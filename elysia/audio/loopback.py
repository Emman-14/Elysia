from __future__ import annotations

from collections import deque
import logging
import threading
import time

import numpy as np

from elysia.audio.mic import FRAME_SAMPLES, SAMPLE_RATE

log = logging.getLogger(__name__)

_SILENCE_FRAME = np.zeros(FRAME_SAMPLES, dtype=np.int16)


class SpeakerLoopback:
    """Captures Windows WASAPI speaker loopback audio resampled to 16 kHz mono 30 ms frames."""

    def __init__(self, target_rate: int = SAMPLE_RATE, frame_samples: int = FRAME_SAMPLES) -> None:
        self.target_rate = target_rate
        self.frame_samples = frame_samples
        self._queue: deque[tuple[np.ndarray, float, float]] = deque(maxlen=15)
        self._lock = threading.Lock()
        self._residual = np.empty(0, dtype=np.int16)
        self._pa = None
        self._stream = None
        self._native_rate = 48000
        self._channels = 2
        self._running = False
        self.device_name = ""

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> bool:
        if self._running:
            return True
        try:
            import pyaudiowpatch as pyaudio
        except Exception as exc:
            log.warning("pyaudiowpatch unavailable (%s); speaker loopback disabled", exc)
            return False

        try:
            pa = pyaudio.PyAudio()
            loopback = pa.get_default_wasapi_loopback()
            if not loopback:
                pa.terminate()
                log.warning("No default WASAPI loopback device found")
                return False

            self._pa = pa
            self._native_rate = int(round(float(loopback.get("defaultSampleRate", 48000))))
            self._channels = max(1, int(loopback.get("maxInputChannels", 2)))
            self.device_name = str(loopback.get("name", "WASAPI Loopback"))
            frames_per_buffer = max(256, int(round(self._native_rate * 0.02)))

            def _cb(in_data, frame_count, _time_info, _status):
                try:
                    raw = np.frombuffer(in_data, dtype=np.float32)
                    if len(raw) > 0:
                        self._push_float_audio(raw)
                except Exception as exc:
                    log.debug("Loopback callback error: %s", exc)
                return (None, pyaudio.paContinue)

            self._stream = pa.open(
                format=pyaudio.paFloat32,
                channels=self._channels,
                rate=self._native_rate,
                frames_per_buffer=frames_per_buffer,
                input=True,
                input_device_index=int(loopback["index"]),
                stream_callback=_cb,
            )
            self._stream.start_stream()
            self._running = True
            log.info(
                "Speaker loopback started: %s (%d Hz, %d ch -> %d Hz mono)",
                self.device_name,
                self._native_rate,
                self._channels,
                self.target_rate,
            )
            return True
        except Exception as exc:
            log.warning("Could not start WASAPI loopback (%s); speaker echo cancellation inactive", exc)
            self.stop()
            return False

    def _push_float_audio(self, interleaved: np.ndarray) -> None:
        if self._channels > 1:
            usable = (len(interleaved) // self._channels) * self._channels
            if usable <= 0:
                return
            mono_f = interleaved[:usable].reshape(-1, self._channels).mean(axis=1)
        else:
            mono_f = interleaved

        if self._native_rate != self.target_rate and len(mono_f) > 1:
            target_len = max(1, int(round(len(mono_f) * self.target_rate / self._native_rate)))
            x_old = np.linspace(0.0, 1.0, len(mono_f), endpoint=False)
            x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
            mono_f = np.interp(x_new, x_old, mono_f)

        pcm = np.clip(mono_f * 32767.0, -32768.0, 32767.0).astype(np.int16)
        with self._lock:
            combined = np.concatenate([self._residual, pcm]) if len(self._residual) else pcm
            offset = 0
            now = time.monotonic()
            while offset + self.frame_samples <= len(combined):
                chunk = combined[offset : offset + self.frame_samples]
                rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)) / 32768.0)
                self._queue.append((chunk, rms, now))
                offset += self.frame_samples
            self._residual = combined[offset:]

    def pop_frame(self) -> tuple[np.ndarray, float]:
        """Return latest recent 480-sample int16 speaker frame and RMS, or silence."""
        now = time.monotonic()
        with self._lock:
            while len(self._queue) > 2:
                self._queue.popleft()
            while self._queue:
                frame, rms, ts = self._queue.popleft()
                if (now - ts) <= 0.15:
                    return frame, rms
        return _SILENCE_FRAME, 0.0

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        with self._lock:
            self._queue.clear()
            self._residual = np.empty(0, dtype=np.int16)
