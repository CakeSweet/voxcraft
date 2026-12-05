import io
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from internal.core.src import backend, presets


class StdioServerTests(unittest.TestCase):
    def run_server(self, core, requests):
        output = io.StringIO()
        with (
            patch.object(backend, "VoxCraftCore", return_value=core),
            patch.object(backend.sys, "stdin", io.StringIO(requests)),
            patch.object(backend.sys, "stdout", output),
        ):
            backend.run_stdio_server()
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def test_accepts_another_request_after_invalid_json_shape(self):
        core = Mock()
        core.dispatch.return_value = {"connected": True}

        responses = self.run_server(core, '[]\n{"id":7,"method":"ping"}\n')

        self.assertEqual(responses, [
            {"id": None, "ok": False, "error": "Requisição inválida."},
            {"id": 7, "ok": True, "result": {"connected": True}},
        ])
        core.dispatch.assert_called_once_with("ping", {})
        core.close.assert_called_once_with()

    def test_non_finite_response_is_reported_without_closing_the_session(self):
        core = Mock()
        core.dispatch.side_effect = [{"value": float("nan")}, {"connected": True}]

        bad, good = self.run_server(
            core, '{"id":1,"method":"meters"}\n{"id":2,"method":"ping"}\n'
        )

        self.assertEqual(bad["id"], 1)
        self.assertFalse(bad["ok"])
        self.assertEqual(good, {"id": 2, "ok": True, "result": {"connected": True}})
        core.close.assert_called_once_with()

    def test_shutdown_acknowledges_and_does_not_close_twice(self):
        core = Mock(spec=backend.VoxCraftCore)
        real_dispatch = backend.VoxCraftCore.dispatch

        def dispatch(method, params):
            return real_dispatch(core, method, params)

        core.dispatch.side_effect = dispatch
        responses = self.run_server(
            core, '{"id":1,"method":"shutdown"}\n{"id":2,"method":"ping"}\n'
        )

        self.assertEqual(responses, [{"id": 1, "ok": True, "result": {"stopping": True}}])
        core.dispatch.assert_called_once_with("shutdown", {})
        core.close.assert_called_once_with()

    def test_broken_stdout_still_closes_core(self):
        core = Mock()
        core.dispatch.return_value = {"connected": True}
        output = Mock()
        output.flush.side_effect = BrokenPipeError
        with (
            patch.object(backend, "VoxCraftCore", return_value=core),
            patch.object(backend.sys, "stdin", io.StringIO('{"id":1,"method":"ping"}\n')),
            patch.object(backend.sys, "stdout", output),
            self.assertRaises(BrokenPipeError),
        ):
            backend.run_stdio_server()
        core.close.assert_called_once_with()


class ParameterValidationTests(unittest.TestCase):
    def test_set_params_rejects_non_finite_and_invalid_types(self):
        core = backend.VoxCraftCore()
        for bad_payload in (
            {"input_gain_db": float("nan")},
            {"output_gain_db": float("inf")},
            {"input_gain_db": True},
            {"noise_suppression_level": True},
            {"noise_suppression_level": 2.0},
            {"bypass": 1},
            {"vocoder_carrier": 123},
            {"echo_linger_ms": -50},
            {"echo_linger_ms": 5050},
            {"echo_linger_ms": float("nan")},
            {"echo_linger_ms": True},
        ):
            with self.assertRaises(ValueError):
                core._set_params(bad_payload)
        result = core._set_params({"input_gain_db": 3, "bypass": True, "echo_linger_ms": 1500})
        self.assertEqual(result["input_gain_db"], 3.0)
        self.assertIs(result["bypass"], True)
        self.assertEqual(result["echo_linger_ms"], 1500.0)


