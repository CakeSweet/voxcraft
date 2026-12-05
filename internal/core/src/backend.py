from __future__ import annotations

from dataclasses import asdict
import json
import math
import sys
from typing import Any

from . import APP_VERSION
from .audio_router import AudioDeviceItem, AudioRouter
from .dsp_engine import DSPParams, RealTimeDSPEngine
from .presets import (
    get_builtin_presets,
    load_user_presets,
    preset_effect_params,
    save_user_presets,
)
from .soundpad import SoundpadLibrary


class VoxCraftCore:
    """Serviço headless de áudio controlado pela interface Tauri via JSON Lines."""

    def __init__(self) -> None:
        self.engine = RealTimeDSPEngine(48000.0)
        self.router = AudioRouter(self.engine)
        self.builtin_presets = get_builtin_presets()
        self.user_presets = load_user_presets()
        self.params = self.builtin_presets["Normal"].copy()
        self.engine.update_params(self.params)
        self.soundpad = SoundpadLibrary()
        self.engine.load_soundpad_clips(self.soundpad.clips)
        self.engine.set_soundpad_volume(self.soundpad.volume)
        self.router.soundpad_monitor_enabled = self.soundpad.monitor_enabled

    @staticmethod
    def _device_data(device: AudioDeviceItem) -> dict[str, Any]:
        return {
            **asdict(device),
            "label": device.label,
            "isVirtualOutput": device.is_virtual_output,
        }

    def _devices(self, refresh: bool = False) -> dict[str, list[dict[str, Any]]]:
        if refresh:
            if self.router.running:
                self.router.stop()
            inputs, outputs = AudioRouter.refresh_backend()
        else:
            inputs, outputs = AudioRouter.list_devices()
        return {
            "inputs": [self._device_data(device) for device in inputs],
            "outputs": [self._device_data(device) for device in outputs],
        }

    def _set_params(self, raw_params: Any) -> dict[str, Any]:
        if not isinstance(raw_params, dict):
            raise ValueError("'params' precisa ser um objeto.")

        current = asdict(self.params)
        unknown = set(raw_params) - set(current)
        if unknown:
            raise ValueError(f"Parâmetros desconhecidos: {', '.join(sorted(unknown))}")

        for key, value in raw_params.items():
            default_value = current[key]
            if type(default_value) is bool:
                if type(value) is not bool:
                    raise ValueError(f"Parâmetro '{key}' precisa ser booleano.")
            elif type(default_value) is int:
                if type(value) is not int:
                    raise ValueError(f"Parâmetro '{key}' precisa ser inteiro.")
            elif type(default_value) is float:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"Parâmetro '{key}' precisa ser numérico e finito.")
                value = float(value)
            elif isinstance(default_value, str):
                if not isinstance(value, str):
                    raise ValueError(f"Parâmetro '{key}' precisa ser texto.")
            current[key] = value

        # O compressor permanece parte da dinâmica global e não pode ser desligado.
        current["comp_enabled"] = True
        self.params = DSPParams(**current)
        self.engine.update_params(self.params)
        return asdict(self.params)

    def _apply_preset(self, name: Any, custom: bool | None = None) -> dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' precisa ser um nome de preset.")

        preset_name = name.strip()
        if preset_name.startswith("★ "):
            preset_name = preset_name[2:].strip()
            custom = True

        if custom is None:
            custom = preset_name in self.user_presets
        preset = (self.user_presets if custom else self.builtin_presets).get(preset_name)
        if preset is None:
            raise ValueError(f"Preset não encontrado: {preset_name}")

        return self._set_params(preset_effect_params(preset))

    def _save_preset(self, name: Any) -> dict[str, str]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' precisa ser um nome de preset.")
        name = name.strip()
        self.user_presets[name] = DSPParams(**preset_effect_params(self.params))
        save_user_presets(self.user_presets)
        return {"name": name}

    def _delete_preset(self, name: Any) -> dict[str, str]:
        if not isinstance(name, str):
            raise ValueError("Somente presets personalizados podem ser excluídos.")
        preset_name = name.strip()
        if preset_name not in self.user_presets:
            raise ValueError("Somente presets personalizados podem ser excluídos.")
        del self.user_presets[preset_name]
        save_user_presets(self.user_presets)
        return {"deleted": preset_name}

    @staticmethod
    def _require_int(value: Any, error_message: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(error_message)
        return value

    def _start_audio(self, params: dict[str, Any]) -> dict[str, Any]:
        input_index = self._require_int(
            params.get("input_index"),
            "'input_index' e 'output_index' são obrigatórios.",
        )
        output_index = self._require_int(
            params.get("output_index"),
            "'input_index' e 'output_index' são obrigatórios.",
        )

        blocksize = self._require_int(
            params.get("blocksize", 512),
            "'blocksize' precisa ser 256, 512 ou 1024.",
        )
        if blocksize not in (256, 512, 1024):
            raise ValueError("'blocksize' precisa ser 256, 512 ou 1024.")
        if not AudioRouter.is_virtual_output(output_index):
            raise ValueError(
                "Selecione uma saída virtual para enviar a voz processada "
                "sem reproduzi-la nos alto-falantes."
            )
        monitor_index = params.get("monitor_index")
        if monitor_index is not None:
            monitor_index = self._require_int(monitor_index, "'monitor_index' inválido.")
        monitor_enabled = bool(params.get("monitor_enabled", False))
        started, message = self.router.start(
            in_idx=input_index,
            out_idx=output_index,
            blocksize=blocksize,
            monitor_enabled=monitor_enabled and monitor_index is not None,
            monitor_idx=monitor_index,
        )
        monitor_error = None
        if started and monitor_enabled and monitor_index is None:
            try:
                self.router.set_default_monitor(True)
            except (ValueError, OSError) as exc:
                monitor_error = str(exc)
        return {
            "started": started,
            "message": message,
            "inputIndex": self.router.last_used_in_idx,
            "outputIndex": self.router.last_used_out_idx,
            "monitorError": monitor_error,
        }

    def dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "ping":
            return {
                "connected": True,
                "version": APP_VERSION,
                "message": "Core Python conectado; motor DSP pronto (áudio parado).",
                "accelerator": self.engine._compute_backend.info.to_dict(),
            }
        if method == "list_devices":
            return self._devices()
        if method == "refresh_devices":
            return self._devices(refresh=True)
        if method == "ensure_virtual_output":
            return self.router.ensure_linux_virtual_output()
        if method == "get_params":
            return asdict(self.params)
        if method == "set_params":
            return self._set_params(params.get("params"))
        if method == "list_presets":
            return {
                "builtIn": list(self.builtin_presets),
                "custom": list(self.user_presets),
            }
        if method == "apply_preset":
            return self._apply_preset(params.get("name"), params.get("custom"))
        if method == "save_preset":
            return self._save_preset(params.get("name"))
        if method == "delete_preset":
            return self._delete_preset(params.get("name"))
        if method == "start_audio":
            return self._start_audio(params)
        if method == "set_monitor":
            self.router.set_default_monitor(bool(params.get("enabled", False)))
            return {}
        if method == "stop_audio":
            self.router.stop()
            self.engine.stop_soundpad()
            return {"stopped": True}
        if method == "soundpad_list":
            return self.soundpad.list_state()
        if method == "soundpad_add":
            item, samples = self.soundpad.add_clip(
                params.get("name"),
                params.get("wavBase64"),
                params.get("shortcut", ""),
            )
            self.engine.set_soundpad_clip(item["id"], samples)
            return {"item": item, "state": self.soundpad.list_state()}
        if method == "soundpad_rename":
            item = self.soundpad.rename_clip(params.get("id"), params.get("name"))
            return {"item": item, "state": self.soundpad.list_state()}
        if method == "soundpad_set_shortcut":
            item = self.soundpad.set_shortcut(params.get("id"), params.get("shortcut", ""))
            return {"item": item, "state": self.soundpad.list_state()}
        if method == "soundpad_trim":
            item, samples = self.soundpad.trim_clip(
                params.get("id"),
                params.get("startMs"),
                params.get("endMs"),
            )
            self.engine.set_soundpad_clip(item["id"], samples)
            return {"item": item, "state": self.soundpad.list_state()}
        if method == "soundpad_delete":
            removed_id = self.soundpad.delete_clip(params.get("id"))
            self.engine.remove_soundpad_clip(removed_id)
            return {"deleted": removed_id, "state": self.soundpad.list_state()}
        if method == "soundpad_play":
            sound_id = params.get("id")
            if not isinstance(sound_id, str) or not self.engine.trigger_soundpad(sound_id):
                raise ValueError("Efeito sonoro não encontrado.")
            return {"playing": self.engine.active_soundpad_ids()}
        if method == "soundpad_stop":
            sound_id = params.get("id")
            self.engine.stop_soundpad(sound_id if isinstance(sound_id, str) else None)
            return {"playing": self.engine.active_soundpad_ids()}
        if method == "soundpad_get_audio":
            return self.soundpad.get_audio_payload(params.get("id"))
        if method == "soundpad_set_settings":
            updated = self.soundpad.set_settings(
                volume=params.get("volume"),
                monitor_enabled=params.get("monitorEnabled"),
            )
            self.engine.set_soundpad_volume(updated["volume"])
            self.router.set_soundpad_monitor(updated["monitorEnabled"])
            return updated
        if method == "meters":
            return {
                "running": self.router.running,
                "inputPeakDb": self.engine.input_peak_db,
                "outputPeakDb": self.engine.output_peak_db,
                "waveform": self.engine.last_waveform.tolist(),
                "soundpadPlaying": self.engine.active_soundpad_ids(),
            }
        if method == "shutdown":
            self.close()
            return {"stopping": True}
        raise ValueError(f"Comando desconhecido: {method}")

    def close(self) -> None:
        self.router.stop()
        self.router.release_linux_virtual_output()


def _handle_request(core: VoxCraftCore, line: str) -> tuple[str, bool]:
    request_id = None
    try:
        request = json.loads(line)
        if not isinstance(request, dict):
            raise ValueError("Requisição inválida.")
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})
        if not isinstance(method, str) or not isinstance(params, dict):
            raise ValueError("Requisição inválida.")
        result = core.dispatch(method, params)
        response = json.dumps(
            {"id": request_id, "ok": True, "result": result},
            ensure_ascii=False,
            allow_nan=False,
        )
        return response, method == "shutdown"
    except Exception as exc:
        error = {"id": request_id, "ok": False, "error": str(exc)}
        try:
            return json.dumps(error, ensure_ascii=False, allow_nan=False), False
        except ValueError:
            # Python's decoder also accepts non-finite values, which JSON cannot echo.
            error["id"] = None
            return json.dumps(error, ensure_ascii=False, allow_nan=False), False


def run_stdio_server() -> None:
    core = VoxCraftCore()
    stopping = False
    try:
        for line in sys.stdin:
            response, stopping = _handle_request(core, line)
            sys.stdout.write(response + "\n")
            sys.stdout.flush()
            if stopping:
                return  # The shutdown command already closed the core.
    finally:
        # Also release audio and virtual endpoints on EOF or a broken pipe.
        if not stopping:
            core.close()


def main() -> None:
    try:
        run_stdio_server()
    except Exception as exc:
        print(f"VoxCraft Python core failed to start: {exc}", file=sys.stderr, flush=True)
        raise


if __name__ == "__main__":
    main()
