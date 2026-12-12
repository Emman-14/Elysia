from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import threading
import winreg

import psutil
from rapidfuzz import fuzz, process, utils

from elysia.config import DATA_DIR

log = logging.getLogger(__name__)

APPS_CACHE_PATH = DATA_DIR / "apps.json"

_PROTECTED_PROCS = {
    "system",
    "system idle process",
    "registry",
    "smss",
    "csrss",
    "wininit",
    "services",
    "lsass",
    "svchost",
    "winlogon",
    "fontdrvhost",
    "dwm",
    "audiodg",
    "explorer",
    "sihost",
    "ctfmon",
    "runtimebroker",
    "shellexperiencehost",
    "startmenuexperiencehost",
    "searchhost",
    "taskhostw",
    "conhost",
    "python",
    "pythonw",
}

_COMMON_ALIASES = {
    "chrome": ("Google Chrome", "chrome.exe"),
    "google chrome": ("Google Chrome", "chrome.exe"),
    "edge": ("Microsoft Edge", "msedge.exe"),
    "notepad": ("Notepad", "notepad.exe"),
    "calculator": ("Calculator", "calc.exe"),
    "calc": ("Calculator", "calc.exe"),
    "paint": ("Paint", "mspaint.exe"),
    "cmd": ("Command Prompt", "cmd.exe"),
    "terminal": ("Windows Terminal", "wt.exe"),
    "powershell": ("PowerShell", "powershell.exe"),
    "spotify": ("Spotify", "spotify:"),
    "steam": ("Steam", "steam:"),
    "discord": ("Discord", "discord:"),
    "vscode": ("Visual Studio Code", "code"),
    "vs code": ("Visual Studio Code", "code"),
    "task manager": ("Task Manager", "taskmgr.exe"),
    "settings": ("Settings", "ms-settings:"),
}


@dataclass
class AppEntry:
    name: str
    source: str  # "start", "steam", "epic"
    launch_target: str


def parse_libraryfolders_vdf(content: str) -> list[str]:
    """Extract Steam library folder paths from libraryfolders.vdf text."""
    paths: list[str] = []
    for match in re.finditer(r'"path"\s+"([^"]+)"', content, re.IGNORECASE):
        raw = match.group(1).replace("\\\\", "\\")
        if raw and raw not in paths:
            paths.append(raw)
    return paths


def parse_appmanifest_acf(content: str) -> tuple[str, str] | None:
    """Extract (appid, name) from a Steam appmanifest_*.acf file."""
    appid_match = re.search(r'"appid"\s+"(\d+)"', content, re.IGNORECASE)
    name_match = re.search(r'"name"\s+"([^"]+)"', content, re.IGNORECASE)
    if not appid_match or not name_match:
        return None
    return appid_match.group(1), name_match.group(1)


def match_app(query: str, index: list[AppEntry], threshold: int = 75) -> AppEntry | None:
    """Fuzzy-match a spoken app name against an AppEntry list."""
    if not query or not index:
        return None
    q = query.strip().lower()
    for entry in index:
        if entry.name.lower() == q:
            return entry

    choices = {i: entry.name for i, entry in enumerate(index)}
    best = process.extractOne(
        query,
        choices,
        scorer=fuzz.WRatio,
        processor=utils.default_process,
        score_cutoff=threshold,
    )
    if best is None:
        return None
    _, _, idx = best
    return index[idx]


def _scan_start_apps() -> list[AppEntry]:
    entries: list[AppEntry] = []
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-StartApps | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return entries
        data = json.loads(proc.stdout)
        if isinstance(data, dict):
            data = [data]
        for item in data:
            name = str(item.get("Name", "")).strip()
            app_id = str(item.get("AppID", "")).strip()
            if name and app_id:
                entries.append(
                    AppEntry(
                        name=name,
                        source="start",
                        launch_target=f"shell:AppsFolder\\{app_id}",
                    )
                )
    except Exception as exc:
        log.warning("StartApps scan failed: %s", exc)
    return entries


