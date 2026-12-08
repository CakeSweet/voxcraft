"""Cancelamento de eco acústico (AEC) e derreverberação de sala em tempo real.

Arquitetura em 3 estágios de baixa latência (5.3 ms @ 48 kHz) executada antes dos
filtros de voz:
1. Filtro Adaptativo Particionado no Domínio da Frequência com Dois Caminhos
   (Two-Path PBFDAF-NLMS, 32 partições = ~170 ms de cauda acústica):
   - Filtro sombra (background) adapta com normalização estritamente limitada
     (`step * px_inst <= 0.85 < 1.0`), impedindo instabilidade em ataques súbitos.
   - Filtro principal (foreground) só copia pesos quando o filtro sombra supera o atual
     sem double-talk, com teto físico de energia por bin e guarda sem cliques.
   - Restrição causal de gradiente no domínio do tempo impede aliasing circular.
2. Supressor Não-Linear de Eco Residual (RES):
   - Elimina distorções não-lineares de alto-falantes e cauda tardia de eco com
     detecção de fala simultânea (coerência + razão erro/eco).
3. Derreverberação Espectral de Sala (Blind Room Echo Suppression):
   - Atenua reflexões tardias e eco de sala (slapback / cauda reverberante) mesmo
     sem sinal de referência far-end, preservando voz direta e sinais estacionários.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading

import numpy as np

from .compute_backend import ComputeBackend


@dataclass(frozen=True)
class _AECStrength:
    mu_bg: float
    res_over_sub: float
    res_floor_db: float
    dereverb_strength: float
    dereverb_floor_db: float


_STRENGTH_PRESETS: tuple[_AECStrength, ...] = (
    _AECStrength(0.52, 1.10, -18.0, 0.28, -9.0),   # 0: Leve
    _AECStrength(0.62, 1.45, -26.0, 0.52, -14.0),  # 1: Moderado
    _AECStrength(0.72, 1.85, -34.0, 0.72, -20.0),  # 2: Forte (padrão)
    _AECStrength(0.80, 2.35, -44.0, 0.88, -26.0),  # 3: Máximo
)


def _resample_linear_f32(samples: np.ndarray, src_sr: float, dst_sr: float) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if len(arr) == 0 or abs(float(src_sr) - float(dst_sr)) <= 1.0:
        return arr
    n_out = max(1, int(round(len(arr) * float(dst_sr) / float(src_sr))))
    if n_out == len(arr):
        return arr
    x_old = np.linspace(0.0, 1.0, len(arr), endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def _smooth_edge_blend(block: np.ndarray, prev_sample: float, fade_len: int = 16) -> np.ndarray:
    """Suaviza transição abrupta no início de um bloco para evitar cliques/pops audíveis."""
    out = block.copy()
    n = min(fade_len, len(out))
    if n <= 1:
        return out
    alpha = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] = np.float32(prev_sample) * (1.0 - alpha) + out[:n] * alpha
    return out


class _ReferenceFifo:
    """Fila FIFO thread-safe para o sinal far-end com detecção de overflow e underrun."""

    def __init__(self, max_samples: int):
        self._chunks: deque[np.ndarray] = deque()
        self._total = 0
        self._max_samples = max(512, int(max_samples))
        self._overflowed = False
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._total = 0
            self._overflowed = False

    def push(self, data: np.ndarray) -> None:
        if len(data) == 0:
            return
        chunk = np.asarray(data, dtype=np.float32).reshape(-1).copy()
        with self._lock:
            self._chunks.append(chunk)
            self._total += len(chunk)
            while self._total > self._max_samples and len(self._chunks) > 1:
                dropped = self._chunks.popleft()
                self._total -= len(dropped)
                self._overflowed = True

    def pop(self, n: int) -> tuple[np.ndarray, bool, bool]:
        """Retorna `(samples, got_ref, overflowed)` para um bloco de `n` amostras."""
        out = np.zeros(n, dtype=np.float32)
        with self._lock:
            overflowed = self._overflowed
            self._overflowed = False
            if self._total == 0:
                return out, False, overflowed
            pos = 0
            while pos < n and self._chunks:
                head = self._chunks[0]
                need = n - pos
                if len(head) <= need:
                    out[pos:pos + len(head)] = head
                    pos += len(head)
                    self._total -= len(head)
                    self._chunks.popleft()
                else:
                    out[pos:] = head[:need]
                    self._chunks[0] = head[need:]
                    self._total -= need
                    pos = n
            # Só considera referência válida quando pelo menos metade do hop é real
            # (evita deslocar a linha de atraso com blocos quase inteiros de zeros).
            got_ref = pos >= max(1, n // 2)
            return out, got_ref, overflowed


class _LinearPBFDAF:
    """Estágio 1: Filtro adaptativo Two-Path PBFDAF-NLMS com estabilidade garantida."""

    _MAX_STEP_NORM = np.float32(0.85)
    _WEIGHT_LEAKAGE = np.float32(0.9992)
    _MAX_BIN_POWER = np.float32(6.0)
    _MAX_WEIGHT_ABS = np.float32(2.5)

    def __init__(
        self,
        hop_samples: int,
        fft_size: int,
        n_partitions: int,
        backend: ComputeBackend,
    ) -> None:
        self.hop_samples = hop_samples
        self.fft_size = fft_size
        self.n_bins = fft_size // 2 + 1
        self.n_partitions = n_partitions
        self._backend = backend

        self._x_prev = np.zeros(hop_samples, dtype=np.float32)
        self._x_frame = np.zeros(fft_size, dtype=np.float32)
        self._e_pad = np.zeros(fft_size, dtype=np.float32)

        self._X_buf = np.zeros((n_partitions, self.n_bins), dtype=np.complex64)
        self._W_fg = np.zeros((n_partitions, self.n_bins), dtype=np.complex64)
        self._W_bg = np.zeros((n_partitions, self.n_bins), dtype=np.complex64)
        self._Px_smooth = np.full(self.n_bins, 1e-4, dtype=np.float32)

        self._Sy = 1e-8
        self._Sefg = 1e-8
        self._Sebg = 1e-8
        self._Sx = 1e-8
        self._bg_better_streak = 0
        self._fg_diverge_streak = 0
        self._erle_smooth = 1.0
        self._filter_converged = False
        self._far_only_leak = 0.25
        self._last_out_sample = 0.0
        self._constrain_phase = 0

        self.last_erle_db = 0.0
        self.double_talk_active = False

    def reset(self) -> None:
        self._x_prev.fill(0.0)
        self._x_frame.fill(0.0)
        self._e_pad.fill(0.0)

        self._X_buf.fill(0.0)
        self._W_fg.fill(0.0)
        self._W_bg.fill(0.0)
        self._Px_smooth.fill(1e-4)

        self._Sy = 1e-8
        self._Sefg = 1e-8
        self._Sebg = 1e-8
        self._Sx = 1e-8
        self._bg_better_streak = 0
        self._fg_diverge_streak = 0
        self._erle_smooth = 1.0
        self._filter_converged = False
        self._far_only_leak = 0.25
        self._last_out_sample = 0.0
        self._constrain_phase = 0
        self.last_erle_db = 0.0
        self.double_talk_active = False

    def clear_delay_line(self) -> None:
        """Limpa a linha de atraso far-end quando a referência entra em silêncio."""
        self._X_buf.fill(0.0)
        self._x_prev.fill(0.0)
        self._Px_smooth.fill(1e-4)
        self._Sx = 1e-8
        self.double_talk_active = False

    def on_reference_discontinuity(self) -> None:
        """Reinicia pesos e linha de atraso após salto de atraso/overflow ou troca de monitor."""
        self._X_buf.fill(0.0)
        self._x_prev.fill(0.0)
        self._W_fg.fill(0.0)
        self._W_bg.fill(0.0)
        self._Px_smooth.fill(1e-4)
        self._Sx = 1e-8
        self._Sefg = self._Sy
        self._Sebg = self._Sy
        self._bg_better_streak = 0
        self._fg_diverge_streak = 0
        self._filter_converged = False
        self.double_talk_active = False

    @property
    def far_only_leak(self) -> float:
        return self._far_only_leak

    def _constrain_and_cap_weights(self) -> None:
        """Aplica restrição causal em metade alternada das partições e teto físico de energia."""
        # Alterna entre primeira e segunda metade das partições (varredura completa a cada ~10.6 ms):
        # reduz 50% do custo de FFT mantendo proteção total contra aliasing circular.
        half = max(1, self.n_partitions // 2)
        if self._constrain_phase == 0:
            sl = slice(0, half)
            self._constrain_phase = 1
        else:
            sl = slice(half, self.n_partitions)
            self._constrain_phase = 0
        self._W_bg[sl] = self._backend.batched_partition_constrain(
            self._W_bg[sl], self.hop_samples, self.fft_size
        )

        # Único cálculo de energia (re^2 + im^2) verifica finitude, teto por bin e teto individual
        w_pow = self._W_bg.real * self._W_bg.real + self._W_bg.imag * self._W_bg.imag
        max_elem_pow = float(np.max(w_pow))
        if not math.isfinite(max_elem_pow):
            self._W_bg.fill(0.0)
            return

        bin_pow = np.sum(w_pow, axis=0)
        over_bins = bin_pow > self._MAX_BIN_POWER
        if np.any(over_bins):
            scale = np.ones(self.n_bins, dtype=np.float32)
            scale[over_bins] = np.sqrt(self._MAX_BIN_POWER / np.maximum(bin_pow[over_bins], 1e-12))
            self._W_bg *= scale[None, :]
            max_elem_pow = float(np.max(w_pow * (scale * scale)[None, :]))

        max_w_sq = float(self._MAX_WEIGHT_ABS) * float(self._MAX_WEIGHT_ABS)
        if max_elem_pow > max_w_sq:
            self._W_bg *= np.float32(float(self._MAX_WEIGHT_ABS) / math.sqrt(max_elem_pow))

    def process_block(
        self,
        y_block: np.ndarray,
        x_block: np.ndarray,
        mu_bg: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Executa um hop do PBFDAF-NLMS de dois caminhos com proteção absoluta contra picos."""
        hop = self.hop_samples

        # Janela overlap-save [x_prev, x_block]
        self._x_frame[:hop] = self._x_prev
        self._x_frame[hop:] = x_block
        self._x_prev[:] = x_block

        # Desloca linha de atraso espectral e insere bloco mais recente na partição 0
        self._X_buf[1:] = self._X_buf[:-1]
        self._X_buf[0] = self._backend.rfft(self._x_frame, n=self.fft_size)

        # Potência instantânea e suavizada da referência far-end por bin
        px_inst = np.sum(
            self._X_buf.real * self._X_buf.real + self._X_buf.imag * self._X_buf.imag,
            axis=0,
        ).astype(np.float32)
        self._Px_smooth = (0.72 * self._Px_smooth + 0.28 * px_inst).astype(np.float32)
        # Normaliza pelo MÁXIMO entre potência instantânea e suavizada:
        # elimina overshoot NLMS (mu_eff > 2) em ataques súbitos após silêncio!
        px_norm = np.maximum(px_inst, self._Px_smooth)

        # Predição de eco dos filtros principal (foreground) e sombra (background)
        Y_hat_fg = np.sum(self._W_fg * self._X_buf, axis=0)
        Y_hat_bg = np.sum(self._W_bg * self._X_buf, axis=0)

        y_hat_fg = self._backend.irfft(Y_hat_fg, n=self.fft_size)[hop:].astype(np.float32, copy=False)
        y_hat_bg = self._backend.irfft(Y_hat_bg, n=self.fft_size)[hop:].astype(np.float32, copy=False)

        e_fg = y_block - y_hat_fg
        e_bg = y_block - y_hat_bg

        # Energias do bloco para controle de dois caminhos e detecção de Double-Talk
        p_y = float(np.mean(y_block * y_block)) + 1e-12
        p_x = float(np.mean(x_block * x_block)) + 1e-12
        p_efg = float(np.mean(e_fg * e_fg)) + 1e-12
        p_ebg = float(np.mean(e_bg * e_bg)) + 1e-12
        p_yhat = float(np.mean(y_hat_fg * y_hat_fg)) + 1e-12

        self._Sy = 0.84 * self._Sy + 0.16 * p_y
        self._Sx = 0.84 * self._Sx + 0.16 * p_x
        self._Sefg = 0.84 * self._Sefg + 0.16 * p_efg
        self._Sebg = 0.84 * self._Sebg + 0.16 * p_ebg

        # Detector de fala simultânea (Double-Talk):
        # Exige convergência real (~6 dB de ERLE) e não declara double-talk quando
        # o filtro sombra está ativamente cancelando o eco melhor que o foreground.
        if p_yhat > 1e-7 and self._Sefg < self._Sy * 0.25:
            self._filter_converged = True

        bg_clearly_cancelling = (p_ebg < p_y * 0.55) and (p_ebg < p_efg * 0.80)
        is_dt = bool(
            self._filter_converged
            and not bg_clearly_cancelling
            and p_efg > max(p_yhat * 0.35, 1.5e-5)
            and p_efg > self._far_only_leak * p_yhat * 3.0
        )
        pre_dt = bool(
            not self._filter_converged
            and self._Sy > max(self._Sx * 1.8, 2.5e-5)
        )
        self.double_talk_active = is_dt
        if not is_dt and p_yhat > 1e-7 and p_efg < p_y * 0.65:
            inst_leak = float(np.clip(p_efg / p_yhat, 0.015, 0.40))
            self._far_only_leak = 0.90 * self._far_only_leak + 0.10 * inst_leak

        # Adaptação NLMS do filtro sombra quando há energia far-end significativa
        if self._Sx > 1e-7 or p_x > 1e-7:
            if is_dt:
                eff_mu = mu_bg * 0.05
            elif pre_dt:
                eff_mu = mu_bg * 0.15
            else:
                eff_mu = mu_bg

            self._e_pad[:hop] = 0.0
            self._e_pad[hop:] = e_bg
            E_bg_spec = self._backend.rfft(self._e_pad, n=self.fft_size)
            pe_bg_spec = (
                E_bg_spec.real * E_bg_spec.real + E_bg_spec.imag * E_bg_spec.imag
            ).astype(np.float32)

            err_scale = 0.85 if is_dt else (0.45 if pre_dt else 0.16)
            bin_err_scale = np.float32(0.75 if is_dt else 0.20)
            reg_floor = np.float32(self.n_partitions * 0.025 + p_ebg * self.fft_size * err_scale)
            denom = px_norm + reg_floor + pe_bg_spec * bin_err_scale

            # Garante matematicamente step * px_inst <= 0.85 < 1.0 em todos os bins
            raw_step = np.float32(eff_mu) / denom
            max_safe_step = self._MAX_STEP_NORM / np.maximum(px_inst, np.float32(1e-9))
            step = np.minimum(raw_step, max_safe_step).astype(np.float32)

            grad = np.conj(self._X_buf) * (E_bg_spec * step)[None, :]
            self._W_bg *= self._WEIGHT_LEAKAGE
            self._W_bg += grad
            self._constrain_and_cap_weights()

            # 1) Promoção Two-Path (W_bg -> W_fg) quando há redução real frente à entrada e ao foreground
            if not is_dt and (
                (p_ebg < p_efg * 0.90 and p_ebg < p_y * 0.88)
                or (self._Sebg < self._Sefg * 0.85 and self._Sebg < self._Sy * 0.88 and p_ebg < p_y * 0.94)
            ):
                self._bg_better_streak += 1
                if self._bg_better_streak >= 2:
                    self._W_fg[:] = self._W_bg
                    self._Sefg = self._Sebg
                    e_fg = _smooth_edge_blend(e_bg, self._last_out_sample, fade_len=16)
                    y_hat_fg = y_hat_bg
                    p_efg = p_ebg
                    self._bg_better_streak = 0
            else:
                self._bg_better_streak = 0

            # 2) Resgate (W_bg <- W_fg) se o filtro sombra divergir
            if p_ebg > max(p_efg, p_y) * 1.25 and (is_dt or p_efg < p_y * 0.98):
                self._W_bg[:] = self._W_fg
                self._Sebg = self._Sefg

        # 3) Guarda rigorosa de saída: impede picos, estouros e injeção em microfone silencioso
        y_peak = float(np.max(np.abs(y_block)))
        e_peak = float(np.max(np.abs(e_fg)))
        yhat_peak = float(np.max(np.abs(y_hat_fg)))
        non_finite = not np.isfinite(e_fg).all()

        if self._filter_converged and is_dt:
            # Em double-talk convergido, eco e voz próxima podem cancelar parcialmente em y_block
            diverge_ratio = 1.65
            max_allowed_peak = max(y_peak + min(yhat_peak, y_peak) + 0.05, 0.06)
        elif self._filter_converged:
            diverge_ratio = 1.22
            max_allowed_peak = max(y_peak * 1.35 + 0.03, 0.06)
        else:
            diverge_ratio = 1.02
            max_allowed_peak = y_peak * 1.12 + 0.015

        silent_mic_injection = (p_y < 1e-6) and (p_efg > max(p_y * 1.25, 1e-6))

        if (
            non_finite
            or silent_mic_injection
            or (p_efg > p_y * diverge_ratio and p_efg > 1e-8)
            or e_peak > max_allowed_peak
        ):
            self._fg_diverge_streak += 1
            severe = (
                non_finite
                or self._fg_diverge_streak >= 2
                or p_efg > (p_y * 1.85 + 1e-6)
                or e_peak > max_allowed_peak * 1.4
            )
            if severe:
                self._W_fg.fill(0.0)
                self._W_bg.fill(0.0)
                self._filter_converged = False
                self._Sefg = self._Sy
                self._Sebg = self._Sy
                self._fg_diverge_streak = 0
            else:
                self._W_fg *= np.float32(0.5)
                self._W_bg[:] = self._W_fg

            # Fallback sem clique para o sinal direto do microfone
            e_fg = _smooth_edge_blend(y_block, self._last_out_sample, fade_len=16)
            y_hat_fg = np.zeros_like(y_block)
            p_efg = p_y
        else:
            self._fg_diverge_streak = 0

        self._last_out_sample = float(e_fg[-1]) if len(e_fg) else 0.0

        # Estimativa suavizada de ERLE (dB)
        erle_inst = max(1.0, self._Sy / max(self._Sefg, 1e-12))
        self._erle_smooth = 0.85 * self._erle_smooth + 0.15 * erle_inst
        self.last_erle_db = float(10.0 * math.log10(max(1.0, self._erle_smooth)))

        return e_fg.astype(np.float32, copy=False), y_hat_fg.astype(np.float32, copy=False)


