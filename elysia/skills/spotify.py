from __future__ import annotations

import ctypes
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
import urllib.parse

import psutil
from rapidfuzz import fuzz, process, utils
import spotipy
from spotipy.exceptions import SpotifyException
from spotipy.oauth2 import SpotifyPKCE

from elysia import net
from elysia.config import DATA_DIR, SpotifyConfig

log = logging.getLogger(__name__)

LIBRARY_CACHE_PATH = DATA_DIR / "spotify_library.json"
TOKEN_CACHE_PATH = DATA_DIR / ".spotify_token"
SPOTIFY_SCOPES = (
    "user-read-playback-state "
    "user-modify-playback-state "
    "user-read-currently-playing "
    "user-library-read "
    "playlist-read-private"
)

_warned_no_api = False
_library_lock = threading.Lock()

_TRAILING_SPOTIFY_RE = re.compile(r"\s+(?:on|in|from)\s+spotify$", re.IGNORECASE)
_LEADING_PLAY_RE = re.compile(r"^(?:please\s+)?play\s+", re.IGNORECASE)
_LEADING_KIND_PREFIXES: list[tuple[re.Pattern[str], str | None]] = [
    (re.compile(r"^(?:the\s+)?album\s+(?:called\s+|named\s+)?", re.IGNORECASE), "album"),
    (re.compile(r"^(?:the\s+)?playlist\s+(?:called\s+|named\s+)?", re.IGNORECASE), "playlist"),
    (re.compile(r"^(?:the\s+)?artist\s+", re.IGNORECASE), "artist"),
    (re.compile(r"^(?:the\s+|a\s+)?(?:song|track)\s+(?:called\s+|named\s+)?", re.IGNORECASE), "track"),
]


def dedupe_repeated_phrase(text: str) -> str:
    """Collapse an exact repeated phrase (e.g. 'play X play X' -> 'play X')."""
    words = text.split()
    if len(words) >= 4 and len(words) % 2 == 0:
        half = len(words) // 2
        if [w.lower().strip(",.!?") for w in words[:half]] == [w.lower().strip(",.!?") for w in words[half:]]:
            return " ".join(words[:half])
    return text


def clean_music_query(query: str, kind: str = "track") -> tuple[str, str]:
    """Strip filler words like 'the song' or 'on Spotify' and infer the Spotify item kind."""
    q = (query or "").strip().strip("\"'").rstrip(".!?").strip()
    q = dedupe_repeated_phrase(q)
    q = _LEADING_PLAY_RE.sub("", q).strip()
    q = _TRAILING_SPOTIFY_RE.sub("", q).strip()
    inferred_kind = kind or "track"
    for pattern, mapped_kind in _LEADING_KIND_PREFIXES:
        m = pattern.match(q)
        if m:
            rest = q[m.end() :].strip()
            if rest:
                q = rest
                if mapped_kind:
                    inferred_kind = mapped_kind
            break
    q = dedupe_repeated_phrase(q)
    q = q.strip("\"'").rstrip(".!?").strip()
    return q, inferred_kind


def _is_spotify_running() -> bool:
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info.get("name") or "").lower() == "spotify.exe":
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def ensure_desktop_running(timeout_s: float = 10.0) -> bool:
    if _is_spotify_running():
        return True
    try:
        os.startfile("spotify:")
    except Exception as exc:
        log.warning("Could not launch Spotify URI: %s", exc)
        return False

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _is_spotify_running():
            time.sleep(1.0)
            return True
        time.sleep(0.4)
    return _is_spotify_running()


def _create_spotify_client(cfg: SpotifyConfig) -> spotipy.Spotify | None:
    if not (cfg.client_id or "").strip():
        return None
    TOKEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    auth_manager = SpotifyPKCE(
        client_id=cfg.client_id.strip(),
        redirect_uri=cfg.redirect_uri,
        scope=SPOTIFY_SCOPES,
        cache_path=str(TOKEN_CACHE_PATH),
        open_browser=True,
    )
    return spotipy.Spotify(auth_manager=auth_manager)


def _is_in_your_library(elem) -> bool:
    """Return True if elem is inside the Spotify 'Your Library' sidebar DataGrid."""
    cur = elem
    for _ in range(7):
        try:
            cur = cur.parent()
        except Exception:
            break
        if cur is None:
            break
        try:
            ctype = cur.element_info.control_type
            wtext = (cur.window_text() or "").strip().lower()
            if ctype == "DataGrid" and wtext == "your library":
                return True
        except Exception:
            continue
    return False


