from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from elysia.config import DEFAULT_CONFIG_PATH, PROJECT_ROOT

log = logging.getLogger(__name__)


def _startup_shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Elysia.lnk"


def is_startup_enabled() -> bool:
    return _startup_shortcut_path().exists()


def set_startup_enabled(enabled: bool) -> bool:
    shortcut_path = _startup_shortcut_path()
    if not enabled:
        if shortcut_path.exists():
            shortcut_path.unlink()
        return False

    try:
        import win32com.client

        shortcut_path.parent.mkdir(parents=True, exist_ok=True)
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortcut(str(shortcut_path))
        shortcut.TargetPath = str(PROJECT_ROOT / "run_hidden.vbs")
        shortcut.WorkingDirectory = str(PROJECT_ROOT)
        shortcut.Description = "Elysia Voice Assistant"
        shortcut.Save()
        return True
    except Exception as exc:
        log.error("Failed to create startup shortcut: %s", exc)
        return is_startup_enabled()


def _create_tray_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing, True)

    grad = QLinearGradient(6, 6, 58, 58)
    grad.setColorAt(0.0, QColor("#FF6FD8"))
    grad.setColorAt(0.5, QColor("#7B5CFF"))
    grad.setColorAt(1.0, QColor("#3FD0FF"))

    painter.setPen(Qt.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(6, 6, 52, 52)

    painter.setBrush(QColor(255, 255, 255, 90))
    painter.drawEllipse(18, 16, 16, 16)
    painter.end()
    return QIcon(pix)


class ElysiaTray(QSystemTrayIcon):
    """System tray icon and control menu for Elysia."""

    def __init__(
        self,
        on_toggle_pause: Callable[[], bool],
        on_show_popup: Callable[[], None],
        on_rescan_apps: Callable[[], None],
        on_sync_spotify: Callable[[], None],
        on_quit: Callable[[], None],
        parent=None,
    ) -> None:
        super().__init__(_create_tray_icon(), parent)
        self.setToolTip("Elysia Voice Assistant")

        self._on_toggle_pause = on_toggle_pause
        self._on_show_popup = on_show_popup
        self._on_rescan_apps = on_rescan_apps
        self._on_sync_spotify = on_sync_spotify
        self._on_quit = on_quit

        menu = QMenu()

        self.pause_action = QAction("Pause listening", menu)
        self.pause_action.triggered.connect(self._handle_pause)
        menu.addAction(self.pause_action)

        show_action = QAction("Show Elysia", menu)
        show_action.triggered.connect(self._on_show_popup)
        menu.addAction(show_action)

        menu.addSeparator()

        rescan_action = QAction("Rescan apps", menu)
        rescan_action.triggered.connect(self._on_rescan_apps)
        menu.addAction(rescan_action)

        sync_action = QAction("Sync Spotify library", menu)
        sync_action.triggered.connect(self._on_sync_spotify)
        menu.addAction(sync_action)

        config_action = QAction("Open config", menu)
        config_action.triggered.connect(self._open_config)
        menu.addAction(config_action)

        self.startup_action = QAction("Start with Windows", menu)
        self.startup_action.setCheckable(True)
        self.startup_action.setChecked(is_startup_enabled())
        self.startup_action.triggered.connect(self._toggle_startup)
        menu.addAction(self.startup_action)

        menu.addSeparator()

        quit_action = QAction("Quit", menu)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._on_show_popup()

    def _handle_pause(self) -> None:
        paused = self._on_toggle_pause()
        self.pause_action.setText("Resume listening" if paused else "Pause listening")

    def _open_config(self) -> None:
        try:
            os.startfile(str(DEFAULT_CONFIG_PATH))
        except Exception as exc:
            log.warning("Could not open config.yaml: %s", exc)

    def _toggle_startup(self, checked: bool) -> None:
        actual = set_startup_enabled(checked)
        self.startup_action.setChecked(actual)
