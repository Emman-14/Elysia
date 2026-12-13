from __future__ import annotations

import logging
import numpy as np

log = logging.getLogger(__name__)

_DEFAULT_SAMPLE_RATE = 16000
_DEFAULT_FRAME_SAMPLES = 480
_SUBFRAME_SAMPLES = 160  # 10 ms at 16 kHz


class EchoCanceller:
    """SpeexDSP acoustic echo canceller subtracting speaker reference audio from mic frames."""

    def __init__(
        self,
        sample_rate: int = _DEFAULT_SAMPLE_RATE,
        subframe_samples: int = _SUBFRAME_SAMPLES,
        filter_length: int = 2048,
    ) -> None:
        self.sample_rate = sample_rate
        self.subframe_samples = subframe_samples
        self._aec = None
        try:
            from pyaec import Aec

            self._aec = Aec(subframe_samples, filter_length, sample_rate, False)
            log.info(
                "SpeexDSP AEC initialized (%d Hz, frame=%d, tail=%d)",
                sample_rate,
                subframe_samples,
                filter_length,
            )
        except Exception as exc:
            log.warning("pyaec unavailable (%s); acoustic echo cancellation disabled", exc)

    @property
    def is_available(self) -> bool:
        return self._aec is not None

    def process(self, mic_frame: np.ndarray, ref_frame: np.ndarray, ref_rms: float) -> np.ndarray:
        """Subtract speaker ref_frame from mic_frame when speakers are active."""
        if self._aec is None or ref_rms < 1e-4:
            return mic_frame

        if len(mic_frame) != len(ref_frame) or len(mic_frame) % self.subframe_samples != 0:
            return mic_frame

        out_chunks: list[np.ndarray] = []
        for idx in range(0, len(mic_frame), self.subframe_samples):
            mic_sub = mic_frame[idx : idx + self.subframe_samples]
            ref_sub = ref_frame[idx : idx + self.subframe_samples]
            cleaned = self._aec.cancel_echo(mic_sub, ref_sub)
            out_chunks.append(np.asarray(cleaned, dtype=np.int16))

        if not out_chunks:
            return mic_frame
        result = np.concatenate(out_chunks)
        if len(result) != _DEFAULT_FRAME_SAMPLES and len(result) != len(mic_frame):
            return mic_frame
        return result