class PresetEchoLingerTests(unittest.TestCase):
    def test_echo_linger_ms_is_saved_and_restored_per_preset(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            presets_file = os.path.join(tmpdir, "user_presets.json")
            with patch.object(presets, "USER_PRESETS_FILE", presets_file):
                core = backend.VoxCraftCore()
                core._set_params({"echo_enabled": True, "echo_linger_ms": 1500})
                core._save_preset("Eco Longo")

                core._set_params({"echo_enabled": True, "echo_linger_ms": 250})
                core._save_preset("Eco Curto")

                reloaded = backend.VoxCraftCore()
                first = reloaded._apply_preset("Eco Longo", custom=True)
                self.assertEqual(first["echo_linger_ms"], 1500.0)

                second = reloaded._apply_preset("Eco Curto", custom=True)
                self.assertEqual(second["echo_linger_ms"], 250.0)

                normal = reloaded._apply_preset("Normal", custom=False)
                self.assertEqual(normal["echo_linger_ms"], 0.0)

    def test_corrupt_user_preset_does_not_discard_valid_presets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            presets_file = os.path.join(tmpdir, "user_presets.json")
            with open(presets_file, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "Valido": {"pitch_enabled": True, "pitch_semitones": -3.0},
                        "Corrompido": "nao-e-um-objeto",
                        "NivelInvalido": {"echo_linger_ms": "invalido"},
                    },
                    handle,
                )
            with patch.object(presets, "USER_PRESETS_FILE", presets_file):
                loaded = presets.load_user_presets()
                self.assertIn("Valido", loaded)
                self.assertEqual(loaded["Valido"].pitch_semitones, -3.0)
                self.assertNotIn("Corrompido", loaded)
                self.assertNotIn("NivelInvalido", loaded)

    def test_delete_preset_strips_name_and_start_audio_rejects_booleans(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            presets_file = os.path.join(tmpdir, "user_presets.json")
            with patch.object(presets, "USER_PRESETS_FILE", presets_file):
                core = backend.VoxCraftCore()
                core._save_preset("Meu Preset")
                deleted = core._delete_preset("  Meu Preset  ")
                self.assertEqual(deleted, {"deleted": "Meu Preset"})
                self.assertNotIn("Meu Preset", core.user_presets)

                for bad_audio_params in (
                    {"input_index": True, "output_index": 1},
                    {"input_index": 0, "output_index": False},
                    {"input_index": 0, "output_index": 1, "blocksize": True},
                    {"input_index": 0.5, "output_index": 1},
                ):
                    with self.assertRaises(ValueError):
                        core._start_audio(bad_audio_params)

    def test_stop_audio_clears_queued_soundpad_voices(self):
        import numpy as np

        core = backend.VoxCraftCore()
        core.engine.load_soundpad_clips({"clip1": np.ones(512, dtype=np.float32) * 0.2})
        self.assertTrue(core.engine.trigger_soundpad("clip1"))
        self.assertEqual(core.engine.active_soundpad_ids(), ["clip1"])
        core.dispatch("stop_audio", {})
        self.assertEqual(core.engine.active_soundpad_ids(), [])


class BackendRpcContractTests(unittest.TestCase):
    def test_rust_core_request_allowlist_matches_python_dispatch(self):
        import re

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        lib_rs_path = os.path.join(repo_root, "internal", "client", "src-back", "src", "lib.rs")
        backend_py_path = os.path.join(repo_root, "internal", "core", "src", "backend.py")

        with open(lib_rs_path, "r", encoding="utf-8") as handle:
            lib_rs = handle.read()
        match = re.search(r"const ALLOWED_METHODS[^=]*=\s*&\[(.*?)\];", lib_rs, re.S)
        self.assertIsNotNone(match, "ALLOWED_METHODS não encontrado em lib.rs")
        rust_methods = set(re.findall(r'"([^"]+)"', match.group(1)))

        with open(backend_py_path, "r", encoding="utf-8") as handle:
            backend_py = handle.read()
        python_methods = set(re.findall(r'if method == "([^"]+)":', backend_py))

        # Todos os métodos permitidos no Rust precisam existir no dispatch Python
        missing_in_python = rust_methods - python_methods
        self.assertEqual(missing_in_python, set(), f"Métodos no Rust sem handler Python: {missing_in_python}")

        # E todo método público do Python (exceto ping/shutdown internos do processo Rust) deve estar na allowlist
        internal_only = {"ping", "shutdown"}
        missing_in_rust = (python_methods - internal_only) - rust_methods
        self.assertEqual(missing_in_rust, set(), f"Métodos no Python fora da allowlist Rust: {missing_in_rust}")

    def test_apply_preset_preserves_global_dynamics_and_meters_are_strict_json(self):
        core = backend.VoxCraftCore()
        core.dispatch("set_params", {
            "params": {
                "input_gain_db": 6.5,
                "output_gain_db": -3.0,
                "gate_threshold_db": -52.0,
                "noise_suppression_enabled": False,
                "noise_suppression_level": 1,
                "echo_cancellation_enabled": False,
                "echo_cancellation_level": 0,
                "comp_enabled": False,
                "comp_threshold_db": -28.0,
                "comp_ratio": 5.5,
            }
        })

        effect_preset = next(name for name in core.builtin_presets if name != "Normal")
        applied = core.dispatch("apply_preset", {"name": effect_preset, "custom": False})
        self.assertEqual(applied["input_gain_db"], 6.5)
        self.assertEqual(applied["output_gain_db"], -3.0)
        self.assertEqual(applied["gate_threshold_db"], -52.0)
        self.assertIs(applied["noise_suppression_enabled"], False)
        self.assertEqual(applied["noise_suppression_level"], 1)
        self.assertIs(applied["echo_cancellation_enabled"], False)
        self.assertEqual(applied["echo_cancellation_level"], 0)
        # O compressor é mantido sempre ativo pelo backend, preservando threshold e ratio globais.
        self.assertIs(applied["comp_enabled"], True)
        self.assertEqual(applied["comp_threshold_db"], -28.0)
        self.assertEqual(applied["comp_ratio"], 5.5)

        # meters deve sempre serializar com allow_nan=False
        meters = core.dispatch("meters", {})
        serialized = json.dumps(meters, allow_nan=False)
        self.assertIn("inputPeakDb", serialized)

        # Método desconhecido deve falhar explicitamente
        with self.assertRaises(ValueError):
            core.dispatch("metodo_inexistente", {})