def _find_search_combobox(win):
    try:
        for cb in win.descendants(control_type="ComboBox"):
            try:
                if _is_in_your_library(cb):
                    continue
                txt = (cb.window_text() or "").strip().lower()
                if txt.startswith("recents"):
                    continue
                return cb
            except Exception:
                continue
    except Exception:
        pass
    return None


def _search_heading_matches(win, query: str) -> bool:
    """Return True only if Spotify is actively showing search results matching query."""
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9']+", query) if len(t) >= 2]
    if not tokens:
        return True
    try:
        for ctype in ("Document", "Group"):
            for elem in win.descendants(control_type=ctype):
                txt = (elem.window_text() or "").strip()
                low = txt.lower()
                if not low.startswith("search for "):
                    continue
                heading = low[len("search for ") :]
                if "|" in heading:
                    heading = heading.split("|", 1)[0]
                heading_clean = heading.replace("+", " ").strip()
                if all(tok in heading_clean for tok in tokens):
                    return True
                if fuzz.token_set_ratio(query, heading_clean, processor=utils.default_process) >= 70:
                    return True
                return False

        # Fallback: check search ComboBox text if Document title switched to playing track
        cb = _find_search_combobox(win)
        if cb is not None:
            cb_text = (cb.window_text() or "").replace("+", " ").strip().lower()
            if cb_text and (
                all(tok in cb_text for tok in tokens)
                or fuzz.token_set_ratio(query, cb_text, processor=utils.default_process) >= 70
            ):
                for dg in win.descendants(control_type="DataGrid"):
                    if (dg.window_text() or "").strip().lower() == "search results":
                        return True
    except Exception:
        pass
    return False


def _find_play_button(win, track_name: str, search_mode: bool = False):
    """Find the best matching Play button inside Spotify's main content area."""
    container = None
    if search_mode:
        try:
            for dg in win.descendants(control_type="DataGrid"):
                if (dg.window_text() or "").strip().lower() == "search results":
                    container = dg
                    break
        except Exception:
            container = None
        if container is None:
            return None

    try:
        buttons = (
            container.descendants(control_type="Button")
            if container is not None
            else win.descendants(control_type="Button")
        )
    except Exception:
        return None

    candidates = []
    for btn in buttons:
        try:
            if search_mode and not btn.is_visible():
                continue
            label = (btn.window_text() or "").strip()
            low = label.lower()
            title_part = ""
            if low.startswith("play "):
                title_part = label[5:].strip()
            elif search_mode and low == "play":
                try:
                    gp = btn.parent().parent()
                    title_part = (gp.window_text() or "").strip() if gp is not None else ""
                except Exception:
                    title_part = ""
            else:
                continue

            if not search_mode and _is_in_your_library(btn):
                continue
            if title_part:
                candidates.append((title_part, btn))
        except Exception:
            continue

    if not candidates:
        return None

    if track_name:
        titles = {i: title for i, (title, _) in enumerate(candidates)}
        cutoff = 65 if search_mode else 70
        best = process.extractOne(
            track_name,
            titles,
            scorer=fuzz.token_set_ratio,
            processor=utils.default_process,
            score_cutoff=cutoff,
        )
        if best is not None:
            _, _, idx = best
            return candidates[idx][1]

    if search_mode:
        return candidates[0][1]
    return None


