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


if __name__ == "__main__":
    unittest.main()
