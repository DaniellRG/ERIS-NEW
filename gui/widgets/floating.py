# -*- coding: utf-8 -*-
"""
gui/widgets/floating.py — ERIS's small always-on-top orb.

FloatingOrb: frameless, always on top, draggable; one click unfolds four
petals (chat, mute, files, terminal), a double click opens the main window,
and outside the orb clicks pass through to what is below it.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient, QRegion
from PyQt6.QtWidgets import QApplication, QWidget

from gui.styles import C


class FloatingOrb(QWidget):
    """Small orb always on top of everything (games, videos, work).

    Drag it anywhere. One click unfolds four petals around it (chat, mute,
    files, terminal); another click, or leaving it with the mouse, folds them.
    A double click opens the main window. Outside the orb (and the open
    petals) clicks pass through to whatever is below it.
    """

    PETALS = {"chat": "\U0001F4AC", "mute": "\U0001F3A4", "files": "\U0001F4CE", "terminal": "\u2328"}
    # centre angle of each petal in degrees (0 = right, counter-clockwise)
    _ANGLES = {"mute": 45, "chat": 135, "files": 225, "terminal": 315}
    _SPAN = 70          # degrees each petal covers
    _GAP = 6            # pixels between orb and petals
    _DEPTH = 40         # petal thickness when fully open
    _ORB = 92           # orb diameter
    _LEAVE_MS = 1200    # fold this long after the mouse leaves

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        side = 2 * (self._ORB // 2 + self._GAP + self._DEPTH + 8)
        self.setFixedSize(side, side)

        self._state = "IDLE"
        self._level = 0.0
        self._color = QColor(C.PRI)
        self._phase = 0.0
        self._progress = 0.0
        self._target = 0.0
        self._hover = None
        self._drag_pos = None
        self._drag_start = None
        self._visible = False
        self._placed = False
        self.show_main_callback = None
        self.petal_callback = None

        self._anim = QTimer(self)
        self._anim.setInterval(33)
        self._anim.timeout.connect(self._tick)
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(QApplication.doubleClickInterval())
        self._click_timer.timeout.connect(self.toggle_petals)
        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(self._LEAVE_MS)
        self._leave_timer.timeout.connect(self._on_leave_timeout)
        self._update_mask()

    # ── geometry ──────────────────────────────────────────────────────────
    def orb_diameter(self) -> int:
        return self._ORB

    def _center(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def on_orb(self, pos) -> bool:
        c = self._center()
        return math.hypot(pos.x() - c.x(), pos.y() - c.y()) <= self._ORB / 2

    def _ring(self):
        inner = self._ORB / 2 + self._GAP
        return inner, inner + self._DEPTH * self._progress

    def petal_at(self, pos):
        if self._progress < 0.6:
            return None
        c = self._center()
        dx, dy = pos.x() - c.x(), c.y() - pos.y()
        dist = math.hypot(dx, dy)
        inner, outer = self._ring()
        if not inner <= dist <= outer:
            return None
        angle = math.degrees(math.atan2(dy, dx)) % 360
        for name, mid in self._ANGLES.items():
            if abs((angle - mid + 180) % 360 - 180) <= self._SPAN / 2:
                return name
        return None

    def _update_mask(self):
        c = self._center()
        if self._progress > 0:
            r = int(self._ring()[1]) + 2
        else:
            r = self._ORB // 2 + 2
        self.setMask(QRegion(int(c.x()) - r, int(c.y()) - r, 2 * r, 2 * r, QRegion.RegionType.Ellipse))

    # ── petals ────────────────────────────────────────────────────────────
    @property
    def expanded(self) -> bool:
        return self._target > 0

    def toggle_petals(self):
        self._target = 0.0 if self.expanded else 1.0
        self._anim.start()

    def _set_progress(self, value: float):
        self._progress = self._target = max(0.0, min(1.0, value))
        self._update_mask()
        self.update()

    def _on_leave_timeout(self):
        if self.expanded:
            self._target = 0.0
            self._anim.start()

    def petal_icon(self, name: str) -> str:
        if name == "mute" and self._state == "MUTED":
            return "\U0001F507"
        return self.PETALS[name]

    def activate_at(self, pos):
        name = self.petal_at(pos)
        if name and self.petal_callback:
            self.petal_callback(name)
        return name

    def open_main(self):
        if self.show_main_callback:
            self.show_main_callback()

    # ── mouse ─────────────────────────────────────────────────────────────
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = e.globalPosition().toPoint()
        elif e.button() == Qt.MouseButton.RightButton:
            self.open_main()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(e.globalPosition().toPoint() - self._drag_pos)
            self._placed = True
            return
        hover = self.petal_at(e.position())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            moved = (e.globalPosition().toPoint() - self._drag_start).manhattanLength()
            if moved < 10:
                if self.on_orb(e.position()):
                    self._click_timer.start()  # a double click cancels it
                else:
                    self.activate_at(e.position())
        self._drag_pos = None
        self._drag_start = None

    def mouseDoubleClickEvent(self, e):
        if self.on_orb(e.position()):
            self._click_timer.stop()
            self.open_main()

    def enterEvent(self, e):
        self._leave_timer.stop()

    def leaveEvent(self, e):
        self._hover = None
        if self.expanded:
            self._leave_timer.start()
        self.update()

    # ── state from ERIS ───────────────────────────────────────────────────
    def set_state(self, state: str):
        self._state = state
        self.update()

    def set_audio_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level or 0.0)))

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        try:
            color = QColor(hex_color)
            if color.isValid():
                self._color = color
        except Exception:
            pass

    # ── animation and painting ────────────────────────────────────────────
    def _tick(self):
        self._phase += 0.08
        if self._progress != self._target:
            step = 0.18 if self._target > self._progress else -0.22
            self._progress = max(0.0, min(1.0, self._progress + step))
            if (step > 0 and self._progress >= self._target) or (step < 0 and self._progress <= self._target):
                self._progress = self._target
            self._update_mask()
        self._level *= 0.9
        self.update()

    def showEvent(self, e):
        self._anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._anim.stop()
        super().hideEvent(e)

    def _state_color(self) -> QColor:
        if self._state == "MUTED":
            return QColor(110, 110, 120)
        if self._state == "ERROR":
            return QColor(220, 60, 60)
        return QColor(self._color)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._center()
        base = self._state_color()
        if self._progress > 0:
            self._paint_petals(p, c, base)
        pulse = 0.5 + 0.5 * math.sin(self._phase)
        r = self._ORB / 2
        if self._state == "SPEAKING":
            r *= 1.0 + 0.08 * self._level + 0.02 * pulse
        elif self._state == "LISTENING":
            r *= 1.0 + 0.05 * self._level
        else:
            r *= 0.97 + 0.03 * pulse
        halo = QRadialGradient(c, r * 1.15)
        glow = QColor(base)
        glow.setAlpha(int(70 + 60 * pulse))
        halo.setColorAt(0.7, glow)
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(c, r * 1.15, r * 1.15)
        core = QRadialGradient(QPointF(c.x() - r * 0.3, c.y() - r * 0.3), r * 1.3)
        core.setColorAt(0.0, base.lighter(170))
        core.setColorAt(0.55, base)
        core.setColorAt(1.0, base.darker(260))
        p.setBrush(QBrush(core))
        p.drawEllipse(c, r * 0.9, r * 0.9)
        if self._state == "THINKING":
            pen = QPen(base.lighter(180), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
            p.drawArc(box, int(-self._phase * 400) % (360 * 16), 100 * 16)
        p.end()

    def _paint_petals(self, p: QPainter, c: QPointF, base: QColor):
        inner, outer = self._ring()
        alpha = int(230 * self._progress)
        font = QFont("Segoe UI Emoji", max(8, int(15 * self._progress)))
        for name, mid in self._ANGLES.items():
            start = mid - self._SPAN / 2
            path = QPainterPath()
            path.arcMoveTo(QRectF(c.x() - outer, c.y() - outer, 2 * outer, 2 * outer), start)
            path.arcTo(QRectF(c.x() - outer, c.y() - outer, 2 * outer, 2 * outer), start, self._SPAN)
            path.arcTo(QRectF(c.x() - inner, c.y() - inner, 2 * inner, 2 * inner), start + self._SPAN, -self._SPAN)
            path.closeSubpath()
            fill = QColor(base.darker(150) if name != self._hover else base)
            fill.setAlpha(alpha)
            p.setPen(QPen(QColor(255, 255, 255, int(90 * self._progress)), 1))
            p.setBrush(fill)
            p.drawPath(path)
            mid_r = (inner + outer) / 2
            x = c.x() + mid_r * math.cos(math.radians(mid))
            y = c.y() - mid_r * math.sin(math.radians(mid))
            p.setFont(font)
            p.setPen(QColor(255, 255, 255, alpha))
            p.drawText(QRectF(x - 14, y - 14, 28, 28), Qt.AlignmentFlag.AlignCenter, self.petal_icon(name))

    # ── show / hide ───────────────────────────────────────────────────────
    def show_float(self):
        self._visible = True
        if not self._placed:
            screen = QApplication.primaryScreen().availableGeometry()
            self.move(screen.right() - self.width() - 20, screen.top() + screen.height() // 3)
            self._placed = True
        self.show()
        self.raise_()

    def hide_float(self):
        self._visible = False
        self.hide()
