from collections import deque
from dataclasses import dataclass
import json
import os
import subprocess
import sys
import threading
from typing import Any
import numpy as np
import sounddevice as sd
from .dsp_engine import RealTimeDSPEngine


@dataclass
class AudioDeviceItem:
    index: int
    name: str
    hostapi: str
    max_in: int
    max_out: int
    default_sr: float

    @property
    def is_virtual_output(self) -> bool:
        return self.max_out > 0 and _is_virtual_output_name(self.name)

    @property
    def label(self) -> str:
        return f"[{self.hostapi}] {self.name} (#{self.index})"


def _resample_linear(data: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(data) == 0:
        return data
    n_out = max(1, int(round(len(data) * float(dst_sr) / float(src_sr))))
    if n_out == len(data):
        return data
    x_old = np.linspace(0.0, 1.0, len(data), endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(x_new, x_old, data).astype(np.float32)


class _SampleFifo:
    """Buffer FIFO contínuo por amostras para suportar taxas/blocos diferentes sem cortes."""

    def __init__(self, max_samples: int = 16384):
        self._chunks: deque[np.ndarray] = deque()
        self._total = 0
        self._max_samples = max_samples
        self._lock = threading.Lock()

    def clear(self):
        with self._lock:
            self._chunks.clear()
            self._total = 0

    def push(self, data: np.ndarray):
        if len(data) == 0:
            return
        chunk = np.asarray(data, dtype=np.float32).reshape(-1).copy()
        with self._lock:
            self._chunks.append(chunk)
            self._total += len(chunk)
            # Evita acúmulo de latência se o relógio de entrada/saída divergir
            while self._total > self._max_samples and len(self._chunks) > 1:
                dropped = self._chunks.popleft()
                self._total -= len(dropped)

    def pop(self, n_frames: int) -> np.ndarray:
        out = np.zeros(n_frames, dtype=np.float32)
        with self._lock:
            if self._total == 0:
                return out
            pos = 0
            while pos < n_frames and self._chunks:
                head = self._chunks[0]
                need = n_frames - pos
                if len(head) <= need:
                    out[pos:pos + len(head)] = head
                    pos += len(head)
                    self._total -= len(head)
                    self._chunks.popleft()
                else:
                    out[pos:] = head[:need]
                    self._chunks[0] = head[need:]
                    self._total -= need
                    pos = n_frames
            return out


_HOSTAPI_PRIORITY = {
    "WASAPI": 0,
    "ASIO": 1,
    "Core Audio": 1,
    "PipeWire": 1,
    "PulseAudio": 1,
    "JACK": 1,
    "ALSA": 2,
    "DirectSound": 2,
    "MME": 3,
    "WDM-KS": 9,
}

_VIRTUAL_OUTPUT_MARKERS = (
    "vb audio",
    "cable input",
    "voicemeeter",
    "virtual audio",
    "virtual output",
    "virtual sink",
    "null sink",
    "null output",
    "dummy output",
    "blackhole",
    "soundflower",
)
_CABLE_INPUT_SINK_NAME = "cable_input"
_CABLE_INPUT_SINK_DESCRIPTION = "CABLE Input"
_CABLE_OUTPUT_SOURCE_NAME = "cable_output"
_CABLE_OUTPUT_SOURCE_DESCRIPTION = "CABLE Output"

_GENERIC_DEV_WORDS = {
    "microfone",
    "microphone",
    "mic",
    "speakers",
    "alto",
    "falantes",
    "line",
    "input",
    "output",
    "audio",
    "device",
    "dispositivo",
    "realtek",
    "high",
    "definition",
    "usb",
    "headset",
    "earphone",
    "headphones",
    "fones",
    "ouvido",
}


def _is_virtual_output_name(name: str) -> bool:
    normalized = " ".join(
        "".join(ch if ch.isalnum() else " " for ch in name.casefold()).split()
    )
    return any(marker in normalized for marker in _VIRTUAL_OUTPUT_MARKERS)


def _is_cable_input_name(name: str) -> bool:
    normalized = "".join(ch for ch in name.casefold() if ch.isalnum())
    return normalized == "cableinput"


def _is_cable_output_name(name: str) -> bool:
    normalized = "".join(ch for ch in name.casefold() if ch.isalnum())
    return normalized == "cableoutput"


def _short_hostapi(api_name: str) -> str:
    if "WASAPI" in api_name:
        return "WASAPI"
    if "DirectSound" in api_name:
        return "DirectSound"
    if "MME" in api_name:
        return "MME"
    if "WDM-KS" in api_name:
        return "WDM-KS"
    if "ASIO" in api_name:
        return "ASIO"
    return api_name


def _hostapi_rank(api_short: str) -> int:
    return _HOSTAPI_PRIORITY.get(api_short, 4)


def _extract_paren_part(name: str) -> str:
    start = name.find("(")
    end = name.rfind(")")
    if start != -1 and end > start + 1:
        part = name[start + 1:end].strip().lower()
    elif start != -1:
        # MME costuma truncar em 31 chars sem fechar o parêntese
        part = name[start + 1:].strip().lower()
    else:
        return ""
    # Windows adiciona prefixos como "2- " ao trocar de porta USB
    i = 0
    while i < len(part) and part[i].isdigit():
        i += 1
    if i > 0 and i < len(part):
        rest = part[i:].lstrip()
        if rest.startswith("-"):
            part = rest[1:].strip()
    return part


def _dev_name_tokens(name: str) -> set[str]:
    clean = []
    for ch in name.lower():
        clean.append(ch if ch.isalnum() else " ")
    return {
        w for w in "".join(clean).split()
        if len(w) >= 3 and w not in _GENERIC_DEV_WORDS
    }


def _name_similarity(target_name: str, cand_name: str) -> int:
    a = " ".join(target_name.lower().split())
    b = " ".join(cand_name.lower().split())
    if not a or not b:
        return 0
    if a == b:
        return 100
    # MME trunca nomes em 31 caracteres no Windows
    min_pref = min(len(a), len(b), 24)
    if min_pref >= 12 and (a[:min_pref] == b[:min_pref]):
        return 90
    pa = _extract_paren_part(a)
    pb = _extract_paren_part(b)
    if pa and pb:
        if pa == pb:
            return 85
        p_pref = min(len(pa), len(pb), 16)
        if p_pref >= 8 and pa[:p_pref] == pb[:p_pref]:
            return 80
    ta = _dev_name_tokens(a)
    tb = _dev_name_tokens(b)
    overlap = len(ta & tb)
    if overlap >= 2:
        return 65 + min(overlap, 10)
    if overlap == 1 and (len(ta) == 1 or len(tb) == 1):
        return 55
    return 0


def _pactl_environment() -> dict[str, str] | None:
    env = None
    if getattr(sys, "frozen", False):
        # pactl is a system executable, not part of the PyInstaller bundle.
        env = os.environ.copy()
        original = env.get("LD_LIBRARY_PATH_ORIG")
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
    return env


def _run_pactl(args: list[str], timeout: float = 1) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["pactl", *args],
        capture_output=True,
        check=True,
        timeout=timeout,
        encoding="utf-8",
        env=_pactl_environment(),
    )


def _linux_sound_endpoints(kind: str) -> list[dict] | None:
    """Return desktop audio endpoints, or None if PulseAudio/PipeWire is unavailable."""
    try:
        result = _run_pactl(["--format=json", "list", kind])
        endpoints = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(endpoints, list) or any(
        not isinstance(endpoint, dict) or not isinstance(endpoint.get("name"), str)
        for endpoint in endpoints
    ):
        return None
    return endpoints


def _desktop_devices(
    devices: list[AudioDeviceItem], *, is_input: bool
) -> list[AudioDeviceItem]:
    if sys.platform == "win32":
        return [device for device in devices if device.hostapi == "WASAPI"] or devices
    if not sys.platform.startswith("linux"):
        return devices

    if is_input:
        devices = [
            device
            for device in devices
            if not _is_cable_output_name(device.name)
        ]
    endpoints = _linux_sound_endpoints("sources" if is_input else "sinks")
    if endpoints is None:
        return devices

    by_name: dict[str, AudioDeviceItem] = {}
    for device in devices:
        by_name.setdefault(device.name.strip().casefold(), device)

    visible: dict[int, AudioDeviceItem] = {}
    unmatched = False
    for endpoint in endpoints:
        name = endpoint["name"]
        if is_input and (
            name.endswith(".monitor")
            or _is_cable_output_name(name)
        ):
            continue
        description = endpoint.get("description") or name
        device = by_name.get(name.casefold()) or by_name.get(description.strip().casefold())
        if device is None:
            unmatched = True
            continue
        visible[device.index] = device

    # Some PortAudio builds expose only the sound server's default route,
    # not every endpoint independently. Never substitute an unrelated raw device.
    if unmatched:
        default = by_name.get("default") or by_name.get("pipewire") or by_name.get("pulse")
        if default is not None:
            visible.setdefault(default.index, default)
    return list(visible.values())


class AudioRouter:
    def __init__(self, dsp: RealTimeDSPEngine):
        self.dsp = dsp
        self.running = False
        self._op_lock = threading.Lock()
        self._abort_event = threading.Event()
        self._stream = None
        self._in_stream = None
        self._out_stream = None
        self._mon_stream = None
        self._ref_stream = None
        self._bridge_fifo = _SampleFifo(max_samples=16384)
        self._mon_fifo = _SampleFifo(max_samples=16384)
        self.monitor_enabled = False
        self.soundpad_monitor_enabled = True
        self.active_sr = 48000
        self.active_out_sr = 48000
        self.active_mon_sr = 48000
        self.active_block = 512
        self.last_used_in_idx: int | None = None
        self.last_used_out_idx: int | None = None
        self._virtual_output_module_id: str | None = None
        self._virtual_microphone_module_id: str | None = None

    def abort_start(self):
        self._abort_event.set()

    @staticmethod
    def list_devices() -> tuple[list[AudioDeviceItem], list[AudioDeviceItem]]:
        try:
            devs = sd.query_devices()
            hostapis = sd.query_hostapis()
        except Exception:
            return [], []
        inputs: list[AudioDeviceItem] = []
        outputs: list[AudioDeviceItem] = []

        for idx, d in enumerate(devs):
            api_name = hostapis[d["hostapi"]]["name"]
            api_short = _short_hostapi(api_name)

            item = AudioDeviceItem(
                index=idx,
                name=d["name"],
                hostapi=api_short,
                max_in=int(d["max_input_channels"]),
                max_out=int(d["max_output_channels"]),
                default_sr=float(d["default_samplerate"]),
            )
            if item.max_in > 0:
                inputs.append(item)
            if item.max_out > 0:
                outputs.append(item)

        # Prioriza WASAPI > DirectSound > MME > WDM-KS (evita erro -9999 do WDM-KS por padrão)
        inputs.sort(key=lambda it: (_hostapi_rank(it.hostapi), it.index))
        outputs.sort(key=lambda it: (_hostapi_rank(it.hostapi), it.index))
        return (
            _desktop_devices(inputs, is_input=True),
            _desktop_devices(outputs, is_input=False),
        )

    @staticmethod
    def is_virtual_output(index: int) -> bool:
        try:
            device = sd.query_devices(index)
            name = str(device.get("name", ""))
            if int(device.get("max_output_channels", 0)) <= 0:
                return False
            if sys.platform.startswith("linux"):
                return _is_cable_input_name(name)
            return _is_virtual_output_name(name)
        except (IndexError, TypeError, ValueError, sd.PortAudioError):
            return False

    @staticmethod
    def refresh_backend() -> tuple[list[AudioDeviceItem], list[AudioDeviceItem]]:
        """Reinicializa o PortAudio para detectar novos dispositivos USB/virtuais conectados."""
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
        return AudioRouter.list_devices()

    def ensure_linux_virtual_output(self) -> dict[str, Any]:
        """Ensure a virtual output and a named source for the processed microphone."""
        if not sys.platform.startswith("linux"):
            return {
                "supported": False,
                "available": False,
                "microphoneAvailable": None,
                "created": False,
                "canRetry": False,
                "message": None,
            }

        # Keep module IDs only for modules loaded by this router. Existing
        # VoxCraft endpoints may belong to another running app instance.
        _, outputs = self.refresh_backend()
        virtual_outputs = [
            device
            for device in outputs
            if device.is_virtual_output
            and _is_cable_input_name(device.name)
        ]
        created = False
        if not virtual_outputs:
            sink_endpoints = _linux_sound_endpoints("sinks")
            if sink_endpoints is None:
                return {
                    "supported": True,
                    "available": False,
                    "microphoneAvailable": False,
                    "created": False,
                    "canRetry": True,
                    "message": (
                        "Não foi possível acessar o PipeWire/PulseAudio pelo pactl. "
                        "Verifique se o servidor de áudio da sessão está ativo."
                    ),
                }

            server_has_voxcraft_sink = any(
                _is_cable_input_name(str(endpoint.get("name", "")))
                or _is_cable_input_name(
                    str(endpoint.get("description", ""))
                )
                for endpoint in sink_endpoints
            )
            if server_has_voxcraft_sink:
                return {
                    "supported": True,
                    "available": False,
                    "microphoneAvailable": False,
                    "created": False,
                    "canRetry": False,
                    "message": (
                        "O servidor de áudio tem a rota VoxCraft, mas o PortAudio "
                        "não a disponibilizou. Atualize os dispositivos ou confira "
                        "a integração PipeWire/PulseAudio."
                    ),
                }

            try:
                result = _run_pactl(
                    [
                        "load-module",
                        "module-null-sink",
                        f"sink_name={_CABLE_INPUT_SINK_NAME}",
                        # The module argument and the property value are parsed separately.
                        (
                            f'''sink_properties="device.description='{_CABLE_INPUT_SINK_DESCRIPTION}'"'''
                        ),
                    ],
                    timeout=5,
                )
                module_id = result.stdout.strip()
                if not module_id.isdigit():
                    raise RuntimeError("o pactl não retornou o identificador do módulo.")
                self._virtual_output_module_id = module_id
                created = True
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                detail = (
                    exc.stderr.strip()
                    if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
                    else str(exc).strip()
                )
                return {
                    "supported": True,
                    "available": False,
                    "microphoneAvailable": False,
                    "created": False,
                    "canRetry": True,
                    "message": (
                        "Não foi possível criar a rota de áudio virtual no "
                        "PipeWire/PulseAudio" + (f": {detail}" if detail else ".")
                    ),
                }

            _, outputs = self.refresh_backend()
            virtual_outputs = [
                device
                for device in outputs
                if device.is_virtual_output
                and _is_cable_input_name(device.name)
            ]

        if not virtual_outputs:
            return {
                "supported": True,
                "available": False,
                "microphoneAvailable": False,
                "created": created,
                "canRetry": False,
                "message": (
                    "A rota virtual foi criada, mas o PortAudio não a disponibilizou "
                    "ao VoxCraft. Confira a integração PipeWire/PulseAudio."
                ),
            }

        sink_endpoints = _linux_sound_endpoints("sinks")
        if sink_endpoints is None:
            return {
                "supported": True,
                "available": True,
                "microphoneAvailable": False,
                "created": created,
                "canRetry": True,
                "message": (
                    "Não foi possível localizar a saída virtual no PipeWire/PulseAudio "
                    "para criar o microfone CABLE Output."
                ),
            }

        selected_output = virtual_outputs[0]
        sink_name = self._linux_sink_name(selected_output, sink_endpoints)
        if sink_name is None:
            return {
                "supported": True,
                "available": True,
                "microphoneAvailable": False,
                "created": created,
                "canRetry": False,
                "message": (
                    "Não foi possível associar a saída virtual selecionada ao "
                    "PipeWire/PulseAudio."
                ),
            }

        monitor_source = f"{sink_name}.monitor"
        source_endpoints = _linux_sound_endpoints("sources")
        if source_endpoints is None or not any(
            endpoint["name"] == monitor_source for endpoint in source_endpoints
        ):
            return {
                "supported": True,
                "available": True,
                "microphoneAvailable": False,
                "created": created,
                "canRetry": True,
                "message": (
                    "A saída virtual não disponibilizou uma fonte de captura para "
                    "o microfone CABLE Output."
                ),
            }

        microphone_exists = any(
            endpoint["name"] == _CABLE_OUTPUT_SOURCE_NAME
            for endpoint in source_endpoints
        )
        microphone_created = False
        if not microphone_exists:
            try:
                result = _run_pactl(
                    [
                        "load-module",
                        "module-remap-source",
                        f"source_name={_CABLE_OUTPUT_SOURCE_NAME}",
                        f"master={monitor_source}",
                        (
                            f'''source_properties="device.description='{_CABLE_OUTPUT_SOURCE_DESCRIPTION}'"'''
                        ),
                    ],
                    timeout=5,
                )
                module_id = result.stdout.strip()
                if not module_id.isdigit():
                    raise RuntimeError("o pactl não retornou o identificador do módulo.")
                self._virtual_microphone_module_id = module_id
                microphone_created = True
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                detail = (
                    exc.stderr.strip()
                    if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
                    else str(exc).strip()
                )
                return {
                    "supported": True,
                    "available": True,
                    "microphoneAvailable": False,
                    "created": created,
                    "microphoneCreated": False,
                    "canRetry": True,
                    "message": (
                        "Não foi possível criar o microfone CABLE Output"
                        + (f": {detail}" if detail else ".")
                    ),
                }

            source_endpoints = _linux_sound_endpoints("sources") or []
            microphone_exists = any(
                endpoint["name"] == _CABLE_OUTPUT_SOURCE_NAME
                for endpoint in source_endpoints
            )
        microphone_available = microphone_exists
        return {
            "supported": True,
            "available": True,
            "microphoneAvailable": microphone_available,
            "created": created,
            "microphoneCreated": microphone_created,
            "canRetry": False,
            "message": None if microphone_available else (
                "O microfone CABLE Output não apareceu no PipeWire/PulseAudio."
            ),
        }

    @staticmethod
    def _linux_sink_name(
        device: AudioDeviceItem,
        endpoints: list[dict[str, Any]],
    ) -> str | None:
        device_name = device.name.strip().casefold()
        for endpoint in endpoints:
            name = endpoint.get("name")
            description = endpoint.get("description")
            if not isinstance(name, str):
                continue
            candidates = {name.strip().casefold()}
            if isinstance(description, str):
                candidates.add(description.strip().casefold())
            if device_name in candidates:
                return name
        return None

    def release_linux_virtual_output(self) -> None:
        module_ids = (
            self._virtual_microphone_module_id,
            self._virtual_output_module_id,
        )
        self._virtual_microphone_module_id = None
        self._virtual_output_module_id = None
        for module_id in module_ids:
            if module_id is None:
                continue
            try:
                _run_pactl(["unload-module", module_id])
            except (OSError, subprocess.SubprocessError):
                pass

    @staticmethod
    def _candidate_rates(dev_info: dict, preferred: list[int] | None = None) -> list[int]:
        raw = []
        if preferred:
            raw.extend(preferred)
        default_sr = int(round(float(dev_info.get("default_samplerate", 48000) or 48000)))
        raw.extend([default_sr, 48000, 44100, 96000, 32000, 16000])
        out: list[int] = []
        for sr in raw:
            if sr > 0 and sr not in out:
                out.append(sr)
        return out

    @staticmethod
    def _equivalent_device_indices(target_idx: int, is_input: bool) -> list[int]:
        """Retorna índices equivalentes (WASAPI, DirectSound, MME) para o mesmo hardware caso a API selecionada falhe."""
        result = [target_idx]
        try:
            devs = sd.query_devices()
            hostapis = sd.query_hostapis()
            target_info = devs[target_idx]
        except Exception:
            return result

        target_name = str(target_info.get("name", ""))
        scored: list[tuple[int, int, int]] = []
        for idx, d in enumerate(devs):
            if idx == target_idx:
                continue
            ch_count = int(d["max_input_channels"] if is_input else d["max_output_channels"])
            if ch_count <= 0:
                continue
            api_short = _short_hostapi(str(hostapis[d["hostapi"]]["name"]))
            if api_short == "WDM-KS":
                continue
            sim = _name_similarity(target_name, str(d.get("name", "")))
            if sim >= 55:
                # Maior similaridade primeiro, depois melhor Host API (WASAPI -> DirectSound -> MME)
                scored.append((-sim, _hostapi_rank(api_short), idx))

        scored.sort()
        for _, _, idx in scored:
            if idx not in result:
                result.append(idx)
        return result

    @staticmethod
    def _find_supported_configs(
        dev_idx: int,
        is_input: bool,
        preferred_srs: list[int] | None = None,
        abort_event: threading.Event | None = None,
    ) -> list[tuple[int, int]]:
        info = sd.query_devices(dev_idx)
        max_ch = int(info["max_input_channels"] if is_input else info["max_output_channels"])
        ch_opts = [1, 2] if is_input else ([2, 1] if max_ch >= 2 else [1])
        if max_ch < 2:
            ch_opts = [1]

        rates = AudioRouter._candidate_rates(info, preferred_srs)
        valid: list[tuple[int, int]] = []
        for sr in rates:
            if abort_event is not None and abort_event.is_set():
                break
            for ch in ch_opts:
                try:
                    if is_input:
                        sd.check_input_settings(device=dev_idx, channels=ch, samplerate=sr, dtype="float32")
                    else:
                        sd.check_output_settings(device=dev_idx, channels=ch, samplerate=sr, dtype="float32")
                    valid.append((sr, ch))
                    break
                except Exception:
                    continue
        if not valid:
            def_sr = int(round(float(info.get("default_samplerate", 48000) or 48000)))
            valid.append((def_sr, ch_opts[0]))
        return valid

    @staticmethod
    def _stream_attempt_modes(blocksize: int) -> list[tuple[int, str]]:
        modes = [(0, "low"), (0, "high")]
        if blocksize > 0:
            modes.insert(0, (blocksize, "low"))
        return modes

    def _reset_echo_reference(self) -> None:
        reset_fn = getattr(self.dsp, "reset_echo_reference", None)
        if callable(reset_fn):
            reset_fn()

    def _push_monitor_audio(self, processed: np.ndarray, src_sr: int) -> None:
        sp_chunk = getattr(self.dsp, "last_soundpad_chunk", None)
        if self.monitor_enabled:
            mon_chunk = _resample_linear(processed, src_sr, self.active_mon_sr)
            self._mon_fifo.push(mon_chunk)
            # Nunca realimentar a própria voz processada como referência far-end do AEC
            # (o loopback do sistema fica pausado durante a escuta para impedir loop fechado).
            if (
                self._mon_stream is not None
                and sp_chunk is not None
                and len(sp_chunk) == len(processed)
                and hasattr(self.dsp, "push_echo_reference")
            ):
                self.dsp.push_echo_reference(sp_chunk, sample_rate=src_sr)
        elif self.soundpad_monitor_enabled and self._mon_stream is not None:
            if sp_chunk is not None and len(sp_chunk) == len(processed):
                mon_chunk = _resample_linear(sp_chunk, src_sr, self.active_mon_sr)
                self._mon_fifo.push(mon_chunk)
                if self._ref_stream is None and hasattr(self.dsp, "push_echo_reference"):
                    self.dsp.push_echo_reference(sp_chunk, sample_rate=src_sr)

    def _start_echo_reference_unlocked(self, in_idx: int, out_idx: int, target_sr: int, blocksize: int) -> None:
        """Captura opcionalmente o loopback da saída padrão do sistema como referência far-end para o AEC."""
        if self._ref_stream is not None or not hasattr(self.dsp, "push_echo_reference"):
            return
        try:
            ref_idx: int | None = None
            extra_settings = None
            if sys.platform.startswith("linux"):
                default_sink = _run_pactl(["get-default-sink"]).stdout.strip()
                if not default_sink or _is_cable_input_name(default_sink):
                    return
                monitor_name = f"{default_sink}.monitor"
                endpoints = _linux_sound_endpoints("sources") or []
                desc_names = {monitor_name.casefold()}
                for ep in endpoints:
                    if ep.get("name") == monitor_name:
                        desc = ep.get("description")
                        if isinstance(desc, str) and desc.strip():
                            desc_names.add(desc.strip().casefold())
                        break
                for idx, dev in enumerate(sd.query_devices()):
                    if idx in (in_idx, out_idx) or int(dev.get("max_input_channels", 0)) <= 0:
                        continue
                    raw_name = str(dev.get("name", "")).strip()
                    if _is_cable_input_name(raw_name):
                        continue
                    if raw_name.casefold() in desc_names:
                        ref_idx = idx
                        break
            elif sys.platform == "win32":
                wasapi_cls = getattr(sd, "WasapiSettings", None)
                if wasapi_cls is None:
                    return
                try:
                    extra_settings = wasapi_cls(loopback=True)
                except TypeError:
                    return
                default_out = self._default_monitor_index()
                if default_out is not None and default_out not in (in_idx, out_idx):
                    if not self.is_virtual_output(default_out):
                        ref_idx = default_out

            if ref_idx is None:
                return

            ref_info = sd.query_devices(ref_idx)
            ref_sr = int(round(float(ref_info.get("default_samplerate", target_sr) or target_sr)))
            max_ch = int(ref_info.get("max_input_channels", 0))
            if max_ch <= 0 and extra_settings is not None:
                max_ch = int(ref_info.get("max_output_channels", 1))
            ref_ch = 2 if max_ch >= 2 else 1

            def ref_cb(indata, frames, time_info, status, _ref_sr=ref_sr):
                # Pausa captura de loopback enquanto "Escutar minha voz" está ativo:
                # evita realimentar a própria voz processada (loop fechado / estouros).
                if not self.running or self.monitor_enabled:
                    return
                if indata.ndim > 1 and indata.shape[1] > 1:
                    mono = np.mean(indata, axis=1, dtype=np.float32)
                else:
                    mono = indata[:, 0] if indata.ndim > 1 else indata
                self.dsp.push_echo_reference(mono, sample_rate=_ref_sr)

            kwargs: dict[str, Any] = {
                "device": ref_idx,
                "samplerate": ref_sr,
                "blocksize": blocksize if blocksize > 0 else 0,
                "channels": ref_ch,
                "dtype": "float32",
                "latency": "low",
                "callback": ref_cb,
            }
            if extra_settings is not None:
                kwargs["extra_settings"] = extra_settings

            stream = sd.InputStream(**kwargs)
            stream.start()
            self._ref_stream = stream
        except Exception:
            if self._ref_stream is not None:
                try:
                    self._ref_stream.close()
                except Exception:
                    pass
                self._ref_stream = None

    def _ensure_soundpad_monitor_unlocked(self, sr: int, blocksize: int, out_idx: int | None) -> None:
        if not self.soundpad_monitor_enabled or self._mon_stream is not None:
            return
        index = self._default_monitor_index()
        if index is None or index == out_idx:
            return
        if self._start_monitor(index, sr, blocksize) is not None and self._mon_stream is not None:
            try:
                self._mon_stream.close()
            except Exception:
                pass
            self._mon_stream = None

    def _finish_stream_start(
        self,
        in_idx: int,
        out_idx: int,
        monitor_idx: int | None,
        monitor_sr: int,
        blocksize: int,
        message: str,
    ) -> tuple[bool, str]:
        self.running = True
        self.last_used_in_idx = in_idx
        self.last_used_out_idx = out_idx
        if self.monitor_enabled and monitor_idx == out_idx:
            self.monitor_enabled = False
            self._mon_fifo.clear()
        elif self.monitor_enabled and monitor_idx is not None:
            error = self._start_monitor(monitor_idx, monitor_sr, blocksize)
            if error:
                self.monitor_enabled = False
                self._mon_fifo.clear()
                message += f" | Monitor off: {error}"
        elif self.soundpad_monitor_enabled:
            self._ensure_soundpad_monitor_unlocked(monitor_sr, blocksize, out_idx)
        self._start_echo_reference_unlocked(in_idx, out_idx, monitor_sr, blocksize)
        return True, message

    @staticmethod
    def _write_output(outdata: np.ndarray, mono: np.ndarray) -> None:
        outdata[:] = mono[:, None]

    def _start_pair(
        self,
        in_idx: int,
        out_idx: int,
        blocksize: int,
        monitor_idx: int | None,
        api_note: str = "",
    ) -> tuple[bool, str]:
        try:
            in_info = sd.query_devices(in_idx)
            out_info = sd.query_devices(out_idx)
        except Exception as exc:
            return False, f"Dispositivo inválido: {exc}"

        in_def = int(round(float(in_info.get("default_samplerate", 48000) or 48000)))
        out_def = int(round(float(out_info.get("default_samplerate", 48000) or 48000)))

        shared_srs = []
        for sr in [48000, in_def, out_def, 44100, 96000]:
            if sr > 0 and sr not in shared_srs:
                shared_srs.append(sr)

        in_ch_opts = [1, 2] if int(in_info["max_input_channels"]) >= 2 else [1]
        out_ch_opts = [2, 1] if int(out_info["max_output_channels"]) >= 2 else [1]

        # Tenta latência baixa com bloco pedido, depois bloco automático, depois latência alta (evita -9999 em USB/MME/WDM-KS)
        attempt_modes = self._stream_attempt_modes(blocksize)

        in_ok_cache: dict[tuple[int, int], bool] = {}
        out_ok_cache: dict[tuple[int, int], bool] = {}

        def _check_in(sr_val: int, ch_val: int) -> bool:
            key = (sr_val, ch_val)
            if key not in in_ok_cache:
                try:
                    sd.check_input_settings(device=in_idx, channels=ch_val, samplerate=sr_val, dtype="float32")
                    in_ok_cache[key] = True
                except Exception:
                    in_ok_cache[key] = False
            return in_ok_cache[key]

        def _check_out(sr_val: int, ch_val: int) -> bool:
            key = (sr_val, ch_val)
            if key not in out_ok_cache:
                try:
                    sd.check_output_settings(device=out_idx, channels=ch_val, samplerate=sr_val, dtype="float32")
                    out_ok_cache[key] = True
                except Exception:
                    out_ok_cache[key] = False
            return out_ok_cache[key]

        last_err = ""
        # 1. Tenta stream duplex (menor latência quando Entrada e Saída aceitam a mesma taxa)
        for blk, lat_mode in attempt_modes:
            for sr in shared_srs:
                for in_ch in in_ch_opts:
                    if self._abort_event.is_set():
                        return False, "Interrompido"
                    if not _check_in(sr, in_ch):
                        continue
                    for out_ch in out_ch_opts:
                        if self._abort_event.is_set():
                            return False, "Interrompido"
                        if not _check_out(sr, out_ch):
                            continue
                        try:
                            self.dsp.set_sample_rate(sr)
                            self.active_sr = sr
                            self.active_out_sr = sr
                            self.active_block = blk if blk > 0 else blocksize

                            def duplex_cb(indata, outdata, frames, time_info, status, _sr=sr):
                                mono = indata[:, 0] if indata.ndim > 1 else indata
                                processed = self.dsp.process(mono)
                                self._write_output(outdata, processed)
                                self._push_monitor_audio(processed, _sr)

                            self._stream = sd.Stream(
                                device=(in_idx, out_idx),
                                samplerate=sr,
                                blocksize=blk,
                                channels=(in_ch, out_ch),
                                dtype="float32",
                                latency=lat_mode,
                                callback=duplex_cb,
                            )
                            self._stream.start()
                            eff_blk = blk if blk > 0 else blocksize
                            prefix = f"Ativo ({api_note}):" if api_note else "Ativo:"
                            msg = f"{prefix} {sr} Hz | Bloco {eff_blk} (~{eff_blk * 1000 / sr:.1f} ms)"
                            return self._finish_stream_start(
                                in_idx, out_idx, monitor_idx, sr, blk, msg
                            )
                        except Exception as e:
                            last_err = str(e)
                            if self._stream is not None:
                                try:
                                    self._stream.close()
                                except Exception:
                                    pass
                                self._stream = None

        if self._abort_event.is_set():
            return False, "Interrompido"

        # 2. Fallback: dois streams separados com taxa independente + resampling automático
        in_configs = self._find_supported_configs(
            in_idx, is_input=True, preferred_srs=[in_def, 48000, 44100], abort_event=self._abort_event
        )
        out_configs = self._find_supported_configs(
            out_idx, is_input=False, preferred_srs=[out_def, 48000, 44100], abort_event=self._abort_event
        )

        paired_configs: list[tuple[tuple[int, int], tuple[int, int]]] = []
        for ic in in_configs:
            for oc in out_configs:
                if ic[0] == oc[0]:
                    paired_configs.append((ic, oc))
        for ic in in_configs:
            for oc in out_configs:
                if ic[0] != oc[0]:
                    paired_configs.append((ic, oc))

        for blk, lat_mode in attempt_modes:
            for (in_sr, in_ch), (out_sr, out_ch) in paired_configs:
                if self._abort_event.is_set():
                    return False, "Interrompido"
                try:
                    self.dsp.set_sample_rate(in_sr)
                    self.active_sr = in_sr
                    self.active_out_sr = out_sr
                    self.active_block = blk if blk > 0 else blocksize
                    self._bridge_fifo.clear()

                    def in_cb(indata, frames, time_info, status, _in_sr=in_sr, _out_sr=out_sr):
                        mono = indata[:, 0] if indata.ndim > 1 else indata
                        processed = self.dsp.process(mono)
                        out_chunk = _resample_linear(processed, _in_sr, _out_sr)
                        self._bridge_fifo.push(out_chunk)
                        self._push_monitor_audio(processed, _in_sr)

                    def out_cb(outdata, frames, time_info, status):
                        out_buf = self._bridge_fifo.pop(frames)
                        self._write_output(outdata, out_buf)

                    self._in_stream = sd.InputStream(
                        device=in_idx,
                        samplerate=in_sr,
                        blocksize=blk,
                        channels=in_ch,
                        dtype="float32",
                        latency=lat_mode,
                        callback=in_cb,
                    )
                    self._out_stream = sd.OutputStream(
                        device=out_idx,
                        samplerate=out_sr,
                        blocksize=blk,
                        channels=out_ch,
                        dtype="float32",
                        latency=lat_mode,
                        callback=out_cb,
                    )
                    self._in_stream.start()
                    self._out_stream.start()
                    sr_txt = f"{in_sr} Hz" if in_sr == out_sr else f"{in_sr}→{out_sr} Hz"
                    eff_blk = blk if blk > 0 else blocksize
                    prefix = f"Ativo (Ponte • {api_note}):" if api_note else "Ativo (Ponte):"
                    msg = f"{prefix} {sr_txt} | Bloco {eff_blk}"
                    return self._finish_stream_start(
                        in_idx, out_idx, monitor_idx, out_sr, blk, msg
                    )
                except Exception as e:
                    last_err = str(e)
                    self._stop_unlocked()

        return False, last_err

    def start(
        self,
        in_idx: int,
        out_idx: int,
        blocksize: int = 512,
        monitor_enabled: bool = False,
        monitor_idx: int | None = None,
    ) -> tuple[bool, str]:
        if not self.is_virtual_output(out_idx):
            return False, (
                "Selecione uma saída virtual para enviar a voz processada "
                "sem reproduzi-la nos alto-falantes."
            )
        with self._op_lock:
            self._abort_event.clear()
            self._stop_unlocked()
            self.last_used_in_idx = None
            self.last_used_out_idx = None
            self.monitor_enabled = monitor_enabled and (monitor_idx is not None) and (monitor_idx != out_idx)
            self._bridge_fifo.clear()
            self._mon_fifo.clear()

            # 1. Tenta o par exato selecionado pelo usuário
            ok, msg = self._start_pair(in_idx, out_idx, blocksize, monitor_idx)
            if ok or self._abort_event.is_set():
                return ok, msg

            first_err = msg
            # 2. Fallback automático para o mesmo dispositivo em APIs mais estáveis (WASAPI -> DirectSound -> MME)
            in_cands = self._equivalent_device_indices(in_idx, is_input=True)
            out_cands = [
                index for index in self._equivalent_device_indices(out_idx, is_input=False)
                if self.is_virtual_output(index)
            ]

            try:
                devs = sd.query_devices()
                hostapis = sd.query_hostapis()
            except Exception:
                devs, hostapis = [], []

            def _dev_api(d_idx: int) -> str:
                try:
                    return _short_hostapi(str(hostapis[devs[d_idx]["hostapi"]]["name"]))
                except Exception:
                    return ""

            # Ordena pares alternativos favorecendo mesma Host API (WASAPI+WASAPI etc.)
            alt_pairs: list[tuple[int, int, int, int, int, str]] = []
            for rank_i, ci in enumerate(in_cands):
                for rank_o, co in enumerate(out_cands):
                    if ci == in_idx and co == out_idx:
                        continue
                    api_i = _dev_api(ci)
                    api_o = _dev_api(co)
                    same_api_pen = 0 if (api_i and api_i == api_o) else 1
                    api_note = api_i if api_i == api_o else f"{api_i}/{api_o}".strip("/")
                    alt_pairs.append((same_api_pen, _hostapi_rank(api_i) + _hostapi_rank(api_o), rank_i + rank_o, ci, co, api_note))

            alt_pairs.sort()
            last_err = first_err
            for _, _, _, ci, co, api_note in alt_pairs[:8]:
                if self._abort_event.is_set():
                    return False, "Interrompido"
                self._stop_unlocked()
                ok, msg = self._start_pair(ci, co, blocksize, monitor_idx, api_note=api_note)
                if ok:
                    return True, msg
                if msg:
                    last_err = msg

            return False, f"Falha ao iniciar áudio: {first_err or last_err}"

    def _start_monitor(self, monitor_idx: int, preferred_sr: int, blocksize: int) -> str | None:
        cand_indices = self._equivalent_device_indices(monitor_idx, is_input=False)
        last_err = ""
        blk_opts = self._stream_attempt_modes(blocksize)

        for m_idx in cand_indices[:4]:
            try:
                configs = self._find_supported_configs(
                    m_idx, is_input=False, preferred_srs=[preferred_sr, 48000, 44100], abort_event=self._abort_event
                )
            except Exception as exc:
                last_err = str(exc)
                continue
            for blk, lat_mode in blk_opts:
                for mon_sr, ch in configs:
                    if self._abort_event.is_set():
                        return "Interrompido"
                    try:
                        self.active_mon_sr = mon_sr
                        self._mon_fifo.clear()

                        def mon_cb(outdata, frames, time_info, status):
                            chunk = self._mon_fifo.pop(frames)
                            self._write_output(outdata, chunk)

                        self._mon_stream = sd.OutputStream(
                            device=m_idx,
                            samplerate=mon_sr,
                            blocksize=blk,
                            channels=ch,
                            dtype="float32",
                            latency=lat_mode,
                            callback=mon_cb,
                        )
                        self._mon_stream.start()
                        return None
                    except Exception as e:
                        last_err = str(e)
                        if self._mon_stream is not None:
                            try:
                                self._mon_stream.close()
                            except Exception:
                                pass
                            self._mon_stream = None
        return last_err or "Erro no monitor"

    @staticmethod
    def _default_monitor_index() -> int | None:
        try:
            if sys.platform.startswith("linux"):
                default_sink = _run_pactl(["get-default-sink"]).stdout.strip()
                endpoints = _linux_sound_endpoints("sinks") or []
                for endpoint in endpoints:
                    if endpoint["name"] != default_sink:
                        continue
                    names = {str(endpoint.get("description") or default_sink).casefold(), default_sink.casefold()}
                    for index, device in enumerate(sd.query_devices()):
                        if device["max_output_channels"] > 0 and device["name"].strip().casefold() in names:
                            return index
                    break
            elif sys.platform == "win32":
                for api in sd.query_hostapis():
                    index = api["default_output_device"]
                    if _short_hostapi(api["name"]) == "WASAPI" and index >= 0:
                        return int(index)
        except (OSError, ValueError, subprocess.SubprocessError, sd.PortAudioError):
            pass

        try:
            index = sd.default.device[1]
            return int(index) if index is not None and index >= 0 else None
        except (IndexError, TypeError, ValueError, sd.PortAudioError):
            return None

    def set_default_monitor(self, enabled: bool) -> None:
        with self._op_lock:
            if not enabled:
                was_enabled = self.monitor_enabled
                self.monitor_enabled = False
                self._mon_fifo.clear()
                if not self.soundpad_monitor_enabled:
                    self._stop_monitor_unlocked()
                if was_enabled:
                    self._reset_echo_reference()
                return
            if not self.running:
                raise ValueError("Inicie o áudio antes de ativar a escuta.")

            if self._mon_stream is not None:
                self._mon_fifo.clear()
                self.monitor_enabled = True
                self._reset_echo_reference()
                return

            index = self._default_monitor_index()
            if index is None:
                raise ValueError("Nenhuma saída padrão disponível para escutar sua voz.")
            if index == self.last_used_out_idx:
                return  # O áudio principal já é reproduzido nessa saída.
            error = self._start_monitor(index, self.active_sr, self.active_block)
            if error is not None:
                raise ValueError(f"Não foi possível ativar a escuta: {error}")
            self.monitor_enabled = True
            self._reset_echo_reference()

    def set_soundpad_monitor(self, enabled: bool) -> None:
        with self._op_lock:
            self.soundpad_monitor_enabled = bool(enabled)
            if not self.running:
                return
            if self.soundpad_monitor_enabled:
                self._ensure_soundpad_monitor_unlocked(
                    self.active_sr, self.active_block, self.last_used_out_idx
                )
            elif not self.monitor_enabled:
                self._stop_monitor_unlocked()

    def _stop_monitor_unlocked(self) -> None:
        self.monitor_enabled = False
        stream, self._mon_stream = self._mon_stream, None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self._mon_fifo.clear()

    def _stop_unlocked(self):
        self.running = False
        streams = (self._stream, self._in_stream, self._out_stream, self._mon_stream, self._ref_stream)
        self._stream = None
        self._in_stream = None
        self._out_stream = None
        self._mon_stream = None
        self._ref_stream = None
        for s in streams:
            if s is not None:
                try:
                    s.stop()
                except Exception:
                    pass
                try:
                    s.close()
                except Exception:
                    pass
        self._bridge_fifo.clear()
        self._mon_fifo.clear()
        self._reset_echo_reference()

    def stop(self):
        self._abort_event.set()
        with self._op_lock:
            self._stop_unlocked()
