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

        params = dsp_engine.DSPParams(gate_threshold_db=-52.0)

        self.assertNotIn("gate_threshold_db", preset_effect_params(params))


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
