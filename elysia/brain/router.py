from __future__ import annotations

import re
from typing import Any

from elysia.skills.spotify import clean_music_query, dedupe_repeated_phrase

_OPEN_RE = re.compile(r"^(?:please\s+)?(?:open|launch|start)\s+(.+)$", re.IGNORECASE)
_CLOSE_RE = re.compile(r"^(?:please\s+)?(?:close|quit|exit)\s+(.+)$", re.IGNORECASE)
_PLAY_RE = re.compile(
    r"^(?:please\s+)?play\s+(.+?)(?:\s+on\s+spotify)?$",
    re.IGNORECASE,
)
_ON_SPOTIFY_RE = re.compile(
    r"^(?:please\s+|put\s+on\s+|play\s+)?(.+?)\s+on\s+spotify$",
    re.IGNORECASE,
)

_MEDIA_MAP = {
    "pause": "pause",
    "pause music": "pause",
    "pause the music": "pause",
    "resume": "resume",
    "resume music": "resume",
    "resume the music": "resume",
    "stop": "stop",
    "stop music": "stop",
    "stop the music": "stop",
    "next": "next",
    "next song": "next",
    "next track": "next",
    "skip": "next",
    "skip song": "next",
    "skip this song": "next",
    "previous": "previous",
    "previous song": "previous",
    "previous track": "previous",
    "prev": "previous",
}

_SET_VOL_RE = re.compile(
    r"^(?:please\s+)?(?:set|change)\s+(?:the\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$",
    re.IGNORECASE,
)
_VOL_UP_RE = re.compile(
    r"^(?:please\s+)?(?:volume\s+up|turn\s+(?:the\s+)?volume\s+up|louder|increase\s+(?:the\s+)?volume)$",
    re.IGNORECASE,
)
_VOL_DOWN_RE = re.compile(
    r"^(?:please\s+)?(?:volume\s+down|turn\s+(?:the\s+)?volume\s+down|quieter|softer|decrease\s+(?:the\s+)?volume)$",
    re.IGNORECASE,
)
_MUTE_RE = re.compile(r"^(?:please\s+)?mute(?:\s+(?:the\s+)?(?:audio|volume|sound))?$", re.IGNORECASE)
_UNMUTE_RE = re.compile(r"^(?:please\s+)?unmute(?:\s+(?:the\s+)?(?:audio|volume|sound))?$", re.IGNORECASE)
_TIME_RE = re.compile(
    r"^(?:what\s+time\s+is\s+it|what'?s\s+the\s+time|tell\s+me\s+the\s+time|what'?s\s+the\s+date|what\s+day\s+is\s+it)$",
    re.IGNORECASE,
)
_LOCK_RE = re.compile(r"^(?:please\s+)?lock\s+(?:the\s+)?(?:pc|computer|screen)$", re.IGNORECASE)


def _clean_text(text: str) -> str:
    return text.strip().rstrip(".!?").strip()


def route_fast(text: str) -> tuple[str, dict[str, Any]] | None:
    """Match common voice commands with regex so they execute without an LLM round-trip."""
    clean = dedupe_repeated_phrase(_clean_text(text))
    if not clean:
        return None

    low = clean.lower()

    if low in _MEDIA_MAP:
        return "media_control", {"action": _MEDIA_MAP[low]}

    if _TIME_RE.match(clean):
        return "get_time", {}

    if _LOCK_RE.match(clean):
        return "lock_pc", {}

    if _MUTE_RE.match(clean):
        return "mute", {"on": True}

    if _UNMUTE_RE.match(clean):
        return "mute", {"on": False}

    if _VOL_UP_RE.match(clean):
        return "change_volume", {"delta": 10}

    if _VOL_DOWN_RE.match(clean):
        return "change_volume", {"delta": -10}

    m = _SET_VOL_RE.match(clean)
    if m:
        level = max(0, min(100, int(m.group(1))))
        return "set_volume", {"level": level}

    m = _PLAY_RE.match(clean)
    if m:
        query, kind = clean_music_query(m.group(1), kind="track")
        if query:
            return "play_music", {"query": query, "kind": kind}

    m = _OPEN_RE.match(clean)
    if m:
        target = m.group(1).strip()
        if target:
            return "open_app", {"name": target}

    m = _CLOSE_RE.match(clean)
    if m:
        target = m.group(1).strip()
        if target:
            return "close_app", {"name": target}

    m = _ON_SPOTIFY_RE.match(clean)
    if m:
        query, kind = clean_music_query(m.group(1), kind="track")
        if query:
            return "play_music", {"query": query, "kind": kind}

    return None