def _get_steam_path() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            val, _ = winreg.QueryValueEx(key, "SteamPath")
            if val:
                return Path(str(val))
    except OSError:
        return None
    return None


def _scan_steam_apps() -> list[AppEntry]:
    entries: list[AppEntry] = []
    steam_path = _get_steam_path()
    if not steam_path or not steam_path.exists():
        return entries

    libs: list[Path] = [steam_path]
    vdf_path = steam_path / "steamapps" / "libraryfolders.vdf"
    if vdf_path.exists():
        try:
            for p in parse_libraryfolders_vdf(vdf_path.read_text(encoding="utf-8", errors="ignore")):
                lp = Path(p)
                if lp not in libs:
                    libs.append(lp)
        except Exception as exc:
            log.debug("Failed reading libraryfolders.vdf: %s", exc)

    seen_ids: set[str] = set()
    for lib in libs:
        steamapps = lib / "steamapps"
        if not steamapps.is_dir():
            continue
        for acf in steamapps.glob("appmanifest_*.acf"):
            try:
                parsed = parse_appmanifest_acf(acf.read_text(encoding="utf-8", errors="ignore"))
                if not parsed:
                    continue
                appid, name = parsed
                if appid in seen_ids or "steamworks common redistributables" in name.lower():
                    continue
                seen_ids.add(appid)
                entries.append(
                    AppEntry(
                        name=name,
                        source="steam",
                        launch_target=f"steam://rungameid/{appid}",
                    )
                )
            except Exception as exc:
                log.debug("Failed reading %s: %s", acf, exc)
    return entries


def _scan_epic_apps() -> list[AppEntry]:
    entries: list[AppEntry] = []
    manifests_dir = Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
    if not manifests_dir.is_dir():
        return entries

    seen_names: set[str] = set()
    for item_path in manifests_dir.glob("*.item"):
        try:
            data = json.loads(item_path.read_text(encoding="utf-8", errors="ignore"))
            display_name = str(data.get("DisplayName", "")).strip()
            app_name = str(data.get("AppName", "")).strip()
            if not display_name or not app_name or app_name in seen_names:
                continue
            seen_names.add(app_name)
            entries.append(
                AppEntry(
                    name=display_name,
                    source="epic",
                    launch_target=f"com.epicgames.launcher://apps/{app_name}?action=launch&silent=true",
                )
            )
        except Exception as exc:
            log.debug("Failed reading %s: %s", item_path, exc)
    return entries


class AppIndex:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: list[AppEntry] = []
        self._load_cache()

    def _load_cache(self) -> None:
        if not APPS_CACHE_PATH.exists():
            return
        try:
            raw = json.loads(APPS_CACHE_PATH.read_text(encoding="utf-8"))
            with self._lock:
                self._entries = [AppEntry(**item) for item in raw]
        except Exception as exc:
            log.debug("Failed loading apps cache: %s", exc)

    def refresh(self) -> dict[str, int]:
        start = _scan_start_apps()
        steam = _scan_steam_apps()
        epic = _scan_epic_apps()

        combined: list[AppEntry] = []
        seen: set[tuple[str, str]] = set()
        for entry in steam + epic + start:
            key = (entry.name.lower(), entry.source)
            if key not in seen:
                seen.add(key)
                combined.append(entry)

        with self._lock:
            self._entries = combined

        try:
            APPS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            APPS_CACHE_PATH.write_text(
                json.dumps([asdict(e) for e in combined], indent=2),
                encoding="utf-8",
            )
        except Exception as exc:
            log.warning("Could not save apps cache: %s", exc)

        counts = {
            "total": len(combined),
            "start": len(start),
            "steam": len(steam),
            "epic": len(epic),
        }
        log.info("App index refreshed: %s", counts)
        return counts

    def counts(self) -> dict[str, int]:
        with self._lock:
            entries = list(self._entries)
        return {
            "total": len(entries),
            "start": sum(1 for e in entries if e.source == "start"),
            "steam": sum(1 for e in entries if e.source == "steam"),
            "epic": sum(1 for e in entries if e.source == "epic"),
        }

    def find(self, query: str) -> AppEntry | None:
        with self._lock:
            entries = list(self._entries)
        return match_app(query, entries)


