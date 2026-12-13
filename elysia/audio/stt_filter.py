from __future__ import annotations

from typing import Iterable


def filter_transcript_segments(segments: Iterable, strict: bool = False) -> str:
    """Filter Whisper segments by no_speech_prob and (when strict) avg_logprob."""
    kept: list[str] = []
    for seg in segments:
        no_speech_prob = float(getattr(seg, "no_speech_prob", 0.0) or 0.0)
        avg_logprob = float(getattr(seg, "avg_logprob", 0.0) or 0.0)
        if strict:
            if no_speech_prob > 0.65:
                continue
            if avg_logprob < -1.2 and no_speech_prob > 0.35:
                continue
        else:
            if no_speech_prob > 0.80:
                continue

        text = getattr(seg, "text", None)
        if text and text.strip():
            kept.append(text.strip())
    return " ".join(kept).strip()