class _SpectralPostFilter:
    """Estágios 2 e 3: Supressão Não-Linear de Eco Residual (RES) + Derreverberação de Sala."""

    def __init__(
        self,
        sample_rate: int,
        hop_samples: int,
        fft_size: int,
        backend: ComputeBackend,
    ) -> None:
        self.sample_rate = sample_rate
        self.hop_samples = hop_samples
        self.fft_size = fft_size
        self.n_bins = fft_size // 2 + 1
        self._backend = backend

        self._freqs = np.fft.rfftfreq(fft_size, d=1.0 / float(sample_rate)).astype(np.float32)
        self._window = np.sqrt(np.hanning(fft_size + 1)[:-1]).astype(np.float32)

        self._stft_prev_e = np.zeros(hop_samples, dtype=np.float32)
        self._stft_prev_yhat = np.zeros(hop_samples, dtype=np.float32)
        self._stft_frame_e = np.zeros(fft_size, dtype=np.float32)
        self._stft_frame_yhat = np.zeros(fft_size, dtype=np.float32)
        self._stft_overlap = np.zeros(hop_samples, dtype=np.float32)
        self._stft_win_buf = np.zeros(fft_size, dtype=np.float32)
        self._ones_gain = np.ones(self.n_bins, dtype=np.float32)

        self._Se_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Syhat_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Stail_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Sye_cross = np.zeros(self.n_bins, dtype=np.complex64)
        self._res_gain = np.ones(self.n_bins, dtype=np.float32)
        self._padded_gain = np.ones(self.n_bins + 2, dtype=np.float32)

        hop_sec = hop_samples / float(sample_rate)
        self._derev_delay_frames = max(3, int(round(0.027 / hop_sec)))
        self._derev_env_window = max(24, int(round(0.28 / hop_sec)))
        self._derev_ring = np.zeros((self._derev_delay_frames, self.n_bins), dtype=np.float32)
        self._derev_ring_idx = 0
        self._derev_rev_psd = np.zeros(self.n_bins, dtype=np.float32)
        self._derev_peak_psd = np.zeros(self.n_bins, dtype=np.float32)
        self._derev_fast_env = 1e-8
        self._derev_slow_env = 1e-8
        self._derev_delay_env: deque[float] = deque(
            [1e-8] * self._derev_env_window,
            maxlen=self._derev_env_window,
        )

        f_norm = np.clip(self._freqs / max(1000.0, sample_rate * 0.25), 0.0, 1.0)
        self._room_gamma = (0.93 - 0.11 * f_norm).astype(np.float32)
        self._voice_bin_mask = (self._freqs >= 85.0) & (self._freqs <= min(6500.0, sample_rate * 0.45))

    def reset(self) -> None:
        self._stft_prev_e.fill(0.0)
        self._stft_prev_yhat.fill(0.0)
        self._stft_frame_e.fill(0.0)
        self._stft_frame_yhat.fill(0.0)
        self._stft_overlap.fill(0.0)

        self._Se_spec.fill(0.0)
        self._Syhat_spec.fill(0.0)
        self._Stail_spec.fill(0.0)
        self._Sye_cross.fill(0.0)
        self._res_gain.fill(1.0)
        self._padded_gain.fill(1.0)

        self._derev_ring.fill(0.0)
        self._derev_ring_idx = 0
        self._derev_rev_psd.fill(0.0)
        self._derev_peak_psd.fill(0.0)
        self._derev_fast_env = 1e-8
        self._derev_slow_env = 1e-8
        self._derev_delay_env = deque(
            [1e-8] * self._derev_env_window,
            maxlen=self._derev_env_window,
        )

    def clear_far_end_stats(self) -> None:
        self._Syhat_spec.fill(0.0)
        self._Stail_spec.fill(0.0)
        self._Sye_cross.fill(0.0)

    def _compute_res_gain(
        self,
        E_spec: np.ndarray,
        pe: np.ndarray,
        strength: _AECStrength,
        double_talk_active: bool,
        far_only_leak: float,
    ) -> np.ndarray:
        res_floor = float(10.0 ** (strength.res_floor_db / 20.0))
        np.multiply(self._stft_frame_yhat, self._window, out=self._stft_win_buf)
        Yhat_spec = self._backend.rfft(self._stft_win_buf, n=self.fft_size)
        pyhat = (Yhat_spec.real * Yhat_spec.real + Yhat_spec.imag * Yhat_spec.imag).astype(np.float32)

        self._Stail_spec = (0.78 * self._Stail_spec + 0.22 * pyhat).astype(np.float32)
        self._Se_spec = (0.65 * self._Se_spec + 0.35 * pe).astype(np.float32)
        self._Syhat_spec = (0.65 * self._Syhat_spec + 0.35 * pyhat).astype(np.float32)
        self._Sye_cross = (0.72 * self._Sye_cross + 0.28 * (Yhat_spec * np.conj(E_spec))).astype(np.complex64)

        coh_num = self._Sye_cross.real * self._Sye_cross.real + self._Sye_cross.imag * self._Sye_cross.imag
        coh_den = np.maximum(self._Syhat_spec * self._Se_spec, 1e-12)
        coherence = np.clip(coh_num / coh_den, 0.0, 1.0).astype(np.float32)

        if double_talk_active:
            leak = float(np.clip(far_only_leak, 0.02, 0.16))
            p_res_echo = (
                (0.75 * strength.res_over_sub)
                * (leak * (pyhat + 0.35 * self._Stail_spec) + 0.35 * coherence * leak * self._Se_spec)
            ).astype(np.float32)
            dt_floor = max(res_floor, 0.32)
            return np.sqrt(
                np.clip(np.maximum(0.0, pe - p_res_echo) / (pe + 1e-12), dt_floor * dt_floor, 1.0)
            ).astype(np.float32)

        p_res_echo = (
            strength.res_over_sub
            * (0.58 * (pyhat + 0.55 * self._Stail_spec) + coherence * self._Se_spec * 0.85)
        ).astype(np.float32)
        g_res = np.sqrt(
            np.clip(np.maximum(0.0, pe - p_res_echo) / (pe + 1e-12), res_floor * res_floor, 1.0)
        ).astype(np.float32)
        echo_dom = (pyhat + self._Stail_spec) > (pe * 0.65 + 1e-10)
        return np.where(echo_dom, np.minimum(g_res, np.maximum(res_floor, g_res * 0.65)), g_res)

    def _compute_dereverb_gain(self, pe: np.ndarray, strength: _AECStrength) -> np.ndarray:
        derev_floor = float(10.0 ** (strength.dereverb_floor_db / 20.0))
        derev_strength = strength.dereverb_strength

        frame_energy = (
            float(np.mean(pe[self._voice_bin_mask]))
            if np.any(self._voice_bin_mask)
            else float(np.mean(pe))
        )
        self._derev_fast_env = 0.55 * self._derev_fast_env + 0.45 * frame_energy
        self._derev_slow_env = 0.96 * self._derev_slow_env + 0.04 * frame_energy
        past_peak_env = max(self._derev_delay_env)
        self._derev_delay_env.append(frame_energy)

        delayed_pe = self._derev_ring[self._derev_ring_idx].copy()
        self._derev_ring[self._derev_ring_idx] = pe
        self._derev_ring_idx = (self._derev_ring_idx + 1) % self._derev_delay_frames

        self._derev_rev_psd = np.maximum(
            self._room_gamma * self._derev_rev_psd,
            delayed_pe * (0.78 * derev_strength),
        ).astype(np.float32)
        self._derev_peak_psd = np.maximum(self._derev_peak_psd * 0.94, delayed_pe).astype(np.float32)

        is_decaying_tail = (
            past_peak_env > 1e-7
            and self._derev_fast_env < past_peak_env * 0.65
            and past_peak_env > self._derev_slow_env * 1.25
        )
        if not is_decaying_tail or derev_strength <= 0.01:
            return self._ones_gain

        decay_factor = float(
            np.clip(
                (past_peak_env * 0.68 - self._derev_fast_env) / max(past_peak_env * 0.55, 1e-12),
                0.0,
                1.0,
            )
        )
        reverb_est = self._derev_rev_psd * (1.85 * derev_strength * decay_factor)
        is_bin_decaying = pe < (self._derev_peak_psd * 0.88)
        return np.where(
            is_bin_decaying,
            np.sqrt(np.clip(np.maximum(0.0, pe - reverb_est) / (pe + 1e-12), derev_floor * derev_floor, 1.0)),
            1.0,
        ).astype(np.float32)

    def process_block(
        self,
        e_block: np.ndarray,
        y_hat_block: np.ndarray,
        has_far_end: bool,
        strength: _AECStrength,
        double_talk_active: bool,
        far_only_leak: float,
    ) -> np.ndarray:
        hop = self.hop_samples

        self._stft_frame_e[:hop] = self._stft_prev_e
        self._stft_frame_e[hop:] = e_block
        self._stft_prev_e[:] = e_block

        self._stft_frame_yhat[:hop] = self._stft_prev_yhat
        self._stft_frame_yhat[hop:] = y_hat_block
        self._stft_prev_yhat[:] = y_hat_block

        np.multiply(self._stft_frame_e, self._window, out=self._stft_win_buf)
        E_spec = self._backend.rfft(self._stft_win_buf, n=self.fft_size)
        pe = (E_spec.real * E_spec.real + E_spec.imag * E_spec.imag).astype(np.float32)

        if has_far_end:
            target_gain = self._compute_res_gain(
                E_spec, pe, strength, double_talk_active, far_only_leak
            )
        else:
            self._Stail_spec *= np.float32(0.75)
            target_gain = self._compute_dereverb_gain(pe, strength)

        target_gain = np.clip(target_gain, 0.0, 1.0).astype(np.float32)

        # Suavização espectral entre bins vizinhos (evita artefatos metálicos)
        self._padded_gain[1:-1] = target_gain
        self._padded_gain[0] = target_gain[0]
        self._padded_gain[-1] = target_gain[-1]
        smooth_target = (
            0.15 * self._padded_gain[:-2]
            + 0.70 * self._padded_gain[1:-1]
            + 0.15 * self._padded_gain[2:]
        ).astype(np.float32)

        coeff = np.where(smooth_target > self._res_gain, 0.82, 0.52).astype(np.float32)
        self._res_gain = np.clip(self._res_gain + coeff * (smooth_target - self._res_gain), 0.0, 1.0).astype(
            np.float32
        )

        # Reconstrução STFT overlap-add (estritamente não-amplificadora)
        filtered = self._backend.irfft(E_spec * self._res_gain, n=self.fft_size)[:self.fft_size]
        filtered = (filtered * self._window).astype(np.float32)
        out_hop = self._stft_overlap + filtered[:hop]
        self._stft_overlap[:] = filtered[hop:]
        return out_hop


