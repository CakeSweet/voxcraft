"""Tratamento de ruídos e supressão espectral em tempo real pré-filtros.

Combina múltiplos estágios profissionais executados exclusivamente na voz raiz
antes de qualquer efeito/modificador:
1. Condicionamento de graves/rumble sub-75 Hz e atenuação cirúrgica de zumbido
   elétrico (50/60 Hz e harmônicos 100/120/150/180/240/300 Hz).
2. Rastreamento de piso de ruído via Minimum Statistics em sub-janelas rolantes
   + IMCRA (adaptação rápida a ventoinhas/ar-condicionado sem absorver fala).
3. VAD com harmonicidade cepstral (faixa de pitch vocal 74–450 Hz) para separar
   voz humana de ruído de fundo, cliques de teclado e batidas na mesa.
4. Supressor instantâneo de transientes impulsivos (teclado mecânico, mouse e
   batidas/plosivas) sem corte de consoantes durante fala ativa.
5. Ganho Ephraim-Malah MMSE-LSA híbrido (24 bandas Bark + refinamento por bin FFT)
   com proteção de harmônicos vocais e eliminação de ruído musical.
6. Suporte opcional a modelo neural ONNX acelerado por GPU/CPU via ComputeBackend.
"""

from __future__ import annotations

import numpy as np

from .compute_backend import ComputeBackend


def _hz_to_bark(freq_hz: np.ndarray | float) -> np.ndarray | float:
    f = np.asarray(freq_hz, dtype=np.float64)
    return 13.1 * np.arctan(0.00076 * f) + 3.5 * np.arctan((f / 7500.0) ** 2)


