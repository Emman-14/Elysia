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
        loopback=None,
        aec=None,
        prefer_wasapi: bool = True,
    ) -> None:
        self.on_level = on_level
        self.device = device
        self.loopback = loopback
        self.aec = aec
        self.prefer_wasapi = prefer_wasapi
        self.frames: queue.Queue[bytes] = queue.Queue(maxsize=400)
        self._muted = False
        self._aec_bypass = False
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None

    @property
    def is_running(self) -> bool:
        return self._stream is not None

    @property
    def aec_bypass(self) -> bool:
        with self._lock:
            return self._aec_bypass

    @aec_bypass.setter
    def aec_bypass(self, value: bool) -> None:
        with self._lock:
            self._aec_bypass = bool(value)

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
        mono_i16 = np.asarray(mono, dtype=np.int16)

        if self.loopback is not None and self.aec is not None and not self.aec_bypass:
            ref_frame, ref_rms = self.loopback.pop_frame()
            mono_i16 = self.aec.process(mono_i16, ref_frame, ref_rms)

        if self.on_level is not None and len(mono_i16) > 0:
            rms = float(np.sqrt(np.mean(mono_i16.astype(np.float32) ** 2)) / 32768.0)
            self.on_level(min(1.0, rms * 8.0))

        raw = mono_i16.tobytes()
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

    def _default_wasapi_input_index(self) -> int | None:
        try:
            for host in sd.query_hostapis():
                if "wasapi" in str(host.get("name", "")).lower():
                    idx = int(host.get("default_input_device", -1))
                    if idx >= 0:
                        return idx
        except Exception as exc:
            log.debug("Could not query WASAPI hostapi: %s", exc)
        return None

    def start(self) -> None:
        if self._stream is not None:
            return

        if self.loopback is not None:
            self.loopback.start()

        if self.device is None and self.prefer_wasapi:
            wasapi_idx = self._default_wasapi_input_index()
            if wasapi_idx is not None:
                try:
                    self._stream = sd.InputStream(
                        samplerate=SAMPLE_RATE,
                        channels=1,
                        dtype="int16",
                        blocksize=FRAME_SAMPLES,
                        device=wasapi_idx,
                        extra_settings=sd.WasapiSettings(exclusive=False, auto_convert=True),
                        callback=self._callback,
                    )
                    self._stream.start()
                    log.info(
                        "Microphone stream started in shared WASAPI mode (device=%d, %d Hz)",
                        wasapi_idx,
                        SAMPLE_RATE,
                    )
                    return
                except Exception as exc:
                    log.warning("Shared WASAPI mic open failed (%s); falling back to default stream", exc)
                    self._stream = None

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
        if self.loopback is not None:
            self.loopback.stop()
