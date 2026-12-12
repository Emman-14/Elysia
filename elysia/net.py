from __future__ import annotations

import socket
import threading
import time

_CACHE_TTL_S = 10.0
_lock = threading.Lock()
_cached_result: bool | None = None
_cached_at: float = 0.0


def _probe(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def is_online(force: bool = False) -> bool:
    """Return True if internet connectivity is available, cached for 10 seconds."""
    global _cached_result, _cached_at
    now = time.monotonic()
    with _lock:
        if not force and _cached_result is not None and (now - _cached_at) < _CACHE_TTL_S:
            return _cached_result

    online = _probe("api.spotify.com", 443, timeout=1.5) or _probe("1.1.1.1", 53, timeout=1.5)
    with _lock:
        _cached_result = online
        _cached_at = time.monotonic()
    return online
