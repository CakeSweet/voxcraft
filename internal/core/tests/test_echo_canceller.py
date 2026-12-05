import math
import time
import unittest

import numpy as np

from internal.core.src import backend, dsp_engine
from internal.core.src.compute_backend import ComputeBackend
from internal.core.src.echo_canceller import AcousticEchoCanceller
from internal.core.src.presets import preset_effect_params


def _make_speech_like(sr: int, duration_s: float, f0: float = 165.0, seed: int = 1) -> np.ndarray:
    """Gera sinal harmônico modulado parecido com fala humana (formantes + envelope silábico)."""
    n = int(round(sr * duration_s))
    t = np.arange(n, dtype=np.float32) / float(sr)
    rng = np.random.default_rng(seed)
    # Modulação leve de pitch + harmônicos vocais
    inst_phase = 2.0 * np.pi * (f0 * t + 6.0 * np.sin(2.0 * np.pi * 2.2 * t) / (2.0 * np.pi * 2.2))
    sig = (
        0.50 * np.sin(inst_phase)
        + 0.30 * np.sin(2.0 * inst_phase + 0.4)
        + 0.22 * np.sin(3.0 * inst_phase + 0.9)
        + 0.14 * np.sin(5.0 * inst_phase + 1.3)
        + 0.08 * np.sin(8.0 * inst_phase + 0.2)
    )
    # Envelope silábico realista (~3.5 Hz) + consoantes leves
    syllable = 0.55 + 0.45 * np.sin(2.0 * np.pi * 3.5 * t)
    fricative = rng.normal(0.0, 0.015, n).astype(np.float32)
    return (0.18 * sig * syllable + fricative).astype(np.float32)


def _simulate_room_echo(far_end: np.ndarray, sr: int) -> np.ndarray:
    """Simula caminho acústico alto-falante -> sala -> microfone com atraso, reflexões e leve não-linearidade."""
    ir_len = int(0.11 * sr)
    ir = np.zeros(ir_len, dtype=np.float32)
    # Atraso direto (~22 ms) + reflexões de parede (~42 ms, ~68 ms, ~92 ms)
    ir[int(0.022 * sr)] = 0.55
    ir[int(0.042 * sr)] = -0.26
    ir[int(0.068 * sr)] = 0.14
    ir[int(0.092 * sr)] = -0.07
    # Pequena distorção não-linear de alto-falante
    speaker_out = np.tanh(far_end * 1.15).astype(np.float32)
    echo = np.convolve(speaker_out, ir, mode="full")[:len(far_end)].astype(np.float32)
    return echo


