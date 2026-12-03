"""Camada de aceleração CPU/GPU para processamento DSP e modelos neurais opcionais.

Mantém latência ultra-baixa em tempo real no callback de áudio:
- Usa GPU (CUDA / DirectML / ROCm / MPS) automaticamente quando `onnxruntime`
  (com modelo neural local) ou `torch`/`cupy` estão disponíveis no ambiente.
- Caso contrário, utiliza FFTs float32 vetorizadas (`scipy.fft` PocketFFT / NumPy)
  com buffers pré-alocados em CPU, garantindo execução determinística sem bloqueios.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import sys
import threading
from typing import Any

import numpy as np

try:
    from scipy import fft as _scipy_fft
except Exception:  # pragma: no cover - fallback defensivo
    _scipy_fft = None


@dataclass(frozen=True)
class AcceleratorInfo:
    device: str          # "cuda", "dml", "rocm", "mps", "cpu"
    provider: str        # "onnxruntime", "torch", "cupy", "scipy-pocketfft", "numpy"
    gpu_available: bool
    neural_model_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "device": self.device,
            "provider": self.provider,
            "gpuAvailable": self.gpu_available,
            "neuralModelLoaded": bool(self.neural_model_path),
        }


class ComputeBackend:
    """Abstração leve de FFT, convolução particionada e inferência neural opcional."""

    _instance: "ComputeBackend | None" = None
    _init_lock = threading.Lock()

    def __init__(self) -> None:
        self._ort = None
        self._torch = None
        self._cupy = None
        self._gpu_device = None
        self._ort_providers: list[str] = []
        self._use_gpu_fft = False

        self.info = self._probe_environment()

    @classmethod
    def get_default(cls) -> "ComputeBackend":
        if cls._instance is None:
            with cls._init_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _probe_environment(self) -> AcceleratorInfo:
        # 1. Verifica ONNX Runtime (preferido para modelos neurais CPU/GPU de baixa latência)
        try:
            import onnxruntime as ort  # type: ignore

            providers = list(ort.get_available_providers())
            self._ort = ort
            self._ort_providers = providers
            gpu_map = (
                ("CUDAExecutionProvider", "cuda"),
                ("DmlExecutionProvider", "dml"),
                ("ROCMExecutionProvider", "rocm"),
                ("CoreMLExecutionProvider", "mps"),
            )
            for prov, dev in gpu_map:
                if prov in providers:
                    return AcceleratorInfo(
                        device=dev,
                        provider="onnxruntime",
                        gpu_available=True,
                    )
        except Exception:
            pass

        # 2. Verifica PyTorch com GPU (CUDA / ROCm / MPS)
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                self._torch = torch
                self._gpu_device = torch.device("cuda")
                self._use_gpu_fft = os.environ.get("VOXCRAFT_GPU_DSP", "0") == "1"
                return AcceleratorInfo(
                    device="cuda",
                    provider="torch",
                    gpu_available=True,
                )
            mps = getattr(getattr(torch, "backends", None), "mps", None)
            if mps is not None and mps.is_available():
                self._torch = torch
                self._gpu_device = torch.device("mps")
                self._use_gpu_fft = os.environ.get("VOXCRAFT_GPU_DSP", "0") == "1"
                return AcceleratorInfo(
                    device="mps",
                    provider="torch",
                    gpu_available=True,
                )
        except Exception:
            pass

        # 3. Verifica CuPy (CUDA nativo compatível com NumPy)
        try:
            import cupy as cp  # type: ignore

            if cp.cuda.runtime.getDeviceCount() > 0:
                self._cupy = cp
                self._use_gpu_fft = os.environ.get("VOXCRAFT_GPU_DSP", "0") == "1"
                return AcceleratorInfo(
                    device="cuda",
                    provider="cupy",
                    gpu_available=True,
                )
        except Exception:
            pass

        # 4. CPU otimizada com SciPy PocketFFT float32 (ou NumPy)
        if _scipy_fft is not None:
            return AcceleratorInfo(
                device="cpu",
                provider="scipy-pocketfft",
                gpu_available=False,
            )
        return AcceleratorInfo(
            device="cpu",
            provider="numpy",
            gpu_available=False,
        )

    def rfft(self, x: np.ndarray, n: int | None = None, axis: int = -1) -> np.ndarray:
        """Executa RFFT float32 otimizada (PocketFFT preserva float32/complex64)."""
        if _scipy_fft is not None:
            return _scipy_fft.rfft(x, n=n, axis=axis)
        return np.fft.rfft(x, n=n, axis=axis).astype(np.complex64, copy=False)

    def irfft(self, X: np.ndarray, n: int | None = None, axis: int = -1) -> np.ndarray:
        """Executa IRFFT float32 otimizada."""
        if _scipy_fft is not None:
            return _scipy_fft.irfft(X, n=n, axis=axis)
        return np.fft.irfft(X, n=n, axis=axis).astype(np.float32, copy=False)

    def batched_partition_constrain(self, weights: np.ndarray, hop: int, fft_size: int) -> np.ndarray:
        """Restrição de gradiente causal em lote para partições PBFDAF (GPU se habilitada ou CPU SIMD)."""
        if self._use_gpu_fft and self._cupy is not None:
            cp = self._cupy
            w_gpu = cp.asarray(weights)
            w_time = cp.fft.irfft(w_gpu, n=fft_size, axis=1)
            w_time[:, hop:] = 0.0
            return cp.asnumpy(cp.fft.rfft(w_time, n=fft_size, axis=1)).astype(np.complex64, copy=False)

        if self._use_gpu_fft and self._torch is not None and self._gpu_device is not None:
            torch = self._torch
            with torch.no_grad():
                w_t = torch.from_numpy(weights).to(self._gpu_device, non_blocking=True)
                w_time = torch.fft.irfft(w_t, n=fft_size, dim=1)
                w_time[:, hop:] = 0.0
                out = torch.fft.rfft(w_time, n=fft_size, dim=1)
                return out.cpu().numpy().astype(np.complex64, copy=False)

        w_time = self.irfft(weights, n=fft_size, axis=1)
        w_time[:, hop:] = 0.0
        return self.rfft(w_time, n=fft_size, axis=1).astype(np.complex64, copy=False)

    def load_optional_onnx_session(self, env_var: str, default_filename: str) -> tuple[Any | None, str | None]:
        """Carrega sessão ONNX Runtime em GPU/CPU caso um modelo neural local exista."""
        if self._ort is None:
            return None, None

        candidates: list[str] = []
        env_path = os.environ.get(env_var, "").strip()
        if env_path:
            candidates.append(env_path)

        if sys.platform == "win32":
            base = os.environ.get("APPDATA") or os.path.expanduser("~")
        else:
            base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        candidates.append(os.path.join(base, "VoxCraftStudio", "models", default_filename))

        model_path = next((p for p in candidates if p and os.path.isfile(p)), None)
        if not model_path:
            return None, None

        try:
            sess_opts = self._ort.SessionOptions()
            sess_opts.intra_op_num_threads = 2
            sess_opts.inter_op_num_threads = 1
            sess_opts.graph_optimization_level = self._ort.GraphOptimizationLevel.ORT_ENABLE_ALL

            preferred = [
                p for p in (
                    "CUDAExecutionProvider",
                    "DmlExecutionProvider",
                    "ROCMExecutionProvider",
                    "CoreMLExecutionProvider",
                    "CPUExecutionProvider",
                )
                if p in self._ort_providers
            ] or ["CPUExecutionProvider"]

            session = self._ort.InferenceSession(model_path, sess_options=sess_opts, providers=preferred)
            return session, model_path
        except Exception as exc:
            print(f"VoxCraft compute_backend: falha ao carregar modelo ONNX '{model_path}': {exc}", file=sys.stderr)
            return None, None
