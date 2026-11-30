"""Supressão de ruído em tempo real de alta precisão (ERB MMSE-LSA + VAD harmônico)."""

from __future__ import annotations

import numpy as np


def _hz_to_erb(freq_hz: np.ndarray | float) -> np.ndarray | float:
    return 21.4 * np.log10(1.0 + 0.00437 * np.asarray(freq_hz, dtype=np.float64))


def _erb_to_hz(erb: np.ndarray | float) -> np.ndarray | float:
    return (np.power(10.0, np.asarray(erb, dtype=np.float64) / 21.4) - 1.0) / 0.00437


def _build_erb_filterbank(
    fft_size: int, sample_rate: float, n_bands: int = 24
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Constrói matrizes de análise e síntese em escala perceptual ERB."""
    bins = fft_size // 2 + 1
    freqs = np.fft.rfftfreq(fft_size, d=1.0 / float(sample_rate)).astype(np.float32)

    f_min = 50.0
    f_max = min(20000.0, float(sample_rate) * 0.48)
    if f_max <= f_min + 100.0:
        f_max = float(sample_rate) * 0.48

    erb_pts = np.linspace(float(_hz_to_erb(f_min)), float(_hz_to_erb(f_max)), n_bands + 2)
    hz_pts = _erb_to_hz(erb_pts)

    weights = np.zeros((n_bands, bins), dtype=np.float32)
    for b in range(n_bands):
        left = float(hz_pts[b])
        center = float(hz_pts[b + 1])
        right = float(hz_pts[b + 2])
        rising = (freqs - left) / max(1e-6, center - left)
        falling = (right - freqs) / max(1e-6, right - center)
        tri = np.maximum(0.0, np.minimum(rising, falling)).astype(np.float32)
        if float(np.sum(tri)) <= 1e-6:
            nearest = int(np.argmin(np.abs(freqs - center)))
            tri[nearest] = 1.0
        weights[b] = tri

    # Normaliza cada banda pela soma de pesos para obter potência média por banda.
    analysis = weights / np.maximum(weights.sum(axis=1, keepdims=True), 1e-12)

    # Matriz de síntese: garante soma unitária em cada bin FFT para reconstrução transparente.
    synth = weights.T.copy()
    low_bins = freqs <= float(hz_pts[1])
    high_bins = freqs >= float(hz_pts[-2])
    synth[low_bins, :] = 0.0
    synth[low_bins, 0] = 1.0
    synth[high_bins, :] = 0.0
    synth[high_bins, -1] = 1.0

    row_sums = synth.sum(axis=1)
    zero_rows = row_sums <= 1e-6
    if np.any(zero_rows):
        centers = hz_pts[1:-1]
        for idx in np.flatnonzero(zero_rows):
            nearest_band = int(np.argmin(np.abs(centers - freqs[idx])))
            synth[idx, nearest_band] = 1.0
        row_sums = synth.sum(axis=1)

    synth /= np.maximum(row_sums[:, None], 1e-12)
    return analysis.astype(np.float32), synth.astype(np.float32), freqs


def _exp1_approx(v: np.ndarray) -> np.ndarray:
    """Aproximação vetorizada rápida da integral exponencial E1(v) (Abramowitz & Stegun)."""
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
    """Supressor de ruído em tempo real estilo Krisp baseado em bandas ERB, MMSE-LSA, MCRA e VAD harmônico."""

    # (over_subtraction, min_gain_linear, vad_floor_linear, bin_residual_blend)
    _STRENGTH = (
        (1.05, 0.20, 0.30, 0.12),   # 0: Leve (-14 dB máx)
        (1.40, 0.08, 0.13, 0.22),   # 1: Moderada (-22 dB máx)
        (1.80, 0.025, 0.04, 0.32),  # 2: Forte (-32 dB máx, padrão)
        (2.30, 0.008, 0.012, 0.42), # 3: Máxima (-42 dB máx)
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
        self._erb_filter, self._erb_interp, self._freqs = _build_erb_filterbank(
            self.fft_size, self.sample_rate, self._n_bands
        )
        bins = self.fft_size // 2 + 1

        # Máscaras espectrais para detecção de atividade de voz (VAD harmônico + formantes)
        self._voice_mask = (self._freqs >= 95.0) & (self._freqs <= min(4200.0, self.sample_rate * 0.45))
        self._low_voice_mask = (self._freqs >= 95.0) & (self._freqs <= 1200.0)
        self._high_mask = self._freqs >= min(3200.0, self.sample_rate * 0.30)
        self._rumble_mask = (self._freqs > 12.0) & (self._freqs < 68.0)

        # Estado de aprendizado de perfil de ruído (por bin e por banda ERB)
        self._history = np.zeros((48, bins), dtype=np.float32)
        self._history_count = 0
        self._history_index = 0
        self._frames_since_profile = 0
        self._noise_power = np.zeros(bins, dtype=np.float32)

        self._noise_band = np.zeros(self._n_bands, dtype=np.float32)
        self._band_s_fast = np.zeros(self._n_bands, dtype=np.float32)
        self._band_s_slow = np.zeros(self._n_bands, dtype=np.float32)
        self._band_min = np.zeros(self._n_bands, dtype=np.float32)
        self._band_min_tmp = np.zeros(self._n_bands, dtype=np.float32)
        self._min_window_counter = 0
        self._min_initialized = False

        # Estimador Ephraim-Malah (a priori SNR) e ganhos suavizados
        self._prev_band_gain = np.ones(self._n_bands, dtype=np.float32)
        self._prev_band_power = np.zeros(self._n_bands, dtype=np.float32)
        self._gain = np.ones(bins, dtype=np.float32)
        self._padded_gain = np.ones(bins + 2, dtype=np.float32)

        # Hangover de fala e detecção de transientes impulsivos (teclado / mouse)
        self._speech_prob = 0.0
        self._speech_hangover = 0
        self._voiced_streak = 0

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

        self._history.fill(0)
        self._history_count = 0
        self._history_index = 0
        self._frames_since_profile = 0
        self._noise_power.fill(0)

        self._noise_band.fill(0)
        self._band_s_fast.fill(0)
        self._band_s_slow.fill(0)
        self._band_min.fill(0)
        self._band_min_tmp.fill(0)
        self._min_window_counter = 0
        self._min_initialized = False

        self._prev_band_gain.fill(1)
        self._prev_band_power.fill(0)
        self._gain.fill(1)
        self._padded_gain.fill(1)

        self._speech_prob = 0.0
        self._speech_hangover = 0
        self._voiced_streak = 0

    def _analyze_speech_features(
        self, power: np.ndarray, band_power: np.ndarray, frame_rms: float
    ) -> tuple[bool, bool, float]:
        """Distingue voz humana de ruído estacionário e cliques impulsivos (teclado/mouse)."""
        voice_power = power[self._voice_mask]
        if len(voice_power) > 4:
            # Flatness espectral (média geométrica / aritmética): voz tem harmônicos claros (< 0.35);
            # ruído branco/rosa/ventoinha tem espectro plano (> 0.50).
            vp = np.maximum(voice_power, 1e-14)
            arith_mean = float(np.mean(vp))
            geom_mean = float(np.exp(np.mean(np.log(vp))))
            flatness = geom_mean / max(arith_mean, 1e-14)
            peak_ratio = float(np.max(vp)) / max(float(np.median(vp)), 1e-14)
        else:
            flatness = 1.0
            peak_ratio = 1.0

        low_voice_energy = float(np.sum(power[self._low_voice_mask]))
        high_energy = float(np.sum(power[self._high_mask])) if np.any(self._high_mask) else 0.0
        total_energy = float(np.sum(power[1:])) + 1e-12
        low_voice_share = low_voice_energy / total_energy

        # Razão sinal-ruído sobre a estimativa atual de banda
        if self._min_initialized:
            ref_noise = np.maximum(self._noise_band, self._band_min) + 1e-12
            # Foca bandas de voz (bandas 1..17 correspondem ~70 Hz – 4.5 kHz)
            voice_bands = band_power[1:18]
            noise_voice_bands = ref_noise[1:18]
            band_snrs = voice_bands / noise_voice_bands
            max_band_snr = float(np.max(band_snrs)) if len(band_snrs) else 1.0
            mean_voice_snr = float(np.mean(band_snrs)) if len(band_snrs) else 1.0
        else:
            max_band_snr = 1.0
            mean_voice_snr = 1.0

        # Tonalidade / harmonicidade (forte em vogais, sustentações vocais e tons puros)
        is_harmonic = (flatness < 0.32 and peak_ratio > 7.5) or (peak_ratio > 18.0)

        # Energia DC pura ou sub-baixa sem conteúdo de ruído de banda alta também não é ruído aprendível
        dc_dominant = float(power[0]) > total_energy * 4.0 and frame_rms > 0.02

        # Detecta cliques isolados (salto súbito sobre o fundo + predominância aguda sem base harmônica vocal)
        prev_total_band = float(np.sum(self._band_s_slow)) + 1e-12
        curr_total_band = float(np.sum(band_power))
        frame_peak = float(np.max(np.abs(self._frame_buf)))
        crest_factor = frame_peak / max(frame_rms, 1e-12)
        is_sudden_burst = (
            (self._min_initialized and curr_total_band > prev_total_band * 3.0)
            or (not self._min_initialized and crest_factor > 4.6)
        )
        is_impulsive_click = (
            is_sudden_burst
            and high_energy > low_voice_energy * 1.35
            and not is_harmonic
            and self._speech_hangover == 0
            and self._voiced_streak == 0
        )

        # Critério robusto de presença vocal (independente de limite fixo em dB):
        has_voice_snr = (
            self._min_initialized
            and not is_impulsive_click
            and (max_band_snr > 4.2 or mean_voice_snr > 2.6)
            and low_voice_share > 0.14
        )
        is_speech_like = (
            dc_dominant
            or (is_harmonic and frame_rms >= 0.008)
            or (has_voice_snr and (is_harmonic or self._voiced_streak >= 1 or self._speech_hangover > 0))
        )

        # Atualiza contador de streak vocal (protege contra cliques de 1 frame = 10 ms)
        if is_harmonic or (has_voice_snr and low_voice_share > 0.25):
            self._voiced_streak = min(self._voiced_streak + 1, 20)
        else:
            self._voiced_streak = 0

        if is_speech_like and not is_impulsive_click:
            # Hangover de ~180 ms (18 quadros de 10 ms) preserva finais de sílabas e consoantes
            self._speech_hangover = 18
            target_prob = 1.0
        elif self._speech_hangover > 0:
            self._speech_hangover -= 1
            target_prob = 0.72
        else:
            target_prob = 0.0

        prob_coeff = 0.65 if target_prob > self._speech_prob else 0.22
        self._speech_prob += prob_coeff * (target_prob - self._speech_prob)

        return is_speech_like, is_impulsive_click, self._speech_prob

    def _update_noise_profile(
        self,
        power: np.ndarray,
        band_power: np.ndarray,
        frame_rms: float,
        is_speech_like: bool,
        is_impulsive_click: bool,
    ) -> bool:
        # Atualiza rastreador contínuo de mínimos espectrais (MCRA-style), nunca sobre fala forte
        if not self._min_initialized:
            if not is_speech_like and not is_impulsive_click:
                self._band_s_fast[:] = band_power
                self._band_s_slow[:] = band_power
                self._band_min[:] = band_power
                self._band_min_tmp[:] = band_power
                self._min_initialized = True
        else:
            self._band_s_fast = 0.62 * self._band_s_fast + 0.38 * band_power
            if not is_speech_like and not is_impulsive_click:
                self._band_s_slow = 0.84 * self._band_s_slow + 0.16 * band_power
                np.minimum(self._band_min, self._band_s_slow, out=self._band_min)
                np.minimum(self._band_min_tmp, self._band_s_slow, out=self._band_min_tmp)
            self._min_window_counter += 1
            # A cada ~80 quadros (~0,8 s) renova a janela de mínimo para acompanhar mudanças de ambiente
            if self._min_window_counter >= 80:
                self._band_min[:] = np.maximum(self._band_min_tmp, self._band_min * 0.5)
                self._band_min_tmp[:] = self._band_s_slow
                self._min_window_counter = 0

        # Não aprende fala nem cliques transitórios como perfil de ruído de fundo
        if is_speech_like or is_impulsive_click:
            return self._history_count >= 12

        # Se ainda não há ruído de fundo estável, só evita aprender sinais muito fortes com característica tonal
        snr_over_min = (
            float(np.median(band_power / np.maximum(self._band_min, 1e-12)))
            if self._min_initialized
            else 1.0
        )
        if frame_rms >= 10.0 ** (-42.0 / 20.0) and snr_over_min > 3.5:
            return self._history_count >= 12

        self._history[self._history_index] = power
        self._history_index = (self._history_index + 1) % len(self._history)
        self._history_count = min(self._history_count + 1, len(self._history))
        self._frames_since_profile += 1

        if self._history_count == 1:
            self._noise_power[:] = power * 1.25
            self._noise_band[:] = band_power * 1.25
        elif self._history_count >= 12 and self._frames_since_profile >= 3:
            profile = self._history[:self._history_count]
            median_psd = np.median(profile, axis=0).astype(np.float32) * 1.38
            if np.any(self._noise_power > 0):
                self._noise_power = 0.65 * self._noise_power + 0.35 * median_psd
            else:
                self._noise_power = median_psd
            band_est = (self._erb_filter @ self._noise_power).astype(np.float32)
            # Bias compensation leve sobre mínimo contínuo protege contra queda lenta de piso
            if self._min_initialized:
                band_est = np.maximum(band_est, self._band_min * 1.25)
            self._noise_band = band_est
            self._frames_since_profile = 0
        elif self._history_count >= 2:
            self._noise_power = 0.80 * self._noise_power + 0.20 * (power * 1.25)
            self._noise_band = (self._erb_filter @ self._noise_power).astype(np.float32)

        return self._history_count >= 12

    def _process_frame(self, block: np.ndarray) -> np.ndarray:
        self._frame_buf[:self.hop_samples] = self._previous_input
        self._frame_buf[self.hop_samples:] = block
        self._previous_input[:] = block

        np.multiply(self._frame_buf, self.window, out=self._windowed_frame)
        spectrum = np.fft.rfft(self._windowed_frame, n=self.fft_size)
        power = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float32)
        band_power = (self._erb_filter @ power).astype(np.float32)
        frame_rms = float(np.sqrt(np.mean(self._frame_buf * self._frame_buf) + 1e-12))

        is_speech_like, is_impulsive_click, speech_prob = self._analyze_speech_features(
            power, band_power, frame_rms
        )
        profile_ready = self._update_noise_profile(
            power, band_power, frame_rms, is_speech_like, is_impulsive_click
        )

        if profile_ready:
            oversubtraction, min_gain, vad_floor, bin_blend = self._STRENGTH[self.level]
            noise_b = np.maximum(self._noise_band, 1e-12)

            # SNR a posteriori por banda ERB
            gamma = np.maximum(band_power / (noise_b * oversubtraction), 1e-4)

            # Estimador Decision-Directed de SNR a priori (Ephraim-Malah): elimina ruído musical
            prev_clean_snr = (
                (self._prev_band_gain * self._prev_band_gain)
                * self._prev_band_power
                / noise_b
            )
            alpha_dd = 0.94
            xi = np.maximum(
                alpha_dd * prev_clean_snr + (1.0 - alpha_dd) * np.maximum(gamma - 1.0, 0.0),
                1e-4,
            )

            # Ganho MMSE-LSA (Log-Spectral Amplitude) em escala perceptual ERB
            nu = (xi / (1.0 + xi)) * gamma
            e1 = _exp1_approx(nu)
            g_lsa = (xi / (1.0 + xi)) * np.exp(0.5 * np.minimum(e1, 14.0))

            # Probabilidade espectral local de presença de fala (OM-LSA)
            spp_band = 1.0 / (1.0 + (1.0 + xi) * np.exp(-np.minimum(nu, 30.0)) * 1.15)
            band_gain = spp_band * g_lsa + (1.0 - spp_band) * min_gain

            # Proteção extra contra cliques e ruído residual fora de segmentos vocais
            if is_impulsive_click:
                band_gain = np.minimum(band_gain, min_gain * 1.6)
                local_blend = 0.0
            else:
                vad_ceiling = vad_floor + (1.0 - vad_floor) * speech_prob
                band_gain = np.minimum(
                    band_gain,
                    np.maximum(vad_ceiling, spp_band * 0.85 + vad_ceiling * 0.15),
                )
                # Reduz blend por bin durante fala ativa para manter timbre vocal 100% natural
                local_blend = bin_blend * (1.0 - 0.55 * speech_prob)

            band_gain = np.clip(band_gain, min_gain, 1.0).astype(np.float32)

            self._prev_band_gain[:] = band_gain
            self._prev_band_power[:] = band_power

            # Mapeia ganhos ERB suaves de volta aos bins FFT
            erb_bin_gain = (self._erb_interp @ band_gain).astype(np.float32)

            # Refinamento estreito por bin para limpar zumbidos tonais de ventoinha/fonte
            min_sq = min_gain * min_gain
            bin_sq = np.maximum(
                power - (oversubtraction * 0.85) * self._noise_power,
                min_sq * power,
            ) / (power + 1e-12)
            bin_wiener = np.sqrt(np.clip(bin_sq, min_sq, 1.0)).astype(np.float32)

            target_gain = (1.0 - local_blend) * erb_bin_gain + local_blend * bin_wiener

            # Suavização leve entre bins vizinhos
            self._padded_gain[1:-1] = target_gain
            self._padded_gain[0] = target_gain[0]
            self._padded_gain[-1] = target_gain[-1]
            target_gain = (
                self._padded_gain[:-2] * 0.15
                + self._padded_gain[1:-1] * 0.70
                + self._padded_gain[2:] * 0.15
            )

            # Atenuação suave de rumble/hum sub-68 Hz (sem afetar DC bin 0)
            if np.any(self._rumble_mask):
                rumble_atten = max(min_gain, 0.35 * (0.35 + 0.65 * speech_prob))
                target_gain[self._rumble_mask] = np.minimum(target_gain[self._rumble_mask], rumble_atten)

            target_gain = np.clip(target_gain, min_gain, 1.0).astype(np.float32)
            smoothing = np.where(target_gain > self._gain, 0.78, 0.28).astype(np.float32)
            self._gain += smoothing * (target_gain - self._gain)
        else:
            self._prev_band_gain.fill(1.0)
            self._prev_band_power[:] = band_power
            self._gain += 0.78 * (1.0 - self._gain)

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
