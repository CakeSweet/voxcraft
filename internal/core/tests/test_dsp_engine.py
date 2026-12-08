import unittest

import numpy as np

from internal.core.src import dsp_engine


class StreamingNoiseSuppressorTests(unittest.TestCase):
    def test_suppressor_handles_variable_callback_sizes(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        source = np.ones(2048, dtype=np.float32) * 0.05

        output = np.concatenate([
            engine.process(source[:256]),
            engine.process(source[256:768]),
            engine.process(source[768:]),
        ])

        self.assertEqual(output.shape, source.shape)
        self.assertTrue(np.isfinite(output).all())

    def test_preserves_frame_count_and_has_twenty_ms_lookahead(self):
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000, level=0)
        first = suppressor.process(np.ones(480, dtype=np.float32))
        second = suppressor.process(np.ones(480, dtype=np.float32))
        third = suppressor.process(np.ones(480, dtype=np.float32))

        self.assertEqual(len(first), 480)
        self.assertEqual(len(second), 480)
        self.assertEqual(len(third), 480)
        np.testing.assert_allclose(first, 0.0, atol=1e-6)
        np.testing.assert_allclose(second, 0.0, atol=1e-6)
        self.assertGreater(float(np.sqrt(np.mean(third[32:] ** 2))), 0.8)

    def test_reset_discards_queued_audio_and_resets_processor(self):
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000)
        suppressor.process(np.ones(480, dtype=np.float32))
        suppressor.reset()
        output = suppressor.process(np.ones(480, dtype=np.float32))

        np.testing.assert_array_equal(output, np.zeros(480, dtype=np.float32))
        self.assertEqual(len(output), 480)

    def test_reduces_stationary_noise_after_profile_warmup(self):
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000, level=3)
        rng = np.random.default_rng(1234)
        source = rng.normal(0.0, 0.003, 48_000 * 2).astype(np.float32)
        output = np.concatenate([
            suppressor.process(source[index:index + 480])
            for index in range(0, len(source), 480)
        ])

        input_rms = float(np.sqrt(np.mean(source[48_000:] ** 2)))
        output_rms = float(np.sqrt(np.mean(output[48_000:] ** 2)))
        self.assertLess(output_rms, input_rms * 0.9)

    def test_does_not_learn_sustained_voice_as_noise(self):
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000, level=3)
        source = (0.1 * np.sin(
            2 * np.pi * 440 * np.arange(48_000, dtype=np.float32) / 48_000
        )).astype(np.float32)
        output = np.concatenate([
            suppressor.process(source[index:index + 512])
            for index in range(0, len(source), 512)
        ])

        self.assertEqual(suppressor._history_count, 0)
        self.assertGreater(float(np.sqrt(np.mean(output[2_000:] ** 2))), 0.06)

    def test_preserves_voice_after_learning_background_noise(self):
        sample_rate = 48_000
        rng = np.random.default_rng(21)
        quiet = rng.normal(0.0, 0.003, sample_rate // 2).astype(np.float32)
        noise = rng.normal(0.0, 0.003, sample_rate * 2).astype(np.float32)
        time = np.arange(sample_rate, dtype=np.float32) / sample_rate
        voice = (0.1 * np.sin(2 * np.pi * 440 * time)).astype(np.float32)
        source = np.concatenate((quiet, voice + noise[:sample_rate], noise[sample_rate:]))
        suppressor = dsp_engine.StreamingNoiseSuppressor(sample_rate, level=3)
        output = np.concatenate([
            suppressor.process(source[index:index + 512])
            for index in range(0, len(source), 512)
        ])

        voice_start = len(quiet) + suppressor.frame_samples
        filtered_voice = output[voice_start:voice_start + sample_rate]
        voice_gain = float(np.dot(filtered_voice, voice) / np.dot(voice, voice))
        residual = filtered_voice - voice_gain * voice
        self.assertGreater(voice_gain, 0.85)
        self.assertLess(
            float(np.sqrt(np.mean(residual ** 2))),
            float(np.sqrt(np.mean(noise[:sample_rate] ** 2))),
        )


class NoiseSuppressionParameterTests(unittest.TestCase):
    def test_changing_level_selects_python_suppressor_strength(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        suppressor = engine._noise_suppressor
        rng = np.random.default_rng(7)
        quiet = rng.normal(0.0, 0.002, 48_000 // 2).astype(np.float32)
        engine.process(quiet)
        history_before = engine._noise_suppressor._history_count
        self.assertGreater(history_before, 0)

        params = engine.params.copy()
        params.noise_suppression_level = 3
        engine.update_params(params)

        self.assertIs(engine._noise_suppressor, suppressor)
        self.assertEqual(engine._noise_suppressor.level, 3)
        self.assertEqual(engine._noise_suppressor._history_count, history_before)

    def test_rejects_unsupported_suppression_level(self):
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(noise_suppression_level=4)
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000, level=1)
        for bad_level in (-1, 4, 1.5, True):
            with self.assertRaises(ValueError):
                suppressor.set_level(bad_level)
        self.assertEqual(suppressor.level, 1)

    def test_parameter_is_global_and_not_saved_in_presets(self):
        from internal.core.src.presets import preset_effect_params

        params = dsp_engine.DSPParams()
        params.noise_suppression_level = 3
        preset = preset_effect_params(params)

        self.assertIs(params.noise_suppression_enabled, True)
        self.assertNotIn("noise_suppression_enabled", preset)
        self.assertNotIn("noise_suppression_level", preset)

    def test_can_disable_noise_suppression_in_effects_chain(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        params = engine.params.copy()
        params.noise_suppression_enabled = False
        params.eq_enabled = False
        params.comp_enabled = False
        params.gate_threshold_db = -80.0
        engine.update_params(params)

        rng = np.random.default_rng(99)
        noise = rng.normal(0.0, 0.015, 48_000).astype(np.float32)
        output = np.concatenate([
            engine.process(noise[i:i + 480])
            for i in range(0, len(noise), 480)
        ])

        self.assertEqual(engine._noise_suppressor._history_count, 0)
        self.assertGreater(
            float(np.sqrt(np.mean(output[24_000:] ** 2))),
            float(np.sqrt(np.mean(noise[24_000:] ** 2))) * 0.85,
        )

    def test_suppressor_runs_only_on_root_voice_before_modifiers(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        params = engine.params.copy()
        params.noise_suppression_enabled = True
        params.noise_suppression_level = 3
        params.ring_enabled = True
        params.ring_freq_hz = 120.0
        params.ring_mix = 1.0
        params.eq_enabled = False
        engine.update_params(params)

        sample_rate = 48_000
        rng = np.random.default_rng(77)
        # Primeiro aquece o perfil de ruído apenas com ruído ambiente
        bg = rng.normal(0.0, 0.012, sample_rate // 2).astype(np.float32)
        for i in range(0, len(bg), 480):
            engine.process(bg[i:i + 480])

        # Depois envia voz raiz limpa + ruído baixo; Ring Modulator deve modular livremente sem o supressor apagar os harmônicos gerados
        t = np.arange(sample_rate, dtype=np.float32) / sample_rate
        voice = (0.12 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
        out = np.concatenate([
            engine.process(voice[i:i + 480])
            for i in range(0, len(voice), 480)
        ])

        tail = out[sample_rate // 2:]
        spectrum = np.abs(np.fft.rfft(tail))
        freqs = np.fft.rfftfreq(len(tail), 1.0 / sample_rate)
        # Bandas laterais do Ring Modulator (440 +/- 120 Hz -> 320 Hz e 560 Hz) devem estar presentes e fortes
        sideband_low = float(np.max(spectrum[(freqs > 315.0) & (freqs < 325.0)]))
        sideband_high = float(np.max(spectrum[(freqs > 555.0) & (freqs < 565.0)]))
        self.assertGreater(sideband_low, 50.0)
        self.assertGreater(sideband_high, 50.0)

    def test_reduces_loud_stationary_noise_and_impulsive_clicks(self):
        suppressor = dsp_engine.StreamingNoiseSuppressor(48_000, level=2)
        rng = np.random.default_rng(42)
        # Ruído constante mais alto (-30 dBFS, acima do antigo teto de -42 dBFS)
        loud_noise = rng.normal(0.0, 0.03, 48_000).astype(np.float32)
        noise_out = np.concatenate([
            suppressor.process(loud_noise[i:i + 480])
            for i in range(0, len(loud_noise), 480)
        ])
        in_rms = float(np.sqrt(np.mean(loud_noise[24_000:] ** 2)))
        out_rms = float(np.sqrt(np.mean(noise_out[24_000:] ** 2)))
        self.assertLess(out_rms, in_rms * 0.45)

        # Clique impulsivo de teclado (~5 kHz sem base vocal) deve ser fortemente atenuado
        t_click = np.arange(480, dtype=np.float32) / 48_000
        click = (0.18 * np.sin(2 * np.pi * 5200.0 * t_click) * np.hanning(480)).astype(np.float32)
        click_out = np.concatenate([
            suppressor.process(click),
            suppressor.process(np.zeros(480, dtype=np.float32)),
            suppressor.process(np.zeros(480, dtype=np.float32)),
        ])
        self.assertLess(float(np.max(np.abs(click_out))), 0.06)

    def test_reduces_hum_plus_broadband_noise_and_runs_strictly_before_voice_modifiers(self):
        sample_rate = 48_000
        rng = np.random.default_rng(108)
        t = np.arange(sample_rate, dtype=np.float32) / sample_rate
        hum_and_hiss = (
            0.015 * np.sin(2 * np.pi * 60.0 * t)
            + 0.008 * np.sin(2 * np.pi * 120.0 * t)
            + rng.normal(0.0, 0.012, sample_rate)
        ).astype(np.float32)

        suppressor = dsp_engine.StreamingNoiseSuppressor(sample_rate, level=2)
        cleaned = np.concatenate([
            suppressor.process(hum_and_hiss[i:i + 480])
            for i in range(0, len(hum_and_hiss), 480)
        ])
        in_rms = float(np.sqrt(np.mean(hum_and_hiss[24_000:] ** 2)))
        out_rms = float(np.sqrt(np.mean(cleaned[24_000:] ** 2)))
        self.assertLess(out_rms, in_rms * 0.35)

        engine = dsp_engine.RealTimeDSPEngine(sample_rate)
        params = engine.params.copy()
        params.noise_suppression_enabled = True
        params.pitch_enabled = True
        params.pitch_semitones = -4.0
        engine.update_params(params)

        call_order = []
        orig_ns = engine._noise_suppressor.process
        orig_pitch = engine._process_pitch_shift

        def wrapped_ns(samples):
            call_order.append("noise_suppressor")
            return orig_ns(samples)

        def wrapped_pitch(samples, semitones):
            call_order.append("pitch_shift")
            return orig_pitch(samples, semitones)

        engine._noise_suppressor.process = wrapped_ns
        engine._process_pitch_shift = wrapped_pitch
        engine.process(np.zeros(480, dtype=np.float32))
        self.assertEqual(call_order, ["noise_suppressor", "pitch_shift"])

    def test_suppressor_and_aec_run_during_bypass_and_keep_state_on_toggle(self):
        sample_rate = 48_000
        engine = dsp_engine.RealTimeDSPEngine(sample_rate)
        params = engine.params.copy()
        params.bypass = True
        params.noise_suppression_enabled = True
        params.noise_suppression_level = 3
        params.echo_cancellation_enabled = True
        params.pitch_enabled = True
        params.pitch_semitones = -5.0
        engine.update_params(params)

        rng = np.random.default_rng(123)
        noise = rng.normal(0.0, 0.015, sample_rate * 2).astype(np.float32)
        out = np.concatenate([
            engine.process(noise[i:i + 480])
            for i in range(0, len(noise), 480)
        ])

        in_rms = float(np.sqrt(np.mean(noise[sample_rate:] ** 2)))
        out_rms = float(np.sqrt(np.mean(out[sample_rate:] ** 2)))
        self.assertLess(out_rms, in_rms * 0.6)
        learned_history = engine._noise_suppressor._history_count
        self.assertGreater(learned_history, 0)

        # Alternar bypass (simular segurar/soltar PTT) não deve zerar o perfil aprendido
        ptt_on = engine.params.copy()
        ptt_on.bypass = False
        engine.update_params(ptt_on)
        engine.process(noise[:480])
        self.assertGreaterEqual(engine._noise_suppressor._history_count, learned_history)

        ptt_off = engine.params.copy()
        ptt_off.bypass = True
        engine.update_params(ptt_off)
        engine.process(noise[:480])
        self.assertGreaterEqual(engine._noise_suppressor._history_count, learned_history)



class NoiseGateTests(unittest.TestCase):
    def test_gate_opens_for_voice_and_closes_after_hold_period(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        voice = np.full(512, 0.1, dtype=np.float32)
        silence = np.zeros(512, dtype=np.float32)
        hold_blocks = max(1, int(0.14 * engine.sr / len(silence)))

        engine._apply_noise_gate_unlocked(voice, -44.0)
        self.assertTrue(engine.gate_is_open)
        self.assertEqual(engine._gate_hold_counter, hold_blocks)

        for _ in range(hold_blocks):
            engine._apply_noise_gate_unlocked(silence, -44.0)
            self.assertTrue(engine.gate_is_open)

        engine._apply_noise_gate_unlocked(silence, -44.0)
        self.assertFalse(engine.gate_is_open)
        for _ in range(20):
            engine._apply_noise_gate_unlocked(silence, -44.0)
        self.assertLess(engine._gate_gain, 0.01)

    def test_gate_threshold_is_global_and_not_saved_in_presets(self):
        from internal.core.src.presets import preset_effect_params

        params = dsp_engine.DSPParams(gate_threshold_db=-52.0, output_gate_threshold_db=-12.0)

        effect_params = preset_effect_params(params)
        self.assertNotIn("gate_threshold_db", effect_params)
        self.assertNotIn("output_gate_threshold_db", effect_params)

    def test_output_reverse_gate_cuts_loud_peaks_and_reopens_after_hold(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        loud = np.full(512, 0.5, dtype=np.float32)    # ~ -6 dB
        quiet = np.full(512, 0.05, dtype=np.float32)  # ~ -26 dB
        hold_blocks = max(1, int(0.14 * engine.sr / len(quiet)))

        # Default 0 dB leaves loud audio open
        unchanged = engine._apply_output_reverse_gate_unlocked(loud.copy(), 0.0)
        self.assertTrue(engine.output_gate_is_open)
        self.assertAlmostEqual(float(np.max(np.abs(unchanged))), 0.5, places=4)

        # Threshold at -12 dB cuts loud (-6 dB) signal quickly
        for _ in range(4):
            cut = engine._apply_output_reverse_gate_unlocked(loud.copy(), -12.0)
        self.assertFalse(engine.output_gate_is_open)
        self.assertLess(float(np.max(np.abs(cut))), 0.02)

        # Holds closed during hold period, then reopens on quiet signal
        for _ in range(hold_blocks):
            engine._apply_output_reverse_gate_unlocked(quiet.copy(), -12.0)
            self.assertFalse(engine.output_gate_is_open)

        engine._apply_output_reverse_gate_unlocked(quiet.copy(), -12.0)
        self.assertTrue(engine.output_gate_is_open)
        for _ in range(25):
            reopened = engine._apply_output_reverse_gate_unlocked(quiet.copy(), -12.0)
        self.assertGreater(float(np.max(np.abs(reopened))), 0.045)

    def test_gate_thresholds_enforce_half_scale_limits(self):
        dsp_engine.DSPParams(gate_threshold_db=-60.0, output_gate_threshold_db=-30.0)
        dsp_engine.DSPParams(gate_threshold_db=-30.0, output_gate_threshold_db=0.0)
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(gate_threshold_db=-29.5)
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(output_gate_threshold_db=-30.5)
        with self.assertRaises(ValueError):
            dsp_engine.DSPParams(output_gate_threshold_db=0.5)


class EchoBufferResetTests(unittest.TestCase):
    def test_re_enabling_echo_clears_stale_ring_buffer(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        p = engine.params.copy()
        p.noise_suppression_enabled = False
        p.echo_cancellation_enabled = False
        p.eq_enabled = False
        p.echo_enabled = True
        p.echo_delay_ms = 50.0
        p.echo_mix = 0.8
        engine.update_params(p)
        engine.process(np.full(512, 0.25, dtype=np.float32))

        p.echo_enabled = False
        engine.update_params(p)
        engine.process(np.zeros(512, dtype=np.float32))

        p.echo_enabled = True
        engine.update_params(p)
        out = engine.process(np.zeros(512, dtype=np.float32))
        self.assertLess(float(np.max(np.abs(out))), 1e-5)


class ExtremeParameterSafetyTests(unittest.TestCase):
    def test_extreme_dsp_parameters_never_crash_or_produce_non_finite_audio(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        p = engine.params.copy()
        p.noise_suppression_enabled = False
        p.echo_cancellation_enabled = False
        p.input_gain_db = 500.0
        p.output_gain_db = 500.0
        p.pitch_enabled = True
        p.pitch_semitones = 500.0
        p.pitch_mix = 1.0
        p.eq_enabled = True
        p.eq_band1_db = -5000.0
        p.eq_band2_db = 5000.0
        p.eq_band5_db = -5000.0
        p.chorus_enabled = True
        p.chorus_delay_ms = 5000.0
        p.chorus_depth_ms = 5000.0
        p.chorus_mix = 1.0
        p.echo_enabled = True
        p.echo_delay_ms = 9000.0
        p.echo_mix = 1.0
        p.dist_enabled = True
        p.dist_downsample = 7
        p.dist_mix = 1.0
        engine.update_params(p)

        block = np.full(512, 0.1, dtype=np.float32)
        out = engine.process(block)
        self.assertEqual(out.shape, block.shape)
        self.assertTrue(np.isfinite(out).all())

        # Diminuir downsample com _bc_counter já avançado não pode falhar
        p.dist_downsample = 2
        engine.update_params(p)
        out2 = engine.process(block)
        self.assertTrue(np.isfinite(out2).all())

    def test_ring_delay_read_chunk_handles_length_exceeding_ring_size(self):
        ring = dsp_engine.RingDelay(128)
        ring.write_chunk(np.linspace(-0.5, 0.5, 128, dtype=np.float32))
        chunk = ring.read_chunk(64, 300)
        self.assertEqual(len(chunk), 300)
        self.assertTrue(np.isfinite(chunk).all())


class BuiltInPresetsAndEffectsTests(unittest.TestCase):
    @staticmethod
    def _voice_signal(sample_rate: int = 48_000, n_samples: int = 2048) -> np.ndarray:
        t = np.arange(n_samples, dtype=np.float32) / float(sample_rate)
        sig = (
            0.18 * np.sin(2.0 * np.pi * 180.0 * t)
            + 0.12 * np.sin(2.0 * np.pi * 360.0 * t)
            + 0.06 * np.sin(2.0 * np.pi * 720.0 * t)
        )
        return sig.astype(np.float32)

    def test_every_builtin_preset_produces_finite_bounded_audio_across_sample_rates(self):
        from internal.core.src.presets import get_builtin_presets

        builtin = get_builtin_presets()
        self.assertGreaterEqual(len(builtin), 10)
        for sample_rate in (44_100, 48_000):
            signal = self._voice_signal(sample_rate, 2048)
            for name, preset_params in builtin.items():
                with self.subTest(preset=name, sample_rate=sample_rate):
                    engine = dsp_engine.RealTimeDSPEngine(sample_rate)
                    p = preset_params.copy()
                    p.noise_suppression_enabled = False
                    p.echo_cancellation_enabled = False
                    engine.update_params(p)

                    out = np.concatenate([
                        engine.process(signal[i:i + 512])
                        for i in range(0, len(signal), 512)
                    ])
                    self.assertEqual(out.shape, signal.shape)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertLessEqual(float(np.max(np.abs(out))), 1.0001)

    def test_every_individual_effect_and_waveform_variant_runs_cleanly(self):
        sample_rate = 48_000
        signal = self._voice_signal(sample_rate, 2048)

        effect_configs = [
            ("pitch_up", {"pitch_enabled": True, "pitch_semitones": 5.0, "pitch_cents": 25.0, "pitch_mix": 1.0}),
            ("pitch_down", {"pitch_enabled": True, "pitch_semitones": -7.0, "pitch_cents": -30.0, "pitch_mix": 0.8}),
            ("freq_shift_pos", {"freq_shift_enabled": True, "freq_shift_hz": 140.0, "freq_shift_mix": 1.0}),
            ("freq_shift_neg", {"freq_shift_enabled": True, "freq_shift_hz": -90.0, "freq_shift_mix": 0.7}),
            ("vocoder_saw", {"vocoder_enabled": True, "vocoder_carrier": "Dente de Serra", "vocoder_mix": 0.9}),
            ("vocoder_sq", {"vocoder_enabled": True, "vocoder_carrier": "Quadrada", "vocoder_mix": 0.9}),
            ("vocoder_chord", {"vocoder_enabled": True, "vocoder_carrier": "Acorde", "vocoder_mix": 0.9}),
            ("vocoder_whisper", {"vocoder_enabled": True, "vocoder_carrier": "Sussurro (Ruído)", "vocoder_mix": 0.9}),
            ("eq_full", {
                "eq_enabled": True, "eq_hpf_enabled": True, "eq_hpf_hz": 120.0,
                "eq_lpf_enabled": True, "eq_lpf_hz": 4500.0,
                "eq_band1_db": 4.0, "eq_band2_db": -3.0, "eq_band3_db": 2.5,
                "eq_band4_db": 5.0, "eq_band5_db": -2.0,
            }),
            ("wah", {"wah_enabled": True, "wah_freq_hz": 2.0, "wah_depth": 0.8, "wah_resonance": 3.5, "wah_mix": 0.9}),
            ("phaser_odd_stages", {"phaser_enabled": True, "phaser_stages": 5, "phaser_feedback": -0.6, "phaser_mix": 0.8}),
            ("chorus", {"chorus_enabled": True, "chorus_rate_hz": 2.5, "chorus_delay_ms": 18.0, "chorus_depth_ms": 6.0, "chorus_mix": 0.7}),
            ("tremolo_sine", {"tremolo_enabled": True, "tremolo_waveform": "Senoide", "tremolo_depth": 0.8}),
            ("tremolo_sq", {"tremolo_enabled": True, "tremolo_waveform": "Quadrada", "tremolo_depth": 0.8}),
            ("tremolo_tri", {"tremolo_enabled": True, "tremolo_waveform": "Triangular", "tremolo_depth": 0.8}),
            ("tremolo_saw", {"tremolo_enabled": True, "tremolo_waveform": "Dente de Serra", "tremolo_depth": 0.8}),
            ("ring_sine", {"ring_enabled": True, "ring_waveform": "Senoide", "ring_freq_hz": 85.0, "ring_mix": 0.9}),
            ("ring_sq", {"ring_enabled": True, "ring_waveform": "Quadrada", "ring_freq_hz": 85.0, "ring_mix": 0.9}),
            ("ring_tri", {"ring_enabled": True, "ring_waveform": "Triangular", "ring_freq_hz": 85.0, "ring_mix": 0.9}),
            ("dist_bit", {"dist_enabled": True, "dist_drive": 10.0, "dist_bits": 6, "dist_downsample": 4, "dist_mix": 0.9}),
            ("echo", {"echo_enabled": True, "echo_delay_ms": 120.0, "echo_feedback": 0.5, "echo_mix": 0.6}),
            ("reverb", {"reverb_enabled": True, "reverb_room": 0.8, "reverb_damp": 0.4, "reverb_mix": 0.5}),
        ]

        for label, overrides in effect_configs:
            with self.subTest(effect=label):
                engine = dsp_engine.RealTimeDSPEngine(sample_rate)
                kwargs = {
                    "noise_suppression_enabled": False,
                    "echo_cancellation_enabled": False,
                    "gate_threshold_db": -80.0,
                    "comp_enabled": False,
                    "eq_enabled": False,
                    **overrides,
                }
                p = dsp_engine.DSPParams(**kwargs)
                engine.update_params(p)
                out = np.concatenate([
                    engine.process(signal[i:i + 512])
                    for i in range(0, len(signal), 512)
                ])
                self.assertEqual(out.shape, signal.shape)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreater(float(np.sqrt(np.mean(out ** 2))), 1e-4)

    def test_sample_rate_change_and_bypass_reset_preserve_clean_output(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        p = engine.params.copy()
        p.noise_suppression_enabled = False
        p.echo_cancellation_enabled = False
        p.reverb_enabled = True
        p.reverb_mix = 0.8
        p.echo_enabled = True
        p.echo_delay_ms = 80.0
        p.echo_mix = 0.8
        engine.update_params(p)

        tone = self._voice_signal(48_000, 1024)
        out1 = engine.process(tone[:512])
        self.assertTrue(np.isfinite(out1).all())

        # Troca de sample rate em tempo real recria filtros e buffers sem erros
        engine.set_sample_rate(44_100)
        self.assertEqual(engine.sr, 44_100)
        out2 = engine.process(self._voice_signal(44_100, 512))
        self.assertTrue(np.isfinite(out2).all())

        # Alternar para bypass (Voz Original) e voltar limpa caudas antigas de eco/reverb
        p_bypass = p.copy()
        p_bypass.bypass = True
        engine.update_params(p_bypass)
        out_bypass = engine.process(np.zeros(512, dtype=np.float32))
        self.assertLess(float(np.max(np.abs(out_bypass))), 1e-5)

        p_active = p.copy()
        p_active.bypass = False
        engine.update_params(p_active)
        out_after = engine.process(np.zeros(512, dtype=np.float32))
        self.assertLess(float(np.max(np.abs(out_after))), 1e-5)


class ComputeBackendTests(unittest.TestCase):
    def test_rfft_irfft_roundtrip_and_causal_partition_constraint(self):
        from internal.core.src.compute_backend import ComputeBackend

        backend = ComputeBackend.get_default()
        info_dict = backend.info.to_dict()
        self.assertIn("device", info_dict)
        self.assertIn("provider", info_dict)
        self.assertIsInstance(info_dict["gpuAvailable"], bool)

        rng = np.random.default_rng(321)
        x = rng.normal(0.0, 0.2, 512).astype(np.float32)
        spec = backend.rfft(x, n=512)
        recon = backend.irfft(spec, n=512)
        np.testing.assert_allclose(recon, x, atol=1e-4)

        # Restrição causal em lote deve zerar a segunda metade de cada partição no domínio do tempo
        fft_size = 256
        hop = 128
        raw_time = rng.normal(0.0, 0.5, (4, fft_size)).astype(np.float32)
        weights = backend.rfft(raw_time, n=fft_size, axis=1).astype(np.complex64)
        constrained = backend.batched_partition_constrain(weights, hop=hop, fft_size=fft_size)
        constrained_time = backend.irfft(constrained, n=fft_size, axis=1)
        np.testing.assert_allclose(constrained_time[:, :hop], raw_time[:, :hop], atol=1e-4)
        np.testing.assert_allclose(constrained_time[:, hop:], 0.0, atol=1e-5)


