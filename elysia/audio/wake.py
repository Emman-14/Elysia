from __future__ import annotations

import re
from typing import Iterable

from rapidfuzz import fuzz

DEFAULT_WAKE_VARIANTS = [
    "elysia",
    "alicia",
    "elisia",
    "elysa",
    "elisa",
    "elicia",
    "alisha",
    "a lisa",
    "eli see ya",
    "ilysia",
]

_LEADING_GREETINGS = {"hey", "hi", "ok", "okay"}


def match_wake(
    text: str,
    variants: Iterable[str] = DEFAULT_WAKE_VARIANTS,
    threshold: int = 80,
) -> tuple[bool, str]:
    """Check if text starts with the wake word (with optional greeting).

    Returns (matched, remainder_text).
    """
    if not text or not text.strip():
        return False, ""

    # Tokenize words along with their original character spans so we can slice
    # the original text cleanly after the matched wake-word prefix.
    raw_tokens = list(re.finditer(r"[A-Za-z0-9']+", text))
    if not raw_tokens:
        return False, ""

    norm_words = [m.group(0).lower().strip("'") for m in raw_tokens]
    start_idx = 0
    if norm_words[0] in _LEADING_GREETINGS:
        start_idx = 1

    if start_idx >= len(norm_words):
        return False, ""

    variant_list = [v.lower().strip() for v in variants if v and v.strip()]
    best_score = -1.0
    best_end_idx = -1

    max_n = min(3, len(norm_words) - start_idx)
    for n in range(1, max_n + 1):
        candidate = " ".join(norm_words[start_idx : start_idx + n])
        for variant in variant_list:
            score = fuzz.ratio(candidate, variant)
            if score >= threshold:
                # Prefer higher score; on ties, prefer longer match (e.g. "a lisa" over "a")
                if score > best_score or (score == best_score and n > (best_end_idx - start_idx)):
                    best_score = score
                    best_end_idx = start_idx + n

    if best_end_idx == -1:
        return False, ""

    cut_pos = raw_tokens[best_end_idx - 1].end()
    remainder = text[cut_pos:].lstrip(" \t\r\n,;:.!?-")
    return True, remainder.strip()
