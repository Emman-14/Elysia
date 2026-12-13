from __future__ import annotations

from typing import Callable

import numpy as np


def parse_voice_spec(voice_spec: str) -> list[tuple[str, float]]:
    """Parse a single Kokoro voice name or weighted blend like 'af_bella:0.65+af_nova:0.35'."""
    raw = voice_spec.strip()
    if not raw:
        raise ValueError("Voice spec must not be empty")

    if "+" not in raw and ":" not in raw:
        return [(raw, 1.0)]

    parts: list[tuple[str, float]] = []
    for item in raw.split("+"):
        token = item.strip()
        if not token:
            raise ValueError(f"Empty component in voice spec: {voice_spec!r}")
        if ":" in token:
            name_str, weight_str = token.split(":", 1)
            name = name_str.strip()
            try:
                weight = float(weight_str.strip())
            except ValueError as exc:
                raise ValueError(
                    f"Invalid weight in voice spec {voice_spec!r}: {weight_str!r}"
                ) from exc
        else:
            name = token
            weight = 1.0

        if not name:
            raise ValueError(f"Missing voice name in voice spec: {voice_spec!r}")
        if not np.isfinite(weight) or weight <= 0.0:
            raise ValueError(
                f"Voice weight must be positive in {voice_spec!r}, got {weight}"
            )
        parts.append((name, weight))

    total = sum(w for _, w in parts)
    return [(name, w / total) for name, w in parts]


def resolve_voice_style(
    voice_spec: str,
    get_style: Callable[[str], np.ndarray],
) -> str | np.ndarray:
    """Resolve a Kokoro voice spec to a voice name string or blended float32 embedding."""
    parts = parse_voice_spec(voice_spec)
    if len(parts) == 1:
        return parts[0][0]

    blended: np.ndarray | None = None
    for name, weight in parts:
        style = np.asarray(get_style(name), dtype=np.float32)
        weighted = style * np.float32(weight)
        blended = weighted if blended is None else (blended + weighted)

    assert blended is not None
    return blended.astype(np.float32, copy=False)
