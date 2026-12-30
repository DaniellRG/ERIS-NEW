"""The pieces of Eris's bar: her sound bars, the icons, the buttons and the cards.

The bars are her: quiet dots at rest, white with his voice, a slow wave while she thinks, and
in the colour of the theme with her own voice (`core/voice_meter.py`). In the closed bar they also
dance with what the PC plays, in the colour of its cover. The same widget is in the
closed bar, next to the line where he writes, and in the middle of the main window.
"""
from __future__ import annotations

import math
import time
from collections import deque

from PyQt6.QtCore import QByteArray, QPointF, QRectF, QSize, QSizeF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from core import bar_pc, voice_meter
from gui.styles import C

# The colours of the look that is worn. `wear` changes these same objects, so whoever imported them follows.
PANEL, CARD, HOVER, RAISED = QColor(), QColor(), QColor(), QColor()  # the bar, a card, a card under the mouse, what stands out
TEXT, DIM, SOFT, FAINT, INK = QColor(), QColor(), QColor(), QColor(), QColor()  # INK is written on TEXT and on the accent
GROOVE, EDGE = QColor(), QColor()                                    # what is left of a bar, and the outline
LOOKS = {
    "black": ((0, 0, 0), (24, 24, 27), (31, 31, 35), (42, 42, 47), (245, 245, 247), (160, 160, 168), (118, 118, 127), (92, 92, 100),
              (0, 0, 0), (255, 255, 255, 46), (255, 255, 255, 30)),
    "glass": ((14, 15, 20, 168), (255, 255, 255, 22), (255, 255, 255, 34), (255, 255, 255, 46), (250, 250, 252), (208, 210, 218),
              (180, 182, 192), (158, 160, 170), (12, 12, 16), (255, 255, 255, 58), (255, 255, 255, 74)),
    "light": ((251, 251, 253), (239, 239, 243), (231, 231, 237), (220, 220, 227), (24, 24, 28), (92, 92, 102), (122, 122, 132),
              (158, 158, 167), (255, 255, 255), (0, 0, 0, 34), (0, 0, 0, 34)),
}
worn = "black"


def wear(look: str) -> None:
    global worn
    worn = look if look in LOOKS else "black"
    for color, value in zip((PANEL, CARD, HOVER, RAISED, TEXT, DIM, SOFT, FAINT, INK, GROOVE, EDGE), LOOKS[worn]):
        color.setRgb(*value)


wear(worn)


def accent() -> QColor:
    color = QColor(C.PRI)
    if worn == "light" and color.lightnessF() > 0.42:  # a bright one cannot be read on white
        color.setHslF(max(0.0, color.hslHueF()), color.hslSaturationF(), 0.40)
    return color


def css(color: QColor) -> str:
    return f"rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})"


class Sized:
    """A piece of the bar at the size the owner chose.

    Everything is counted in the bar's own pixels, the ones of its normal size: here they become real ones, so
    a page says ``width() - 28`` in the three sizes. The bar has the ``unit``; whoever is inside asks for it.
    Real Qt widgets (labels, layouts, style sheets) know nothing of this: what they get goes through ``px``.
    """

    _unit = None

    @property
    def unit(self) -> float:
        if self._unit is None:
            up = self.parentWidget()
            while up is not None and getattr(up, "_unit", None) is None:
                up = up.parentWidget()
            if up is None:
                return 1.0
            self._unit = up._unit
        return self._unit

    def px(self, many: float) -> int:
        return round(many * self.unit)

    def sharp(self) -> float:
        """How many real points one of its pixels has, for a picture that is kept."""
        return self.devicePixelRatioF() * self.unit

    def _in_units(self, real: int) -> float:
        return real if self.unit == 1 else real / self.unit

    def width(self) -> float:
        return self._in_units(super().width())

    def height(self) -> float:
        return self._in_units(super().height())

    def x(self) -> float:
        return self._in_units(super().x())

    def y(self) -> float:
        return self._in_units(super().y())

    def rect(self) -> QRectF:
        return QRectF(0, 0, self.width(), self.height())

    def setGeometry(self, *box) -> None:  # noqa: N802 (Qt names)
        x, y, wide, tall = box if len(box) == 4 else box[0].getRect()
        left, top = self.px(x), self.px(y)  # each side on its own: two neighbours neither overlap nor leave a gap
        super().setGeometry(left, top, self.px(x + wide) - left, self.px(y + tall) - top)

    def move(self, x: float, y: float) -> None:
        super().move(self.px(x), self.px(y))

    def resize(self, wide: float, tall: float) -> None:
        super().resize(self.px(wide), self.px(tall))

    def setFixedSize(self, wide, tall: float | None = None) -> None:  # noqa: N802
        """Two numbers of its own, or a ``sizeHint``, which is already real."""
        super().setFixedSize(wide) if tall is None else super().setFixedSize(self.px(wide), self.px(tall))

    def setFixedWidth(self, wide: float) -> None:  # noqa: N802
        super().setFixedWidth(self.px(wide))

    def setFixedHeight(self, tall: float) -> None:  # noqa: N802
        super().setFixedHeight(self.px(tall))

    def painter(self) -> QPainter:
        p = QPainter(self)
        if self.unit != 1:
            p.scale(self.unit, self.unit)
        return p

    def spot(self, event) -> QPointF:
        """Where the mouse is."""
        return event.position() / self.unit


class Piece(Sized, QWidget):
    """Something that only holds others."""


