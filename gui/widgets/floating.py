# -*- coding: utf-8 -*-
"""
gui/widgets/floating.py — ERIS's small always-on-top orb.

FloatingOrb: frameless, always on top, draggable. It shows ERIS's own
particle orb (ParticleOrb, the same design as always); one click unfolds four
petals (chat, mute, files, terminal), a double click writes to her, the right
button opens her menu (look_menu.py), and outside the orb clicks pass through to what is below it.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import QApplication, QWidget

from gui.styles import C
from gui.widgets import float_place
from gui.widgets.orb import NoOrb, ParticleOrb, WebGLOrb


class FloatingOrb(QWidget):
    """Small orb always on top of everything (games, videos, work).

    Drag it anywhere. One click unfolds four petals around it (chat, mute,
    files, terminal); another click, or leaving it with the mouse, folds them.
    A double click writes to her, the right button opens her menu. Outside the orb (and the open
    petals) clicks pass through to whatever is below it.
    """

    PETALS = {"chat": "\U0001F4AC", "mute": "\U0001F3A4", "files": "\U0001F4CE", "terminal": "\u2328"}
    # centre angle of each petal in degrees (0 = right, counter-clockwise)
    _ANGLES = {"mute": 45, "chat": 135, "files": 225, "terminal": 315}
    _SPAN = 72          # degrees each petal covers (same as assets/sphere.html)
    _R = 80             # sphere radius in pixels
    _ORB = 2 * _R       # orb diameter (ERIS's usual particle sphere)
    _R_IN = 1.12        # petals start at this many radii (sphere.html R_IN)
    _R_OUT = 1.92       # and end here when fully open (sphere.html R_OUT)
    _LEAVE_MS = 1200    # fold this long after the mouse leaves

    def __init__(self, parent=None, asleep: bool = False):
        """``asleep``: the sphere itself is made the first time the orb is shown."""
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        side = 2 * int(self._R * self._R_OUT * 1.08 + 10)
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
        self._carried = False
        self.write_callback = self.menu_callback = None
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
        self._put_orb(NoOrb(self) if asleep else self._make_orb())
        self._update_mask()

    def _put_orb(self, orb):
        self._orb = orb
        side = self.width()
        self._orb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._orb.setMinimumSize(0, 0)
        if self._page_petals():
            self._orb.setGeometry(0, 0, side, side)  # the page draws the petals too
        else:
            offset = (side - self._ORB) // 2
            self._orb.setGeometry(offset, offset, self._ORB, self._ORB)

    def _wake(self):
        """The first time it is seen: the sphere takes the place that was kept for it."""
        kept = self._orb
        self._put_orb(self._make_orb())
        self._orb.set_state(kept._state)
        self._orb.show()
        kept.deleteLater()

    def _make_orb(self):
        """ERIS's usual particle sphere; the painted orb if Chromium fails."""
        try:
            return WebGLOrb(self, floating=True, radius=self._R)
        except Exception:
            return ParticleOrb(self)

    def _page_petals(self) -> bool:
        """True when the particle page draws the petals (same look as the
        big orb); the painted fallback orb gets petals painted here."""
        return hasattr(self._orb, "set_wheel")

    def _sync_wheel(self):
        if self._page_petals():
            self._orb.set_wheel(self.expanded, self._hover)

    # ── geometry ──────────────────────────────────────────────────────────
    def orb_diameter(self) -> int:
        return self._ORB

    def _center(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def on_orb(self, pos) -> bool:
        c = self._center()
        return math.hypot(pos.x() - c.x(), pos.y() - c.y()) <= self._R * 1.05

    def _ring(self):
        inner = self._R * self._R_IN
        return inner, inner + (self._R * self._R_OUT - inner) * self._progress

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
            r = int(self._ring()[1] * 1.08) + 4
        else:
            r = int(self._R * 1.15)
        float_place.cut(self, QRegion(int(c.x()) - r, int(c.y()) - r, 2 * r, 2 * r, QRegion.RegionType.Ellipse))

    # ── petals ────────────────────────────────────────────────────────────
    @property
    def expanded(self) -> bool:
        return self._target > 0

    def toggle_petals(self):
        self._target = 0.0 if self.expanded else 1.0
        self._hover = None
        self._anim.start()
        self._sync_wheel()

    def _set_progress(self, value: float):
        self._progress = self._target = max(0.0, min(1.0, value))
        self._update_mask()
        self._sync_wheel()
        self.update()

    def _on_leave_timeout(self):
        if self.expanded:
            self._target = 0.0
            self._hover = None
            self._anim.start()
            self._sync_wheel()

    def petal_icon(self, name: str) -> str:
        if name == "mute" and self._state == "MUTED":
            return "\U0001F507"
        return self.PETALS[name]

    def activate_at(self, pos):
        name = self.petal_at(pos)
        if name and self.petal_callback:
            self.petal_callback(name)
        return name

    def seen(self) -> QRect:
        """The sphere, without the room its petals take around it."""
        side = (self.width() - self._ORB) // 2
        return QRect(side, side, self._ORB, self._ORB)

    # ── mouse ─────────────────────────────────────────────────────────────
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = e.globalPosition().toPoint()
        elif e.button() == Qt.MouseButton.RightButton:
            if self.menu_callback:
                self.menu_callback(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            at = e.globalPosition().toPoint()
            if (at - self._drag_start).manhattanLength() >= 10 and float_place.system_carries(self):
                self._drag_pos = self._drag_start = None
                return
            self.move(at - self._drag_pos)
            self._carried = True
            return
        hover = self.petal_at(e.position())
        if hover != self._hover:
            self._hover = hover
            self._sync_wheel()
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            moved = (e.globalPosition().toPoint() - self._drag_start).manhattanLength()
            if moved < 10:
                if self.on_orb(e.position()):
                    self._click_timer.start()  # a double click cancels it
                else:
                    self.activate_at(e.position())
            if self._carried:
                self._carried = False
                float_place.keep(self, "orb", self.seen())
        self._drag_pos = None
        self._drag_start = None

    def mouseDoubleClickEvent(self, e):
        if self.on_orb(e.position()):
            self._click_timer.stop()
            if self.write_callback:
                self.write_callback()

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
        self._orb.set_state(state)
        self.update()

    def set_audio_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level or 0.0)))
        self._orb.set_audio_level(self._level)

    def set_emotional_color(self, hex_color: str, strength: float = 0.5, emotion: str = ""):
        self._orb.set_emotional_color(hex_color, strength, emotion)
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
            if not self._progress:
                QTimer.singleShot(300, self._cut_again)  # her page draws the last petals a moment later
        self._level *= 0.9
        if self._progress == self._target and self._page_petals():
            self._anim.stop()  # nothing left to animate here; the page draws the rest
        self.update()

    def _cut_again(self):
        if not self._progress and float_place.leaves_traces():
            self.clearMask()
            self._update_mask()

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
        if self._progress > 0 and not self._page_petals():
            self._paint_petals(p, c, base)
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
            fill = QColor(base) if name == self._hover else QColor(28, 32, 40)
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
        if isinstance(self._orb, NoOrb):
            self._wake()
        if not self.isVisible():
            float_place.put(self, "orb", self.seen())
        if hasattr(self._orb, "set_paused"):
            self._orb.set_paused(False)
        self.show()
        self.raise_()

    def hide_float(self):
        self._visible = False
        if hasattr(self._orb, "set_paused"):
            self._orb.set_paused(True)
        self.hide()
