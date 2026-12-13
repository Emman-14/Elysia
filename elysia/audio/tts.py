from __future__ import annotations

import logging
from pathlib import Path
import re
import threading
from typing import Callable

from kokoro_onnx import Kokoro
import numpy as np
import sounddevice as sd
import soundfile as sf

from elysia.audio.mic import MicStream
from elysia.audio.voice_blend import resolve_voice_style
from elysia.config import ElysiaConfig, TTSConfig

log = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    clean = " ".join(text.strip().split())
    if not clean:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(clean) if p.strip()]
    return parts or [clean]


class TTSEngine:
    """Local neural TTS using Kokoro ONNX."""

    def __init__(
        self,
        cfg: TTSConfig,
        project_root: Path | None = None,
        mic: MicStream | None = None,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.mic = mic
        self.on_level = on_level
        self._lock = threading.Lock()

        root = project_root or Path(__file__).resolve().parent.parent.parent
        model_path = Path(cfg.model_path)
        if not model_path.is_absolute():
            model_path = root / model_path
        voices_path = Path(cfg.voices_path)
        if not voices_path.is_absolute():
            voices_path = root / voices_path

        if not model_path.exists() or not voices_path.exists():
            raise FileNotFoundError(
                f"Kokoro model files missing: {model_path} / {voices_path}. "
                "Run scripts/download_models.py first."
            )

        self.kokoro = Kokoro(str(model_path), str(voices_path))
        self._voice: str | np.ndarray = resolve_voice_style(
            cfg.voice, self.kokoro.get_voice_style
        )
        log.info("Kokoro TTS loaded (voice=%s)", cfg.voice)

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        samples, sr = self.kokoro.create(
            text,
            voice=self._voice,
            speed=self.cfg.speed,
            lang="en-us",
        )
        return np.asarray(samples, dtype=np.float32), int(sr)

    def synthesize_to_wav(self, text: str, output_path: Path | str) -> Path:
        samples, sr = self.synthesize(text)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out), samples, sr)
        return out

    def _play_with_levels(self, samples: np.ndarray, sr: int) -> None:
        chunk_size = max(1, int(sr * 0.03))
        with sd.OutputStream(samplerate=sr, channels=1, dtype="float32") as stream:
            for idx in range(0, len(samples), chunk_size):
                chunk = samples[idx : idx + chunk_size]
                if self.on_level is not None and len(chunk) > 0:
                    rms = float(np.sqrt(np.mean(chunk ** 2)))
                    self.on_level(min(1.0, rms * 4.5))
                stream.write(chunk.reshape(-1, 1))
        if self.on_level is not None:
            self.on_level(0.0)

    def speak(self, text: str) -> None:
        sentences = split_sentences(text)
        if not sentences:
            return

        with self._lock:
            if self.mic is not None:
                self.mic.muted = True
            try:
                for sentence in sentences:
                    try:
                        samples, sr = self.synthesize(sentence)
                        self._play_with_levels(samples, sr)
                    except Exception as exc:
                        log.error("TTS playback error for %r: %s", sentence, exc)
            finally:
                if self.mic is not None:
                    self.mic.muted = False


def create_tts_from_config(
    cfg: ElysiaConfig,
    mic: MicStream | None = None,
    on_level: Callable[[float], None] | None = None,
) -> TTSEngine:
    return TTSEngine(
        cfg.tts,
        project_root=cfg.resolve_path(".").resolve(),
        mic=mic,
        on_level=on_level,
    )