class Scroll(Sized, QScrollArea):
    """A list that goes up and down, with a thin bar at its side."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(scroll_style(self.unit))


_family = ""


def font(px: float, bold: bool = False) -> QFont:
    global _family
    if not _family:
        have = QFontDatabase.families()
        _family = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans") if f in have), "sans-serif")
    f = QFont(_family)
    f.setPixelSize(round(px))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def letters_for(p: QPainter, px: float, bold: bool = False) -> QFont:
    """The font to write with ``p``: made smaller or larger, letters fitted to whole pixels would be left uneven."""
    f = font(px, bold)
    if abs(p.worldTransform().m11()) != 1:
        f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def write(p: QPainter, text: str, box: QRectF, px: float, color: QColor, bold: bool = False,
          align=Qt.AlignmentFlag.AlignLeft, cut=Qt.TextElideMode.ElideRight) -> None:
    """One line, cut with an ellipsis when it does not fit."""
    f = letters_for(p, px, bold)
    p.setFont(f)
    p.setPen(color)
    p.drawText(box, align | Qt.AlignmentFlag.AlignVCenter,
               QFontMetrics(f).elidedText(text, cut, int(box.width() + 0.5) + 1))  # another size may leave it half a pixel short


PASS, WAIT, GAP = 36.0, 0.9, 44.0  # a long title runs: pixels a second, seconds before it begins, room between its end and its beginning


def pass_time(text: str, wide: float, px: float, bold: bool = False) -> float:
    """Seconds a title needs to run once and be back at its beginning; 0 when it fits."""
    long = QFontMetrics(font(px, bold)).horizontalAdvance(text)
    return 0.0 if long <= wide + 1 else WAIT + (long + GAP) / PASS


def write_running(p: QPainter, text: str, box: QRectF, px: float, color: QColor, bold: bool, gone: float) -> None:
    """The same line ``gone`` seconds after it began to run."""
    letters = letters_for(p, px, bold)
    long, moved = QFontMetrics(letters).horizontalAdvance(text), max(0.0, gone - WAIT) * PASS
    p.save()
    p.setClipRect(box, Qt.ClipOperation.IntersectClip)
    p.setFont(letters)
    p.setPen(color)
    for x in (box.left() - moved, box.left() - moved + long + GAP):
        p.drawText(QRectF(x, box.top(), long + 4, box.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
    p.restore()


def write_two(p: QPainter, text: str, box: QRectF, px: float, color: QColor) -> None:
    """A name in the middle, in two lines when one is not enough: its end is often what tells it apart."""
    ruler, first, rest = QFontMetrics(letters_for(p, px)), "", text.split()
    while rest and (not first or ruler.horizontalAdvance(f"{first} {rest[0]}") <= box.width()):
        first = f"{first} {rest.pop(0)}".strip()
    tall = ruler.height()
    for at, line in enumerate((first, " ".join(rest))):
        write(p, line, QRectF(box.left(), box.top() + at * tall, box.width(), tall), px, color, align=Qt.AlignmentFlag.AlignHCenter,
              cut=Qt.TextElideMode.ElideMiddle if at else Qt.TextElideMode.ElideRight)


def clock(seconds: float) -> str:
    seconds = max(0, int(math.ceil(seconds)))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


# ── icons: line drawings on a 24 px grid ─────────────────────────────────────

_LINES = {
    "scan": '<path d="M4 8.5V6a2 2 0 0 1 2-2h2.5M15.5 4H18a2 2 0 0 1 2 2v2.5M20 15.5V18a2 2 0 0 1-2 2h-2.5M8.5 20H6a2 2 0 0 1-2-2v-2.5M8 9.5h8M8 14.5h5"/>',
    "up": '<path d="M6 14.5l6-6 6 6"/>', "down": '<path d="M6 9.5l6 6 6-6"/>',
    "home": '<path d="M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"/>',
    "timer": '<circle cx="12" cy="13.5" r="7"/><path d="M12 13.5V9.8M9.8 3.5h4.4"/>',
    "chat": '<path d="M20 11.5a7.5 7 0 0 1-11 6.2L4.5 19l1.3-3.8A7.5 7 0 1 1 20 11.5z"/>',
    "wifi": '<path d="M3.5 9.5a12.5 12.5 0 0 1 17 0M6.4 12.8a8.3 8.3 0 0 1 11.2 0M9.2 16a4.2 4.2 0 0 1 5.6 0M12 19.2v.1"/>',
    "wifi_off": '<path d="M3.5 9.5a12.5 12.5 0 0 1 4-2.6M11.6 6.3a12.5 12.5 0 0 1 8.9 3.2M6.4 12.8a8.3 8.3 0 0 1 4-2.1'
                'M15.6 11.6a8.3 8.3 0 0 1 2 1.2M9.2 16a4.2 4.2 0 0 1 5.6 0M12 19.2v.1M4.5 4.5l15 15"/>',
    "bluetooth": '<path d="M7 8l10 8-5 4.2V3.8L17 8 7 16"/>',
    "bluetooth_off": '<path d="M12 8.2V3.8L17 8l-2.7 2.2M7 16l5-4M12 12v8.2l3.7-3.1M4.5 4.5l15 15"/>',
    "mic": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5"/>',
    "mic_off": '<path d="M15 9V6.5a3 3 0 0 0-5.6-1.5M9 10v1.5a3 3 0 0 0 4.6 2.5M5.5 11.5a6.5 6.5 0 0 0 10.2 5.3M18.3 13.2'
               'a6.5 6.5 0 0 0 .2-1.7M12 18v2.5M4 4l16 16"/>',
    "moon": '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    "pin": '<path d="M9 4h6l-.8 6 2.8 3v1.5H7V13l2.8-3zM12 14.5V20"/>',
    "sliders": '<path d="M4 7.5h9M17.5 7.5H20M4 16.5h2.5M11 16.5h9"/><circle cx="15.2" cy="7.5" r="2.2"/><circle cx="8.8" cy="16.5" r="2.2"/>',
    "gear": '<circle cx="12" cy="12" r="6.2"/><circle cx="12" cy="12" r="2.3"/><path d="M12 5.8V3.4M12 20.6v-2.4M5.8 12H3.4M20.6 12h-2.4'
            'M7.6 7.6 5.9 5.9M18.1 18.1l-1.7-1.7M7.6 16.4l-1.7 1.7M18.1 5.9l-1.7 1.7"/>',
    "calendar": '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10.2h16M8.5 3.5v3.5M15.5 3.5v3.5"/>',
    "folder": '<path d="M3.5 8a2 2 0 0 1 2-2h4l2 2.3h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    "copied": '<rect x="5" y="5" width="14" height="15.5" rx="3"/><path d="M9 5a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 5v1.5H9zM9 11.5h6M9 15.5h4"/>',
    "grid": '<rect x="4.5" y="4.5" width="6" height="6" rx="1.8"/><rect x="13.5" y="4.5" width="6" height="6" rx="1.8"/>'
            '<rect x="4.5" y="13.5" width="6" height="6" rx="1.8"/><rect x="13.5" y="13.5" width="6" height="6" rx="1.8"/>',
    "volume": '<path d="M4 9.5v5h3.2L12 18.5v-13L7.2 9.5zM15.5 9a4.5 4.5 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/>',
    "volume_off": '<path d="M4 9.5v5h3.2L12 18.5v-13L7.2 9.5zM15.5 9.5l5 5M20.5 9.5l-5 5"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6"/><path d="M15.3 15.3 20 20"/>',
    "phone": '<rect x="7" y="3" width="10" height="18" rx="2.6"/><path d="M11 18h2"/>',
    "out": '<path d="M9.5 5H6.5A2.5 2.5 0 0 0 4 7.5v10A2.5 2.5 0 0 0 6.5 20h10a2.5 2.5 0 0 0 2.5-2.5v-3M13.5 4H20v6.5M20 4l-8.5 8.5"/>',
    "cross": '<path d="M7 7l10 10M17 7 7 17"/>',
    "plus": '<path d="M12 6v12M6 12h12"/>',
    "star": '<path d="M12 4.2l2.3 4.9 5.3.700-3.9 3.7 1 5.3-4.7-2.6-4.7 2.6 1-5.3-3.9-3.7 5.3-.700z"/>',
    "left": '<path d="M14.5 6l-6 6 6 6"/>',
    "right": '<path d="M9.5 6l6 6-6 6"/>',
    "camera": '<path d="M4 9a2 2 0 0 1 2-2h1.8l1.4-2h5.6l1.4 2H18a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><circle cx="12" cy="12.8" r="3.3"/>',
    "lock": '<rect x="5.5" y="10.5" width="13" height="9.5" rx="2.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    "screen": '<rect x="3.5" y="5" width="17" height="11.5" rx="2.3"/><path d="M12 16.5V20M8.5 20h7"/>',
    "headphones": '<path d="M5 14.5V12a7 7 0 0 1 14 0v2.5"/><rect x="4" y="13" width="4" height="6.5" rx="1.8"/><rect x="16" y="13" width="4" height="6.5" rx="1.8"/>',
    "words": '<path d="M5 7h14M5 12h9M5 17h11"/>',
    "clip": '<rect x="3.5" y="6.5" width="12" height="11" rx="2.5"/><path d="M15.5 11l5-3v8l-5-3"/>',
    "mark": '<path d="M5.5 4.5l5.5 14.5 2.2-6 6-2.2z"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="2" fill="COLOR"/>',
    "send": '<path d="M12 19.5V5M6 11l6-6 6 6"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z" fill="COLOR"/>',
    "pause": '<rect x="7" y="5.5" width="3.2" height="13" rx="1" fill="COLOR"/><rect x="13.8" y="5.5" width="3.2" height="13" rx="1" fill="COLOR"/>',
    "back": '<path d="M4.7 9.200A8 8 0 1 1 4 12.500M4.300 4.800v4.700h4.700M9 10.200l1.500-1v6.300"/><rect x="12.800" y="9.200" width="3.400" height="6.300" rx="1.700"/>',
    "ahead": '<path d="M19.300 9.200A8 8 0 1 0 20 12.500M19.700 4.800v4.700h-4.700M8.400 10.200l1.500-1v6.300"/><rect x="12.200" y="9.200" width="3.400" height="6.300" rx="1.700"/>',
    "next": '<path d="M6 6v12l8.5-6z" fill="COLOR"/><path d="M17.5 6v12"/>',
    "previous": '<path d="M18 6v12l-8.5-6z" fill="COLOR"/><path d="M6.5 6v12"/>',
    "note": '<path d="M9.5 17.5V6l9-2v11.5"/><circle cx="7.2" cy="17.5" r="2.3"/><circle cx="16.2" cy="15.5" r="2.3"/>',
    "bell": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15zM10 20.5h4"/>',
    "check": '<path d="M6 12.5l4 4 8-9"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    "cloud": '<path d="M7.5 18.5a4 4 0 0 1-.3-8 5 5 0 0 1 9.6-.8 4.4 4.4 0 0 1 .2 8.8z"/>',
    "cloud_sun": '<path d="M8.5 19.5a3.5 3.5 0 0 1-.2-7 4.5 4.5 0 0 1 8.6-.6 3.8 3.8 0 0 1 .1 7.6z"/><path d="M5.2 9.5A4 4 0 0 1 12 6.2M8 2.5v1M2.5 8.5h1M4 4.5l.8.8"/>',
    "rain": '<path d="M7.5 14.5a4 4 0 0 1-.3-8 5 5 0 0 1 9.6-.8 4.4 4.4 0 0 1 .2 8.8zM8.5 17.5l-1 2.5M12.5 17.5l-1 2.5M16.5 17.5l-1 2.5"/>',
    "storm": '<path d="M7.5 14.5a4 4 0 0 1-.3-8 5 5 0 0 1 9.6-.8 4.4 4.4 0 0 1 .2 8.8M12.5 12l-2.5 4h4l-2.5 4.5"/>',
    "snow": '<path d="M7.5 14.5a4 4 0 0 1-.3-8 5 5 0 0 1 9.6-.8 4.4 4.4 0 0 1 .2 8.8zM8 18h.01M12 18h.01M16 18h.01M10 21h.01M14 21h.01"/>',
    "eye": '<path d="M3.5 12c2-4 5-6 8.5-6s6.5 2 8.5 6c-2 4-5 6-8.5 6s-6.5-2-8.5-6z"/><circle cx="12" cy="12" r="2.7"/>',
    "eye_off": '<path d="M9 6.5A9 9 0 0 1 12 6c3.5 0 6.5 2 8.5 6a13 13 0 0 1-2.3 3.2M14.5 17.6A8.5 8.5 0 0 1 12 18c-3.5 0-6.5-2-8.5-6a13 13 0 0 1 3-3.8M4.5 4.5l15 15"/>',
    "bars": '<path d="M5 10v4M8.5 7v10M12 4.5v15M15.5 8v8M19 10.5v3"/>',
    "bars_off": '<path d="M5 10v4M8.5 11.5V17M12 4.5v4.6M12 15v4.5M15.5 8v4.6M19 10.5v3M4.5 4.5l15 15"/>',
    "palette": '<path d="M12 4a8 8 0 1 0 0 16c1.2 0 1.9-.8 1.9-1.8 0-1.2-.9-1.6-.9-2.5 0-.9.7-1.5 1.7-1.5H17a3 3 0 0 0 3-3C20 7 16.5 4 12 4z"/>'
               '<circle cx="8" cy="11.5" r=".8" fill="COLOR"/><circle cx="11" cy="8" r=".8" fill="COLOR"/><circle cx="15.3" cy="8.8" r=".8" fill="COLOR"/>',
    "chip": '<rect x="7" y="7" width="10" height="10" rx="2.2"/><path d="M10 4v3M14 4v3M10 17v3M14 17v3M4 10h3M4 14h3M17 10h3M17 14h3"/>',
    "book": '<path d="M12 7c-1.8-1.5-4.3-2-7.5-2v12.5c3.2 0 5.7.5 7.5 2 1.8-1.5 4.3-2 7.5-2V5c-3.2 0-5.7.5-7.5 2zM12 7v12.5"/>',
    "heart": '<path d="M12 19.5C7.5 16 4 13 4 9.3A4.2 4.2 0 0 1 12 7.5a4.2 4.2 0 0 1 8 1.8c0 3.7-3.5 6.7-8 10.2z"/>',
    "game": '<path d="M8 8h8a4.5 4.5 0 0 1 4.3 5.8l-.6 2a2.3 2.3 0 0 1-4 .8L14.5 15h-5l-1.2 1.6a2.3 2.3 0 0 1-4-.8l-.6-2A4.5 4.5 0 0 1 8 8zM8.5 10.3v3M7 11.8h3M15.5 11.8h.01"/>',
    "refresh": '<path d="M19 12a7 7 0 1 1-2.2-5.1L19 9M19 4.5V9h-4.5"/>',
    "upload": '<path d="M12 15.5V4.5M7.5 9 12 4.5 16.5 9M5 15v3a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 18v-3"/>',
    "power": '<path d="M12 4v7.5M7.5 6.8a7 7 0 1 0 9 0"/>',
    "pulse": '<path d="M3.5 12.5H8l2.2-6 3.6 11.5 2.2-5.5h4.5"/>',
    "fog": '<path d="M7.5 12.5a4 4 0 0 1 .2-7 5 5 0 0 1 9.1.2 4 4 0 0 1 .7 6.8M4.5 15.5h15M7 19h10"/>',
}
_drawn: dict = {}
SURE_FOR = 4000  # ms to press a second time what asks for it
LONG, JUMP = 600.0, 10.0  # what lasts this long is jumped along, by so many seconds


def icon(p: QPainter, name: str, box: QRectF, color: QColor, width: float = 1.7) -> None:
    ratio = p.device().devicePixelRatioF() * abs(p.worldTransform().m11())
    key = (name, color.rgba(), round(box.width() * ratio), width)
    if key not in _drawn:
        if len(_drawn) > 300:
            _drawn.clear()
        paint = color.name()
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{paint}" stroke-width="{width}" '
               f'stroke-linecap="round" stroke-linejoin="round">{_LINES[name].replace("COLOR", paint)}</svg>')
        picture = QPixmap(QSize(key[2], key[2]))
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
        painter.end()
        _drawn[key] = picture
    p.save()
    p.setOpacity(p.opacity() * color.alphaF())
    p.drawPixmap(box, _drawn[key], QRectF(_drawn[key].rect()))
    p.restore()


# ── her sound bars ───────────────────────────────────────────────────────────

def _his_voice() -> float:
    from core import mic_source
    source = mic_source.active()
    return source.level() if source else 0.0


class Beat:
    """The sound of the PC as something that dances: what matters is how much it goes up and down, not how loud it is."""

    def __init__(self):
        self._low = self._high = 0.0

    def feel(self, loud: float) -> float:
        if loud < 0.003:
            return 0.0
        self._high = loud if loud > self._high else self._high - (self._high - loud) * 0.01
        self._low = loud if loud < self._low or not self._low else self._low + (loud - self._low) * 0.01
        return 0.16 + 0.76 * (loud - self._low) / max(0.2 * self._high, 0.004, self._high - self._low)


class SoundBars(Sized, QWidget):
    """Rounded bars around the middle; ``count`` is how many there may be, the width decides how many show."""

    LIVELY, CALM = 33, 90  # ms between two looks: something moves, or nothing does

    def __init__(self, parent=None, count: int = 23, thick: float = 3.0, gap: float = 3.0):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._count, self._thick, self._gap = count | 1, thick, gap
        self.upright = False  # one over the other, for a bar at the side of the screen
        self.state = "IDLE"
        self.heights = [0.0] * self._count
        self.song = None      # the colour of what plays, to dance with it
        self._meter, self._beat, self._his = bar_pc.Meter(), Beat(), False
        self._past = deque([0.0] * (self._count // 2 + 1), maxlen=self._count // 2 + 1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._look)

    def set_state(self, state: str) -> None:
        self.state = state
        if self.isVisible():
            self._timer.start(self.LIVELY)
        self.update()

    def play(self, color: QColor | None) -> None:
        """Dance with the sound of the PC in that colour, or stop."""
        if color != self.song:
            self.song = color
            if color is None:
                self._past.extend([0.0] * len(self._past))
            self.update()

    def showEvent(self, event):  # noqa: N802 (Qt name)
        super().showEvent(event)
        self._timer.start(self.CALM)

    def hideEvent(self, event):  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def _look(self) -> None:
        if self.step(time.monotonic()):
            self.update()
        moving = self.state in ("SPEAKING", "THINKING") or max(self.heights) > 0.02
        wanted = self.LIVELY if moving else self.CALM
        if self._timer.interval() != wanted:
            self._timer.start(wanted)

    def goals(self, now: float) -> list:
        middle = self._count // 2
        if self.state == "THINKING":
            return [0.10 + 0.34 * max(0.0, math.sin(now * 5 - i * 0.55)) ** 2 for i in range(self._count)]
        heard = 0.0 if self.state in ("SPEAKING", "MUTED", "INITIATING") else _his_voice()
        self._his = heard > 0.12
        if self.song is not None and self.state != "SPEAKING" and not self._his:
            return self._dance(now)
        goals = []
        for i in range(self._count):
            far = abs(i - middle)
            loud = voice_meter.level(now - far * 0.028) if self.state == "SPEAKING" else heard * 0.8
            lean = 1 - 0.6 * (far / max(1, middle)) ** 1.4               # lower towards the ends
            uneven = 0.72 + 0.28 * math.sin(i * 2.4 + now * (7 if loud else 0))  # no two bars alike
            goals.append(loud * lean * uneven)
        return goals

    def _dance(self, now: float) -> list:
        """The newest sound is in the middle, and goes away to both ends."""
        self._past.appendleft(self._beat.feel(self._meter.level()) if bar_pc.WINDOWS else 0.4 + 0.2 * math.sin(now * 4))
        middle = self._count // 2
        return [self._past[abs(i - middle)] * (1 - 0.45 * abs(i - middle) / max(1, middle)) * (0.74 + 0.26 * math.sin(i * 2.4 + now * 5))
                for i in range(self._count)]

    def step(self, now: float) -> bool:
        """Move towards the goals: up at once, down softly. True when something changed."""
        changed = False
        for i, goal in enumerate(self.goals(now)):
            old = self.heights[i]
            new = old + (goal - old) * (0.6 if goal > old else 0.28)
            new = 0.0 if new < 0.01 else new
            changed = changed or abs(new - old) > 0.004
            self.heights[i] = new
        return changed

    def color(self) -> QColor:
        if self.state == "SPEAKING":
            return accent()
        if self.song is not None and self.state != "THINKING" and not self._his and max(self.heights) > 0.02:
            return self.song
        if self.state == "LISTENING":
            return TEXT
        return DIM if self.state == "THINKING" or max(self.heights) > 0.05 else FAINT

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color())
        middle, pitch = self._count // 2, self._thick + self._gap
        long, deep = (self.height(), self.width()) if self.upright else (self.width(), self.height())
        for i, height in enumerate(self.heights):
            x = long / 2 + (i - middle) * pitch - self._thick / 2
            if x < 0 or x + self._thick > long:
                continue
            tall = self._thick + height * (deep - self._thick)
            bar = QRectF(x, (deep - tall) / 2, self._thick, tall)
            p.drawRoundedRect(QRectF(bar.y(), bar.x(), tall, self._thick) if self.upright else bar, self._thick / 2, self._thick / 2)
        p.end()


# ── buttons ──────────────────────────────────────────────────────────────────

class IconButton(Sized, QAbstractButton):
    """A line icon; ``lit`` paints it with the colour of the theme (or ``hot``), ``solid`` gives it a white disc."""

    def __init__(self, name: str, tip: str, parent=None, size: int = 30, drawing: float = 17, solid: bool = False, tab: bool = False):
        super().__init__(parent)
        self._tab, self._count = tab, 0  # a tab that is open is a light disc
        self.name, self.lit, self.hot, self._drawing, self._solid = name, False, None, drawing, solid
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.say(tip)

    def say(self, tip: str) -> None:
        self.setToolTip(tip)
        self.setAccessibleName(tip)

    def count(self, many: int) -> None:
        """A small number on its corner."""
        if many != self._count:
            self._count = many
            self.update()

    def look(self, name: str = "", lit: bool | None = None, tip: str = "") -> None:
        self.name, self.lit = name or self.name, self.lit if lit is None else lit
        if tip:
            self.say(tip)
        self.update()

    def enterEvent(self, event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        whole = self.rect()
        over = self.isEnabled() and (self.underMouse() or self.hasFocus())
        disc = self._solid or self._tab and self.isChecked()
        if disc or over or self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(TEXT if disc else RAISED)
            p.drawEllipse(whole) if disc or self._tab else p.drawRoundedRect(whole, 9, 9)
        color = INK if disc else (self.hot or accent()) if self.lit else TEXT if over or self.isChecked() else DIM
        if not self.isEnabled():
            color = FAINT
        side = self._drawing * (0.84 if self.isDown() else 1.0)  # it gives under the finger
        icon(p, self.name, QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side), color)
        if self._count:
            spot = QRectF(self.width() - 12.5, 0.5, 12.5, 12.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent())
            p.drawEllipse(spot)
            write(p, str(min(self._count, 99)), spot, 8.5, INK, True, Qt.AlignmentFlag.AlignHCenter)
        p.end()


class WordButton(Sized, QAbstractButton):
    """A small rounded button with a word; ``strong`` is the one that matters in its card."""

    def __init__(self, words: str, parent=None, strong: bool = False, plain: bool = False):
        super().__init__(parent)
        self.setText(words)
        self._strong, self._plain = strong, plain
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        size = self.wants()
        return QSize(math.ceil(size.width() * self.unit), self.px(size.height()))

    def wants(self) -> QSizeF:
        """The room its word needs."""
        return QSizeF(QFontMetrics(font(12.5, True)).horizontalAdvance(self.text()) + (4 if self._plain else 28), 28)

    def enterEvent(self, event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        over = self.underMouse() or self.hasFocus()
        ink = TEXT if over or self.isChecked() else DIM
        if self._strong:
            ink = INK
        if not self._plain and (self._strong or self.isChecked() or over):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush((accent().lighter(112) if over else accent()) if self._strong else RAISED)
            p.drawRoundedRect(self.rect(), self.height() / 2, self.height() / 2)
        write(p, self.text(), self.rect(), 12.5, ink, bold=True, align=Qt.AlignmentFlag.AlignHCenter)
        p.end()


class Line(Sized, QLineEdit):
    """Where he writes: no frame, on whatever is behind."""

    def __init__(self, hint: str, parent=None, px: float = 13):
        super().__init__(parent)
        self.setPlaceholderText(hint)
        self.setAccessibleName(hint)
        self.setFont(font(px * self.unit))
        self.setStyleSheet(f"QLineEdit{{background:transparent;border:none;color:{css(TEXT)};"
                           f"selection-background-color:{accent().name()};selection-color:{INK.name()};}}")
        palette = self.palette()
        palette.setColor(palette.ColorRole.PlaceholderText, DIM)
        self.setPalette(palette)


# ── cards ────────────────────────────────────────────────────────────────────

class Card(Sized, QWidget):
    """A dark rounded surface that may be pressed whole."""

    pressed = pyqtSignal()

    def __init__(self, parent=None, tip: str = ""):
        super().__init__(parent)
        self._live = bool(tip)
        if tip:
            self.setToolTip(tip)
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._live and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(self.spot(event)):
            self.pressed.emit()

    def back(self, p: QPainter) -> QPainterPath:
        shape = QPainterPath()
        shape.addRoundedRect(self.rect(), 16, 16)
        p.fillPath(shape, HOVER if self._live and self.underMouse() else CARD)
        return shape

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.draw(p, self.back(p))
        p.end()

    def draw(self, p: QPainter, shape: QPainterPath) -> None:
        """What the card says."""


def squared(picture: bytes, side: int, ratio: float) -> QPixmap:
    """The middle of a picture, as a square of ``side``."""
    whole, real = QPixmap(), round(side * ratio)
    if not picture or not whole.loadFromData(picture) or whole.isNull():
        return QPixmap()
    big = whole.scaled(real, real, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    cut = big.copy((big.width() - real) // 2, (big.height() - real) // 2, real, real)
    cut.setDevicePixelRatio(ratio)
    return cut


def lively(cover: QPixmap) -> QColor:
    """The colour that stands out in a cover, as light or as dark as it takes to see it on the bar."""
    image, best = cover.toImage().scaled(12, 12, transformMode=Qt.TransformationMode.SmoothTransformation), (0.0, None)
    for at in range(image.width() * image.height()):
        color = image.pixelColor(at % 12, at // 12)
        vivid = color.hslSaturationF() * (1 - abs(2 * color.lightnessF() - 1))
        best = max(best, (vivid, color), key=lambda found: found[0])
    if best[0] < 0.18:  # black, white or grey
        return QColor(TEXT)
    hue, full, light, _ = best[1].getHslF()
    return QColor.fromHslF(max(0.0, hue), max(0.6, full), 0.40 if worn == "light" else max(0.62, min(0.74, light)))


def draw_cover(p: QPainter, cover: QPixmap, box: QRectF, round_: float) -> None:
    shape = QPainterPath()
    shape.addRoundedRect(box, round_, round_)
    if cover.isNull():
        p.fillPath(shape, RAISED)
        side = box.width() * 0.5
        icon(p, "note", QRectF(box.center().x() - side / 2, box.center().y() - side / 2, side, side), DIM)
        return
    p.save()
    p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    p.drawPixmap(box, cover, QRectF(cover.rect()))
    p.restore()


def music_buttons(track, few: bool = False) -> tuple:
    """The buttons of what plays: another song, or ten seconds back and forth in something long."""
    skips = "next" in track.can
    jumps = "seek" in track.can and track.length > 0 and (track.length >= LONG or not skips)
    if few:
        return ("back", "play", "ahead") if jumps and not skips else ("previous", "play", "next")
    return ("previous", *(["back"] if jumps else []), "play", *(["ahead"] if jumps else []), "next")


class MusicCard(Card):
    """What plays: cover, title, a line to move along it, and its buttons."""

    order = pyqtSignal(str, str)     # name, program
    moved = pyqtSignal(float, str)   # seconds, program
    wanted = pyqtSignal()            # nothing plays and he pressed the card
    SIDE, PAD = 88, 16
    BUTTONS = {"previous": "Anterior", "back": "10 segundos atrás", "play": "Reproducir", "ahead": "10 segundos adelante", "next": "Siguiente"}

    def __init__(self, parent=None):
        super().__init__(parent, tip="")
        self._to, self._near = None, False  # where he is dragging the line to, and is the mouse over it
        self.setMouseTracking(True)
        self.track, self._cover, self._picture, self._seen = None, QPixmap(), None, 0.0
        self._tint = QColor(CARD)
        self._buttons = {name: IconButton(name, tip, self, *((40, 21) if name == "play" else (34, 22) if name in ("back", "ahead") else (34, 19)), solid=name == "play")
                         for name, tip in self.BUTTONS.items()}
        for name, button in self._buttons.items():
            button.clicked.connect(lambda _=False, n=name: self._press(n))
            button.hide()
        self.pressed.connect(self.wanted)

    def _press(self, name: str) -> None:
        if self.track and name in ("back", "ahead"):
            to = self.position() + (JUMP if name == "ahead" else -JUMP)
            self.moved.emit(max(0.0, min(self.track.length - 1, to)), self.track.source)
        elif self.track:
            self.order.emit("pause" if name == "play" and self.track.playing else name, self.track.source)

    def put(self, track, picture: bytes) -> None:
        self.track, self._seen = track, time.monotonic()
        if picture != self._picture:
            self._picture, self._cover = picture, squared(picture, self.SIDE, self.sharp())
            tiny = self._cover.toImage().scaled(1, 1, transformMode=Qt.TransformationMode.SmoothTransformation)
            self._tint = QColor(tiny.pixelColor(0, 0)) if not tiny.isNull() else QColor(CARD)
        self._live = track is None
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._live else Qt.CursorShape.ArrowCursor)
        if track:
            self._buttons["play"].look("pause" if track.playing else "play", tip="Pausar" if track.playing else "Reproducir")
        else:
            self._to = None
        self._lay()
        self.update()

    def _middle(self) -> tuple:
        """Where the row of buttons has its middle, and the room between two of them."""
        return self.width() / 2, self.height() - 32, 8

    def _lay(self) -> None:
        there = music_buttons(self.track) if self.track else ()
        x, y, gap = self._middle()
        x -= (sum(self._buttons[name].width() for name in there) + gap * (len(there) - 1)) / 2
        for name, button in self._buttons.items():
            button.setVisible(name in there)
        for name in there:
            self._buttons[name].move(round(x), round(y - self._buttons[name].height() / 2))
            x += self._buttons[name].width() + gap

    def resizeEvent(self, _event):  # noqa: N802
        self._lay()

    def bar(self) -> QRectF:
        side = 48 if self.track and self.track.length >= 3600 else 40
        return QRectF(self.PAD + side, self.height() - 72, self.width() - 2 * self.PAD - 2 * side, 4)

    def position(self) -> float:
        passed = time.monotonic() - self._seen if self.track.playing else 0.0
        return min(self.track.length or 1e9, self.track.position + passed)

    def _on_line(self, at) -> bool:
        return bool(self.track and self.track.length and "seek" in self.track.can and self.bar().adjusted(-6, -9, 6, 9).contains(at))

    def _drag_line(self, x: float) -> None:
        bar = self.bar()
        self._to = max(0.0, min(1.0, (x - bar.left()) / bar.width())) * self.track.length
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._on_line(self.spot(event)):
            self._drag_line(self.spot(event).x())
        else:
            super().mousePressEvent(event)  # the bar itself may be carried from here

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._to is not None and self.track:
            self._drag_line(self.spot(event).x())
            return
        near = self._on_line(self.spot(event))
        if near != self._near:
            self._near = near
            self.setCursor(Qt.CursorShape.PointingHandCursor if near or self._live else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._near = False
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._to is not None and self.track:
            to, self._to = self._to, None
            self.moved.emit(to, self.track.source)
            self.update()
            return
        super().mouseReleaseEvent(event)

    def draw_line(self, p, left: QRectF, right: QRectF) -> None:
        """How far it is, with both times; under the mouse it grows a knob to drag."""
        bar, live = self.bar(), self._near or self._to is not None
        at = self.position() if self._to is None else self._to
        thick = 6 if live else 4
        line = QRectF(bar.left(), bar.center().y() - thick / 2, bar.width(), thick)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(GROOVE)
        p.drawRoundedRect(line, thick / 2, thick / 2)
        if not self.track.length:
            return
        long = line.width() * min(1.0, at / self.track.length)
        p.setBrush(accent() if live else TEXT)
        p.drawRoundedRect(QRectF(line.left(), line.top(), max(float(thick), long), thick), thick / 2, thick / 2)
        if live:
            p.setBrush(TEXT)
            p.drawEllipse(QRectF(line.left() + long - 6.5, line.center().y() - 6.5, 13, 13))
        write(p, clock(math.floor(at)), left, 11, TEXT if self._to is not None else DIM)
        write(p, clock(self.track.length), right, 11, DIM, align=Qt.AlignmentFlag.AlignRight)

    def tinted(self, p, shape) -> None:
        """A little of the cover's own light, so each song looks like itself."""
        if not self._cover.isNull():
            strong = min(0.6, self._tint.hsvSaturationF())
            tint = QColor.fromHsvF(max(0.0, self._tint.hsvHueF()), *((strong * 0.4, 0.97) if worn == "light" else (strong, 0.30)))
            tint.setAlpha(170)
            p.fillPath(shape, tint)

    def draw(self, p, shape):
        if self.track is None:
            side = 26
            icon(p, "note", QRectF((self.width() - side) / 2, self.height() / 2 - 42, side, side), DIM)
            write(p, "No suena nada", QRectF(0, self.height() / 2 - 6, self.width(), 20), 14, TEXT, True, Qt.AlignmentFlag.AlignHCenter)
            write(p, "Tocá para pedirle una canción", QRectF(0, self.height() / 2 + 15, self.width(), 18), 12, DIM,
                  align=Qt.AlignmentFlag.AlignHCenter)
            return
        self.tinted(p, shape)
        draw_cover(p, self._cover, QRectF(self.PAD, self.PAD, self.SIDE - 16, self.SIDE - 16), 10)
        x = self.PAD + self.SIDE - 16 + 14
        write(p, self.track.title, QRectF(x, self.PAD + 14, self.width() - x - self.PAD, 22), 15, TEXT, True)
        write(p, self.track.artist or self.track.app, QRectF(x, self.PAD + 36, self.width() - x - self.PAD, 18), 12.5, DIM)
        top = self.bar().center().y() - 8
        self.draw_line(p, QRectF(self.PAD, top, 42, 16), QRectF(self.width() - self.PAD - 42, top, 42, 16))


