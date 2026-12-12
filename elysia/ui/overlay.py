from __future__ import annotations

import ctypes
import logging

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from elysia.config import UIConfig
from elysia.ui.orb import OrbWidget

log = logging.getLogger(__name__)

_GWL_EXSTYLE = -20
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_TOOLWINDOW = 0x00000080
_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010


class GradientTitleLabel(QLabel):
    """Renders the Elysia header label with a pink -> violet -> cyan horizontal gradient."""

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setFont(self.font())

        grad = QLinearGradient(0, 0, max(60, self.width()), 0)
        grad.setColorAt(0.0, QColor("#FF6FD8"))
        grad.setColorAt(0.5, QColor("#7B5CFF"))
        grad.setColorAt(1.0, QColor("#3FD0FF"))

        painter.setPen(QPen(grad, 1.0))
        painter.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.text())


class ElysiaOverlay(QWidget):
    """Non-activating, always-on-top bottom-right glass popup card."""

    state_changed = Signal(str)
    transcript_changed = Signal(str)
    response_changed = Signal(str)
    level_changed = Signal(float)
    followup_changed = Signal(bool)
    show_requested = Signal()

    def __init__(self, cfg: UIConfig) -> None:
        super().__init__(None)
        self.cfg = cfg
        self._followup_active = False
        self._anim_group: QParallelAnimationGroup | None = None
        self._hide_anim: QPropertyAnimation | None = None

        self.setFixedSize(int(self.cfg.width), int(self.cfg.height))
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._build_ui()

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._fade_out)

        # Wire thread-safe Qt signals
        self.state_changed.connect(self._on_state)
        self.transcript_changed.connect(self._on_transcript)
        self.response_changed.connect(self._on_response)
        self.level_changed.connect(self.orb.set_level)
        self.followup_changed.connect(self._on_followup)
        self.show_requested.connect(self.show_popup)

        app = QGuiApplication.instance()
        if app is not None:
            app.primaryScreenChanged.connect(self._hook_screen)
            if app.primaryScreen() is not None:
                self._hook_screen(app.primaryScreen())

    def _hook_screen(self, screen) -> None:
        if screen is None:
            return
        try:
            screen.availableGeometryChanged.connect(lambda _g: self._reposition())
        except Exception:
            pass
        if self.isVisible():
            self._reposition()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 16, 12)
        root.setSpacing(12)

        self.orb = OrbWidget(self, size=56)
        root.addWidget(self.orb, 0, Qt.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        text_col.setContentsMargins(0, 1, 0, 1)

        self.title_label = GradientTitleLabel("Elysia", self)
        title_font = QFont("Segoe UI", 10, QFont.Bold)
        self.title_label.setFont(title_font)
        self.title_label.setFixedHeight(18)
        text_col.addWidget(self.title_label)

        self.transcript_label = QLabel("", self)
        t_font = QFont("Segoe UI", 8)
        t_font.setItalic(True)
        self.transcript_label.setFont(t_font)
        self.transcript_label.setStyleSheet("color: rgba(196, 194, 214, 215); background: transparent;")
        self.transcript_label.setWordWrap(False)
        text_col.addWidget(self.transcript_label)

        self.response_label = QLabel("Listening…", self)
        r_font = QFont("Segoe UI", 10)
        self.response_label.setFont(r_font)
        self.response_label.setStyleSheet("color: rgba(255, 255, 255, 245); background: transparent;")
        self.response_label.setWordWrap(True)
        self.response_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        text_col.addWidget(self.response_label, 1)

        root.addLayout(text_col, 1)

    def _target_pos(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QGuiApplication.screens()[0].availableGeometry()
        margin = int(self.cfg.margin)
        if self.cfg.corner == "bottom-left":
            x = geo.left() + margin
            y = geo.bottom() - self.height() - margin
        else:
            x = geo.right() - self.width() - margin
            y = geo.bottom() - self.height() - margin
        return QPoint(x, y)

    def _reposition(self) -> None:
        self.move(self._target_pos())

    def _apply_win32_noactivate_topmost(self) -> None:
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex_style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            user32.SetWindowLongW(
                hwnd,
                _GWL_EXSTYLE,
                ex_style | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW,
            )
            user32.SetWindowPos(
                hwnd,
                _HWND_TOPMOST,
                0,
                0,
                0,
                0,
                _SWP_NOACTIVATE | _SWP_NOMOVE | _SWP_NOSIZE,
            )
        except Exception as exc:
            log.debug("Win32 SetWindowPos/SetWindowLong failed: %s", exc)

    def show_popup(self) -> None:
        self._auto_hide_timer.stop()
        if self._hide_anim is not None:
            self._hide_anim.stop()

        end_pos = self._target_pos()
        was_visible = self.isVisible() and self.windowOpacity() > 0.8

        if not was_visible:
            start_pos = QPoint(end_pos.x(), end_pos.y() + 30)
            self.move(start_pos)
            self.setWindowOpacity(0.0)
            super().show()
            self._apply_win32_noactivate_topmost()

            pos_anim = QPropertyAnimation(self, b"pos", self)
            pos_anim.setDuration(220)
            pos_anim.setStartValue(start_pos)
            pos_anim.setEndValue(end_pos)
            pos_anim.setEasingCurve(QEasingCurve.OutCubic)

            op_anim = QPropertyAnimation(self, b"windowOpacity", self)
            op_anim.setDuration(220)
            op_anim.setStartValue(0.0)
            op_anim.setEndValue(1.0)
            op_anim.setEasingCurve(QEasingCurve.OutCubic)

            group = QParallelAnimationGroup(self)
            group.addAnimation(pos_anim)
            group.addAnimation(op_anim)
            self._anim_group = group
            group.start()
        else:
            self.move(end_pos)
            self._apply_win32_noactivate_topmost()

    def _fade_out(self) -> None:
        if self._followup_active or not self.isVisible():
            return
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(200)
        anim.setStartValue(self.windowOpacity())
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.InCubic)
        anim.finished.connect(self.hide)
        self._hide_anim = anim
        anim.start()

    def _schedule_auto_hide(self) -> None:
        if not self._followup_active and self.cfg.auto_hide_s > 0:
            self._auto_hide_timer.start(int(self.cfg.auto_hide_s * 1000))

    def _on_followup(self, active: bool) -> None:
        self._followup_active = active
        if active:
            self._auto_hide_timer.stop()
        else:
            self._schedule_auto_hide()

    def _on_state(self, state: str) -> None:
        self.orb.set_state(state)
        if state in ("listening", "thinking", "speaking", "error"):
            self._auto_hide_timer.stop()
            self.show_popup()
            if state == "listening":
                self.response_label.setText("Listening…")
            elif state == "thinking":
                self.response_label.setText("Thinking…")
        elif state == "idle":
            self._schedule_auto_hide()

    def _on_transcript(self, text: str) -> None:
        fm = QFontMetrics(self.transcript_label.font())
        elided = fm.elidedText(text.strip(), Qt.ElideRight, max(120, self.transcript_label.width()))
        self.transcript_label.setText(elided)

    def _on_response(self, text: str) -> None:
        clean = " ".join((text or "").strip().split())
        fm = QFontMetrics(self.response_label.font())
        avail_w = max(160, self.response_label.width() or (self.width() - 106))
        line_h = fm.lineSpacing()
        max_h = line_h * 3 + 2
        # Trim text progressively if it exceeds 3 wrapped lines
        shown = clean
        while shown and fm.boundingRect(0, 0, avail_w, 1000, Qt.TextWordWrap, shown).height() > max_h:
            shown = shown[:-4].rstrip() + "…"
            if len(shown) <= 4:
                break
        self.response_label.setText(shown)
        if clean:
            self.show_popup()

    def show_test_card(self) -> None:
        self.orb.set_state("idle")
        self._on_transcript("Hey Elysia")
        self._on_response("I'm ready whenever you need me.")
        self.show_popup()
        self._schedule_auto_hide()

    def mousePressEvent(self, _event) -> None:
        self._auto_hide_timer.stop()
        self.hide()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 22.0, 22.0)

        # Glass background
        painter.fillPath(path, QColor(18, 16, 28, 215))

        # 1 px soft gradient border
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(255, 111, 216, 210))
        grad.setColorAt(0.5, QColor(123, 92, 255, 200))
        grad.setColorAt(1.0, QColor(63, 208, 255, 210))

        painter.setPen(QPen(grad, 1.2))
        painter.drawPath(path)
