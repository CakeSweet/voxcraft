from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import uuid
import wave
from typing import Any

import numpy as np

from .presets import get_user_data_dir

SOUNDPAD_DIR = os.path.join(get_user_data_dir(), "soundpad")
SOUNDPAD_INDEX_FILE = os.path.join(SOUNDPAD_DIR, "library.json")

TARGET_SAMPLE_RATE = 48000
MAX_SOUNDPAD_WAV_BYTES = 36 * 1024 * 1024
MAX_SOUNDPAD_DURATION_MS = 180_000
MIN_TRIM_DURATION_MS = 50
PEAK_COUNT = 96
MAX_NAME_LENGTH = 80

_VALID_ID_RE = re.compile(r"^[0-9a-f]{16,64}$")


def _resample_linear(data: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(data) == 0:
        return data.astype(np.float32, copy=False)
    n_out = max(1, int(round(len(data) * float(dst_sr) / float(src_sr))))
    if n_out == len(data):
        return data.astype(np.float32, copy=False)
    x_old = np.linspace(0.0, 1.0, len(data), endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(x_new, x_old, data).astype(np.float32)


def sanitize_sound_name(raw_name: Any) -> str:
    if not isinstance(raw_name, str):
        raise ValueError("O nome do efeito sonoro precisa ser texto.")
    cleaned = "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in raw_name).strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        raise ValueError("Informe um nome válido para o efeito sonoro.")
    return cleaned[:MAX_NAME_LENGTH]


def sanitize_shortcut(raw_shortcut: Any) -> str:
    if raw_shortcut is None:
        return ""
    if not isinstance(raw_shortcut, str):
        raise ValueError("O atalho precisa ser texto.")
    cleaned = raw_shortcut.strip()
    if len(cleaned) > 80:
        raise ValueError("Atalho inválido.")
    return cleaned


def compute_waveform_peaks(samples: np.ndarray, count: int = PEAK_COUNT) -> list[float]:
    if len(samples) == 0 or count <= 0:
        return [0.0] * max(0, count)
    edges = np.linspace(0, len(samples), count + 1, dtype=np.int64)
    peaks: list[float] = []
    for idx in range(count):
        start = int(edges[idx])
        end = int(edges[idx + 1])
        if end <= start:
            end = min(len(samples), start + 1)
        segment = samples[start:end]
        peak = float(np.max(np.abs(segment))) if len(segment) > 0 else 0.0
        peaks.append(round(min(1.0, max(0.0, peak)), 4))
    return peaks


def decode_wav_bytes(wav_bytes: bytes) -> np.ndarray:
    if not isinstance(wav_bytes, (bytes, bytearray)) or len(wav_bytes) == 0:
        raise ValueError("Arquivo de áudio vazio.")
    if len(wav_bytes) > MAX_SOUNDPAD_WAV_BYTES:
        raise ValueError("O efeito sonoro excede o tamanho máximo permitido (36 MB).")

    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sampwidth = wav_file.getsampwidth()
            framerate = wav_file.getframerate()
            n_frames = wav_file.getnframes()
            comptype = wav_file.getcomptype()
            if comptype != "NONE":
                raise ValueError("Formato WAV comprimido não suportado.")
            if channels not in (1, 2):
                raise ValueError("Somente áudio mono ou estéreo é suportado.")
            if sampwidth not in (1, 2, 3, 4):
                raise ValueError("Profundidade de bits WAV não suportada.")
            if framerate < 8000 or framerate > 192000:
                raise ValueError("Taxa de amostragem inválida.")
            if n_frames <= 0:
                raise ValueError("O arquivo de áudio não contém amostras.")
            duration_ms = (n_frames * 1000.0) / float(framerate)
            if duration_ms > MAX_SOUNDPAD_DURATION_MS:
                raise ValueError("O efeito sonoro deve ter no máximo 3 minutos.")
            raw_frames = wav_file.readframes(n_frames)
    except wave.Error as exc:
        raise ValueError(f"Arquivo WAV inválido: {exc}") from exc

    usable_bytes = (len(raw_frames) // sampwidth) * sampwidth
    if usable_bytes == 0:
        raise ValueError("O arquivo de áudio está vazio.")
    if usable_bytes != len(raw_frames):
        raw_frames = raw_frames[:usable_bytes]

    if sampwidth == 1:
        pcm = (np.frombuffer(raw_frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sampwidth == 2:
        pcm = np.frombuffer(raw_frames, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 3:
        raw_u8 = np.frombuffer(raw_frames, dtype=np.uint8)
        triplets = raw_u8.reshape(-1, 3).astype(np.int32)
        signed = triplets[:, 0] | (triplets[:, 1] << 8) | (triplets[:, 2] << 16)
        signed = np.where((signed & 0x800000) != 0, signed - 0x1000000, signed)
        pcm = signed.astype(np.float32) / 8388608.0
    else:
        pcm = np.frombuffer(raw_frames, dtype="<i4").astype(np.float32) / 2147483648.0

    if channels == 2:
        usable = (len(pcm) // 2) * 2
        pcm = pcm[:usable].reshape(-1, 2).mean(axis=1).astype(np.float32)

    if framerate != TARGET_SAMPLE_RATE:
        pcm = _resample_linear(pcm, framerate, TARGET_SAMPLE_RATE)

    if len(pcm) == 0:
        raise ValueError("O arquivo de áudio está vazio.")
    max_samples = int((MAX_SOUNDPAD_DURATION_MS / 1000.0) * TARGET_SAMPLE_RATE)
    if len(pcm) > max_samples:
        raise ValueError("O efeito sonoro deve ter no máximo 3 minutos.")

    return np.clip(pcm, -1.0, 1.0).astype(np.float32)


def encode_wav_bytes(samples: np.ndarray, sample_rate: int = TARGET_SAMPLE_RATE) -> bytes:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm16 = np.round(clipped * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm16.tobytes())
    return buffer.getvalue()


class SoundpadLibrary:
    def __init__(self, base_dir: str | None = None) -> None:
        self.base_dir = os.path.realpath(base_dir or SOUNDPAD_DIR)
        self.index_file = os.path.join(self.base_dir, "library.json")
        self.items: list[dict[str, Any]] = []
        self.clips: dict[str, np.ndarray] = {}
        self.volume: float = 1.0
        self.monitor_enabled: bool = True
        self._load()

    def _ensure_dir(self) -> None:
        os.makedirs(self.base_dir, exist_ok=True)

    def _resolve_clip_path(self, sound_id: str) -> str:
        if not isinstance(sound_id, str) or not _VALID_ID_RE.match(sound_id):
            raise ValueError("Identificador de efeito sonoro inválido.")
        candidate = os.path.realpath(os.path.join(self.base_dir, f"{sound_id}.wav"))
        base_prefix = self.base_dir + os.sep
        if not candidate.startswith(base_prefix):
            raise ValueError("Caminho de arquivo inválido.")
        return candidate

    def _find_item(self, sound_id: str) -> dict[str, Any]:
        if not isinstance(sound_id, str):
            raise ValueError("Efeito sonoro não encontrado.")
        for item in self.items:
            if item.get("id") == sound_id:
                return item
        raise ValueError("Efeito sonoro não encontrado.")

    def _load(self) -> None:
        self.items = []
        self.clips = {}
        self.volume = 1.0
        self.monitor_enabled = True

        if not os.path.exists(self.index_file):
            return
        try:
            with open(self.index_file, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception:
            return
        if not isinstance(raw, dict):
            return

        vol = raw.get("volume", 1.0)
        if isinstance(vol, (int, float)) and not isinstance(vol, bool) and math.isfinite(float(vol)):
            self.volume = max(0.0, min(1.5, float(vol)))
        if isinstance(raw.get("monitorEnabled"), bool):
            self.monitor_enabled = raw["monitorEnabled"]

        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            return

        seen_ids: set[str] = set()
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            sound_id = entry.get("id")
            if not isinstance(sound_id, str) or not _VALID_ID_RE.match(sound_id) or sound_id in seen_ids:
                continue
            try:
                clip_path = self._resolve_clip_path(sound_id)
                if not os.path.isfile(clip_path):
                    continue
                with open(clip_path, "rb") as audio_handle:
                    samples = decode_wav_bytes(audio_handle.read())
                name = sanitize_sound_name(entry.get("name", "Efeito"))
                shortcut = sanitize_shortcut(entry.get("shortcut", ""))
            except Exception:
                continue

            seen_ids.add(sound_id)
            duration_ms = int(round((len(samples) * 1000.0) / TARGET_SAMPLE_RATE))
            peaks = entry.get("peaks")
            if not isinstance(peaks, list) or len(peaks) != PEAK_COUNT:
                peaks = compute_waveform_peaks(samples, PEAK_COUNT)
            self.clips[sound_id] = samples
            self.items.append({
                "id": sound_id,
                "name": name,
                "shortcut": shortcut,
                "durationMs": duration_ms,
                "peaks": peaks,
            })

    def _save(self) -> None:
        self._ensure_dir()
        payload = {
            "volume": self.volume,
            "monitorEnabled": self.monitor_enabled,
            "items": self.items,
        }
        tmp_path = self.index_file + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self.index_file)

    @staticmethod
    def _public_item(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"],
            "name": item["name"],
            "shortcut": item["shortcut"],
            "durationMs": item["durationMs"],
            "peaks": list(item["peaks"]),
        }

    def list_state(self) -> dict[str, Any]:
        return {
            "items": [self._public_item(item) for item in self.items],
            "volume": self.volume,
            "monitorEnabled": self.monitor_enabled,
        }

    def add_clip(self, name: Any, wav_base64: Any, shortcut: Any = "") -> tuple[dict[str, Any], np.ndarray]:
        clean_name = sanitize_sound_name(name)
        clean_shortcut = sanitize_shortcut(shortcut)
        if not isinstance(wav_base64, str) or not wav_base64:
            raise ValueError("Dados de áudio ausentes.")
        max_b64_len = ((MAX_SOUNDPAD_WAV_BYTES + 2) // 3) * 4 + 64
        if len(wav_base64) > max_b64_len:
            raise ValueError("O efeito sonoro excede o tamanho máximo permitido (36 MB).")
        try:
            raw_bytes = base64.b64decode(wav_base64, validate=True)
        except Exception as exc:
            raise ValueError("Dados de áudio inválidos.") from exc

        samples = decode_wav_bytes(raw_bytes)
        canonical_wav = encode_wav_bytes(samples, TARGET_SAMPLE_RATE)

        sound_id = uuid.uuid4().hex
        self._ensure_dir()
        clip_path = self._resolve_clip_path(sound_id)
        tmp_clip_path = clip_path + ".tmp"
        with open(tmp_clip_path, "wb") as handle:
            handle.write(canonical_wav)
        os.replace(tmp_clip_path, clip_path)

        if clean_shortcut:
            for existing in self.items:
                if existing.get("shortcut") == clean_shortcut:
                    existing["shortcut"] = ""

        item = {
            "id": sound_id,
            "name": clean_name,
            "shortcut": clean_shortcut,
            "durationMs": int(round((len(samples) * 1000.0) / TARGET_SAMPLE_RATE)),
            "peaks": compute_waveform_peaks(samples, PEAK_COUNT),
        }
        self.items.append(item)
        self.clips[sound_id] = samples
        self._save()
        return self._public_item(item), samples

    def rename_clip(self, sound_id: Any, name: Any) -> dict[str, Any]:
        item = self._find_item(sound_id)
        item["name"] = sanitize_sound_name(name)
        self._save()
        return self._public_item(item)

    def set_shortcut(self, sound_id: Any, shortcut: Any) -> dict[str, Any]:
        item = self._find_item(sound_id)
        clean_shortcut = sanitize_shortcut(shortcut)
        if clean_shortcut:
            for existing in self.items:
                if existing["id"] != item["id"] and existing.get("shortcut") == clean_shortcut:
                    existing["shortcut"] = ""
        item["shortcut"] = clean_shortcut
        self._save()
        return self._public_item(item)

    def trim_clip(self, sound_id: Any, start_ms: Any, end_ms: Any) -> tuple[dict[str, Any], np.ndarray]:
        item = self._find_item(sound_id)
        samples = self.clips.get(item["id"])
        if samples is None:
            raise ValueError("Áudio do efeito não encontrado.")

        if isinstance(start_ms, bool) or not isinstance(start_ms, (int, float)) or not math.isfinite(float(start_ms)):
            raise ValueError("Tempo inicial inválido.")
        if isinstance(end_ms, bool) or not isinstance(end_ms, (int, float)) or not math.isfinite(float(end_ms)):
            raise ValueError("Tempo final inválido.")

        total_ms = (len(samples) * 1000.0) / TARGET_SAMPLE_RATE
        start = max(0.0, float(start_ms))
        end = min(total_ms, float(end_ms))
        if end - start < MIN_TRIM_DURATION_MS:
            raise ValueError("O corte precisa ter pelo menos 50 ms de duração.")

        start_idx = max(0, min(len(samples) - 1, int(round(start * TARGET_SAMPLE_RATE / 1000.0))))
        end_idx = max(start_idx + 1, min(len(samples), int(round(end * TARGET_SAMPLE_RATE / 1000.0))))
        trimmed = samples[start_idx:end_idx].copy()

        # Suavização curta nas pontas evita estalo ao cortar fora do cruzamento por zero.
        fade_samples = min(int(0.003 * TARGET_SAMPLE_RATE), len(trimmed) // 4)
        if fade_samples > 1:
            ramp = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
            trimmed[:fade_samples] *= ramp
            trimmed[-fade_samples:] *= ramp[::-1]

        canonical_wav = encode_wav_bytes(trimmed, TARGET_SAMPLE_RATE)
        clip_path = self._resolve_clip_path(item["id"])
        tmp_clip_path = clip_path + ".tmp"
        with open(tmp_clip_path, "wb") as handle:
            handle.write(canonical_wav)
        os.replace(tmp_clip_path, clip_path)

        self.clips[item["id"]] = trimmed
        item["durationMs"] = int(round((len(trimmed) * 1000.0) / TARGET_SAMPLE_RATE))
        item["peaks"] = compute_waveform_peaks(trimmed, PEAK_COUNT)
        self._save()
        return self._public_item(item), trimmed

    def delete_clip(self, sound_id: Any) -> str:
        item = self._find_item(sound_id)
        target_id = item["id"]
        clip_path = self._resolve_clip_path(target_id)
        self.items = [entry for entry in self.items if entry.get("id") != target_id]
        self.clips.pop(target_id, None)
        if os.path.exists(clip_path):
            os.remove(clip_path)
        self._save()
        return target_id

    def get_audio_payload(self, sound_id: Any) -> dict[str, Any]:
        item = self._find_item(sound_id)
        samples = self.clips.get(item["id"])
        if samples is None:
            raise ValueError("Áudio do efeito não encontrado.")
        wav_bytes = encode_wav_bytes(samples, TARGET_SAMPLE_RATE)
        return {
            "id": item["id"],
            "name": item["name"],
            "durationMs": item["durationMs"],
            "peaks": list(item["peaks"]),
            "wavBase64": base64.b64encode(wav_bytes).decode("ascii"),
        }

    def set_settings(self, volume: Any = None, monitor_enabled: Any = None) -> dict[str, Any]:
        if volume is not None:
            if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(float(volume)):
                raise ValueError("Volume do Soundpad inválido.")
            self.volume = max(0.0, min(1.5, float(volume)))
        if monitor_enabled is not None:
            if type(monitor_enabled) is not bool:
                raise ValueError("Configuração de monitor do Soundpad inválida.")
            self.monitor_enabled = monitor_enabled
        self._save()
        return {
            "volume": self.volume,
            "monitorEnabled": self.monitor_enabled,
        }
