"""Supressão de ruído em tempo real baseada no algoritmo do OBS (SpeexDSP: Bark + IMCRA + Ephraim-Malah MMSE-LSA)."""

from __future__ import annotations

import numpy as np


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

    # Máscara das bandas vocais (~100 Hz a ~5 kHz) para estimação global Pframe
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
    """Supressor de ruído estilo OBS Studio (SpeexDSP: 24 bandas Bark, IMCRA e MMSE-LSA)."""

    # (over_subtraction, suppress_db, bark_weight, click_cap)
    _STRENGTH = (
        (1.15, -18.0, 0.72, 0.25),   # 0: Leve (-18 dB)
        (1.40, -26.0, 0.74, 0.12),   # 1: Moderada (-26 dB)
        (1.65, -35.0, 0.76, 0.04),   # 2: Forte (-35 dB, padrão estilo OBS)
        (2.00, -48.0, 0.80, 0.015),  # 3: Máxima (-48 dB)
    )

    def __init__(self, sample_rate: float, level: int = 2):
        self.sample_rate = max(8000, int(round(sample_rate)))
        self.level = 2
        self.set_level(level)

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
        # Buffer de saída para manter callbacks contínuos durante o look-ahead.
        self._output = np.zeros(self.frame_samples, dtype=np.float32)
        self._first_frame = True

        self._n_bands = 24
        (
            self._bark_filter,
            self._bark_synth,
            self._freqs,
            self._voice_band_mask,
        ) = _build_bark_filterbank(self.fft_size, self.sample_rate, self._n_bands)
        bins = self.fft_size // 2 + 1

        # Máscaras auxiliares para distinguir fala pura na inicialização, cliques e rumble sub-65 Hz
        self._voice_mask = (self._freqs >= 95.0) & (self._freqs <= min(4200.0, self.sample_rate * 0.45))
        self._low_voice_mask = (self._freqs >= 95.0) & (self._freqs <= 1200.0)
        self._high_mask = self._freqs >= min(3200.0, self.sample_rate * 0.30)
        self._rumble_mask = (self._freqs > 14.0) & (self._freqs < 65.0)

        # Estado IMCRA (Improved Minima Controlled Recursive Averaging) estilo SpeexDSP
        self._history_count = 0
        self._noise_power = np.zeros(bins, dtype=np.float32)
        self._S = np.zeros(bins, dtype=np.float32)
        self._Smin = np.zeros(bins, dtype=np.float32)
        self._Stmp = np.zeros(bins, dtype=np.float32)
        self._padded_ps = np.zeros(bins + 2, dtype=np.float32)
        self._min_count = 0

        # Memória espectral Ephraim-Malah (old_ps, zeta, Pframe e ganhos suavizados)
        self._old_ps = np.zeros(bins, dtype=np.float32)
        self._old_band_ps = np.zeros(self._n_bands, dtype=np.float32)
        self._band_zeta = np.zeros(self._n_bands, dtype=np.float32)
        self._gain = np.ones(bins, dtype=np.float32)
        self._padded_gain = np.ones(bins + 2, dtype=np.float32)

        self._p_frame = 0.02
        self._speech_hangover = 0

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
        self._padded_ps.fill(0)
        self._min_count = 0

        self._old_ps.fill(0)
        self._old_band_ps.fill(0)
        self._band_zeta.fill(0)
        self._gain.fill(1)
        self._padded_gain.fill(1)

        self._p_frame = 0.02
        self._speech_hangover = 0

    def _analyze_frame(
        self, ps: np.ndarray, band_ps: np.ndarray, frame_rms: float
    ) -> tuple[bool, bool, bool]:
        """Analisa características do quadro para partida segura, fala tonal e cliques impulsivos."""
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

        total_energy = float(np.sum(ps[1:])) + 1e-12
        dc_dominant = float(ps[0]) > total_energy * 4.0 and frame_rms > 0.02
        is_strong_tonal_voice = dc_dominant or (
            flatness < 0.18 and peak_ratio > 25.0 and frame_rms >= 0.015
        )

        low_voice_energy = float(np.sum(ps[self._low_voice_mask]))
        high_energy = float(np.sum(ps[self._high_mask])) if np.any(self._high_mask) else 0.0

        # Clique impulsivo: salto brusco de energia aguda sobre fundo já conhecido, sem fala ativa
        if self._history_count >= 4:
            prev_band_total = float(np.sum(self._bark_filter @ self._S)) + 1e-12
            curr_band_total = float(np.sum(band_ps))
            is_sudden_burst = curr_band_total > prev_band_total * 3.0
        else:
            is_sudden_burst = False

        is_impulsive_click = (
            is_sudden_burst
            and high_energy > low_voice_energy * 1.35
            and not is_strong_tonal_voice
            and self._p_frame < 0.35
            and self._speech_hangover == 0
        )

        is_vocal_frame = is_strong_tonal_voice or self._p_frame > 0.72
        return is_strong_tonal_voice, is_vocal_frame, is_impulsive_click

    def _update_noise_imcra(
        self,
        ps: np.ndarray,
        is_strong_tonal_voice: bool,
        is_vocal_frame: bool,
        is_impulsive_click: bool,
    ) -> bool:
        """Estima o piso de ruído por bin usando IMCRA (S, Smin, Stmp) estilo SpeexDSP/OBS."""
        # Suavização espectral entre bins vizinhos antes da estimativa de mínimo
        self._padded_ps[1:-1] = ps
        self._padded_ps[0] = ps[0]
        self._padded_ps[-1] = ps[-1]
        s_cur = (
            0.15 * self._padded_ps[:-2]
            + 0.70 * self._padded_ps[1:-1]
            + 0.15 * self._padded_ps[2:]
        ).astype(np.float32)

        if self._history_count == 0:
            if is_strong_tonal_voice or is_impulsive_click:
                return False
            self._S[:] = s_cur
            self._Smin[:] = s_cur
            self._Stmp[:] = s_cur
            self._noise_power[:] = s_cur * 1.15
            self._history_count = 1
            self._min_count = 0
            return True

        self._S = 0.80 * self._S + 0.20 * s_cur

        # Mínimo sempre acompanha quedas imediatas do ambiente
        np.minimum(self._Smin, self._S, out=self._Smin)
        if not is_vocal_frame and not is_impulsive_click:
            np.minimum(self._Stmp, self._S, out=self._Stmp)
            self._min_count += 1
            if self._min_count >= 120:
                self._Smin[:] = np.minimum(self._Stmp, self._Smin * 1.6 + 1e-12)
                self._Stmp[:] = self._S
                self._min_count = 0

        if is_impulsive_click:
            return True

        # update_noise_prob estilo SpeexDSP: bins próximos do mínimo são ruído puro
        is_noise_bin = (self._S <= 2.3 * self._Smin) | (ps <= self._noise_power)

        if self._history_count < 18 and not is_vocal_frame:
            beta_up = 1.0 / float(self._history_count + 1)
            beta_down = beta_up
        else:
            beta_up = 0.035 if not is_vocal_frame else 0.015
            beta_down = 0.075

        target_psd = ps * 1.15
        down_mask = ps < self._noise_power
        if np.any(down_mask):
            self._noise_power[down_mask] += beta_down * (
                target_psd[down_mask] - self._noise_power[down_mask]
            )

        up_mask = (~down_mask) & is_noise_bin
        if is_vocal_frame:
            up_mask &= self._S <= 1.75 * self._Smin
        if np.any(up_mask):
            self._noise_power[up_mask] += beta_up * (
                target_psd[up_mask] - self._noise_power[up_mask]
            )

        if not is_vocal_frame:
            self._history_count = min(self._history_count + 1, 1_000_000)

        return True

    def _process_frame(self, block: np.ndarray) -> np.ndarray:
        self._frame_buf[:self.hop_samples] = self._previous_input
        self._frame_buf[self.hop_samples:] = block
        self._previous_input[:] = block

        np.multiply(self._frame_buf, self.window, out=self._windowed_frame)
        spectrum = np.fft.rfft(self._windowed_frame, n=self.fft_size)
        ps = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float32)
        band_ps = (self._bark_filter @ ps).astype(np.float32)
        frame_rms = float(np.sqrt(np.mean(self._frame_buf * self._frame_buf) + 1e-12))

        is_strong_tonal_voice, is_vocal_frame, is_impulsive_click = self._analyze_frame(
            ps, band_ps, frame_rms
        )
        profile_ready = self._update_noise_imcra(
            ps, is_strong_tonal_voice, is_vocal_frame, is_impulsive_click
        )

        if profile_ready:
            over_sub, suppress_db, bark_weight, click_cap = self._STRENGTH[self.level]
            gain_floor = float(10.0 ** (suppress_db / 20.0))

            noise_eff = np.maximum(self._noise_power * over_sub, 1e-12)
            band_noise = np.maximum((self._bark_filter @ noise_eff).astype(np.float32), 1e-12)

            # 1. Estágio em 24 bandas Bark (Decision-Directed a priori SNR + Pframe estilo SpeexDSP)
            band_post = np.clip(band_ps / band_noise - 1.0, 0.0, 100.0)
            band_prior = np.maximum(
                0.86 * (self._old_band_ps / band_noise) + 0.14 * band_post,
                1e-4,
            )
            self._band_zeta = (0.70 * self._band_zeta + 0.30 * band_prior).astype(np.float32)

            if not is_impulsive_click:
                voice_zeta = self._band_zeta[self._voice_band_mask]
                mean_zeta = float(np.mean(voice_zeta))
                max_zeta = float(np.max(voice_zeta))
                speech_score = 0.45 * float(np.log1p(mean_zeta * 2.0)) + 0.55 * float(np.log1p(max_zeta * 0.8))
                raw_p_frame = float(np.clip((speech_score - 0.30) / 1.15, 0.02, 0.995))

                if raw_p_frame > 0.52:
                    self._speech_hangover = 10  # ~100 ms preserva terminações suaves sem alongar ruído
                elif self._speech_hangover > 0:
                    self._speech_hangover -= 1
                    raw_p_frame = max(raw_p_frame, 0.55)

                p_coeff = 0.78 if raw_p_frame > self._p_frame else 0.28
                self._p_frame += p_coeff * (raw_p_frame - self._p_frame)

            q_local = np.clip(
                0.95 - 0.85 * self._p_frame * np.minimum(self._band_zeta / 1.5, 1.0),
                0.05,
                0.98,
            ).astype(np.float32)

            nu_b = (band_prior / (1.0 + band_prior)) * (1.0 + band_post)
            e1_b = _exp1_approx(nu_b)
            gh1_b = np.minimum((band_prior / (1.0 + band_prior)) * np.exp(0.5 * np.minimum(e1_b, 14.0)), 1.0)
            p_band = 1.0 / (
                1.0 + (q_local / (1.0 - q_local)) * (1.0 + band_prior) * np.exp(-np.minimum(nu_b, 25.0))
            )
            band_gain = ((gh1_b ** p_band) * (gain_floor ** (1.0 - p_band))).astype(np.float32)

            # 2. Refinamento por bin FFT (remove zumbidos tonais sem gerar ruído musical)
            bin_post = np.clip(ps / noise_eff - 1.0, 0.0, 100.0)
            bin_prior = np.maximum(
                0.90 * (self._old_ps / noise_eff) + 0.10 * bin_post,
                1e-4,
            )
            nu_k = (bin_prior / (1.0 + bin_prior)) * (1.0 + bin_post)
            e1_k = _exp1_approx(nu_k)
            gh1_k = np.minimum((bin_prior / (1.0 + bin_prior)) * np.exp(0.5 * np.minimum(e1_k, 14.0)), 1.0)
            p_bin_prior = np.clip((self._bark_synth @ p_band).astype(np.float32), 0.02, 0.99)
            q_k = 1.0 - p_bin_prior
            p_k = 1.0 / (
                1.0 + (q_k / (1.0 - q_k)) * (1.0 + bin_prior) * np.exp(-np.minimum(nu_k, 25.0))
            )
            bin_gain = ((gh1_k ** p_k) * (gain_floor ** (1.0 - p_k))).astype(np.float32)

            bark_to_bin = (self._bark_synth @ band_gain).astype(np.float32)
            target_gain = bark_weight * bark_to_bin + (1.0 - bark_weight) * bin_gain

            if is_impulsive_click:
                target_gain = np.minimum(target_gain, max(gain_floor, click_cap))

            # Suavização espectral leve entre bins vizinhos
            self._padded_gain[1:-1] = target_gain
            self._padded_gain[0] = target_gain[0]
            self._padded_gain[-1] = target_gain[-1]
            target_gain = (
                self._padded_gain[:-2] * 0.12
                + self._padded_gain[1:-1] * 0.76
                + self._padded_gain[2:] * 0.12
            )

            # Atenuação de rumble sub-65 Hz sem tocar no bin DC (0 Hz)
            if np.any(self._rumble_mask):
                rumble_cap = max(gain_floor, 0.25 * (0.20 + 0.80 * self._p_frame))
                target_gain[self._rumble_mask] = np.minimum(target_gain[self._rumble_mask], rumble_cap)

            target_gain = np.clip(target_gain, gain_floor, 1.0).astype(np.float32)
            smoothing = np.where(target_gain > self._gain, 0.82, 0.35).astype(np.float32)
            self._gain += smoothing * (target_gain - self._gain)

            # Atualiza memória de energia limpa para o próximo quadro (0.2 / 0.8 estilo SpeexDSP)
            self._old_band_ps = (0.20 * self._old_band_ps + 0.80 * (band_gain * band_gain) * band_ps).astype(
                np.float32
            )
            self._old_ps = (0.20 * self._old_ps + 0.80 * (self._gain * self._gain) * ps).astype(np.float32)
        else:
            self._old_band_ps = (0.20 * self._old_band_ps + 0.80 * band_ps).astype(np.float32)
            self._old_ps = (0.20 * self._old_ps + 0.80 * ps).astype(np.float32)
            self._gain += 0.82 * (1.0 - self._gain)

        filtered = np.fft.irfft(spectrum * self._gain, n=self.fft_size)[:self.frame_samples]
        filtered = (filtered * self.window).astype(np.float32)

        output = self._overlap + filtered[:self.hop_samples]
        self._overlap[:] = filtered[self.hop_samples:]
        return output

    def process(self, samples: np.ndarray) -> np.ndarray:
        source = np.asarray(samples, dtype=np.float32).reshape(-1)
        count = len(source)
        if not count:
            return source.copy()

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
        return output