class WeatherCard(Card):
    def __init__(self, parent=None):
        super().__init__(parent, tip="Preguntarle por el clima")
        self.sky = None

    def put(self, sky) -> None:
        self.sky = sky
        self.update()

    def draw(self, p, shape):
        wide = self.width() - 28
        if not self.sky:
            icon(p, "cloud", QRectF(self.width() - 42, 14, 26, 26), FAINT)
            write(p, "Clima", QRectF(14, 14, wide, 22), 14, TEXT, True)
            write(p, "Sin datos por ahora", QRectF(14, 52, wide, 18), 12, DIM)
            return
        write(p, f"{self.sky['now']}°", QRectF(14, 12, 70, 34), 28, TEXT)
        icon(p, self.sky["sky"], QRectF(self.width() - 44, 14, 28, 28), accent() if "sun" in self.sky["sky"] else DIM)
        write(p, self.sky["words"], QRectF(14, 45, wide, 17), 12.5, DIM)
        write(p, f"{self.sky['low']}° a {self.sky['high']}° en {self.sky['city']}", QRectF(14, 62, wide, 15), 11, SOFT)


class ReminderCard(Card):
    def __init__(self, parent=None):
        super().__init__(parent, tip="Pedirle un recordatorio")
        self.entry = None

    def put(self, entry) -> None:
        self.entry = entry
        self.update()

    def draw(self, p, shape):
        wide = self.width() - 28
        icon(p, "bell", QRectF(self.width() - 38, 14, 20, 20), accent() if self.entry else FAINT)
        if not self.entry:
            write(p, "Recordatorios", QRectF(14, 13, wide - 24, 22), 14, TEXT, True)
            write(p, "Ninguno pendiente", QRectF(14, 52, wide, 18), 12, DIM)
            return
        write(p, self.entry["when"], QRectF(14, 13, wide - 24, 22), 14, TEXT, True)
        write(p, self.entry["text"], QRectF(14, 42, wide, 18), 12.5, DIM)
        if self.entry["more"]:
            write(p, f"y {self.entry['more']} más", QRectF(14, 60, wide, 15), 11, SOFT)


