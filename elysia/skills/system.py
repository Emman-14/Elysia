from __future__ import annotations

import ctypes
from datetime import datetime
import logging
from pathlib import Path
import subprocess
import threading
import time
from typing import Callable

import screen_brightness_control as sbc

log = logging.getLogger(__name__)

_VK_LWIN = 0x5B
_VK_D = 0x44
_KEYEVENTF_KEYUP = 0x0002
_SCREENSHOT_DISPATCHER: Callable[[], str] | None = None


def set_screenshot_dispatcher(fn: Callable[[], str]) -> None:
    global _SCREENSHOT_DISPATCHER
    _SCREENSHOT_DISPATCHER = fn


def set_brightness(level: int) -> str:
    clamped = max(0, min(100, int(level)))
    try:
        sbc.set_brightness(clamped)
        return f"Brightness set to {clamped} percent."
    except Exception as exc:
        log.error("set_brightness failed: %s", exc)
        return "I couldn't adjust the screen brightness."


def lock_pc() -> str:
    try:
        ctypes.windll.user32.LockWorkStation()
        return "Locking your PC."
    except Exception as exc:
        log.error("lock_pc failed: %s", exc)
        return "I couldn't lock the PC."


def sleep_pc() -> str:
    try:
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        return "Putting your PC to sleep."
    except Exception as exc:
        log.error("sleep_pc failed: %s", exc)
        return "I couldn't put the PC to sleep."


def shutdown_pc() -> str:
    subprocess.Popen(["shutdown", "/s", "/t", "5"])
    return "Shutting down your PC in five seconds."


def restart_pc() -> str:
    subprocess.Popen(["shutdown", "/r", "/t", "5"])
    return "Restarting your PC in five seconds."


def sign_out() -> str:
    subprocess.Popen(["shutdown", "/l"])
    return "Signing out now."


def show_desktop() -> str:
    user32 = ctypes.windll.user32
    user32.keybd_event(_VK_LWIN, 0, 0, 0)
    user32.keybd_event(_VK_D, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(_VK_D, 0, _KEYEVENTF_KEYUP, 0)
    user32.keybd_event(_VK_LWIN, 0, _KEYEVENTF_KEYUP, 0)
    return "Showing the desktop."


def take_screenshot() -> str:
    if threading.current_thread() is not threading.main_thread() and _SCREENSHOT_DISPATCHER is not None:
        return _SCREENSHOT_DISPATCHER()
    try:
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is None:
            return "Screenshot requires the desktop UI to be running."
        screen = app.primaryScreen()
        if screen is None:
            return "No primary screen found."

        out_dir = Path.home() / "Pictures" / "Screenshots"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"Elysia_{stamp}.png"

        pixmap = screen.grabWindow(0)
        if pixmap.save(str(out_path), "PNG"):
            return f"Saved screenshot to {out_path.name}."
        return "I couldn't save the screenshot."
    except Exception as exc:
        log.error("take_screenshot failed: %s", exc)
        return "I couldn't take a screenshot."
