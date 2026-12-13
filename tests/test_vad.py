import queue

import numpy as np

from elysia.audio.vad import FRAME_SAMPLES, VADSegmenter


def _make_frame(amplitude: float, freq_hz: float = 440.0) -> bytes:
    t = np.arange(FRAME_SAMPLES, dtype=np.float32) / 16000.0
    pcm = (amplitude * np.sin(2.0 * np.pi * freq_hz * t) * 32767.0).astype(np.int16)
    return pcm.tobytes()


def test_low_rms_noise_ignored():
    seg = VADSegmenter(
        aggressiveness=3,
        pre_roll_ms=60,
        silence_ms=120,
        min_voiced_frames=3,
        min_rms=0.015,
    )
    # Even if webrtcvad would say True, min_rms must reject low-level noise.
    seg.vad.is_speech = lambda _frame, _sr: True  # type: ignore[method-assign]

    q: queue.Queue[bytes] = queue.Queue()
    quiet_frame = _make_frame(amplitude=0.005)
    assert seg._is_speech(quiet_frame) is False
    for _ in range(15):
        q.put(quiet_frame)

    assert seg.next_segment(q, timeout_s=0.15) is None


def test_short_click_below_min_voiced_frames_ignored():
    seg = VADSegmenter(
        aggressiveness=3,
        pre_roll_ms=60,
        silence_ms=120,
        min_voiced_frames=5,
        min_rms=0.015,
    )
    seg.vad.is_speech = lambda _frame, _sr: True  # type: ignore[method-assign]

    q: queue.Queue[bytes] = queue.Queue()
    loud = _make_frame(amplitude=0.2)
    silence = bytes(FRAME_SAMPLES * 2)

    # 2 loud frames (< min_voiced_frames=5) followed by silence must not trigger.
    for _ in range(2):
        q.put(loud)
    for _ in range(12):
        q.put(silence)

    assert seg.next_segment(q, timeout_s=0.15) is None


def test_sufficient_voiced_frames_returns_segment():
    seg = VADSegmenter(
        aggressiveness=3,
        pre_roll_ms=60,
        silence_ms=120,
        min_voiced_frames=5,
        min_rms=0.015,
    )
    seg.vad.is_speech = lambda _frame, _sr: True  # type: ignore[method-assign]

    q: queue.Queue[bytes] = queue.Queue()
    loud = _make_frame(amplitude=0.2)
    silence = bytes(FRAME_SAMPLES * 2)

    for _ in range(6):
        q.put(loud)
    for _ in range(6):
        q.put(silence)

    out = seg.next_segment(q, timeout_s=0.5)
    assert out is not None
    assert out.dtype == np.float32
    assert len(out) >= 7 * FRAME_SAMPLES
