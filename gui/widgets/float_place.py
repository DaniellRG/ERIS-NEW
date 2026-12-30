"""Where her floating looks were left (`data/float_places.json`, per PC).

A place is the middle of what is seen of her, as a part of one screen: with another resolution, or
with that screen unplugged, she is still whole and in sight.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtGui import QGuiApplication, QRegion

from core import safe_json

PLACES = Path(__file__).resolve().parents[2] / "data" / "float_places.json"
_USUAL = (0.92, 0.45)  # to the right, a little over the middle


def kept(name: str) -> dict:
    try:
        found = safe_json.load(PLACES).get(name)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def inside(middle: QPoint, seen: QRect, area: QRect) -> QPoint:
    """The corner of the window so that ``seen`` (its part that is drawn) is whole in ``area``."""
    x = max(area.left(), min(middle.x() - seen.width() // 2, area.right() + 1 - seen.width()))
    y = max(area.top(), min(middle.y() - seen.height() // 2, area.bottom() + 1 - seen.height()))
    return QPoint(x, y) - seen.topLeft()


def _part(value) -> float:
    return min(1.0, max(0.0, float(value)))


def put(widget, name: str, seen: QRect) -> None:
    """Move her window to the place he gave her."""
    was = kept(name)
    screen = next((s for s in QGuiApplication.screens() if s.name() == was.get("screen")), None)
    at = _USUAL
    if screen is not None:
        try:
            at = (_part(was["x"]), _part(was["y"]))
        except (KeyError, TypeError, ValueError):
            pass
    area = (screen or QGuiApplication.primaryScreen()).availableGeometry()
    middle = QPoint(area.left() + round(at[0] * area.width()), area.top() + round(at[1] * area.height()))
    widget.move(inside(middle, seen, area))


def system_carries(widget) -> bool:
    """With Wayland itself (no XWayland) only the desktop can carry a window: hand it over.

    True when it took it; the place cannot be known then, so it is not kept."""
    window = widget.windowHandle()
    return bool(window) and QGuiApplication.platformName().startswith("wayland") and window.startSystemMove()


def leaves_traces() -> bool:
    """XWayland goes on showing what was painted outside of the shape of a window."""
    return QGuiApplication.platformName() == "xcb"


def cut(widget, shape: QRegion) -> None:
    """Give her window only ``shape``, and clean the rest first where it would stay in sight."""
    if leaves_traces() and widget.isVisible() and shape != widget.mask():
        widget.clearMask()
        widget.repaint()
    widget.setMask(shape)


def keep(widget, name: str, seen: QRect, **more) -> None:
    """Remember where she is (and ``more``, such as her size)."""
    middle = widget.pos() + seen.center()
    screen = QGuiApplication.screenAt(middle) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry()
    found = {"screen": screen.name(), **more,
             "x": round(_part((middle.x() - area.left()) / max(1, area.width())), 4),
             "y": round(_part((middle.y() - area.top()) / max(1, area.height())), 4)}
    try:
        everyone = safe_json.load(PLACES)
        safe_json.save(PLACES, {**everyone, name: found})
    except (OSError, ValueError) as exc:
        print(f"[ERIS] Her place was not kept: {exc}")