_APP_INDEX = AppIndex()


def get_app_index() -> AppIndex:
    return _APP_INDEX


def rescan_apps() -> dict[str, int]:
    return _APP_INDEX.refresh()


def _launch_entry(entry: AppEntry) -> None:
    if entry.source == "start":
        subprocess.Popen(["explorer.exe", entry.launch_target])
    else:
        os.startfile(entry.launch_target)


def open_app(name: str) -> str:
    query = (name or "").strip()
    if not query:
        return "Please tell me which app to open."

    entry = _APP_INDEX.find(query)
    if entry is None:
        # Refresh once if index was empty
        if _APP_INDEX.counts()["total"] == 0:
            _APP_INDEX.refresh()
            entry = _APP_INDEX.find(query)

    if entry is not None:
        try:
            _launch_entry(entry)
            return f"Opening {entry.name}."
        except Exception as exc:
            log.warning("Failed launching %s (%s): %s", entry.name, entry.launch_target, exc)

    alias = _COMMON_ALIASES.get(query.lower())
    if alias:
        pretty, target = alias
        try:
            if target.endswith(":"):
                os.startfile(target)
            else:
                subprocess.Popen(target, shell=True)
            return f"Opening {pretty}."
        except Exception as exc:
            log.warning("Alias launch failed for %s: %s", query, exc)

    return f"I couldn't find an app called {query}."


def _visible_windows_by_pid() -> dict[int, list[str]]:
    titles: dict[int, list[str]] = {}
    user32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            titles.setdefault(pid.value, []).append(title)
        return True

    try:
        user32.EnumWindows(enum_proc(callback), 0)
    except Exception as exc:
        log.debug("EnumWindows failed: %s", exc)
    return titles


def close_app(name: str) -> str:
    query = (name or "").strip()
    if not query:
        return "Please tell me which app to close."

    win_titles = _visible_windows_by_pid()
    candidates: list[tuple[str, psutil.Process]] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").strip()
            if not pname:
                continue
            stem = pname[:-4] if pname.lower().endswith(".exe") else pname
            if stem.lower() in _PROTECTED_PROCS:
                continue
            candidates.append((stem, proc))
            for title in win_titles.get(proc.info["pid"], []):
                candidates.append((title, proc))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not candidates:
        return f"I couldn't find {query} running."

    labels = {i: label for i, (label, _) in enumerate(candidates)}
    best = process.extractOne(
        query,
        labels,
        scorer=fuzz.WRatio,
        processor=utils.default_process,
        score_cutoff=75,
    )
    if best is None:
        return f"I couldn't find {query} running."

    _, _, best_idx = best
    matched_label, target_proc = candidates[best_idx]
    target_name = (target_proc.name() or "").lower()

    terminated = 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            stem = pname[:-4] if pname.endswith(".exe") else pname
            if stem in _PROTECTED_PROCS:
                continue
            if pname == target_name:
                proc.terminate()
                terminated += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if terminated > 0:
        clean_name = matched_label[:-4] if matched_label.lower().endswith(".exe") else matched_label
        return f"Closed {clean_name}."
    return f"I couldn't close {query}."


def list_running_apps() -> str:
    win_titles = _visible_windows_by_pid()
    names: list[str] = []
    seen: set[str] = set()
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pid = proc.info["pid"]
            if pid not in win_titles:
                continue
            pname = (proc.info.get("name") or "").strip()
            stem = pname[:-4] if pname.lower().endswith(".exe") else pname
            if stem.lower() in _PROTECTED_PROCS:
                continue
            key = stem.lower()
            if key not in seen:
                seen.add(key)
                names.append(stem)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not names:
        return "No user apps appear to be open."
    shown = ", ".join(sorted(names)[:10])
    return f"Open apps: {shown}."