class AcousticEchoCanceller:
    """Cancelador de eco acústico (PBFDAF Dois Caminhos + RES + Derreverberação de Sala)."""

    _STRENGTH = _STRENGTH_PRESETS

    def __init__(
        self,
        sample_rate: float = 48000.0,
        level: int = 2,
        tail_ms: float = 170.0,
        backend: ComputeBackend | None = None,
    ) -> None:
        self.sample_rate = max(8000, int(round(sample_rate)))
        self.level = 2
        self.set_level(level)
        self._backend = backend or ComputeBackend.get_default()

        # Bloco hop potência de 2 (~5.33 ms em 48 kHz) alinha 1:1 com blocos 256/512/1024
        target_hop = max(64, int(round(self.sample_rate * 0.0053333)))
        pow2 = 1 << max(6, int(round(math.log2(target_hop))))
        self.hop_samples = min(512, max(64, pow2))
        self.fft_size = self.hop_samples * 2
        self.n_bins = self.fft_size // 2 + 1

        hop_ms = 1000.0 * self.hop_samples / float(self.sample_rate)
        self.n_partitions = max(8, min(40, int(math.ceil(tail_ms / hop_ms))))

        # Fila far-end (~140 ms) absorve jitter entre threads sem acumular atraso excessivo
        self._ref_fifo = _ReferenceFifo(max_samples=int(self.sample_rate * 0.14))
        self._ref_active_hold = 0
        self._ref_underrun_streak = 0
        self._ref_hold_blocks = max(12, int(round(0.25 / (self.hop_samples / float(self.sample_rate)))))
        self._had_far_end = False
        self._pending_ref_reset = False

        # Buffers de streaming (mic e saída)
        self._mic_in_buf = np.empty(0, dtype=np.float32)
        self._out_buf = np.empty(0, dtype=np.float32)
        self._y_peak_env = 0.0

        self._linear = _LinearPBFDAF(self.hop_samples, self.fft_size, self.n_partitions, self._backend)
        self._postfilter = _SpectralPostFilter(self.sample_rate, self.hop_samples, self.fft_size, self._backend)

        # Métricas diagnósticas leves (sem I/O)
        self.last_erle_db = 0.0
        self.double_talk_active = False
        self.reference_active = False

    def set_level(self, level: int) -> None:
        if type(level) is not int or level not in range(len(_STRENGTH_PRESETS)):
            raise ValueError("O nível do cancelamento de eco precisa estar entre 0 e 3.")
        self.level = level

    def reset(self) -> None:
        self._ref_fifo.clear()
        self._ref_active_hold = 0
        self._ref_underrun_streak = 0
        self._had_far_end = False
        self._pending_ref_reset = False
        self._mic_in_buf = np.empty(0, dtype=np.float32)
        self._out_buf = np.empty(0, dtype=np.float32)
        self._y_peak_env = 0.0

        self._linear.reset()
        self._postfilter.reset()

        self.last_erle_db = 0.0
        self.double_talk_active = False
        self.reference_active = False

    def reset_reference(self) -> None:
        """Descarta fila far-end e agenda reinício limpo da linha de atraso (thread-safe)."""
        self._ref_fifo.clear()
        self._pending_ref_reset = True

    def push_reference(self, samples: np.ndarray, sample_rate: float | None = None) -> None:
        """Envia áudio de referência far-end (soundpad ou loopback do sistema)."""
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if len(arr) == 0:
            return
        if not np.isfinite(arr).all():
            arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        if sample_rate is not None and abs(float(sample_rate) - float(self.sample_rate)) > 1.0:
            arr = _resample_linear_f32(arr, float(sample_rate), float(self.sample_rate))
        self._ref_fifo.push(arr)

    def _apply_output_safety_guard(self, out_hop: np.ndarray, y_block: np.ndarray) -> np.ndarray:
        """Garante que o AEC nunca emita NaN/Inf ou picos desproporcionais acima da entrada."""
        if not np.isfinite(out_hop).all():
            return np.zeros_like(y_block)

        y_peak = float(np.max(np.abs(y_block)))
        if y_peak > self._y_peak_env:
            self._y_peak_env = 0.75 * y_peak + 0.25 * self._y_peak_env
        else:
            self._y_peak_env = 0.92 * self._y_peak_env + 0.08 * y_peak

        ceiling = max(1.05, self._y_peak_env * 1.45)
        out_peak = float(np.max(np.abs(out_hop)))
        if out_peak > ceiling:
            scale = np.float32(ceiling)
            return (scale * np.tanh(out_hop / scale)).astype(np.float32)
        return out_hop

    def _process_hop(self, y_block: np.ndarray) -> np.ndarray:
        strength = _STRENGTH_PRESETS[self.level]

        if self._pending_ref_reset:
            self._pending_ref_reset = False
            self._ref_active_hold = 0
            self._ref_underrun_streak = 0
            self._had_far_end = False
            self._linear.on_reference_discontinuity()
            self._postfilter.clear_far_end_stats()

        x_block, got_ref, overflowed = self._ref_fifo.pop(self.hop_samples)

        if overflowed:
            # Overflow na FIFO significa salto de atraso entre clocks: reinicia pesos antes de filtrar
            self._linear.on_reference_discontinuity()
            self._postfilter.clear_far_end_stats()

        if got_ref:
            self._ref_underrun_streak = 0
            ref_energy = float(np.mean(x_block * x_block))
            if ref_energy > 1e-7:
                self._ref_active_hold = self._ref_hold_blocks
            elif self._ref_active_hold > 0:
                self._ref_active_hold -= 1
        else:
            # Underrun de callback: não desloca zeros falsos na linha de atraso (causaria erro de fase!)
            self._ref_underrun_streak += 1
            if self._ref_active_hold > 0:
                self._ref_active_hold -= 1
            if self._ref_underrun_streak >= 6 and self._had_far_end:
                self._linear.clear_delay_line()
                self._postfilter.clear_far_end_stats()
                self._had_far_end = False

        has_far_end = self._ref_active_hold > 0
        self.reference_active = has_far_end

        if has_far_end and got_ref:
            self._had_far_end = True
            e_block, y_hat_block = self._linear.process_block(y_block, x_block, strength.mu_bg)
            self.last_erle_db = self._linear.last_erle_db
            self.double_talk_active = self._linear.double_talk_active
        else:
            if not has_far_end and self._had_far_end:
                self._linear.clear_delay_line()
                self._postfilter.clear_far_end_stats()
                self._had_far_end = False
            self.double_talk_active = False
            e_block = y_block
            y_hat_block = np.zeros_like(y_block)

        out_hop = self._postfilter.process_block(
            e_block=e_block,
            y_hat_block=y_hat_block,
            has_far_end=(has_far_end and got_ref),
            strength=strength,
            double_talk_active=self.double_talk_active,
            far_only_leak=self._linear.far_only_leak,
        )
        return self._apply_output_safety_guard(out_hop, y_block)

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Processa um chunk mono float32 preservando exatamente o número de amostras."""
        source = np.asarray(samples, dtype=np.float32).reshape(-1)
        count = len(source)
        if count == 0:
            return source.copy()
        if not np.isfinite(source).all():
            source = np.nan_to_num(source, nan=0.0, posinf=0.0, neginf=0.0)

        buf = np.concatenate((self._mic_in_buf, source)) if len(self._mic_in_buf) else source
        pos = 0
        end = len(buf)
        produced: list[np.ndarray] = []

        while end - pos >= self.hop_samples:
            block = buf[pos:pos + self.hop_samples]
            pos += self.hop_samples
            produced.append(self._process_hop(block))

        self._mic_in_buf = buf[pos:].copy() if pos < end else np.empty(0, dtype=np.float32)

        if produced:
            self._out_buf = (
                np.concatenate((self._out_buf, *produced))
                if len(self._out_buf)
                else np.concatenate(produced)
            )

        if len(self._out_buf) < count:
            pad = np.zeros(count - len(self._out_buf), dtype=np.float32)
            self._out_buf = np.concatenate((pad, self._out_buf)) if len(self._out_buf) else pad

        output = self._out_buf[:count].copy()
        self._out_buf = (
            self._out_buf[count:].copy()
            if len(self._out_buf) > count
            else np.empty(0, dtype=np.float32)
        )
        return output
