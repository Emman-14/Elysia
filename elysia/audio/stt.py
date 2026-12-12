from __future__ import annotations

import importlib.util
import logging
import os
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel

from elysia.config import STTConfig

log = logging.getLogger(__name__)
_DLL_HANDLES: list[Any] = []


def _register_nvidia_dlls() -> None:
    """Register CUDA/cuDNN DLL directories installed via pip nvidia-* packages."""
    path_entries: list[str] = []
    for pkg in ("nvidia.cublas", "nvidia.cudnn", "nvidia.cuda_nvrtc"):
        try:
            spec = importlib.util.find_spec(pkg)
            if not spec or not spec.submodule_search_locations:
                continue
            for loc in spec.submodule_search_locations:
                bin_dir = Path(loc) / "bin"
                if bin_dir.is_dir():
                    bin_str = str(bin_dir)
                    handle = os.add_dll_directory(bin_str)
                    _DLL_HANDLES.append(handle)
                    path_entries.append(bin_str)
                    log.debug("Added DLL directory: %s", bin_dir)
        except Exception as exc:
            log.debug("Could not inspect %s: %s", pkg, exc)
    if path_entries:
        os.environ["PATH"] = os.pathsep.join(path_entries) + os.pathsep + os.environ.get("PATH", "")


def _load_wav_16k(path: str | Path) -> np.ndarray:
    samples, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    if sr != 16000 and len(samples) > 0:
        target_len = max(1, int(round(len(samples) * 16000 / sr)))
        x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
        x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
        samples = np.interp(x_new, x_old, samples).astype(np.float32)
    return np.asarray(samples, dtype=np.float32)


class SpeechRecognizer:
    """Wrapper around faster-whisper with automatic CUDA -> CPU fallback."""

    def __init__(self, cfg: STTConfig) -> None:
        self.cfg = cfg
        self.device_used = "cpu"
        self.compute_type_used = "int8"
        self.model: WhisperModel | None = None
        self._hotwords_supported = True
        self._load_model()

    def _test_transcribe(self, model: WhisperModel) -> None:
        silence = np.zeros(16000, dtype=np.float32)
        segments, _ = model.transcribe(silence, beam_size=1, vad_filter=False, language=self.cfg.language)
        list(segments)

    def _load_model(self) -> None:
        _register_nvidia_dlls()

        if self.cfg.device in ("auto", "cuda"):
            try:
                log.info("Trying faster-whisper on CUDA (%s, float16)...", self.cfg.model_gpu)
                model = WhisperModel(self.cfg.model_gpu, device="cuda", compute_type="float16")
                self._test_transcribe(model)
                self.model = model
                self.device_used = "cuda"
                self.compute_type_used = "float16"
                log.info("STT initialized on CUDA (%s)", self.cfg.model_gpu)
                return
            except Exception as exc:
                log.warning("CUDA STT failed (%s); falling back to CPU (%s)", exc, self.cfg.model_cpu)

        model = WhisperModel(self.cfg.model_cpu, device="cpu", compute_type="int8")
        self._test_transcribe(model)
        self.model = model
        self.device_used = "cpu"
        self.compute_type_used = "int8"
        log.info("STT initialized on CPU (%s, int8)", self.cfg.model_cpu)

    def transcribe(self, audio: np.ndarray | str | Path) -> str:
        if self.model is None:
            raise RuntimeError("STT model not initialized")

        if isinstance(audio, (str, Path)):
            audio = _load_wav_16k(audio)

        kwargs: dict[str, Any] = {
            "beam_size": 1,
            "vad_filter": False,
            "language": self.cfg.language,
            "condition_on_previous_text": False,
            "no_speech_threshold": 0.6,
            "log_prob_threshold": -1.0,
            "compression_ratio_threshold": 2.2,
        }
        if self._hotwords_supported:
            kwargs["hotwords"] = "Elysia"

        try:
            segments, _ = self.model.transcribe(audio, **kwargs)
        except TypeError as exc:
            if "hotwords" in str(exc):
                self._hotwords_supported = False
                kwargs.pop("hotwords", None)
                segments, _ = self.model.transcribe(audio, **kwargs)
            else:
                raise

        kept: list[str] = []
        for seg in segments:
            if getattr(seg, "no_speech_prob", 0.0) > 0.65:
                continue
            if seg.text and seg.text.strip():
                kept.append(seg.text.strip())
        return " ".join(kept).strip()
