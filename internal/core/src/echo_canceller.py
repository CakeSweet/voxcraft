"""Cancelamento de eco acústico (AEC) e derreverberação de sala em tempo real.

Arquitetura em 3 estágios de baixa latência (5.3 ms @ 48 kHz) executada antes dos
filtros de voz:
1. Filtro Adaptativo Particionado no Domínio da Frequência com Dois Caminhos
   (Two-Path PBFDAF-NLMS, 32 partições = ~170 ms de cauda acústica):
   - Filtro sombra (background) adapta rapidamente ao caminho acústico alto-falante -> mic.
   - Filtro principal (foreground) só copia pesos quando o filtro sombra supera o atual,
     evitando divergência em fala simultânea (Double-Talk).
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
import math
import threading

import numpy as np

from .compute_backend import ComputeBackend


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


class _ReferenceFifo:
    """Fila FIFO thread-safe de baixa contenção para o sinal de referência far-end."""

    def __init__(self, max_samples: int):
        self._chunks: deque[np.ndarray] = deque()
        self._total = 0
        self._max_samples = max(256, int(max_samples))
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._total = 0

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

    def pop(self, n: int) -> tuple[np.ndarray, bool]:
        """Retorna exatamente `n` amostras e indica se havia referência real na fila."""
        out = np.zeros(n, dtype=np.float32)
        with self._lock:
            if self._total == 0:
                return out, False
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
            return out, True


class AcousticEchoCanceller:
    """Cancelador de eco acústico (PBFDAF Dois Caminhos + RES + Derreverberação de Sala)."""

    # (mu_bg, res_over_sub, res_floor_db, dereverb_strength, dereverb_floor_db)
    _STRENGTH = (
        (0.55, 1.10, -18.0, 0.28, -9.0),    # 0: Leve
        (0.68, 1.45, -26.0, 0.52, -14.0),   # 1: Moderado
        (0.78, 1.85, -34.0, 0.72, -20.0),   # 2: Forte (padrão)
        (0.86, 2.35, -44.0, 0.88, -26.0),   # 3: Máximo
    )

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

        # Número de partições de frequência para cobrir a cauda acústica desejada
        hop_ms = 1000.0 * self.hop_samples / float(self.sample_rate)
        self.n_partitions = max(8, min(40, int(math.ceil(tail_ms / hop_ms))))

        self._freqs = np.fft.rfftfreq(self.fft_size, d=1.0 / float(self.sample_rate)).astype(np.float32)
        self._window = np.sqrt(np.hanning(self.fft_size + 1)[:-1]).astype(np.float32)

        # Fila de referência far-end (até ~200 ms para tolerar jitter de threads)
        self._ref_fifo = _ReferenceFifo(max_samples=int(self.sample_rate * 0.22))
        self._ref_active_hold = 0
        self._ref_hold_blocks = max(12, int(round(0.25 / (self.hop_samples / float(self.sample_rate)))))
        self._had_far_end = False

        # Buffers de streaming (mic e saída STFT overlap-add)
        self._mic_in_buf = np.empty(0, dtype=np.float32)
        self._out_buf = np.empty(0, dtype=np.float32)

        # Estado do filtro PBFDAF (overlap-save 50%)
        self._x_prev = np.zeros(self.hop_samples, dtype=np.float32)
        self._x_frame = np.zeros(self.fft_size, dtype=np.float32)
        self._e_pad = np.zeros(self.fft_size, dtype=np.float32)

        # Linha de atraso espectral X_buf[0] = bloco mais recente
        self._X_buf = np.zeros((self.n_partitions, self.n_bins), dtype=np.complex64)
        self._W_fg = np.zeros((self.n_partitions, self.n_bins), dtype=np.complex64)
        self._W_bg = np.zeros((self.n_partitions, self.n_bins), dtype=np.complex64)
        self._Px_smooth = np.full(self.n_bins, 1e-5, dtype=np.float32)

        # Estatísticas do filtro de dois caminhos (Two-Path DTD)
        self._Sy = 1e-8
        self._Sefg = 1e-8
        self._Sebg = 1e-8
        self._Sx = 1e-8
        self._bg_better_streak = 0
        self._fg_diverge_streak = 0
        self._erle_smooth = 1.0
        self._filter_converged = False
        self._far_only_leak = 0.25

        # Estado do Supressor de Eco Residual (RES) + STFT pós-filtro (overlap-add 50%)
        self._stft_prev_e = np.zeros(self.hop_samples, dtype=np.float32)
        self._stft_prev_yhat = np.zeros(self.hop_samples, dtype=np.float32)
        self._stft_frame_e = np.zeros(self.fft_size, dtype=np.float32)
        self._stft_frame_yhat = np.zeros(self.fft_size, dtype=np.float32)
        self._stft_overlap = np.zeros(self.hop_samples, dtype=np.float32)

        self._Se_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Syhat_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Stail_spec = np.zeros(self.n_bins, dtype=np.float32)
        self._Sye_cross = np.zeros(self.n_bins, dtype=np.complex64)
        self._res_gain = np.ones(self.n_bins, dtype=np.float32)
        self._padded_gain = np.ones(self.n_bins + 2, dtype=np.float32)

        # Estado da Derreverberação Espectral de Sala (Blind Room Echo Control)
        # Atraso de ~27 ms separa som direto das primeiras reflexões/slapback de sala
        self._derev_delay_frames = max(3, int(round(0.027 / (self.hop_samples / float(self.sample_rate)))))
        self._derev_env_window = max(24, int(round(0.28 / (self.hop_samples / float(self.sample_rate)))))
        self._derev_ring = np.zeros((self._derev_delay_frames, self.n_bins), dtype=np.float32)
        self._derev_ring_idx = 0
        self._derev_rev_psd = np.zeros(self.n_bins, dtype=np.float32)
        self._derev_peak_psd = np.zeros(self.n_bins, dtype=np.float32)
        self._derev_fast_env = 1e-8
        self._derev_slow_env = 1e-8
        self._derev_delay_env = deque([1e-8] * self._derev_env_window, maxlen=self._derev_env_window)

        # Curva de decaimento de sala dependente da frequência (graves reverberam mais que agudos)
        f_norm = np.clip(self._freqs / max(1000.0, self.sample_rate * 0.25), 0.0, 1.0)
        self._room_gamma = (0.93 - 0.11 * f_norm).astype(np.float32)
        self._voice_bin_mask = (self._freqs >= 85.0) & (self._freqs <= min(6500.0, self.sample_rate * 0.45))

        # Métricas diagnósticas leves (sem I/O)
        self.last_erle_db = 0.0
        self.double_talk_active = False
        self.reference_active = False

    def set_level(self, level: int) -> None:
        if type(level) is not int or level not in range(len(self._STRENGTH)):
            raise ValueError("O nível do cancelamento de eco precisa estar entre 0 e 3.")
        self.level = level

    def reset(self) -> None:
        self._ref_fifo.clear()
        self._ref_active_hold = 0
        self._had_far_end = False
        self._mic_in_buf = np.empty(0, dtype=np.float32)
        self._out_buf = np.empty(0, dtype=np.float32)

        self._x_prev.fill(0.0)
        self._x_frame.fill(0.0)
        self._e_pad.fill(0.0)

        self._X_buf.fill(0.0)
        self._W_fg.fill(0.0)
        self._W_bg.fill(0.0)
        self._Px_smooth.fill(1e-5)

        self._Sy = 1e-8
        self._Sefg = 1e-8
        self._Sebg = 1e-8
        self._Sx = 1e-8
        self._bg_better_streak = 0
        self._fg_diverge_streak = 0
        self._erle_smooth = 1.0
        self._filter_converged = False
        self._far_only_leak = 0.25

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

        self.last_erle_db = 0.0
        self.double_talk_active = False
        self.reference_active = False

    def push_reference(self, samples: np.ndarray, sample_rate: float | None = None) -> None:
        """Envia áudio de referência far-end (monitor, soundpad ou loopback do sistema)."""
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if len(arr) == 0:
            return
        if not np.isfinite(arr).all():
            arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        if sample_rate is not None and abs(float(sample_rate) - float(self.sample_rate)) > 1.0:
            arr = _resample_linear_f32(arr, float(sample_rate), float(self.sample_rate))
        self._ref_fifo.push(arr)

    def _run_linear_pbfdaf(self, y_block: np.ndarray, x_block: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Estágio 1: PBFDAF-NLMS de dois caminhos (overlap-save causal sem atraso)."""
        hop = self.hop_samples
        mu_bg = self._STRENGTH[self.level][0]

        # Monta janela overlap-save [x_prev, x_block]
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

        self._Sy = 0.84 * self._Sy + 0.16 * p_y
        self._Sx = 0.84 * self._Sx + 0.16 * p_x
        self._Sefg = 0.84 * self._Sefg + 0.16 * p_efg
        self._Sebg = 0.84 * self._Sebg + 0.16 * p_ebg

        # Detector de fala simultânea (Double-Talk) persistente:
        # Uma vez que W_fg convergiu no caminho acústico, qualquer salto de p_efg relativo
        # ao eco predito p_yhat indica voz próxima ativa (double-talk), protegendo W_fg e a voz!
        p_yhat = float(np.mean(y_hat_fg * y_hat_fg)) + 1e-12
        if p_yhat > 1e-7 and self._Sefg < self._Sy * 0.45:
            self._filter_converged = True

        # Mede vazamento linear real durante quadros apenas far-end
        is_dt = bool(
            self._filter_converged
            and p_efg > max(p_yhat * 0.35, 1.5e-5)
            and p_efg > self._far_only_leak * p_yhat * 3.0
        )
        # Antes de convergir (ex.: usuário de fone sem eco real), reduz passo se mic >> referência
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
                eff_mu = mu_bg * 0.04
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

            # Regularização normalizada pelo erro (incondicional mesmo antes de convergir):
            # impede explosão de gradiente em bins fracos ou em fala próxima sem eco.
            err_scale = 0.85 if is_dt else (0.45 if pre_dt else 0.14)
            bin_err_scale = np.float32(0.75 if is_dt else 0.18)
            reg_floor = np.float32(self.n_partitions * 0.02 + p_ebg * self.fft_size * err_scale)
            denom = self._Px_smooth + reg_floor + pe_bg_spec * bin_err_scale
            step = (eff_mu / denom).astype(np.float32)
            grad = np.conj(self._X_buf) * (E_bg_spec * step)[None, :]
            self._W_bg *= np.float32(0.9995)
            self._W_bg += grad

            # Restrição causal em todas as partições evita aliasing circular entre partições
            self._W_bg[:] = self._backend.batched_partition_constrain(
                self._W_bg, hop, self.fft_size
            )

            # Teto físico de segurança nos pesos adaptativos
            max_w = float(np.max(np.abs(self._W_bg)))
            if not math.isfinite(max_w) or max_w > 16.0:
                if not math.isfinite(max_w) or max_w > 64.0:
                    self._W_bg.fill(0.0)
                else:
                    self._W_bg *= np.float32(16.0 / max_w)

            # Lógica de Dois Caminhos (Two-Path):
            # 1) Promove W_bg -> W_fg apenas quando NÃO há double-talk e há redução real frente à entrada
            if not is_dt and (
                (p_ebg < p_efg * 0.90 and p_ebg < p_y * 0.88)
                or (self._Sebg < self._Sefg * 0.85 and self._Sebg < self._Sy * 0.88 and p_ebg < p_y * 0.94)
            ):
                self._bg_better_streak += 1
                if self._bg_better_streak >= 2:
                    self._W_fg[:] = self._W_bg
                    self._Sefg = self._Sebg
                    e_fg = e_bg
                    y_hat_fg = y_hat_bg
                    p_efg = p_ebg
                    self._bg_better_streak = 0
            else:
                self._bg_better_streak = 0

            # 2) Resgata W_bg <- W_fg se W_bg divergiu durante double-talk ou pico inesperado
            if p_ebg > max(p_efg, p_y) * 1.25 and (is_dt or p_efg < p_y * 0.98):
                self._W_bg[:] = self._W_fg
                self._Sebg = self._Sefg

        # 3) Guarda instantânea de saída: nunca emite e_fg amplificado acima da entrada y_block
        diverge_ratio = 1.30 if self._filter_converged else 1.03
        y_peak = float(np.max(np.abs(y_block)))
        e_peak = float(np.max(np.abs(e_fg)))
        non_finite = not np.isfinite(e_fg).all()
        if (
            non_finite
            or (p_efg > p_y * diverge_ratio and p_efg > 1e-7)
            or e_peak > max(1.5, y_peak * 2.2 + 0.05)
        ):
            self._fg_diverge_streak += 1
            if (
                non_finite
                or self._fg_diverge_streak >= 2
                or p_efg > p_y * 2.0
                or e_peak > max(2.0, y_peak * 3.0)
            ):
                self._W_fg.fill(0.0)
                self._W_bg.fill(0.0)
                self._filter_converged = False
                self._Sefg = self._Sy
                self._Sebg = self._Sy
                self._fg_diverge_streak = 0
            else:
                self._W_fg *= np.float32(0.5)
                self._W_bg[:] = self._W_fg
            e_fg = y_block.copy()
            y_hat_fg = np.zeros_like(y_block)
            p_efg = p_y
        else:
            self._fg_diverge_streak = 0

        # Atualiza estimativa de ERLE (Echo Return Loss Enhancement) em dB
        erle_inst = max(1.0, self._Sy / max(self._Sefg, 1e-12))
        self._erle_smooth = 0.85 * self._erle_smooth + 0.15 * erle_inst
        self.last_erle_db = float(10.0 * math.log10(max(1.0, self._erle_smooth)))

        return e_fg.astype(np.float32, copy=False), y_hat_fg.astype(np.float32, copy=False)

    def _run_spectral_postfilter(
        self,
        e_block: np.ndarray,
        y_hat_block: np.ndarray,
        has_far_end: bool,
    ) -> np.ndarray:
        """Estágios 2 e 3: Supressão de Eco Residual (RES) + Derreverberação de Sala."""
        hop = self.hop_samples
        _, res_over_sub, res_floor_db, derev_strength, derev_floor_db = self._STRENGTH[self.level]
        res_floor = float(10.0 ** (res_floor_db / 20.0))
        derev_floor = float(10.0 ** (derev_floor_db / 20.0))

        # Monta janelas 50% sobrepostas com sqrt(Hann) para reconstrução exata (unit-gain)
        self._stft_frame_e[:hop] = self._stft_prev_e
        self._stft_frame_e[hop:] = e_block
        self._stft_prev_e[:] = e_block

        self._stft_frame_yhat[:hop] = self._stft_prev_yhat
        self._stft_frame_yhat[hop:] = y_hat_block
        self._stft_prev_yhat[:] = y_hat_block

        E_spec = self._backend.rfft(self._stft_frame_e * self._window, n=self.fft_size)
        pe = (E_spec.real * E_spec.real + E_spec.imag * E_spec.imag).astype(np.float32)

        target_gain = np.ones(self.n_bins, dtype=np.float32)

        # --- Estágio 2: Supressão Não-Linear de Eco Residual (RES) ---
        if has_far_end:
            Yhat_spec = self._backend.rfft(self._stft_frame_yhat * self._window, n=self.fft_size)
            pyhat = (Yhat_spec.real * Yhat_spec.real + Yhat_spec.imag * Yhat_spec.imag).astype(np.float32)

            self._Stail_spec = (0.78 * self._Stail_spec + 0.22 * pyhat).astype(np.float32)
            self._Se_spec = (0.65 * self._Se_spec + 0.35 * pe).astype(np.float32)
            self._Syhat_spec = (0.65 * self._Syhat_spec + 0.35 * pyhat).astype(np.float32)
            self._Sye_cross = (0.72 * self._Sye_cross + 0.28 * (Yhat_spec * np.conj(E_spec))).astype(np.complex64)

            coh_num = self._Sye_cross.real * self._Sye_cross.real + self._Sye_cross.imag * self._Sye_cross.imag
            coh_den = np.maximum(self._Syhat_spec * self._Se_spec, 1e-12)
            coherence = np.clip(coh_num / coh_den, 0.0, 1.0).astype(np.float32)

            if self.double_talk_active:
                # Em fala simultânea: estima eco residual apenas pelo vazamento real aprendido (preserva 100% da voz próxima!)
                leak = float(np.clip(self._far_only_leak, 0.02, 0.16))
                p_res_echo = (
                    (0.75 * res_over_sub) * (leak * (pyhat + 0.35 * self._Stail_spec) + 0.35 * coherence * leak * self._Se_spec)
                ).astype(np.float32)
                dt_floor = max(res_floor, 0.32)
                g_res = np.sqrt(
                    np.clip(np.maximum(0.0, pe - p_res_echo) / (pe + 1e-12), dt_floor * dt_floor, 1.0)
                ).astype(np.float32)
            else:
                # Apenas far-end (sem voz próxima): corte profundo de eco residual e distorção não-linear
                p_res_echo = (
                    res_over_sub * (0.58 * (pyhat + 0.55 * self._Stail_spec) + coherence * self._Se_spec * 0.85)
                ).astype(np.float32)
                g_res = np.sqrt(
                    np.clip(np.maximum(0.0, pe - p_res_echo) / (pe + 1e-12), res_floor * res_floor, 1.0)
                ).astype(np.float32)
                echo_dom = (pyhat + self._Stail_spec) > (pe * 0.65 + 1e-10)
                g_res = np.where(echo_dom, np.minimum(g_res, np.maximum(res_floor, g_res * 0.65)), g_res)

            target_gain = np.minimum(target_gain, g_res)
        else:
            self._Stail_spec *= np.float32(0.75)

            # --- Estágio 3: Derreverberação Espectral de Sala (Blind Room Echo Suppression) ---
            # Atua apenas quando não há far-end ativo e há cauda reverberante decaindo após picos vocais,
            # preservando sinais estacionários (ruído branco) e fala direta contínua!
            frame_energy = float(np.mean(pe[self._voice_bin_mask])) if np.any(self._voice_bin_mask) else float(np.mean(pe))
            self._derev_fast_env = 0.55 * self._derev_fast_env + 0.45 * frame_energy
            self._derev_slow_env = 0.96 * self._derev_slow_env + 0.04 * frame_energy
            past_peak_env = max(self._derev_delay_env)
            self._derev_delay_env.append(frame_energy)

            delayed_pe = self._derev_ring[self._derev_ring_idx].copy()
            self._derev_ring[self._derev_ring_idx] = pe
            self._derev_ring_idx = (self._derev_ring_idx + 1) % self._derev_delay_frames

            # Estima PSD da cauda reverberante com decaimento exponencial de sala (~250 ms)
            self._derev_rev_psd = np.maximum(
                self._room_gamma * self._derev_rev_psd,
                delayed_pe * (0.78 * derev_strength),
            ).astype(np.float32)
            self._derev_peak_psd = np.maximum(self._derev_peak_psd * 0.94, delayed_pe).astype(np.float32)

            # Engaja apenas quando a energia atual está claramente abaixo de um pico vocal recente (<280 ms)
            is_decaying_tail = (
                past_peak_env > 1e-7
                and self._derev_fast_env < past_peak_env * 0.65
                and past_peak_env > self._derev_slow_env * 1.25
            )
            if is_decaying_tail and derev_strength > 0.01:
                decay_factor = float(
                    np.clip(
                        (past_peak_env * 0.68 - self._derev_fast_env) / max(past_peak_env * 0.55, 1e-12),
                        0.0,
                        1.0,
                    )
                )
                reverb_est = self._derev_rev_psd * (1.85 * derev_strength * decay_factor)
                is_bin_decaying = pe < (self._derev_peak_psd * 0.88)
                g_derev = np.where(
                    is_bin_decaying,
                    np.sqrt(np.clip(np.maximum(0.0, pe - reverb_est) / (pe + 1e-12), derev_floor * derev_floor, 1.0)),
                    1.0,
                ).astype(np.float32)
                target_gain = np.minimum(target_gain, g_derev)

        # Suavização espectral entre bins vizinhos (evita artefatos metálicos)
        self._padded_gain[1:-1] = target_gain
        self._padded_gain[0] = target_gain[0]
        self._padded_gain[-1] = target_gain[-1]
        smooth_target = (
            0.15 * self._padded_gain[:-2]
            + 0.70 * self._padded_gain[1:-1]
            + 0.15 * self._padded_gain[2:]
        ).astype(np.float32)

        # Ataque rápido para abrir na fala direta, descida ágil no eco residual
        coeff = np.where(smooth_target > self._res_gain, 0.82, 0.52).astype(np.float32)
        self._res_gain += coeff * (smooth_target - self._res_gain)

        # Reconstrução STFT overlap-add
        filtered = self._backend.irfft(E_spec * self._res_gain, n=self.fft_size)[:self.fft_size]
        filtered = (filtered * self._window).astype(np.float32)
        out_hop = self._stft_overlap + filtered[:hop]
        self._stft_overlap[:] = filtered[hop:]
        return out_hop

    def _process_hop(self, y_block: np.ndarray) -> np.ndarray:
        x_block, got_ref = self._ref_fifo.pop(self.hop_samples)
        ref_energy = float(np.mean(x_block * x_block)) if got_ref else 0.0

        if got_ref and ref_energy > 1e-7:
            self._ref_active_hold = self._ref_hold_blocks
        elif self._ref_active_hold > 0:
            self._ref_active_hold -= 1

        has_far_end = self._ref_active_hold > 0
        self.reference_active = has_far_end

        if has_far_end:
            self._had_far_end = True
            e_block, y_hat_block = self._run_linear_pbfdaf(y_block, x_block)
        else:
            if self._had_far_end:
                self._X_buf.fill(0.0)
                self._x_prev.fill(0.0)
                self._Px_smooth.fill(1e-5)
                self._Sx = 1e-8
                self._had_far_end = False
            self.double_talk_active = False
            e_block = y_block
            y_hat_block = np.zeros_like(y_block)

        return self._run_spectral_postfilter(e_block, y_hat_block, has_far_end)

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
            # Pré-roll silencioso inicial apenas nos primeiros < 5.3 ms se count < hop_samples
            pad = np.zeros(count - len(self._out_buf), dtype=np.float32)
            self._out_buf = np.concatenate((pad, self._out_buf)) if len(self._out_buf) else pad

        output = self._out_buf[:count].copy()
        self._out_buf = (
            self._out_buf[count:].copy()
            if len(self._out_buf) > count
            else np.empty(0, dtype=np.float32)
        )
        return output
