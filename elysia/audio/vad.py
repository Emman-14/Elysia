from __future__ import annotations

from collections import deque
import queue
import time
from typing import Iterator

import numpy as np
import webrtcvad

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = 480


class VADSegmenter:
    """Segments continuous 30 ms int16 mic frames into speech utterances (float32)."""

    def __init__(
        self,
        aggressiveness: int = 2,
        pre_roll_ms: int = 300,
        silence_ms: int = 800,
        min_voiced_frames: int = 3,
        max_segment_s: float = 15.0,
        min_rms: float = 0.01,
    ) -> None:
        self.vad = webrtcvad.Vad(aggressiveness)
        self.pre_roll_frames = max(1, pre_roll_ms // FRAME_MS)
        self.silence_frames = max(1, silence_ms // FRAME_MS)
        self.min_voiced_frames = max(1, min_voiced_frames)
        self.max_frames = max(1, int(max_segment_s * 1000 / FRAME_MS))
        self.min_rms = float(min_rms)
        self._expected_bytes = FRAME_SAMPLES * 2

    def _is_speech(self, frame: bytes) -> bool:
        if len(frame) != self._expected_bytes:
            return False
        if self.min_rms > 0:
            pcm = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0
            if float(np.sqrt(np.mean(pcm * pcm))) < self.min_rms:
                return False
        try:
            return self.vad.is_speech(frame, SAMPLE_RATE)
        except Exception:
            return False

    def next_segment(
        self,
        frame_queue: queue.Queue[bytes],
        timeout_s: float | None = None,
        stop_check=None,
        max_segment_s: float | None = None,
    ) -> np.ndarray | None:
        """Wait for one speech segment and return float32 audio in [-1, 1], or None on timeout/stop."""
        pre_roll: deque[bytes] = deque(maxlen=self.pre_roll_frames)
        voiced_run = 0
        voiced_total = 0
        triggered = False
        collected: list[bytes] = []
        silent_run = 0
        deadline = (time.monotonic() + timeout_s) if timeout_s is not None else None
        max_frames = (
            max(1, int(max_segment_s * 1000 / FRAME_MS))
            if max_segment_s is not None
            else self.max_frames
        )

        while True:
            if stop_check is not None and stop_check():
                return None

            if not triggered and deadline is not None and time.monotonic() >= deadline:
                return None

            try:
                frame = frame_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            speech = self._is_speech(frame)

            if not triggered:
                pre_roll.append(frame)
                if speech:
                    voiced_run += 1
                    if voiced_run >= self.min_voiced_frames:
                        triggered = True
                        collected = list(pre_roll)
                        voiced_total = voiced_run
                        silent_run = 0
                else:
                    voiced_run = 0
            else:
                collected.append(frame)
                if speech:
                    voiced_total += 1
                    silent_run = 0
                else:
                    silent_run += 1

                if silent_run >= self.silence_frames or len(collected) >= max_frames:
                    if voiced_total < self.min_voiced_frames:
                        triggered = False
                        voiced_run = 0
                        voiced_total = 0
                        silent_run = 0
                        collected = []
                        continue
                    pcm = np.frombuffer(b"".join(collected), dtype=np.int16)
                    return pcm.astype(np.float32) / 32768.0

    def iter_segments(
        self,
        frame_queue: queue.Queue[bytes],
        stop_check=None,
    ) -> Iterator[np.ndarray]:
        while stop_check is None or not stop_check():
            seg = self.next_segment(frame_queue, timeout_s=None, stop_check=stop_check)
            if seg is not None:
                yield seg
