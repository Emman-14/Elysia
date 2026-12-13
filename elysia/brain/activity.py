from __future__ import annotations

import json
from pathlib import Path
import re
import threading
import time
from typing import Any

_META_QUERY_RE = re.compile(
    r"^(?:hi|hello|hey|yo|good\s+(?:morning|afternoon|evening)|"
    r"how\s+are\s+you(?:\s+doing)?|how'?s\s+it\s+going|how\s+you\s+doing|"
    r"what\s+(?:have\s+you\s+been\s+up\s+to|did\s+you\s+do|are\s+you\s+up\s+to|"
    r"have\s+you\s+done).*|what'?s\s+up)\W*$",
    re.IGNORECASE,
)


def describe_tool_action(name: str, args: dict[str, Any] | None = None) -> str:
    """Convert a tool invocation into a natural past-tense activity summary."""
    a = args or {}
    if name == "open_app":
        return f"opened {a.get('name', 'an app')}"
    if name == "close_app":
        return f"closed {a.get('name', 'an app')}"
    if name == "list_running_apps":
        return "checked which apps are open"
    if name == "play_music":
        query = str(a.get("query") or "music").strip()
        return f"played {query} on Spotify"
    if name == "media_control":
        action = str(a.get("action") or "").strip().lower()
        mapping = {
            "pause": "paused the music",
            "resume": "resumed the music",
            "stop": "stopped the music",
            "next": "skipped to the next track",
            "previous": "went back to the previous track",
        }
        return mapping.get(action, f"updated media playback ({action or 'control'})")
    if name == "set_volume":
        return f"set the volume to {a.get('level', '')}%"
    if name == "change_volume":
        delta = int(a.get("delta", 0) or 0)
        return "turned the volume up" if delta >= 0 else "turned the volume down"
    if name == "mute":
        return "muted the audio" if a.get("on", True) else "unmuted the audio"
    if name in ("set_brightness", "change_brightness"):
        return "adjusted screen brightness"
    if name == "get_time":
        return "checked the time"
    if name == "get_weather":
        city = str(a.get("city") or "").strip()
        return f"checked the weather in {city}" if city else "checked the weather"
    if name == "web_search":
        query = str(a.get("query") or "").strip()
        return f"searched the web for {query}" if query else "searched the web"
    if name == "open_url":
        return "opened a web page"
    if name == "set_timer":
        label = str(a.get("label") or "").strip()
        return f"set a timer for {label}" if label else "set a timer"
    if name == "list_timers":
        return "checked active timers"
    if name == "cancel_timer":
        return "cancelled a timer"
    if name == "take_screenshot":
        return "took a screenshot"
    if name == "show_desktop":
        return "minimized windows to the desktop"
    if name == "find_file":
        return f"looked up {a.get('name', 'a file')}"
    if name == "open_folder":
        return f"opened the {a.get('name', '')} folder".replace("  ", " ").strip()
    if name == "lock_pc":
        return "locked the PC"
    return f"ran {name.replace('_', ' ')}"


def _is_meta_activity_query(text: str) -> bool:
    clean = " ".join(text.strip().split())
    if not clean:
        return True
    return bool(_META_QUERY_RE.match(clean))


class ActivityLog:
    """Thread-safe, optionally persisted log of Elysia's recent actions and chats."""

    def __init__(self, path: Path | None = None, max_age_hours: float = 24.0) -> None:
        self.path = Path(path) if path is not None else None
        self.max_age_s = max(60.0, float(max_age_hours) * 3600.0)
        self._lock = threading.Lock()
        self._entries: list[dict[str, Any]] = []
        self._load()

    def _prune_locked(self, now_ts: float) -> None:
        cutoff = now_ts - self.max_age_s
        self._entries = [e for e in self._entries if float(e.get("ts", 0.0)) >= cutoff]

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
            loaded: list[dict[str, Any]] = []
            for line in lines:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict) and "ts" in item and "summary" in item:
                    loaded.append(item)
            with self._lock:
                self._entries = loaded
                self._prune_locked(time.time())
        except OSError:
            pass

    def _save_locked(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = "\n".join(json.dumps(e, ensure_ascii=False) for e in self._entries)
            self.path.write_text(payload + ("\n" if payload else ""), encoding="utf-8")
        except OSError:
            pass

    def record(self, summary: str, kind: str = "action", ts: float | None = None) -> None:
        clean = " ".join(str(summary).strip().split())
        if not clean:
            return
        now_ts = time.time() if ts is None else float(ts)
        entry = {"ts": now_ts, "kind": kind, "summary": clean}
        with self._lock:
            self._entries.append(entry)
            self._prune_locked(now_ts)
            self._save_locked()

    def record_tool(self, name: str, args: dict[str, Any] | None = None, ts: float | None = None) -> None:
        self.record(describe_tool_action(name, args), kind="tool", ts=ts)

    def record_chat(self, user_text: str, ts: float | None = None) -> None:
        clean = " ".join(user_text.strip().split())
        if len(clean) < 4 or _is_meta_activity_query(clean):
            return
        snippet = clean if len(clean) <= 60 else (clean[:57].rstrip() + "...")
        self.record(f"chatted with you about '{snippet}'", kind="chat", ts=ts)

    def recent_entries(
        self,
        window_minutes: int = 60,
        max_items: int = 12,
        now_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        ref = time.time() if now_ts is None else float(now_ts)
        cutoff = ref - max(1, int(window_minutes)) * 60.0
        with self._lock:
            recent = [dict(e) for e in self._entries if float(e.get("ts", 0.0)) >= cutoff]
        if max_items > 0 and len(recent) > max_items:
            recent = recent[-max_items:]
        return recent

    def format_for_prompt(
        self,
        window_minutes: int = 60,
        max_items: int = 12,
        now_ts: float | None = None,
    ) -> str:
        ref = time.time() if now_ts is None else float(now_ts)
        entries = self.recent_entries(window_minutes=window_minutes, max_items=max_items, now_ts=ref)
        if not entries:
            return "Nothing specific in the past hour yet — just been chilling and waiting for the user."

        parts: list[str] = []
        for entry in entries:
            age_min = max(0, int((ref - float(entry.get("ts", ref))) // 60))
            if age_min == 0:
                when = "just now"
            elif age_min == 1:
                when = "1 minute ago"
            else:
                when = f"{age_min} minutes ago"
            parts.append(f"{when}: {entry['summary']}")
        return "; ".join(parts)
