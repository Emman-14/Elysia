from __future__ import annotations

import math
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

PINK = QColor("#FF6FD8")
VIOLET = QColor("#7B5CFF")
CYAN = QColor("#3FD0FF")
ERROR_RED = QColor("#FF4D6D")


class OrbWidget(QWidget):
    """Animated 72 px gradient orb reflecting Elysia's live state."""

    def __init__(self, parent: QWidget | None = None, size: int = 72) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._state = "idle"
        self._level = 0.0
        self._smooth_level = 0.0
        self._phase = 0.0
        self._angle = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 fps
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        self._phase += 0.075
        if self._state == "thinking":
            self._angle = (self._angle + 5.5) % 360.0
        else:
            self._angle = (self._angle + 1.1) % 360.0
        self._smooth_level += (self._level - self._smooth_level) * 0.28
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        center = QPointF(cx, cy)

        is_err = self._state == "error"
        c_primary = ERROR_RED if is_err else PINK
        c_mid = QColor("#B5174E") if is_err else VIOLET
        c_accent = QColor("#FF8FA3") if is_err else CYAN

        # Base orb radius modulation
        breathe = 0.05 * math.sin(self._phase)
        if self._state == "listening":
            scale = 0.92 + 0.22 * self._smooth_level + 0.03 * math.sin(self._phase * 1.4)
        elif self._state == "speaking":
            scale = 0.95 + 0.24 * self._smooth_level
        elif self._state == "thinking":
            scale = 0.96 + 0.04 * math.sin(self._phase * 2.0)
        else:
            scale = 0.92 + breathe

        base_r = min(w, h) * 0.29 * scale

        # Outer ambient glow
        glow_r = base_r * (1.85 + 0.45 * self._smooth_level)
        glow = QRadialGradient(center, glow_r)
        glow_c1 = QColor(c_mid)
        glow_c1.setAlpha(115 if self._state in ("listening", "speaking") else 75)
        glow_c2 = QColor(c_accent)
        glow_c2.setAlpha(0)
        glow.setColorAt(0.0, glow_c1)
        glow.setColorAt(1.0, glow_c2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, glow_r, glow_r)

        # Listening: 3 wavy concentric rings
        if self._state == "listening":
            for idx in range(3):
                ring_r = base_r * (1.18 + idx * 0.22) + self._smooth_level * (5.0 + idx * 2.0)
                path = QPainterPath()
                steps = 48
                amp = (1.2 + self._smooth_level * 3.5) * (1.0 - idx * 0.15)
                freq = 5 + idx
                phase_off = self._phase * (1.4 + idx * 0.4) + idx * 1.1
                for s in range(steps + 1):
                    theta = (2.0 * math.pi * s) / steps
                    r = ring_r + amp * math.sin(freq * theta + phase_off)
                    px = cx + r * math.cos(theta)
                    py = cy + r * math.sin(theta)
                    if s == 0:
                        path.moveTo(px, py)
                    else:
                        path.lineTo(px, py)
                ring_color = QColor(CYAN if idx % 2 == 0 else PINK)
                ring_color.setAlpha(max(35, 130 - idx * 35))
                painter.setPen(QPen(ring_color, 1.3))
                painter.setBrush(Qt.NoBrush)
                painter.drawPath(path)

        # Main orb body: rotating conical gradient + inner highlight
        conical = QConicalGradient(center, self._angle)
        conical.setColorAt(0.0, c_primary)
        conical.setColorAt(0.35, c_mid)
        conical.setColorAt(0.7, c_accent)
        conical.setColorAt(1.0, c_primary)

        painter.setPen(Qt.NoPen)
        painter.setBrush(conical)
        painter.drawEllipse(center, base_r, base_r)

        # Specular glass highlight on upper-left
        highlight_center = QPointF(cx - base_r * 0.28, cy - base_r * 0.28)
        hl = QRadialGradient(highlight_center, base_r * 0.85)
        hl.setColorAt(0.0, QColor(255, 255, 255, 165))
        hl.setColorAt(0.45, QColor(255, 255, 255, 45))
        hl.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(hl)
        painter.drawEllipse(QRectF(cx - base_r, cy - base_r, base_r * 2.0, base_r * 2.0))
