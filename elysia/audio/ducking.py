from __future__ import annotations

from contextlib import contextmanager
import logging
import os
import threading
import time
from typing import Iterator

import comtypes
from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

log = logging.getLogger(__name__)

_IGNORED_PROCS = {
    "lightingservice.exe",
    "armourycrate.usersessionhelper.exe",
    "nvcontainer.exe",
    "audiodg.exe",
}


class AudioDucker:
    """Temporarily lowers volume of other active Windows audio sessions while Elysia listens or speaks."""

    def __init__(self, duck_factor: float = 0.15) -> None:
        self.duck_factor = max(0.0, min(1.0, float(duck_factor)))
        self._lock = threading.Lock()
        self._saved_volumes: dict[tuple[int, int], tuple[object, float]] = {}
        self._depth = 0

    def _iter_other_active_sessions(self) -> Iterator:
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            sessions = AudioUtilities.GetAllSessions()
        except Exception as exc:
            log.debug("GetAllSessions failed: %s", exc)
            return

        own_pid = os.getpid()
        for session in sessions:
            try:
                proc = getattr(session, "Process", None)
                if proc is None:
                    continue
                pid = int(getattr(session, "ProcessId", 0) or 0)
                if pid == own_pid:
                    continue
                pname = (proc.name() or "").strip().lower()
                if not pname or pname in _IGNORED_PROCS:
                    continue
                if getattr(session, "State", 0) != 1:
                    continue
                yield session
            except Exception:
                continue

    def is_other_audio_playing(self, peak_threshold: float = 0.015) -> bool:
        with self._lock:
            if self._depth > 0:
                return bool(self._saved_volumes)
        for session in self._iter_other_active_sessions():
            try:
                meter = session._ctl.QueryInterface(IAudioMeterInformation)
                if float(meter.GetPeakValue()) > peak_threshold:
                    return True
            except Exception:
                continue
        return False

    def duck(self) -> None:
        changed = False
        with self._lock:
            self._depth += 1
            if self._depth > 1:
                return
            self._saved_volumes.clear()
            for session in self._iter_other_active_sessions():
                try:
                    vol = session.SimpleAudioVolume
                    orig = float(vol.GetMasterVolume())
                    pid = int(getattr(session, "ProcessId", 0) or 0)
                    ctl_id = id(getattr(session, "_ctl", session))
                    self._saved_volumes[(pid, ctl_id)] = (vol, orig)
                    target = 0.0 if self.duck_factor == 0.0 else max(0.0, min(1.0, orig * self.duck_factor))
                    vol.SetMasterVolume(target, None)
                    changed = True
                except Exception as exc:
                    log.debug("Could not duck session: %s", exc)
        if changed:
            time.sleep(0.04)

    def restore(self, force: bool = False) -> None:
        with self._lock:
            if force:
                self._depth = 0
            else:
                if self._depth <= 0:
                    return
                self._depth -= 1
                if self._depth > 0:
                    return

            saved = list(self._saved_volumes.values())
            self._saved_volumes.clear()

        for vol, orig in saved:
            try:
                vol.SetMasterVolume(max(0.0, min(1.0, orig)), None)
            except Exception as exc:
                log.debug("Could not restore session volume: %s", exc)

    @contextmanager
    def ducked(self):
        self.duck()
        try:
            yield
        finally:
            self.restore()