def _build_bark_filterbank(
    fft_size: int, sample_rate: float, n_bands: int = 24
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Constrói banco de filtros em escala crítica Bark estilo SpeexDSP/OBS."""
    bins = fft_size // 2 + 1
    freqs = np.fft.rfftfreq(fft_size, d=1.0 / float(sample_rate)).astype(np.float32)

    f_max = min(20000.0, float(sample_rate) * 0.48)
    bark_freqs = _hz_to_bark(freqs)
    bark_pts = np.linspace(0.0, float(_hz_to_bark(f_max)), n_bands + 2)
    centers_bark = bark_pts[1:-1]

    weights = np.zeros((n_bands, bins), dtype=np.float32)
    for b in range(n_bands):
        left = float(bark_pts[b])
        center = float(bark_pts[b + 1])
        right = float(bark_pts[b + 2])
        rising = (bark_freqs - left) / max(1e-6, center - left)
        falling = (right - bark_freqs) / max(1e-6, right - center)
        tri = np.maximum(0.0, np.minimum(rising, falling)).astype(np.float32)
        if float(np.sum(tri)) <= 1e-6:
            nearest = int(np.argmin(np.abs(bark_freqs - center)))
            tri[nearest] = 1.0
        weights[b] = tri

    # Análise normalizada por banda (potência média na banda Bark)
    analysis = weights / np.maximum(weights.sum(axis=1, keepdims=True), 1e-12)

    # Síntese Bark -> bins FFT com soma unitária por bin
    synth = weights.T.copy()
    low_bins = bark_freqs <= float(centers_bark[0])
    high_bins = bark_freqs >= float(centers_bark[-1])
    synth[low_bins, :] = 0.0
    synth[low_bins, 0] = 1.0
    synth[high_bins, :] = 0.0
    synth[high_bins, -1] = 1.0

    row_sums = synth.sum(axis=1)
    zero_rows = row_sums <= 1e-6
    if np.any(zero_rows):
        for idx in np.flatnonzero(zero_rows):
            nearest_band = int(np.argmin(np.abs(centers_bark - bark_freqs[idx])))
            synth[idx, nearest_band] = 1.0
        row_sums = synth.sum(axis=1)

    synth /= np.maximum(row_sums[:, None], 1e-12)

    # Máscara das bandas vocais (~95 Hz a ~5 kHz) para estimação global Pframe
    bark_low_voice = float(_hz_to_bark(95.0))
    bark_high_voice = float(_hz_to_bark(min(5000.0, float(sample_rate) * 0.44)))
    voice_band_mask = (centers_bark >= bark_low_voice) & (centers_bark <= bark_high_voice)
    if not np.any(voice_band_mask):
        voice_band_mask = np.ones(n_bands, dtype=bool)

    return analysis.astype(np.float32), synth.astype(np.float32), freqs, voice_band_mask


def _exp1_approx(v: np.ndarray) -> np.ndarray:
    """Aproximação vetorizada da integral exponencial E1(v) para ganho MMSE-LSA."""
    vc = np.clip(v, 1e-5, 35.0)
    small = vc <= 1.0
    out = np.empty_like(vc, dtype=np.float32)

    if np.any(small):
        vs = vc[small]
        out[small] = (
            -np.log(vs)
            - 0.57721566
            + vs * (0.99999193 + vs * (-0.24991055 + vs * (0.05519968 + vs * (-0.00976004 + 0.00107857 * vs))))
        )

    large = ~small
    if np.any(large):
        vl = vc[large]
        num = vl * (vl + 2.334733) + 0.250621
        den = vl * (vl + 3.330657) + 1.681534
        out[large] = (np.exp(-vl) / vl) * (num / den)

    return out


class StreamingNoiseSuppressor:
    """Tratamento de ruídos e supressor espectral em tempo real (Bark + Minimum Statistics + MMSE-LSA)."""

    # (over_subtraction, suppress_db, bark_weight, click_cap, hum_notch_floor, musical_smooth)
    _STRENGTH = (
        (1.20, -20.0, 0.70, 0.14, 0.22, 0.25),   # 0: Leve (-20 dB)
        (1.50, -30.0, 0.72, 0.06, 0.12, 0.45),   # 1: Moderada (-30 dB)
        (1.80, -40.0, 0.74, 0.02, 0.05, 0.65),   # 2: Forte (-40 dB, padrão)
        (2.20, -54.0, 0.78, 0.008, 0.02, 0.82),  # 3: Máxima (-54 dB)
    )

    def __init__(
        self,
        sample_rate: float,
        level: int = 2,
        backend: ComputeBackend | None = None,
    ):
        self.sample_rate = max(8000, int(round(sample_rate)))
        self.level = 2
        self.set_level(level)
        self._backend = backend or ComputeBackend.get_default()

        # Sessão ONNX neural opcional (GPU CUDA/DirectML/CoreML ou CPU) se presente no sistema
        self._onnx_session, self._onnx_model_path = self._backend.load_optional_onnx_session(
            "VOXCRAFT_DENOISE_ONNX", "denoiser.onnx"
        )

        self.hop_samples = max(1, int(round(self.sample_rate / 100.0)))
        self.frame_samples = self.hop_samples * 2
        self.fft_size = 1 << (self.frame_samples - 1).bit_length()
        self.window = np.sqrt(
            np.hanning(self.frame_samples + 1)[:-1]
        ).astype(np.float32)

        self._input = np.empty(0, dtype=np.float32)
        self._previous_input = np.zeros(self.hop_samples, dtype=np.float32)
        self._frame_buf = np.zeros(self.frame_samples, dtype=np.float32)
        self._windowed_frame = np.zeros(self.frame_samples, dtype=np.float32)
        self._overlap = np.zeros(self.hop_samples, dtype=np.float32)
        # Buffer de saída mantém callbacks contínuos durante o look-ahead de 20 ms.
        self._output = np.zeros(self.frame_samples, dtype=np.float32)
        self._first_frame = True

        self._n_bands = 24
        (
            self._bark_filter,
            self._bark_synth,
            self._freqs,
            self._voice_band_mask,
        ) = _build_bark_filterbank(self.fft_size, self.sample_rate, self._n_bands)
        self._bark_col_sum = self._bark_filter.sum(axis=0).astype(np.float32)
        bins = self.fft_size // 2 + 1
        self._bins = bins
        self._cep_log_ps = np.zeros(bins, dtype=np.float32)

        # Máscaras de faixa espectral para tratamento de ruídos
        self._voice_mask = (self._freqs >= 95.0) & (self._freqs <= min(4200.0, self.sample_rate * 0.45))
        self._cep_voice_mask = (self._freqs >= 80.0) & (self._freqs <= min(3000.0, self.sample_rate * 0.40))
        self._low_voice_mask = (self._freqs >= 95.0) & (self._freqs <= 1200.0)
        self._mid_voice_mask = (self._freqs >= 250.0) & (self._freqs <= 3200.0)
        self._high_mask = self._freqs >= min(2800.0, self.sample_rate * 0.28)
        self._rumble_mask = (self._freqs > 14.0) & (self._freqs < 75.0)
        self._thump_mask = (self._freqs > 14.0) & (self._freqs < 160.0)

        # Bins candidatos de zumbido elétrico (50 Hz e 60 Hz + harmônicos até 300 Hz)
        hum_freqs = (50.0, 60.0, 100.0, 120.0, 150.0, 180.0, 200.0, 240.0, 250.0, 300.0)
        hum_indices: list[int] = []
        bin_hz = float(self.sample_rate) / float(self.fft_size)
        for hf in hum_freqs:
            if hf < self.sample_rate * 0.4:
                k = int(round(hf / bin_hz))
                if 1 <= k < bins - 3 and k not in hum_indices:
                    hum_indices.append(k)
        self._hum_bins = np.asarray(hum_indices, dtype=np.int32)
        self._hum_score = np.zeros(len(self._hum_bins), dtype=np.float32)
        self._hum_neighbors: list[np.ndarray] = []
        for k in hum_indices:
            n_lo = max(1, k - 3)
            n_hi = min(bins - 1, k + 4)
            left = np.arange(n_lo, max(n_lo, k - 1), dtype=np.int32)
            right = np.arange(min(bins, k + 2), n_hi, dtype=np.int32)
            self._hum_neighbors.append(np.concatenate((left, right)))

        # Faixa cepstral para pitch humano (74 Hz .. 450 Hz) -> quefrency em amostras
        self._pitch_q_min = max(4, int(round(self.sample_rate / 450.0)))
        self._pitch_q_max = min(self.fft_size // 2 - 2, int(round(self.sample_rate / 74.0)))

        # Estado IMCRA + Minimum Statistics em 6 sub-janelas rolantes (15 quadros = 150 ms cada)
        self._history_count = 0
        self._noise_power = np.zeros(bins, dtype=np.float32)
        self._S = np.zeros(bins, dtype=np.float32)
        self._Smin = np.zeros(bins, dtype=np.float32)
        self._Stmp = np.zeros(bins, dtype=np.float32)
        self._subwin_count = 6
        self._subwin_len = 15
        self._subwin_mins = np.full((self._subwin_count, bins), np.inf, dtype=np.float32)
        self._subwin_idx = 0
        self._min_count = 0
        self._padded_ps = np.zeros(bins + 2, dtype=np.float32)

        # Memória espectral Ephraim-Malah e pós-filtro anti-ruído musical
        self._old_ps = np.zeros(bins, dtype=np.float32)
        self._old_band_ps = np.zeros(self._n_bands, dtype=np.float32)
        self._band_zeta = np.zeros(self._n_bands, dtype=np.float32)
        self._gain = np.ones(bins, dtype=np.float32)
        self._padded_gain = np.ones(bins + 2, dtype=np.float32)
        self._padded_gain5 = np.ones(bins + 4, dtype=np.float32)

        self._p_frame = 0.02
        self._speech_hangover = 0
        self._harmonicity_smooth = 0.0
        self._prev_high_energy = 0.0
        self._prev_thump_energy = 0.0

    def set_level(self, level: int) -> None:
        if type(level) is not int or level not in range(len(self._STRENGTH)):
            raise ValueError("O nível da supressão de ruído precisa estar entre 0 e 3.")
        self.level = level

    def reset(self) -> None:
        self._input = np.empty(0, dtype=np.float32)
        self._previous_input.fill(0)
        self._frame_buf.fill(0)
        self._windowed_frame.fill(0)
        self._overlap.fill(0)
        self._output = np.zeros(self.frame_samples, dtype=np.float32)
        self._first_frame = True

        self._history_count = 0
        self._noise_power.fill(0)
        self._S.fill(0)
        self._Smin.fill(0)
        self._Stmp.fill(0)
        self._subwin_mins.fill(np.inf)
        self._subwin_idx = 0
        self._min_count = 0
        self._padded_ps.fill(0)
        self._hum_score.fill(0)

        self._old_ps.fill(0)
        self._old_band_ps.fill(0)
        self._band_zeta.fill(0)
        self._gain.fill(1)
        self._padded_gain.fill(1)
        self._padded_gain5.fill(1)

        self._p_frame = 0.02
        self._speech_hangover = 0
        self._harmonicity_smooth = 0.0
        self._prev_high_energy = 0.0
        self._prev_thump_energy = 0.0

    def _compute_cepstral_harmonicity(self, ps: np.ndarray, low_voice_energy: float, high_energy: float) -> float:
        """Mede periodicidade harmônica de voz (74–450 Hz) restrita à banda vocal 80–3000 Hz."""
        if self._pitch_q_max <= self._pitch_q_min + 2:
            return 0.0
        # Cliques agudos (ex.: 5 kHz) sem energia vocal em 95–1200 Hz não possuem harmonicidade vocal
        if low_voice_energy < high_energy * 0.35 or low_voice_energy < 1e-9:
            return 0.0
        band_ps = ps[self._cep_voice_mask]
        floor = float(np.median(band_ps)) + 1e-12
        log_ps = self._cep_log_ps
        log_ps.fill(np.float32(np.log(floor)))
        log_ps[self._cep_voice_mask] = np.log(np.maximum(band_ps, 1e-12)).astype(np.float32)
        cep = self._backend.irfft(log_ps, n=self.fft_size)
        pitch_band = cep[self._pitch_q_min:self._pitch_q_max]
        peak = float(np.max(pitch_band))
        baseline = float(np.median(np.abs(pitch_band))) + 1e-5
        score = (peak / baseline - 2.8) / 5.5
        return float(np.clip(score, 0.0, 1.0))

    def _analyze_frame(
        self, ps: np.ndarray, band_ps: np.ndarray, frame_rms: float
    ) -> tuple[bool, bool, bool, bool, float]:
        """Analisa características do quadro: voz tonal/harmônica, cliques impulsivos e batidas na mesa."""
        voice_power = ps[self._voice_mask]
        if len(voice_power) > 4:
            vp = np.maximum(voice_power, 1e-14)
            arith_mean = float(np.mean(vp))
            geom_mean = float(np.exp(np.mean(np.log(vp))))
            flatness = geom_mean / max(arith_mean, 1e-14)
            peak_ratio = float(np.max(vp)) / max(float(np.median(vp)), 1e-14)
        else:
            flatness = 1.0
            peak_ratio = 1.0

        low_voice_energy = float(np.sum(ps[self._low_voice_mask]))
        mid_voice_energy = float(np.sum(ps[self._mid_voice_mask]))
        high_energy = float(np.sum(ps[self._high_mask])) if np.any(self._high_mask) else 0.0
        thump_energy = float(np.sum(ps[self._thump_mask])) if np.any(self._thump_mask) else 0.0

        harmonicity = (
            self._compute_cepstral_harmonicity(ps, low_voice_energy, high_energy)
            if frame_rms >= 0.004
            else 0.0
        )
        self._harmonicity_smooth = 0.55 * self._harmonicity_smooth + 0.45 * harmonicity

        total_energy = float(np.sum(ps[1:])) + 1e-12
        # Captura DC puro e degraus DC (look-ahead inicial) sem confundir com ruído
        dc_dominant = float(ps[0]) > total_energy * 1.0 and frame_rms > 0.02

        # Exclui zumbido elétrico isolado (<130 Hz) e cliques puramente agudos (>2.8 kHz) de voz tonal
        has_vocal_body = (low_voice_energy + mid_voice_energy) > (high_energy * 0.85) and (
            mid_voice_energy > thump_energy * 0.25 or low_voice_energy > thump_energy * 0.50
        )
        is_strong_tonal_voice = dc_dominant or (
            has_vocal_body
            and frame_rms >= 0.015
            and (
                (flatness < 0.18 and peak_ratio > 25.0)
                or (harmonicity > 0.62 and flatness < 0.30 and peak_ratio > 12.0)
            )
        )

        # Detecção de transientes impulsivos (teclado mecânico, mouse, estalos e batidas na mesa)
        if self._history_count >= 4:
            prev_band_total = float(np.dot(self._bark_col_sum, self._S)) + 1e-12
            curr_band_total = float(np.sum(band_ps))
            is_sudden_burst = curr_band_total > prev_band_total * 2.2
            high_burst = high_energy > max(self._prev_high_energy * 2.8, 1e-8)
            thump_burst = thump_energy > max(self._prev_thump_energy * 3.2, 1e-8)
        else:
            is_sudden_burst = False
            high_burst = False
            thump_burst = False

        if self._history_count == 0:
            self._prev_high_energy = high_energy
            self._prev_thump_energy = thump_energy
        else:
            if not high_burst:
                self._prev_high_energy = 0.85 * self._prev_high_energy + 0.15 * high_energy
            if not thump_burst:
                self._prev_thump_energy = 0.85 * self._prev_thump_energy + 0.15 * thump_energy

        speech_inactive = self._p_frame < 0.42 and self._speech_hangover == 0 and not is_strong_tonal_voice

        # Clique impulsivo de teclado / mouse (salto agudo sem base vocal, mesmo em quadros adjacentes)
        is_impulsive_click = (
            speech_inactive
            and high_energy > low_voice_energy * 1.20
            and (is_sudden_burst or high_burst)
        )

        # Batida na mesa / plosiva sub-160 Hz sem corpo vocal nos médios
        is_desk_thump = (
            speech_inactive
            and thump_burst
            and thump_energy > (mid_voice_energy * 2.8 + 1e-9)
            and harmonicity < 0.40
        )

        is_vocal_frame = is_strong_tonal_voice or self._p_frame > 0.68
        return is_strong_tonal_voice, is_vocal_frame, is_impulsive_click, is_desk_thump, harmonicity

    def _update_noise_imcra(
        self,
        ps: np.ndarray,
        is_strong_tonal_voice: bool,
        is_vocal_frame: bool,
        is_transient: bool,
    ) -> bool:
        """Estima o piso de ruído por bin usando Minimum Statistics em sub-janelas + IMCRA."""
        self._padded_ps[1:-1] = ps
        self._padded_ps[0] = ps[0]
        self._padded_ps[-1] = ps[-1]
        s_cur = (
            0.15 * self._padded_ps[:-2]
            + 0.70 * self._padded_ps[1:-1]
            + 0.15 * self._padded_ps[2:]
        ).astype(np.float32)

        mean_ps = float(np.mean(ps))
        if self._history_count == 0:
            # Ignora silêncio digital puro (ex.: pré-roll STFT inicial do AEC ou mic mutado)
            # para não congelar o piso de ruído em ~1e-19 e travar p_frame em 1.0!
            if mean_ps < 1e-10 or is_strong_tonal_voice or is_transient:
                return False
            self._S[:] = s_cur
            self._Smin[:] = s_cur
            self._Stmp[:] = s_cur
            self._subwin_mins[:] = s_cur[None, :]
            self._noise_power[:] = s_cur * 1.15
            self._history_count = 1
            self._min_count = 0
            return True

        # Recupera automaticamente se o perfil tiver sido inicializado em piso próximo de zero
        if (
            float(np.mean(self._noise_power)) < 1e-10
            and mean_ps > 1e-8
            and not is_strong_tonal_voice
            and not is_transient
        ):
            self._S[:] = s_cur
            self._Smin[:] = s_cur
            self._Stmp[:] = s_cur
            self._subwin_mins[:] = s_cur[None, :]
            self._noise_power[:] = s_cur * 1.15
            self._history_count = 1
            self._min_count = 0
            return True

        # Em transientes impulsivos, congela o estimador de ruído para não contaminar o piso
        if is_transient:
            return True

        self._S = (0.78 * self._S + 0.22 * s_cur).astype(np.float32)

        # Minimum Statistics em 6 sub-janelas rolantes (acompanha mudanças de ventoinha/AC em ~150–900 ms)
        np.minimum(self._Smin, self._S, out=self._Smin)
        if not is_vocal_frame:
            np.minimum(self._Stmp, self._S, out=self._Stmp)
            self._min_count += 1
            if self._min_count >= self._subwin_len:
                self._subwin_mins[self._subwin_idx] = self._Stmp
                self._subwin_idx = (self._subwin_idx + 1) % self._subwin_count
                rolling_min = np.min(self._subwin_mins, axis=0)
                self._Smin[:] = np.minimum(rolling_min, self._Smin * 1.8 + 1e-12)
                self._Stmp[:] = self._S
                self._min_count = 0

        # Classificação probabilística de bins de ruído
        is_noise_bin = (self._S <= 2.25 * self._Smin) | (ps <= self._noise_power)

        if self._history_count < 16 and not is_vocal_frame:
            beta_up = 1.0 / float(self._history_count + 1)
            beta_down = beta_up
        else:
            beta_up = 0.045 if not is_vocal_frame else 0.012
            beta_down = 0.085

        target_psd = ps * 1.18
        down_mask = ps < self._noise_power
        if np.any(down_mask):
            self._noise_power[down_mask] += beta_down * (
                target_psd[down_mask] - self._noise_power[down_mask]
            )

        up_mask = (~down_mask) & is_noise_bin
        if is_vocal_frame:
            up_mask &= self._S <= 1.70 * self._Smin
        if np.any(up_mask):
            self._noise_power[up_mask] += beta_up * (
                target_psd[up_mask] - self._noise_power[up_mask]
            )

        if not is_vocal_frame:
            self._history_count = min(self._history_count + 1, 1_000_000)

        # Rastreamento adaptativo de zumbido elétrico estacionário (50/60 Hz e harmônicos)
        if self._history_count >= 5 and len(self._hum_bins) > 0:
            for idx, (k, neigh_idx) in enumerate(zip(self._hum_bins, self._hum_neighbors)):
                # Compara energia mínima persistente no bin de rede elétrica com seus vizinhos imediatos
                local_floor = float(np.median(self._noise_power[neigh_idx])) if len(neigh_idx) else 1e-12
                hum_peak = float(self._noise_power[k])
                ratio = hum_peak / max(local_floor, 1e-12)
                if ratio > 3.5:
                    self._hum_score[idx] = min(1.0, self._hum_score[idx] + 0.14)
                else:
                    self._hum_score[idx] = max(0.0, self._hum_score[idx] - 0.05)

        return True

    def _apply_optional_onnx_mask(self, ps: np.ndarray, target_gain: np.ndarray) -> np.ndarray:
        """Integra máscara de modelo neural ONNX (GPU/CPU) quando configurado pelo usuário."""
        if self._onnx_session is None:
            return target_gain
        try:
            inp = self._onnx_session.get_inputs()[0]
            mag = np.sqrt(np.maximum(ps, 1e-12)).astype(np.float32)
            # Aceita modelos que recebem espectro de magnitude (1, bins) ou (1, 1, bins)
            shape = inp.shape
            if len(shape) == 3 and (shape[-1] in (self._bins, None) or isinstance(shape[-1], str)):
                feed = mag[None, None, :]
            elif len(shape) == 2 and (shape[-1] in (self._bins, None) or isinstance(shape[-1], str)):
                feed = mag[None, :]
            else:
                return target_gain
            out = self._onnx_session.run(None, {inp.name: feed})[0]
            mask = np.asarray(out, dtype=np.float32).reshape(-1)
            if len(mask) == self._bins and np.isfinite(mask).all():
                mask = np.clip(mask, 0.0, 1.0)
                return (0.40 * target_gain + 0.60 * mask).astype(np.float32)
        except Exception:
            # Desativa silenciosamente se o modelo tiver assinatura incompatível para não afetar tempo real
            self._onnx_session = None
        return target_gain

    def _process_frame(self, block: np.ndarray) -> np.ndarray:
        self._frame_buf[:self.hop_samples] = self._previous_input
        self._frame_buf[self.hop_samples:] = block
        self._previous_input[:] = block

        np.multiply(self._frame_buf, self.window, out=self._windowed_frame)
        spectrum = self._backend.rfft(self._windowed_frame, n=self.fft_size)
        ps = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float32)
        band_ps = (self._bark_filter @ ps).astype(np.float32)
        frame_rms = float(np.sqrt(np.mean(self._frame_buf * self._frame_buf) + 1e-12))

        (
            is_strong_tonal_voice,
            is_vocal_frame,
            is_impulsive_click,
            is_desk_thump,
            harmonicity,
        ) = self._analyze_frame(ps, band_ps, frame_rms)

        is_transient = is_impulsive_click or is_desk_thump
        profile_ready = self._update_noise_imcra(
            ps, is_strong_tonal_voice, is_vocal_frame, is_transient
        )

        if profile_ready:
            (
                over_sub,
                suppress_db,
                bark_weight,
                click_cap,
                hum_notch_floor,
                musical_smooth,
            ) = self._STRENGTH[self.level]
            gain_floor = float(10.0 ** (suppress_db / 20.0))

            noise_eff = np.maximum(self._noise_power * over_sub, 1e-12)
            band_noise = np.maximum((self._bark_filter @ noise_eff).astype(np.float32), 1e-12)

            # 1. Estágio em 24 bandas Bark (Decision-Directed a priori SNR + Pframe com harmonicidade)
            band_post = np.clip(band_ps / band_noise - 1.0, 0.0, 100.0)
            band_prior = np.maximum(
                0.86 * (self._old_band_ps / band_noise) + 0.14 * band_post,
                1e-4,
            )
            self._band_zeta = (0.68 * self._band_zeta + 0.32 * band_prior).astype(np.float32)

            if not is_transient:
                voice_zeta = self._band_zeta[self._voice_band_mask]
                mean_zeta = float(np.mean(voice_zeta))
                max_zeta = float(np.max(voice_zeta))
                speech_score = (
                    0.42 * float(np.log1p(mean_zeta * 2.0))
                    + 0.48 * float(np.log1p(max_zeta * 0.85))
                    + 0.32 * harmonicity
                )
                raw_p_frame = float(np.clip((speech_score - 0.34) / 1.15, 0.015, 0.995))

                if raw_p_frame > 0.52 or is_strong_tonal_voice:
                    self._speech_hangover = 10  # ~100 ms preserva terminações suaves sem alongar ruído
                elif self._speech_hangover > 0:
                    self._speech_hangover -= 1
                    raw_p_frame = max(raw_p_frame, 0.52)

                p_coeff = 0.82 if raw_p_frame > self._p_frame else 0.32
                self._p_frame += p_coeff * (raw_p_frame - self._p_frame)

            q_local = np.clip(
                0.96 - 0.86 * self._p_frame * np.minimum(self._band_zeta / 1.4, 1.0),
                0.04,
                0.985,
            ).astype(np.float32)

            nu_b = (band_prior / (1.0 + band_prior)) * (1.0 + band_post)
            e1_b = _exp1_approx(nu_b)
            gh1_b = np.minimum((band_prior / (1.0 + band_prior)) * np.exp(0.5 * np.minimum(e1_b, 14.0)), 1.0)
            p_band = 1.0 / (
                1.0 + (q_local / (1.0 - q_local)) * (1.0 + band_prior) * np.exp(-np.minimum(nu_b, 25.0))
            )
            band_gain = ((gh1_b ** p_band) * (gain_floor ** (1.0 - p_band))).astype(np.float32)

            # 2. Refinamento por bin FFT (remove zumbidos tonais e preserva harmônicos vocais)
            bin_post = np.clip(ps / noise_eff - 1.0, 0.0, 100.0)
            bin_prior = np.maximum(
                0.88 * (self._old_ps / noise_eff) + 0.12 * bin_post,
                1e-4,
            )
            nu_k = (bin_prior / (1.0 + bin_prior)) * (1.0 + bin_post)
            e1_k = _exp1_approx(nu_k)
            gh1_k = np.minimum((bin_prior / (1.0 + bin_prior)) * np.exp(0.5 * np.minimum(e1_k, 14.0)), 1.0)
            p_bin_prior = np.clip((self._bark_synth @ p_band).astype(np.float32), 0.015, 0.992)
            q_k = 1.0 - p_bin_prior
            p_k = 1.0 / (
                1.0 + (q_k / (1.0 - q_k)) * (1.0 + bin_prior) * np.exp(-np.minimum(nu_k, 25.0))
            )
            bin_gain = ((gh1_k ** p_k) * (gain_floor ** (1.0 - p_k))).astype(np.float32)

            bark_to_bin = (self._bark_synth @ band_gain).astype(np.float32)
            target_gain = bark_weight * bark_to_bin + (1.0 - bark_weight) * bin_gain

            # 3. Proteção de harmônicos vocais quando há fala confirmada (evita voz metálica/abafada)
            if self._p_frame > 0.55 and harmonicity > 0.35:
                strong_voice_bins = self._voice_mask & (bin_prior > 1.8)
                if np.any(strong_voice_bins):
                    target_gain[strong_voice_bins] = np.maximum(
                        target_gain[strong_voice_bins],
                        np.minimum(1.0, target_gain[strong_voice_bins] * 1.12 + 0.04),
                    )

            # 4. Corte cirúrgico adaptativo de zumbido elétrico (50/60 Hz + harmônicos confirmados)
            if len(self._hum_bins) > 0:
                for idx, k in enumerate(self._hum_bins):
                    score = float(self._hum_score[idx])
                    if score > 0.35:
                        # Permite passagem parcial se houver voz forte exatamente naquele bin, mas corta em pausas
                        notch_cap = hum_notch_floor + (1.0 - hum_notch_floor) * (1.0 - score)
                        if self._p_frame > 0.72 and bin_prior[k] > 8.0:
                            notch_cap = max(notch_cap, 0.45)
                        lo = max(1, int(k) - 1)
                        hi = min(self._bins, int(k) + 2)
                        target_gain[lo:hi] = np.minimum(target_gain[lo:hi], max(gain_floor, notch_cap))

            # 5. Tratamento de transientes impulsivos (cliques de teclado/mouse e batidas na mesa)
            if is_impulsive_click:
                target_gain = np.minimum(target_gain, max(gain_floor, click_cap))
            elif is_desk_thump and np.any(self._thump_mask):
                target_gain[self._thump_mask] = np.minimum(
                    target_gain[self._thump_mask], max(gain_floor, click_cap * 1.4)
                )

            # 6. Eliminação de ruído musical (pós-filtro de regularização espectral em quadros de ruído)
            if self._p_frame < 0.48 and not is_transient:
                self._padded_gain5[2:-2] = target_gain
                self._padded_gain5[:2] = target_gain[0]
                self._padded_gain5[-2:] = target_gain[-1]
                # Média local de 5 bins suprime picos espúrios isolados ("birdies" / ruído aquoso)
                local_avg5 = (
                    0.15 * self._padded_gain5[:-4]
                    + 0.20 * self._padded_gain5[1:-3]
                    + 0.30 * self._padded_gain5[2:-2]
                    + 0.20 * self._padded_gain5[3:-1]
                    + 0.15 * self._padded_gain5[4:]
                ).astype(np.float32)
                # Colapsa ganhos isolados que sobem acima da vizinhança durante silêncio
                quiet_weight = float(np.clip((0.48 - self._p_frame) / 0.40, 0.0, 1.0)) * musical_smooth
                target_gain = np.minimum(
                    target_gain,
                    target_gain * (1.0 - quiet_weight) + local_avg5 * quiet_weight,
                )
                # Piso limpo adicional durante silêncio profundo (sem voz nem harmônicos)
                if self._p_frame < 0.18:
                    silence_scale = 0.55 + 0.45 * (self._p_frame / 0.18)
                    target_gain = np.maximum(gain_floor, target_gain * silence_scale)

            # Suavização espectral leve entre bins vizinhos
            self._padded_gain[1:-1] = target_gain
            self._padded_gain[0] = target_gain[0]
            self._padded_gain[-1] = target_gain[-1]
            target_gain = (
                self._padded_gain[:-2] * 0.12
                + self._padded_gain[1:-1] * 0.76
                + self._padded_gain[2:] * 0.12
            )

            # 7. Atenuação de rumble sub-75 Hz sem tocar no bin DC (0 Hz)
            if np.any(self._rumble_mask):
                rumble_cap = max(gain_floor, 0.18 * (0.15 + 0.85 * self._p_frame))
                target_gain[self._rumble_mask] = np.minimum(target_gain[self._rumble_mask], rumble_cap)

            # 8. Máscara neural ONNX opcional (GPU/CPU)
            if self._onnx_session is not None and not is_transient:
                target_gain = self._apply_optional_onnx_mask(ps, target_gain)

            target_gain = np.clip(target_gain, gain_floor, 1.0).astype(np.float32)

            # Balística de ganho:
            # - Ataque instantâneo para baixo em cliques/batidas impulsivas (corta o pico no 1º quadro!)
            # - Ataque rápido para cima na entrada de fala (preserva consoantes iniciais)
            # - Release suave na voz e firme em silêncio
            if is_impulsive_click:
                self._gain = np.minimum(self._gain * 0.15 + target_gain * 0.85, target_gain * 1.15).astype(np.float32)
            elif is_desk_thump and np.any(self._thump_mask):
                smoothing = np.where(target_gain > self._gain, 0.84, 0.42).astype(np.float32)
                smoothing[self._thump_mask] = 0.92
                self._gain += smoothing * (target_gain - self._gain)
            else:
                down_rate = 0.48 if self._p_frame < 0.30 else 0.34
                smoothing = np.where(target_gain > self._gain, 0.86, down_rate).astype(np.float32)
                self._gain += smoothing * (target_gain - self._gain)

            # Atualiza memória de energia limpa para o próximo quadro (Decision-Directed)
            if not is_transient:
                self._old_band_ps = (
                    0.20 * self._old_band_ps + 0.80 * (band_gain * band_gain) * band_ps
                ).astype(np.float32)
                self._old_ps = (
                    0.20 * self._old_ps + 0.80 * (self._gain * self._gain) * ps
                ).astype(np.float32)
        else:
            self._old_band_ps = (0.20 * self._old_band_ps + 0.80 * band_ps).astype(np.float32)
            self._old_ps = (0.20 * self._old_ps + 0.80 * ps).astype(np.float32)
            self._gain += 0.85 * (1.0 - self._gain)

        filtered = self._backend.irfft(spectrum * self._gain, n=self.fft_size)[:self.frame_samples]
        filtered = (filtered * self.window).astype(np.float32)

        output = self._overlap + filtered[:self.hop_samples]
        self._overlap[:] = filtered[self.hop_samples:]
        return output

    def process(self, samples: np.ndarray) -> np.ndarray:
        source = np.asarray(samples, dtype=np.float32).reshape(-1)
        count = len(source)
        if not count:
            return source.copy()
        if not np.isfinite(source).all():
            source = np.nan_to_num(source, nan=0.0, posinf=0.0, neginf=0.0)

        buf = np.concatenate((self._input, source)) if len(self._input) else source
        pos = 0
        end = len(buf)
        produced = []
        while end - pos >= self.hop_samples:
            block = buf[pos:pos + self.hop_samples]
            pos += self.hop_samples
            frame_output = self._process_frame(block)
            if self._first_frame:
                # Esse quadro só contém o pré-roll silencioso anterior à entrada.
                self._first_frame = False
            else:
                produced.append(frame_output)
        self._input = buf[pos:].copy() if pos < end else np.empty(0, dtype=np.float32)

        if produced:
            self._output = np.concatenate((self._output, *produced))

        if len(self._output) < count:
            self._output = np.pad(self._output, (0, count - len(self._output)))
        output = self._output[:count].copy()
        self._output = self._output[count:].copy() if len(self._output) > count else np.empty(0, dtype=np.float32)
        if not np.isfinite(output).all():
            output = np.nan_to_num(output, nan=0.0, posinf=0.0, neginf=0.0)
        return output
