from __future__ import annotations

import logging
import time

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)


def _make_chime(sample_rate: int = 24000) -> np.ndarray:
    """Synthesize a soft two-tone rising sine chime."""
    t1 = np.linspace(0.0, 0.085, int(sample_rate * 0.085), endpoint=False)
    t2 = np.linspace(0.0, 0.13, int(sample_rate * 0.13), endpoint=False)

    env1 = np.maximum(0.0, np.sin(np.pi * t1 / t1[-1])) ** 1.4
    env2 = np.exp(-t2 * 18.0) * np.minimum(1.0, t2 / 0.01)

    tone1 = 0.22 * np.sin(2.0 * np.pi * 659.25 * t1) * env1
    tone2 = 0.22 * np.sin(2.0 * np.pi * 987.77 * t2) * env2
    return np.concatenate([tone1, tone2]).astype(np.float32)


_CHIME_SR = 24000
_CHIME_WAVE = _make_chime(_CHIME_SR)


def play_chime(repeat: int = 1, gap_s: float = 0.15) -> None:
    try:
        for i in range(max(1, repeat)):
            sd.play(_CHIME_WAVE, samplerate=_CHIME_SR, blocking=True)
            if i + 1 < repeat:
                time.sleep(gap_s)
    except Exception as exc:
        log.debug("Could not play chime: %s", exc)
