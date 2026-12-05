import base64
import io
import os
import tempfile
import unittest
import wave

import numpy as np

from internal.core.src import dsp_engine, soundpad


def _make_wav_b64(duration_s: float = 0.4, sample_rate: int = 48000, channels: int = 1, freq: float = 440.0) -> str:
    n_frames = int(round(duration_s * sample_rate))
    t = np.arange(n_frames, dtype=np.float32) / float(sample_rate)
    mono = 0.5 * np.sin(2.0 * np.pi * freq * t)
    if channels == 2:
        interleaved = np.column_stack([mono, mono * 0.5]).reshape(-1)
    else:
        interleaved = mono
    pcm16 = np.round(np.clip(interleaved, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm16.tobytes())
    return base64.b64encode(buf.getvalue()).decode("ascii")


class SoundpadLibraryTests(unittest.TestCase):
    def test_add_rename_shortcut_trim_delete_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lib = soundpad.SoundpadLibrary(base_dir=tmpdir)
            item_a, _ = lib.add_clip("  Efeito Legal \n", _make_wav_b64(0.5, 24000, 2), "ALT+Digit1")
            item_b, _ = lib.add_clip("Segundo", _make_wav_b64(0.3, 48000, 1), "CTRL+Digit2")

            self.assertEqual(item_a["name"], "Efeito Legal")
            self.assertEqual(item_a["shortcut"], "ALT+Digit1")
            self.assertAlmostEqual(item_a["durationMs"], 500, delta=25)
            self.assertEqual(len(item_a["peaks"]), soundpad.PEAK_COUNT)

            renamed = lib.rename_clip(item_a["id"], "Novo Nome")
            self.assertEqual(renamed["name"], "Novo Nome")

            # Atribuir o mesmo atalho ao item_b limpa do item_a
            lib.set_shortcut(item_b["id"], "ALT+Digit1")
            state = lib.list_state()
            by_id = {entry["id"]: entry for entry in state["items"]}
            self.assertEqual(by_id[item_a["id"]]["shortcut"], "")
            self.assertEqual(by_id[item_b["id"]]["shortcut"], "ALT+Digit1")

            # Corte válido
            trimmed, trimmed_samples = lib.trim_clip(item_a["id"], 100.0, 300.0)
            self.assertAlmostEqual(trimmed["durationMs"], 200, delta=10)
            self.assertGreater(len(trimmed_samples), 0)

            # Corte menor que o mínimo (50 ms) deve falhar
            with self.assertRaises(ValueError):
                lib.trim_clip(item_a["id"], 100.0, 120.0)

            # Recarga do disco preserva itens, volume e monitor
            lib.set_settings(volume=1.25, monitor_enabled=False)
            reloaded = soundpad.SoundpadLibrary(base_dir=tmpdir)
            reloaded_state = reloaded.list_state()
            self.assertEqual(len(reloaded_state["items"]), 2)
            self.assertAlmostEqual(reloaded_state["volume"], 1.25)
            self.assertFalse(reloaded_state["monitorEnabled"])

            # Exclusão remove item e arquivo WAV do disco
            wav_path = os.path.join(tmpdir, f"{item_a['id']}.wav")
            self.assertTrue(os.path.isfile(wav_path))
            reloaded.delete_clip(item_a["id"])
            self.assertFalse(os.path.isfile(wav_path))
            self.assertEqual(len(reloaded.list_state()["items"]), 1)

    def test_rejects_invalid_ids_and_names(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lib = soundpad.SoundpadLibrary(base_dir=tmpdir)
            with self.assertRaises(ValueError):
                lib.rename_clip("../escape", "teste")
            with self.assertRaises(ValueError):
                lib.add_clip("   ", _make_wav_b64(0.1))
            with self.assertRaises(ValueError):
                lib.get_audio_payload("not-a-valid-id")

    def test_rejects_non_finite_trim_and_volume_and_handles_truncated_wav(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lib = soundpad.SoundpadLibrary(base_dir=tmpdir)
            item, _ = lib.add_clip("Clipe", _make_wav_b64(0.4, 48000, 1))

            for bad_start, bad_end in (
                (float("nan"), 200.0),
                (0.0, float("nan")),
                (float("-inf"), 200.0),
                (0.0, float("inf")),
            ):
                with self.assertRaises(ValueError):
                    lib.trim_clip(item["id"], bad_start, bad_end)

            for bad_vol in (float("nan"), float("inf"), float("-inf"), True):
                with self.assertRaises(ValueError):
                    lib.set_settings(volume=bad_vol)

            # Base64 gigantesco deve falhar antes de alocar decode completo
            oversized = "A" * (((soundpad.MAX_SOUNDPAD_WAV_BYTES + 2) // 3) * 4 + 128)
            with self.assertRaises(ValueError):
                lib.add_clip("Enorme", oversized)

            # WAV truncado com byte ímpar em 16-bit PCM não deve estourar erro de buffer NumPy
            valid_wav = base64.b64decode(_make_wav_b64(0.1, 48000, 1))
            truncated_wav = valid_wav[:-1]
            decoded = soundpad.decode_wav_bytes(truncated_wav)
            self.assertGreater(len(decoded), 0)
            self.assertTrue(np.isfinite(decoded).all())


class SoundpadEngineMixingTests(unittest.TestCase):
    def test_soundpad_plays_post_dsp_and_during_bypass(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        clip = np.ones(1024, dtype=np.float32) * 0.4
        engine.load_soundpad_clips({"clip1": clip})
        engine.set_soundpad_volume(1.0)

        silence = np.zeros(512, dtype=np.float32)
        out_idle = engine.process(silence)
        self.assertTrue(np.allclose(out_idle, 0.0))

        self.assertTrue(engine.trigger_soundpad("clip1"))
        self.assertEqual(engine.active_soundpad_ids(), ["clip1"])

        # Mesmo com bypass (Voz Original) ativo, Soundpad continua sendo mixado na saída
        bypass_params = engine.params.copy()
        bypass_params.bypass = True
        engine.update_params(bypass_params)

        out_block_1 = engine.process(silence)
        self.assertGreater(float(np.max(np.abs(out_block_1))), 0.25)
        self.assertGreater(float(np.max(np.abs(engine.last_soundpad_chunk))), 0.25)

        out_block_2 = engine.process(silence)
        self.assertGreater(float(np.max(np.abs(out_block_2))), 0.25)
        self.assertEqual(engine.active_soundpad_ids(), [])

        engine.trigger_soundpad("clip1")
        self.assertEqual(engine.active_soundpad_ids(), ["clip1"])
        engine.stop_soundpad("clip1")
        self.assertEqual(engine.active_soundpad_ids(), [])

    def test_wav_bit_depths_and_validation_errors(self):
        n = 480
        mono = np.linspace(-0.5, 0.5, n, dtype=np.float32)

        # 8-bit unsigned PCM
        buf8 = io.BytesIO()
        with wave.open(buf8, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(1)
            wf.setframerate(48000)
            wf.writeframes(np.round((mono * 127.0) + 128.0).astype(np.uint8).tobytes())
        dec8 = soundpad.decode_wav_bytes(buf8.getvalue())
        self.assertEqual(len(dec8), n)
        self.assertTrue(np.isfinite(dec8).all())

        # 24-bit signed PCM
        scaled24 = np.round(mono * 8388607.0).astype(np.int32)
        b0 = (scaled24 & 0xFF).astype(np.uint8)
        b1 = ((scaled24 >> 8) & 0xFF).astype(np.uint8)
        b2 = ((scaled24 >> 16) & 0xFF).astype(np.uint8)
        raw24 = np.column_stack([b0, b1, b2]).tobytes()
        buf24 = io.BytesIO()
        with wave.open(buf24, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(3)
            wf.setframerate(48000)
            wf.writeframes(raw24)
        dec24 = soundpad.decode_wav_bytes(buf24.getvalue())
        self.assertEqual(len(dec24), n)
        np.testing.assert_allclose(dec24, mono, atol=1e-3)

        # 32-bit signed PCM
        buf32 = io.BytesIO()
        with wave.open(buf32, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(4)
            wf.setframerate(48000)
            wf.writeframes(np.round(mono * 2147483647.0).astype("<i4").tobytes())
        dec32 = soundpad.decode_wav_bytes(buf32.getvalue())
        self.assertEqual(len(dec32), n)
        np.testing.assert_allclose(dec32, mono, atol=1e-4)

        # Rejeita WAV vazio ou corrompido
        for bad in (b"", b"not-a-wav-file"):
            with self.assertRaises(ValueError):
                soundpad.decode_wav_bytes(bad)

    def test_corrupt_library_json_recovers_cleanly_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            index_file = os.path.join(tmpdir, "library.json")
            with open(index_file, "w", encoding="utf-8") as handle:
                handle.write("{corrupt json")
            lib = soundpad.SoundpadLibrary(base_dir=tmpdir)
            self.assertEqual(lib.list_state()["items"], [])
            self.assertEqual(lib.volume, 1.0)

            # Volume NaN e itens com arquivo ausente são ignorados com segurança
            with open(index_file, "w", encoding="utf-8") as handle:
                handle.write('{"volume": NaN, "items": [{"id": "0123456789abcdef", "name": "Ghost"}]}')
            lib2 = soundpad.SoundpadLibrary(base_dir=tmpdir)
            self.assertEqual(lib2.volume, 1.0)
            self.assertEqual(lib2.list_state()["items"], [])

    def test_polyphonic_soundpad_mix_and_selective_stop(self):
        engine = dsp_engine.RealTimeDSPEngine(48_000)
        engine.load_soundpad_clips({
            "a": np.full(1024, 0.25, dtype=np.float32),
            "b": np.full(1024, 0.15, dtype=np.float32),
        })
        engine.set_soundpad_volume(1.0)
        p = engine.params.copy()
        p.bypass = True
        p.noise_suppression_enabled = False
        p.echo_cancellation_enabled = False
        engine.update_params(p)

        self.assertTrue(engine.trigger_soundpad("a"))
        self.assertTrue(engine.trigger_soundpad("b"))
        self.assertEqual(set(engine.active_soundpad_ids()), {"a", "b"})

        out1 = engine.process(np.zeros(512, dtype=np.float32))
        np.testing.assert_allclose(out1, 0.40, atol=1e-4)

        # Parar apenas 'a' mantém 'b' tocando no bloco seguinte
        engine.stop_soundpad("a")
        self.assertEqual(engine.active_soundpad_ids(), ["b"])
        out2 = engine.process(np.zeros(512, dtype=np.float32))
        np.testing.assert_allclose(out2, 0.15, atol=1e-4)
        self.assertEqual(engine.active_soundpad_ids(), [])


if __name__ == "__main__":
    unittest.main()

