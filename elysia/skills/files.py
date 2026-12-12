from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
import time

from rapidfuzz import fuzz

log = logging.getLogger(__name__)


def _user_folder_map() -> dict[str, Path]:
    home = Path.home()
    return {
        "desktop": home / "Desktop",
        "documents": home / "Documents",
        "downloads": home / "Downloads",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "videos": home / "Videos",
    }


def open_folder(name: str) -> str:
    raw = (name or "").strip()
    if not raw:
        return "Please tell me which folder to open."

    folders = _user_folder_map()
    target = folders.get(raw.lower())
    if target is None:
        candidate = Path(os.path.expandvars(os.path.expanduser(raw)))
        if candidate.exists():
            target = candidate

    if target is None or not target.exists():
        return f"I couldn't find the folder {raw}."

    os.startfile(str(target))
    return f"Opening {target.name}."


def find_file(name: str) -> str:
    query = (name or "").strip()
    if not query:
        return "Please tell me which file to find."

    roots = [p for p in _user_folder_map().values() if p.is_dir()]
    deadline = time.monotonic() + 3.0
    max_depth = 5
    matches: list[tuple[float, Path]] = []

    for root in roots:
        if time.monotonic() >= deadline:
            break
        root_parts = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            if time.monotonic() >= deadline:
                break
            cur = Path(dirpath)
            depth = len(cur.parts) - root_parts
            if depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]

            for fname in filenames:
                if fname.startswith("."):
                    continue
                stem = Path(fname).stem
                score = max(
                    fuzz.WRatio(query.lower(), fname.lower()),
                    fuzz.WRatio(query.lower(), stem.lower()),
                )
                if score >= 72:
                    matches.append((score, cur / fname))

    if not matches:
        return f"I couldn't find a file matching {query}."

    matches.sort(key=lambda item: item[0], reverse=True)
    best_score, best_path = matches[0]
    close_matches = [p for s, p in matches if s >= best_score - 5]

    if len(close_matches) > 1:
        subprocess.Popen(["explorer", f"/select,{best_path}"])
        return f"Found multiple matches; showing {best_path.name} in Explorer."

    os.startfile(str(best_path))
    return f"Opening {best_path.name}."