class AcousticEchoCancellerTests(unittest.TestCase):
    def test_cancels_far_end_acoustic_echo_strongly(self):
        sr = 48_000
        far_end = _make_speech_like(sr, 2.2, f0=145.0, seed=11)
        mic_echo = _simulate_room_echo(far_end, sr)

        aec = AcousticEchoCanceller(sr, level=2)
        block = 256
        out_chunks = []
        for i in range(0, len(far_end), block):
            ref_blk = far_end[i:i + block]
            mic_blk = mic_echo[i:i + block]
            aec.push_reference(ref_blk, sample_rate=sr)
            out_chunks.append(aec.process(mic_blk))
        cleaned = np.concatenate(out_chunks)

        # Mede ERLE após convergência inicial (segundo 1.0 até 2.2)
        echo_tail = mic_echo[sr:]
        clean_tail = cleaned[sr:]
        in_rms = float(np.sqrt(np.mean(echo_tail ** 2)))
        out_rms = float(np.sqrt(np.mean(clean_tail ** 2)))
        erle_db = 20.0 * math.log10(max(in_rms, 1e-9) / max(out_rms, 1e-9))

        self.assertGreater(erle_db, 15.0, f"ERLE abaixo do esperado: {erle_db:.2f} dB")
        self.assertTrue(np.isfinite(cleaned).all())

    def test_preserves_near_end_voice_during_double_talk(self):
        sr = 48_000
        far_end = _make_speech_like(sr, 2.5, f0=130.0, seed=22)
        echo = _simulate_room_echo(far_end, sr)

        # Voz próxima entra a partir de 1.2 s (fala simultânea / double-talk)
        near_end = np.zeros_like(far_end)
        near_voice = _make_speech_like(sr, 1.3, f0=235.0, seed=33) * 1.1
        near_end[int(1.2 * sr):int(1.2 * sr) + len(near_voice)] = near_voice[:len(near_end) - int(1.2 * sr)]
        mic = (echo + near_end).astype(np.float32)

        aec = AcousticEchoCanceller(sr, level=2)
        block = 256
        out = []
        for i in range(0, len(mic), block):
            aec.push_reference(far_end[i:i + block], sample_rate=sr)
            out.append(aec.process(mic[i:i + block]))
        cleaned = np.concatenate(out)

        # No segmento de double-talk (1.4s..2.4s), o sinal limpo deve ficar muito mais próximo da voz próxima
        # do que o microfone bruto com eco!
        sl = slice(int(1.4 * sr), int(2.4 * sr))
        # Alinha atraso STFT de 1 hop (256 amostras)
        hop = aec.hop_samples
        target = near_end[sl.start:sl.stop - hop]
        raw_err = float(np.sqrt(np.mean((mic[sl.start:sl.stop - hop] - target) ** 2)))
        clean_seg = cleaned[sl.start + hop:sl.stop]
        clean_err = float(np.sqrt(np.mean((clean_seg - target) ** 2)))

        # Erro em relação à voz próxima limpa cai drasticamente e energia vocal permanece forte
        self.assertLess(clean_err, raw_err * 0.55)
        self.assertGreater(float(np.sqrt(np.mean(clean_seg ** 2))), float(np.sqrt(np.mean(target ** 2))) * 0.65)

    def test_blind_room_dereverberation_attenuates_room_tail_without_far_end(self):
        sr = 48_000
        # Rajada vocal curta de 180 ms seguida de cauda reverberante de sala (300 ms) sem referência far-end
        burst = _make_speech_like(sr, 0.18, f0=190.0, seed=5)
        total_len = int(0.8 * sr)
        dry = np.zeros(total_len, dtype=np.float32)
        dry[int(0.05 * sr):int(0.05 * sr) + len(burst)] = burst

        # Resposta impulsiva de sala reverberante (reflexões em 32..240 ms)
        rng = np.random.default_rng(9)
        rir_len = int(0.28 * sr)
        rir = np.zeros(rir_len, dtype=np.float32)
        rir[0] = 1.0
        t_rir = np.arange(rir_len, dtype=np.float32) / float(sr)
        late_start = int(0.030 * sr)
        decay = np.exp(-t_rir[late_start:] / 0.085)
        rir[late_start:] = rng.normal(0.0, 0.05, rir_len - late_start).astype(np.float32) * decay
        reverb_mic = np.convolve(dry, rir, mode="full")[:total_len].astype(np.float32)

        aec = AcousticEchoCanceller(sr, level=3)
        block = 256
        out = np.concatenate([
            aec.process(reverb_mic[i:i + block])
            for i in range(0, len(reverb_mic), block)
        ])

        # Cauda após o fim da fala (0.28 s .. 0.50 s) deve ser atenuada
        tail_sl = slice(int(0.28 * sr), int(0.50 * sr))
        in_tail_rms = float(np.sqrt(np.mean(reverb_mic[tail_sl] ** 2)))
        out_tail_rms = float(np.sqrt(np.mean(out[tail_sl] ** 2)))
        self.assertLess(out_tail_rms, in_tail_rms * 0.72)

        # Fala direta (0.06 s .. 0.22 s) permanece preservada
        direct_sl = slice(int(0.06 * sr), int(0.22 * sr))
        self.assertGreater(
            float(np.sqrt(np.mean(out[direct_sl] ** 2))),
            float(np.sqrt(np.mean(reverb_mic[direct_sl] ** 2))) * 0.75,
        )

    def test_rejects_invalid_level_and_excludes_from_presets(self):
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(echo_cancellation_level=4)
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(echo_cancellation_level=-1)
        aec = AcousticEchoCanceller(48_000, level=1)
        for bad in (-1, 4, 1.5, True):
            with self.assertRaises(ValueError):
                aec.set_level(bad)
        self.assertEqual(aec.level, 1)

        params = dsp_engine.DSPParams(echo_cancellation_enabled=False, echo_cancellation_level=3)
        preset = preset_effect_params(params)
        self.assertNotIn("echo_cancellation_enabled", preset)
        self.assertNotIn("echo_cancellation_level", preset)

        core = backend.VoxCraftCore()
        for bad_payload in (
            {"echo_cancellation_level": True},
            {"echo_cancellation_level": 2.0},
            {"echo_cancellation_level": 5},
            {"echo_cancellation_enabled": 1},
        ):
            with self.assertRaises(ValueError):
                core._set_params(bad_payload)

        ok = core._set_params({"echo_cancellation_enabled": True, "echo_cancellation_level": 3})
        self.assertIs(ok["echo_cancellation_enabled"], True)
        self.assertEqual(ok["echo_cancellation_level"], 3)

    def test_pipeline_order_aec_then_noise_suppression_then_voice_modifiers(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        p = engine.params.copy()
        p.echo_cancellation_enabled = True
        p.noise_suppression_enabled = True
        p.pitch_enabled = True
        p.pitch_semitones = -3.0
        engine.update_params(p)

        order = []
        orig_aec = engine._echo_canceller.process
        orig_ns = engine._noise_suppressor.process
        orig_pitch = engine._process_pitch_shift

        def wrap_aec(s):
            order.append("aec")
            return orig_aec(s)

        def wrap_ns(s):
            order.append("noise_suppressor")
            return orig_ns(s)

        def wrap_pitch(s, st):
            order.append("pitch_shift")
            return orig_pitch(s, st)

        engine._echo_canceller.process = wrap_aec
        engine._noise_suppressor.process = wrap_ns
        engine._process_pitch_shift = wrap_pitch

        engine.process(np.zeros(512, dtype=np.float32))
        self.assertEqual(order, ["aec", "noise_suppressor", "pitch_shift"])

    def test_headphone_near_end_speech_with_uncorrelated_far_end_does_not_blow_up(self):
        sr = 48_000
        rng = np.random.default_rng(404)
        # Referência far-end com música/fala + trechos bem fracos, sem NENHUM eco real no microfone (uso com fone)
        far_loud = _make_speech_like(sr, 1.0, f0=115.0, seed=71) * 0.8
        far_quiet = rng.normal(0.0, 2e-4, sr).astype(np.float32)
        far_end = np.concatenate([far_quiet[:sr // 2], far_loud, far_quiet[sr // 2:]])
        near_voice = (_make_speech_like(sr, 2.0, f0=210.0, seed=72) * 1.6)[:len(far_end)]

        aec = AcousticEchoCanceller(sr, level=3)
        block = 256
        out_chunks = []
        for i in range(0, len(near_voice), block):
            aec.push_reference(far_end[i:i + block], sample_rate=sr)
            out_chunks.append(aec.process(near_voice[i:i + block]))
        cleaned = np.concatenate(out_chunks)

        self.assertTrue(np.isfinite(cleaned).all())
        in_peak = float(np.max(np.abs(near_voice)))
        out_peak = float(np.max(np.abs(cleaned)))
        in_rms = float(np.sqrt(np.mean(near_voice ** 2)))
        out_rms = float(np.sqrt(np.mean(cleaned ** 2)))
        self.assertLessEqual(out_peak, in_peak * 1.10)
        self.assertLessEqual(out_rms, in_rms * 1.05)

    def test_sudden_loud_far_end_onset_after_silence_never_spikes_or_rings(self):
        sr = 48_000
        rng = np.random.default_rng(901)
        # Alterna pausas silenciosas com rajadas far-end muito altas (cenário que explodia mu_eff > 2)
        silence = np.zeros(sr // 2, dtype=np.float32)
        burst = np.clip(_make_speech_like(sr, 0.35, f0=180.0, seed=91) * 4.5, -0.98, 0.98).astype(np.float32)
        t_chime = np.arange(int(0.2 * sr), dtype=np.float32) / float(sr)
        chime = (0.90 * np.sin(2.0 * np.pi * 880.0 * t_chime) * np.exp(-t_chime * 8.0)).astype(np.float32)
        far_end = np.concatenate([silence, burst, silence[:sr // 4], chime, silence[:sr // 4], burst])

        # Microfone tem apenas ruído ambiente leve + eco parcial em parte do trecho
        mic = rng.normal(0.0, 0.004, len(far_end)).astype(np.float32)
        mic += _simulate_room_echo(far_end, sr) * 0.25

        for lvl in (2, 3):
            aec = AcousticEchoCanceller(sr, level=lvl)
            block = 256
            out_chunks = []
            for i in range(0, len(far_end), block):
                aec.push_reference(far_end[i:i + block], sample_rate=sr)
                out_chunks.append(aec.process(mic[i:i + block]))
            cleaned = np.concatenate(out_chunks)
            self.assertTrue(np.isfinite(cleaned).all())
            in_peak = float(np.max(np.abs(mic)))
            out_peak = float(np.max(np.abs(cleaned)))
            self.assertLessEqual(
                out_peak,
                max(in_peak * 1.25, 0.08),
                f"Pico inesperado no nível {lvl}: out_peak={out_peak:.3f}, in_peak={in_peak:.3f}",
            )

    def test_reference_fifo_overflow_and_underrun_delay_jumps_never_spike(self):
        sr = 48_000
        far_end = _make_speech_like(sr, 2.5, f0=140.0, seed=314)
        mic = _simulate_room_echo(far_end, sr) + _make_speech_like(sr, 2.5, f0=230.0, seed=315) * 0.35

        aec = AcousticEchoCanceller(sr, level=3)
        block = 256
        out_chunks = []
        for idx, i in enumerate(range(0, len(mic), block)):
            if idx == 120:
                # Força overflow na FIFO far-end (salto abrupto de atraso entre clocks)
                aec.push_reference(far_end[max(0, i - 16_000):i + block], sample_rate=sr)
            elif idx in range(180, 188) or idx in range(260, 264):
                # Simula underruns de callback do loopback (não envia referência)
                pass
            else:
                aec.push_reference(far_end[i:i + block], sample_rate=sr)
            out_chunks.append(aec.process(mic[i:i + block]))

        cleaned = np.concatenate(out_chunks)
        self.assertTrue(np.isfinite(cleaned).all())
        in_peak = float(np.max(np.abs(mic)))
        out_peak = float(np.max(np.abs(cleaned)))
        self.assertLessEqual(out_peak, max(in_peak * 1.30, 0.15))

    def test_closed_feedback_loop_self_reference_never_explodes_or_howls(self):
        sr = 48_000
        block = 256
        delay_blocks = 4  # ~21 ms de latência de monitoramento em loop fechado
        rng = np.random.default_rng(515)
        seed_voice = _make_speech_like(sr, 0.4, f0=175.0, seed=516) * 0.8

        for lvl in range(4):
            aec = AcousticEchoCanceller(sr, level=lvl)
            loop_ring = [np.zeros(block, dtype=np.float32) for _ in range(delay_blocks)]
            peaks = []
            total_blocks = int(2.0 * sr // block)
            for b in range(total_blocks):
                fb = loop_ring.pop(0)
                start = b * block
                voice_seg = seed_voice[start:start + block] if start + block <= len(seed_voice) else np.zeros(block, dtype=np.float32)
                mic_blk = (voice_seg + 0.65 * fb + rng.normal(0.0, 0.002, block)).astype(np.float32)
                # Pior caso: saída atrasada realimentada simultaneamente no mic e na referência far-end
                aec.push_reference(fb, sample_rate=sr)
                out_blk = aec.process(mic_blk)
                self.assertTrue(np.isfinite(out_blk).all())
                peaks.append(float(np.max(np.abs(out_blk))))
                loop_ring.append(out_blk.copy())

            self.assertLessEqual(max(peaks), 1.05, f"Loop fechado explodiu no nível {lvl}: max={max(peaks):.3f}")
            # Depois que a voz inicial para (último 0.5 s), o loop não deve oscilar alto
            tail_max = max(peaks[-90:])
            self.assertLess(tail_max, 0.15, f"Loop fechado sustentou uivo no nível {lvl}: tail_max={tail_max:.3f}")

    def test_narrowband_loud_far_end_tones_into_silent_mic_never_inject_bursts(self):
        sr = 48_000
        rng = np.random.default_rng(606)
        n = int(1.8 * sr)
        t = np.arange(n, dtype=np.float32) / float(sr)
        far_end = (0.85 * np.sin(2.0 * np.pi * (440.0 + 300.0 * t) * t)).astype(np.float32)
        silent_mic = rng.normal(0.0, 1e-4, n).astype(np.float32)

        aec = AcousticEchoCanceller(sr, level=3)
        block = 256
        out = []
        for i in range(0, n, block):
            aec.push_reference(far_end[i:i + block], sample_rate=sr)
            out.append(aec.process(silent_mic[i:i + block]))
        cleaned = np.concatenate(out)

        self.assertTrue(np.isfinite(cleaned).all())
        self.assertLess(float(np.max(np.abs(cleaned))), 0.01)

    def test_reset_reference_clears_stale_buffer_cleanly(self):
        sr = 48_000
        aec = AcousticEchoCanceller(sr, level=2)
        aec.push_reference(np.full(2048, 0.5, dtype=np.float32), sample_rate=sr)
        aec.reset_reference()
        out = aec.process(np.zeros(512, dtype=np.float32))
        self.assertTrue(np.isfinite(out).all())
        self.assertFalse(aec.reference_active)
        self.assertLess(float(np.max(np.abs(out))), 1e-6)


class EnhancedNoiseTreatmentTests(unittest.TestCase):
    def test_suppresses_mains_hum_harmonics_and_desk_thump(self):
        sr = 48_000
        rng = np.random.default_rng(777)
        t = np.arange(sr * 2, dtype=np.float32) / float(sr)
        # Zumbido elétrico 60 Hz + 120 Hz + 180 Hz + chiado de fundo
        hum_noise = (
            0.025 * np.sin(2.0 * np.pi * 60.0 * t)
            + 0.015 * np.sin(2.0 * np.pi * 120.0 * t)
            + 0.010 * np.sin(2.0 * np.pi * 180.0 * t)
            + rng.normal(0.0, 0.008, len(t))
        ).astype(np.float32)

        ns = dsp_engine.StreamingNoiseSuppressor(sr, level=2)
        cleaned = np.concatenate([
            ns.process(hum_noise[i:i + 480])
            for i in range(0, len(hum_noise), 480)
        ])
        in_rms = float(np.sqrt(np.mean(hum_noise[sr:] ** 2)))
        out_rms = float(np.sqrt(np.mean(cleaned[sr:] ** 2)))
        atten_db = 20.0 * math.log10(max(in_rms, 1e-9) / max(out_rms, 1e-9))
        self.assertGreater(atten_db, 14.0, f"Atenuação de hum+chiado baixa: {atten_db:.2f} dB")

        # Batida impulsiva na mesa (~80 Hz por 10 ms)
        t_thump = np.arange(480, dtype=np.float32) / float(sr)
        thump = (0.22 * np.sin(2.0 * np.pi * 80.0 * t_thump) * np.hanning(480)).astype(np.float32)
        thump_out = np.concatenate([
            ns.process(thump),
            ns.process(np.zeros(480, dtype=np.float32)),
            ns.process(np.zeros(480, dtype=np.float32)),
        ])
        self.assertLess(float(np.max(np.abs(thump_out))), 0.05)

    def test_realtime_budget_for_full_aec_and_noise_suppression(self):
        sr = 48_000
        engine = dsp_engine.RealTimeDSPEngine(sr)
        far_end = _make_speech_like(sr, 1.0, f0=150.0, seed=55)
        mic = _simulate_room_echo(far_end, sr) + np.random.default_rng(56).normal(0.0, 0.01, sr).astype(np.float32)

        block = 256
        # Warm-up de um bloco para não medir alocação inicial de buffers/FFT
        engine.push_echo_reference(far_end[:block], sample_rate=sr)
        engine.process(mic[:block])

        t0 = time.perf_counter()
        for i in range(0, sr, block):
            engine.push_echo_reference(far_end[i:i + block], sample_rate=sr)
            engine.process(mic[i:i + block])
        elapsed = time.perf_counter() - t0

        # 1 segundo de áudio em blocos de 256 amostras deve rodar confortavelmente abaixo de 1.0 s em CPU
        self.assertLess(elapsed, 0.75, f"Processamento AEC+NS lento demais para tempo real: {elapsed:.3f}s")
        info = ComputeBackend.get_default().info.to_dict()
        self.assertIn(info["device"], ("cuda", "dml", "rocm", "mps", "cpu"))
