from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger(__name__)


class TimerManager:
    """Manages countdown timers and reminders with a callback when they expire."""

    def __init__(self, on_fire: Callable[[str, str], None] | None = None) -> None:
        self.on_fire = on_fire
        self._lock = threading.Lock()
        self._timers: list[tuple[threading.Timer, str]] = []

    def set_callback(self, on_fire: Callable[[str, str], None]) -> None:
        self.on_fire = on_fire

    def _fire(self, label: str, message: str) -> None:
        log.info("Timer fired: %s -> %s", label, message)
        if self.on_fire is not None:
            try:
                self.on_fire(label, message)
            except Exception as exc:
                log.error("Timer callback error: %s", exc)

    def set_timer(self, seconds: int, label: str = "timer") -> str:
        secs = max(1, int(seconds))
        clean_label = (label or "timer").strip()

        if secs >= 60 and secs % 60 == 0:
            mins = secs // 60
            unit = "minute" if mins == 1 else "minutes"
            spoken = f"Your {mins}-{unit} {clean_label} is done." if clean_label != "timer" else f"Your {mins}-{unit} timer is done."
            confirm = f"Set a {mins}-{unit} timer."
        else:
            unit = "second" if secs == 1 else "seconds"
            spoken = f"Your {secs}-{unit} {clean_label} is done." if clean_label != "timer" else f"Your {secs}-{unit} timer is done."
            confirm = f"Set a {secs}-{unit} timer."

        timer = threading.Timer(secs, self._fire, args=(clean_label, spoken))
        timer.daemon = True
        with self._lock:
            self._timers.append((timer, clean_label))
        timer.start()
        return confirm

    def set_reminder(self, minutes: float, text: str) -> str:
        mins = max(0.1, float(minutes))
        secs = max(1, int(round(mins * 60)))
        clean_text = (text or "reminder").strip()
        spoken = f"Reminder: {clean_text}."
        timer = threading.Timer(secs, self._fire, args=(clean_text, spoken))
        timer.daemon = True
        with self._lock:
            self._timers.append((timer, clean_text))
        timer.start()
        nice_mins = int(mins) if mins == int(mins) else mins
        unit = "minute" if nice_mins == 1 else "minutes"
        return f"I'll remind you to {clean_text} in {nice_mins} {unit}."

    def cancel_all(self) -> str:
        with self._lock:
            count = 0
            for timer, _ in self._timers:
                if timer.is_alive():
                    timer.cancel()
                    count += 1
            self._timers.clear()
        if count == 0:
            return "There are no active timers."
        return f"Cancelled {count} active {'timer' if count == 1 else 'timers'}."


_MANAGER = TimerManager()


def get_timer_manager() -> TimerManager:
    return _MANAGER


def set_timer(seconds: int, label: str = "timer") -> str:
    return _MANAGER.set_timer(seconds=seconds, label=label)


def set_reminder(minutes: float, text: str) -> str:
    return _MANAGER.set_reminder(minutes=minutes, text=text)


def cancel_timers() -> str:
    return _MANAGER.cancel_all()