def draw_ring(p: QPainter, box: QRectF, part: float, thick: float) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(RAISED, thick))
    p.drawEllipse(box)
    if part > 0:
        p.setPen(QPen(accent(), thick, cap=Qt.PenCapStyle.RoundCap))
        p.drawArc(box, 90 * 16, -round(360 * 16 * min(1.0, part)))


def rounds(done: int) -> str:
    return "Ninguna ronda hoy" if not done else "1 ronda hoy" if done == 1 else f"{done} rondas hoy"


def time_left(facts: dict) -> float:
    return max(0.0, facts["until"] - time.time()) if facts.get("on") else 0.0


class FocusCard(Card):
    def __init__(self, parent=None):
        super().__init__(parent, tip="Concentración")
        self.facts = {"on": False, "done": 0}
        self.button = IconButton("play", "Empezar 25 minutos", self, 32, 16, solid=True)

    def resizeEvent(self, _event):  # noqa: N802
        self.button.move(self.width() - 46, round(self.height() / 2) - 16)

    def put(self, facts: dict) -> None:
        self.facts = facts
        self.button.look("stop" if facts["on"] else "play", tip="Terminar la concentración" if facts["on"] else "Empezar 25 minutos")
        self.update()

    def draw(self, p, shape):
        on, wide = self.facts["on"], self.width() - 66
        write(p, clock(time_left(self.facts)) if on else "25:00", QRectF(14, 14, wide, 32), 26, accent() if on else TEXT)
        words = rounds(self.facts["done"]) if not on else "Concentración" if self.facts["phase"] == "work" else "Descanso"
        write(p, words, QRectF(14, 50, wide, 18), 12, DIM)


