from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)  # 480 samples


def list_input_devices() -> list[dict]:
    devices = sd.query_devices()
    result = []
    for idx, dev in enumerate(devices):
        if dev.get("max_input_channels", 0) > 0:
            result.append(
                {
                    "index": idx,
                    "name": dev.get("name", f"Device {idx}"),
                    "channels": dev.get("max_input_channels", 0),
                    "default_samplerate": dev.get("default_samplerate", 0),
                }
            )
    return result


class MicStream:
    """Captures 16 kHz mono int16 30 ms frames from the default microphone."""

    def __init__(
        self,
        on_level: Callable[[float], None] | None = None,
        device: int | str | None = None,
    ) -> None:
        self.on_level = on_level
        self.device = device
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=400)
        self._muted = False
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None

    @property
    def muted(self) -> bool:
        with self._lock:
            return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        with self._lock:
            self._muted = bool(value)
        if value:
            self.clear()

    def clear(self) -> None:
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break

    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            log.debug("Mic stream status: %s", status)
        if self.muted:
            return

        mono = indata[:, 0] if indata.ndim > 1 else indata
        if self.on_level is not None and len(mono) > 0:
            rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2)) / 32768.0)
            self.on_level(min(1.0, rms * 8.0))

        raw = mono.astype(np.int16, copy=False).tobytes()
        try:
            self.frames.put_nowait(raw)
        except queue.Full:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                pass
            try:
                self.frames.put_nowait(raw)
            except queue.Full:
                pass

    def start(self) -> None:
        if self._stream is not None:
            return
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=FRAME_SAMPLES,
            device=self.device,
            callback=self._callback,
        )
        self._stream.start()
        log.info("Microphone stream started (%d Hz, %d samples/frame)", SAMPLE_RATE, FRAME_SAMPLES)

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:
                log.debug("Error closing mic stream: %s", exc)
            self._stream = None