def _ui_play_track(track_name: str, track_uri: str | None = None, search_mode: bool = False) -> bool:
    """Focus Spotify desktop window and trigger playback on the matching track via UIA."""
    try:
        from pywinauto import Desktop
        from pywinauto.keyboard import send_keys
    except Exception as exc:
        log.warning("pywinauto unavailable: %s", exc)
        return False

    target = (track_name or "").strip()
    start_time = time.monotonic()
    deadline = start_time + 8.0
    win = None

    while time.monotonic() < deadline:
        try:
            spotify_pids = [
                p.info["pid"]
                for p in psutil.process_iter(["pid", "name"])
                if (p.info.get("name") or "").lower() == "spotify.exe"
            ]
            if not spotify_pids:
                time.sleep(0.35)
                continue
            desktop = Desktop(backend="uia")
            win = None
            for w in desktop.windows():
                if w.process_id() in spotify_pids and w.is_visible():
                    win = w
                    break
            if win is None:
                time.sleep(0.35)
                continue

            if search_mode and not _search_heading_matches(win, target):
                time.sleep(0.35)
                continue

            btn = _find_play_button(win, target, search_mode=search_mode)
            if btn is not None:
                try:
                    log.info("Spotify UIA invoking button: %r", btn.window_text())
                except Exception:
                    pass
                try:
                    btn.invoke()
                    return True
                except Exception as exc:
                    log.debug("Button.invoke() failed (%s); checking foreground before click_input", exc)
                    win.set_focus()
                    if ctypes.windll.user32.GetForegroundWindow() == win.handle:
                        btn.click_input()
                        return True
        except Exception as exc:
            log.debug("UIA lookup attempt failed: %s", exc)
        time.sleep(0.35)

    # Secondary fallback for offline / album view: double-click matching item outside Your Library
    if not search_mode and win is not None and target:
        try:
            for elem in win.descendants():
                try:
                    name = (elem.window_text() or "").strip()
                    if name and target.lower() in name.lower() and not _is_in_your_library(elem):
                        elem.double_click_input()
                        return True
                except Exception:
                    continue
        except Exception as exc:
            log.debug("Secondary UIA double-click fallback failed: %s", exc)

    # Fallback: open track URI directly and press Enter
    if track_uri:
        try:
            os.startfile(track_uri)
            time.sleep(2.0)
            if win is not None:
                win.set_focus()
            send_keys("{ENTER}")
            return True
        except Exception as exc:
            log.warning("Track URI fallback failed: %s", exc)
    return False