class TasksCard(Card):
    def __init__(self, parent=None):
        super().__init__(parent, tip="Ver las tareas")
        self.tasks: list = []

    def put(self, tasks: list) -> None:
        self.tasks = tasks
        self.update()

    def draw(self, p, shape):
        wide, left = self.width() - 28, [t for t in self.tasks if not t["done"]]
        icon(p, "check", QRectF(self.width() - 38, 14, 20, 20), DIM if left else FAINT)
        if not left:
            write(p, "Tareas", QRectF(14, 13, wide - 24, 22), 14, TEXT, True)
            write(p, "Todo hecho" if self.tasks else "Agregá la primera", QRectF(14, 52, wide, 18), 12, DIM)
            return
        write(p, "1 tarea" if len(left) == 1 else f"{len(left)} tareas", QRectF(14, 13, wide - 24, 22), 14, TEXT, True)
        for row, task in enumerate(left[:2]):
            write(p, task["title"], QRectF(14, 39 + row * 18, wide, 17), 12.5, DIM)


# ── the page of focus and tasks ──────────────────────────────────────────────

class FocusPanel(Card):
    """The ring of the round that runs, and how to begin or end one."""

    begin = pyqtSignal(int)
    end = pyqtSignal()
    LENGTHS = (15, 25, 50)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.facts, self.minutes = {"on": False, "done": 0}, 25
        self._lengths = []
        for minutes in self.LENGTHS:
            button = WordButton(str(minutes), self)
            button.setToolTip(f"{minutes} minutos")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(minutes == self.minutes)
            button.clicked.connect(lambda _=False, m=minutes: self._pick(m))
            self._lengths.append(button)
        self._go = WordButton("Empezar", self, strong=True)
        self._go.clicked.connect(lambda: self.end.emit() if self.facts["on"] else self.begin.emit(self.minutes))

    def _pick(self, minutes: int) -> None:
        self.minutes = minutes
        self.update()

    def resizeEvent(self, _event):  # noqa: N802
        x = 176
        for button in self._lengths:
            button.setGeometry(x, 88, 42, 28)
            x += 46
        self._go.setGeometry(176, 126, 134, 32)

    def put(self, facts: dict) -> None:
        self.facts = facts
        self._go.setText("Terminar" if facts["on"] else "Empezar")
        for button in self._lengths:
            button.setVisible(not facts["on"])
        self.update()

    def draw(self, p, shape):
        on = self.facts["on"]
        left = time_left(self.facts) if on else self.minutes * 60
        ring = QRectF(22, (self.height() - 130) / 2, 130, 130)
        draw_ring(p, ring, 1 - left / self.facts["whole"] if on else 0.0, 7)
        write(p, clock(left), ring, 29, TEXT, align=Qt.AlignmentFlag.AlignHCenter)
        wide = self.width() - 176 - 14
        if on:
            doing = (self.facts["topic"] or "Trabajando") if self.facts["phase"] == "work" else "Descanso"
            write(p, doing, QRectF(176, 28, wide, 22), 15, TEXT, True)
            write(p, f"Ronda {self.facts['round']} de {self.facts['rounds']}", QRectF(176, 50, wide, 18), 12.5, DIM)
        else:
            write(p, "¿Cuántos minutos?", QRectF(176, 28, wide, 22), 15, TEXT, True)
            write(p, rounds(self.facts["done"]), QRectF(176, 50, wide, 18), 12.5, DIM)


