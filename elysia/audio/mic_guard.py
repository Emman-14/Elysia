from __future__ import annotations

import logging
from typing import Iterable
import winreg

log = logging.getLogger(__name__)

_CONSENT_BASE = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
_SELF_NAMES = {"python.exe", "pythonw.exe", "python", "pythonw"}


def _friendly_app_name(raw_key: str) -> str:
    if "#" in raw_key:
        return raw_key.rsplit("#", 1)[-1].strip()
    if "_" in raw_key:
        return raw_key.split("_", 1)[0].strip()
    return raw_key.strip()


def find_active_mic_apps(entries: Iterable[tuple[str, int, int]]) -> list[str]:
    """Filter (key_name, LastUsedTimeStart, LastUsedTimeStop) records for other active mic consumers."""
    active: set[str] = set()
    for raw_key, start_ts, stop_ts in entries:
        if start_ts > 0 and stop_ts == 0:
            friendly = _friendly_app_name(raw_key)
            if friendly and friendly.lower() not in _SELF_NAMES:
                active.add(friendly)
    return sorted(active)


def _scan_registry_entries(reg_path: str) -> list[tuple[str, int, int]]:
    entries: list[tuple[str, int, int]] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, idx)
                    idx += 1
                except OSError:
                    break
                if sub.lower() == "nonpackaged":
                    entries.extend(_scan_registry_entries(reg_path + "\\" + sub))
                    continue
                try:
                    with winreg.OpenKey(key, sub) as subkey:
                        start_ts, _ = winreg.QueryValueEx(subkey, "LastUsedTimeStart")
                        stop_ts, _ = winreg.QueryValueEx(subkey, "LastUsedTimeStop")
                        entries.append((sub, int(start_ts), int(stop_ts)))
                except OSError:
                    continue
    except OSError as exc:
        log.debug("Microphone ConsentStore scan failed (%s): %s", reg_path, exc)
    return entries


def get_other_mic_apps() -> list[str]:
    """Return names of other Windows applications currently using the microphone."""
    return find_active_mic_apps(_scan_registry_entries(_CONSENT_BASE))