def _load_library_cache() -> list[dict]:
    if not LIBRARY_CACHE_PATH.exists():
        return []
    try:
        with _library_lock:
            return json.loads(LIBRARY_CACHE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        log.warning("Failed reading Spotify library cache: %s", exc)
        return []


def _save_library_cache(items: list[dict]) -> None:
    LIBRARY_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _library_lock:
        LIBRARY_CACHE_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _extract_track_record(track: dict, album_override: dict | None = None) -> dict | None:
    if not track or not track.get("uri") or not track.get("name"):
        return None
    album = album_override or track.get("album") or {}
    album_uri = album.get("uri") or ""
    if not album_uri:
        return None
    artists = ", ".join(a.get("name", "") for a in (track.get("artists") or []) if a.get("name"))
    return {
        "name": track["name"],
        "artists": artists,
        "album": album.get("name", ""),
        "album_uri": album_uri,
        "track_uri": track["uri"],
        "track_number": int(track.get("track_number") or 0),
    }


def sync_library(cfg: SpotifyConfig) -> str:
    if not net.is_online():
        return "I'm offline right now, so I can't sync your Spotify library."
    sp = _create_spotify_client(cfg)
    if sp is None:
        return "Spotify Client ID isn't set in config.yaml yet."

    records_by_uri: dict[str, dict] = {}

    def _add(track: dict, album_override: dict | None = None) -> None:
        rec = _extract_track_record(track, album_override=album_override)
        if rec:
            records_by_uri[rec["track_uri"]] = rec

    try:
        # 1. Saved tracks
        results = sp.current_user_saved_tracks(limit=50)
        while results:
            for item in results.get("items") or []:
                _add(item.get("track") or {})
            results = sp.next(results) if results.get("next") else None

        # 2. Saved albums and their tracks
        albums_page = sp.current_user_saved_albums(limit=50)
        while albums_page:
            for item in albums_page.get("items") or []:
                album = item.get("album") or {}
                tracks_page = album.get("tracks") or {}
                while tracks_page:
                    for tr in tracks_page.get("items") or []:
                        _add(tr, album_override=album)
                    tracks_page = sp.next(tracks_page) if tracks_page.get("next") else None
            albums_page = sp.next(albums_page) if albums_page.get("next") else None

        # 3. User playlists
        playlists_page = sp.current_user_playlists(limit=50)
        while playlists_page:
            for pl in playlists_page.get("items") or []:
                pl_id = pl.get("id")
                if not pl_id:
                    continue
                items_page = sp.playlist_items(pl_id, limit=100)
                while items_page:
                    for item in items_page.get("items") or []:
                        _add(item.get("track") or {})
                    items_page = sp.next(items_page) if items_page.get("next") else None
            playlists_page = sp.next(playlists_page) if playlists_page.get("next") else None

        items = list(records_by_uri.values())
        _save_library_cache(items)
        log.info("Synced %d Spotify tracks to cache", len(items))
        return f"Synced {len(items)} songs from your Spotify library."
    except Exception as exc:
        log.warning("Spotify library sync failed: %s", exc)
        return "I couldn't sync your Spotify library right now."


def _pick_computer_device(sp: spotipy.Spotify, timeout_s: float = 10.0) -> str | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            devices = (sp.devices() or {}).get("devices") or []
            for dev in devices:
                if (dev.get("type") or "").lower() == "computer":
                    return dev.get("id")
            if devices:
                return devices[0].get("id")
        except Exception as exc:
            log.debug("devices() poll error: %s", exc)
        time.sleep(0.6)
    return None


def _play_online(query: str, kind: str, cfg: SpotifyConfig) -> str:
    global _warned_no_api
    sp = _create_spotify_client(cfg)
    if sp is None:
        ensure_desktop_running()
        os.startfile("spotify:search:" + urllib.parse.quote(query))
        time.sleep(1.0)
        played = _ui_play_track(query, search_mode=True)
        if played:
            return f"Playing {query} on Spotify."
        if not _warned_no_api:
            _warned_no_api = True
            return (
                f"I searched Spotify for {query}, but couldn't click play automatically. "
                "Adding a Spotify Client ID in config makes playback more reliable."
            )
        return f"I searched Spotify for {query}, but couldn't click play automatically."

    search_kind = kind if kind in {"track", "album", "playlist", "artist"} else "track"
    try:
        res = sp.search(q=query, type=search_kind, limit=5)
        items = ((res or {}).get(f"{search_kind}s") or {}).get("items") or []
        if not items:
            return f"I couldn't find {query} on Spotify."

        first = items[0]
        ensure_desktop_running()
        device_id = _pick_computer_device(sp, timeout_s=10.0)

        if search_kind == "track":
            album_uri = (first.get("album") or {}).get("uri")
            track_uri = first.get("uri")
            track_name = first.get("name", query)
            artists = ", ".join(a.get("name", "") for a in (first.get("artists") or []) if a.get("name"))
            try:
                if album_uri and track_uri:
                    sp.start_playback(
                        device_id=device_id,
                        context_uri=album_uri,
                        offset={"uri": track_uri},
                    )
                else:
                    sp.start_playback(device_id=device_id, uris=[track_uri])
                return f"Playing {track_name} by {artists}." if artists else f"Playing {track_name}."
            except SpotifyException as exc:
                log.warning("Spotify API playback failed (status %s); falling back to UIA", exc.http_status)
                if album_uri:
                    os.startfile(album_uri)
                    time.sleep(2.5)
                _ui_play_track(track_name, track_uri=track_uri)
                return f"Playing {track_name}."
            except Exception as exc:
                log.warning("Spotify start_playback failed (%s); falling back to UIA", exc)
                if album_uri:
                    os.startfile(album_uri)
                    time.sleep(2.5)
                _ui_play_track(track_name, track_uri=track_uri)
                return f"Playing {track_name}."
        else:
            ctx_uri = first.get("uri")
            title = first.get("name", query)
            try:
                sp.start_playback(device_id=device_id, context_uri=ctx_uri)
                return f"Playing {title} on Spotify."
            except Exception as exc:
                log.warning("Spotify context playback failed (%s); opening URI", exc)
                if ctx_uri:
                    os.startfile(ctx_uri)
                return f"Opening {title} on Spotify."
    except Exception as exc:
        log.warning("Spotify online search failed: %s", exc)
        return "I had trouble reaching Spotify."


def _play_offline(query: str) -> str:
    library = _load_library_cache()
    if not library:
        return "I can't find that song in your downloaded music."

    choices = {
        i: f"{item.get('name', '')} {item.get('artists', '')}".strip()
        for i, item in enumerate(library)
    }
    best = process.extractOne(
        query,
        choices,
        scorer=fuzz.token_set_ratio,
        processor=utils.default_process,
        score_cutoff=70,
    )
    if best is None:
        return "I can't find that song in your downloaded music."

    _, _, idx = best
    item = library[idx]
    track_name = item.get("name", query)
    album_name = item.get("album", "its album")
    album_uri = item.get("album_uri", "")
    track_uri = item.get("track_uri", "")

    ensure_desktop_running()
    if album_uri:
        os.startfile(album_uri)
        time.sleep(2.5)
    _ui_play_track(track_name, track_uri=track_uri)
    return f"Playing {track_name} from {album_name}."


def play_music(query: str, kind: str = "track", cfg: SpotifyConfig | None = None) -> str:
    q, clean_kind = clean_music_query(query, kind=kind)
    if not q:
        return "Please tell me what song or artist to play."

    spotify_cfg = cfg or SpotifyConfig()
    if net.is_online():
        return _play_online(q, kind=clean_kind, cfg=spotify_cfg)
    return _play_offline(q)