class TaskRow(Sized, QAbstractButton):
    def __init__(self, task: dict, parent=None):
        super().__init__(parent)
        self.task = task
        self.setText(task["title"])
        self.setCheckable(True)
        self.setChecked(task["done"])
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(task["title"])

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        ring, done = QRectF(3, 6, 16, 16), self.isChecked()
        p.setPen(Qt.PenStyle.NoPen if done else QPen(TEXT if self.underMouse() or self.hasFocus() else DIM, 1.5))
        p.setBrush(accent() if done else Qt.BrushStyle.NoBrush)
        p.drawEllipse(ring)
        if done:
            icon(p, "check", ring.adjusted(1, 1, -1, -1), INK, 3.2)
        box = QRectF(28, 0, self.width() - 34, 28)
        write(p, self.text(), box, 13, SOFT if done else TEXT)
        if done:
            wide = min(box.width(), QFontMetrics(letters_for(p, 13)).horizontalAdvance(self.text()))
            p.setPen(QPen(SOFT, 1))
            p.drawLine(round(box.left()), 15, round(box.left() + wide), 15)
        p.end()


class TasksPanel(Card):
    """His list, the same one Eris keeps when he tells her."""

    added = pyqtSignal(str)
    marked = pyqtSignal(str, bool)
    cleared = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tasks: list | None = None
        self._clear = WordButton("Borrar hechas", self, plain=True)
        self._clear.clicked.connect(self.cleared)
        self._area = Scroll(self)
        self.line = Line("Agregar una tarea", self)
        self.line.returnPressed.connect(self._add)
        self.put([])

    def _add(self) -> None:
        title = self.line.text().strip()
        if title:
            self.line.clear()
            self.added.emit(title)

    def resizeEvent(self, _event):  # noqa: N802
        wide = self._clear.wants().width()
        self._clear.setGeometry(self.width() - wide - 14, 11, wide, 26)
        self._area.setGeometry(12, 42, self.width() - 20, self.height() - 42 - 42)
        self.line.setGeometry(38, self.height() - 38, self.width() - 52, 28)

    def put(self, tasks: list) -> None:
        if tasks == self.tasks:
            return
        self.tasks = tasks
        inside = QWidget(self._area)
        inside.setStyleSheet("background:transparent;")
        rows = QVBoxLayout(inside)
        rows.setContentsMargins(0, 0, self.px(4), 0)
        rows.setSpacing(0)
        for task in tasks:
            row = TaskRow(task, inside)
            row.clicked.connect(lambda done, i=task["id"]: self.marked.emit(i, done))
            rows.addWidget(row)
        rows.addStretch(1)
        self._area.setWidget(inside)
        self._clear.setVisible(any(t["done"] for t in tasks))
        self.update()

    def draw(self, p, shape):
        write(p, "Tareas", QRectF(16, 12, 70, 22), 15, TEXT, True)
        if self.tasks:
            done = sum(1 for t in self.tasks if t["done"])
            room = (self._clear.x() if done else self.width() - 14) - 80
            write(p, f"{done} de {len(self.tasks)}" + (" hechas" if room > 90 else ""), QRectF(76, 13, room, 22), 12, DIM)
        else:
            write(p, "Anotá algo o decíselo a Eris", QRectF(16, 60, self.width() - 32, 20), 12.5, DIM)
        y = round(self.height() - 24)
        p.setPen(QPen(DIM, 1.6, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(18, y, 28, y)
        p.drawLine(23, y - 5, 23, y + 5)


def menu_style(unit: float = 1) -> str:
    """The menus of the right button, dressed like the bar."""
    def px(n: float) -> int:
        return round(n * unit)
    solid = QColor(PANEL.red(), PANEL.green(), PANEL.blue())
    lit = RAISED if RAISED.alpha() == 255 else QColor(70, 72, 82)
    return (f"QMenu{{background:{css(solid)};color:{css(TEXT)};border:1px solid {css(GROOVE)};padding:{px(6)}px;font-size:{px(13)}px;}}"
            f"QMenu::item{{padding:{px(7)}px {px(26)}px {px(7)}px {px(30)}px;border-radius:7px;}}QMenu::item:selected{{background:{css(lit)};}}"
            f"QMenu::separator{{height:1px;background:{css(GROOVE)};margin:{px(5)}px {px(8)}px;}}"
            f"QMenu::indicator{{width:7px;height:7px;left:12px;border-radius:3px;}}QMenu::indicator:checked{{background:{css(accent())};}}")


def scroll_style(unit: float = 1) -> str:
    return ("QScrollArea{background:transparent;border:none;}"
            f"QScrollBar:vertical{{background:transparent;width:{round(6 * unit)}px;margin:0;}}"
            f"QScrollBar::handle:vertical{{background:{css(GROOVE)};border-radius:{int(3 * unit)}px;min-height:{round(24 * unit)}px;}}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")


# ── the talk ─────────────────────────────────────────────────────────────────

class TalkPanel(Scroll):
    """The last things they said to each other, his at the right."""

    KEEP = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.said: list = []
        inside = QWidget(self)
        inside.setStyleSheet("background:transparent;")
        self._rows = QVBoxLayout(inside)
        self._rows.setContentsMargins(self.px(4), self.px(4), self.px(8), self.px(4))
        self._rows.setSpacing(self.px(8))
        self._rows.addStretch(1)
        self._dots = SoundBars(inside, count=7, thick=4, gap=4)  # she is thinking
        self._dots.setFixedSize(60, 20)
        self._dots.hide()
        self._rows.addWidget(self._dots)
        self.setWidget(inside)
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high))

    def think(self, on: bool) -> None:
        if on == self._dots.isHidden():
            self._dots.set_state("THINKING" if on else "IDLE")
            self._dots.setVisible(on)

    def add(self, hers: bool, text: str) -> None:
        text = text.strip()
        if not text:
            return
        from PyQt6.QtWidgets import QLabel
        self.said = (self.said + [(hers, text)])[-self.KEEP:]
        words = QLabel(text)
        words.setTextFormat(Qt.TextFormat.PlainText)
        words.setWordWrap(True)
        letters = font(13.5 * self.unit)
        words.setFont(letters)
        words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        wide = min(self.px(480), max(QFontMetrics(letters).horizontalAdvance(part) for part in text.split("\n")) + self.px(6 if hers else 30))
        words.setFixedWidth(wide)
        words.setStyleSheet(f"color:{css(TEXT)};" if hers else
                            f"color:{css(TEXT)};background:{css(RAISED)};border-radius:{self.px(13)}px;padding:{self.px(5)}px {self.px(12)}px;")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(words) if hers else row.addStretch(1)
        row.addStretch(1) if hers else row.addWidget(words)
        self._rows.insertLayout(self._rows.count() - 1, row)
        while self._rows.count() > self.KEEP + 2:
            old = self._rows.takeAt(1).layout()
            while old and old.count():
                gone = old.takeAt(0).widget()
                if gone:
                    gone.deleteLater()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if not self.said:
            p, room = QPainter(self.viewport()), self.viewport()
            p.scale(self.unit, self.unit)
            write(p, "Acá queda lo que hablan. Escribile abajo o hablale.", QRectF(0, 0, room.width() / self.unit, room.height() / self.unit), 13, DIM,
                  align=Qt.AlignmentFlag.AlignHCenter)
            p.end()
