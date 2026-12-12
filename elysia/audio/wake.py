from __future__ import annotations

from collections import Counter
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


def _match_at(
    norm_words: list[str],
    start_idx: int,
    variant_list: list[str],
    threshold: int,
) -> int:
    if start_idx >= len(norm_words):
        return -1

    best_score = -1.0
    best_end_idx = -1
    max_n = min(3, len(norm_words) - start_idx)
    for n in range(1, max_n + 1):
        candidate = " ".join(norm_words[start_idx : start_idx + n])
        for variant in variant_list:
            score = fuzz.ratio(candidate, variant)
            if score >= threshold:
                if score > best_score or (score == best_score and n > (best_end_idx - start_idx)):
                    best_score = score
                    best_end_idx = start_idx + n
    return best_end_idx


def match_wake(
    text: str,
    variants: Iterable[str] = DEFAULT_WAKE_VARIANTS,
    threshold: int = 80,
) -> tuple[bool, str]:
    """Check if text invokes the wake word (prefix or mid-utterance fallback).

    Rejects Whisper repetition hallucinations and returns (matched, remainder_text).
    """
    if not text or not text.strip():
        return False, ""

    raw_tokens = list(re.finditer(r"[A-Za-z0-9']+", text))
    if not raw_tokens:
        return False, ""

    norm_words = [m.group(0).lower().strip("'") for m in raw_tokens]

    # Guard against Whisper hallucination loops like "Elysia Elysia Elysia..."
    if len(norm_words) >= 4:
        top_count = Counter(norm_words).most_common(1)[0][1]
        if top_count / len(norm_words) > 0.6:
            return False, ""

    variant_list = [v.lower().strip() for v in variants if v and v.strip()]

    # 1. Standard prefix check (with optional greeting)
    prefix_start = 1 if norm_words[0] in _LEADING_GREETINGS else 0
    best_end_idx = _match_at(norm_words, prefix_start, variant_list, threshold)

    # 2. Stricter mid-utterance fallback (e.g. lyrics followed by "Elysia pause")
    if best_end_idx == -1 and len(norm_words) > 1:
        strict_threshold = max(threshold, 88)
        for pos in range(1, len(norm_words)):
            cand_start = pos + 1 if norm_words[pos] in _LEADING_GREETINGS else pos
            end_idx = _match_at(norm_words, cand_start, variant_list, strict_threshold)
            if end_idx != -1:
                cut_pos = raw_tokens[end_idx - 1].end()
                rem = text[cut_pos:].lstrip(" \t\r\n,;:.!?-").strip()
                if rem or (len(norm_words) - end_idx) <= 2:
                    return True, rem
        return False, ""

    if best_end_idx == -1:
        return False, ""

    cut_pos = raw_tokens[best_end_idx - 1].end()
    remainder = text[cut_pos:].lstrip(" \t\r\n,;:.!?-")
    return True, remainder.strip()
