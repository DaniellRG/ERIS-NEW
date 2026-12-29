"""The controls of Eris's Settings: switches, lists, fields and cards, dressed like her bar.

They take their colours from ``bar_parts`` (black, glass or light), so the bar and the windows look
like one thing and change together. ``sheet`` is the style of the ordinary Qt controls; ``P`` gives
the same colours as names for a style sheet, always opaque: a window has nothing of its own behind.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui.styles import C, THEMES, _base_dir
from gui.widgets import bar_parts as parts
from gui.widgets.bar_parts import IconButton, Sized, accent, icon, write

_CHEVRON = (_base_dir() / "assets" / "ui" / "chevron_down.svg").as_posix()
WIDE = 250  # the lists and the fields at the right of a row


# ── colours ──────────────────────────────────────────────────────────────────

def panel() -> QColor:
    """The bar's own colour, opaque."""
    return QColor(21, 23, 31) if parts.worn == "glass" else QColor(parts.PANEL)


def tone(color: QColor, under: QColor | None = None) -> QColor:
    """A colour as it looks on the window: the see-through ones are mixed with what is under them."""
    under, part = under or panel(), color.alphaF()
    return QColor(*(round(a * part + b * (1 - part)) for a, b in
                    ((color.red(), under.red()), (color.green(), under.green()), (color.blue(), under.blue()))))


class _Palette:
    """Names for a style sheet; what is not here comes from the theme."""

    _NAMES = {
        "BG": panel, "BG2": panel, "SURFACE": lambda: tone(parts.CARD), "SURFACE2": lambda: tone(parts.CARD),
        "BG3": lambda: tone(parts.RAISED), "HOVER": lambda: tone(parts.HOVER), "BORDER": lambda: tone(parts.EDGE),
        "EDGE": lambda: tone(parts.EDGE), "TEXT": lambda: parts.TEXT, "TEXT_BRIGHT": lambda: parts.TEXT,
        "PRI_LIGHT": lambda: parts.TEXT, "TEXT_DIM": lambda: parts.DIM, "FAINT": lambda: parts.FAINT, "INK": lambda: parts.INK,
        "PRI": accent,
        "SUCCESS": lambda: QColor("#15803d" if parts.worn == "light" else "#4ade80"),
        "WARNING": lambda: QColor("#a15c07" if parts.worn == "light" else "#fbbf24"),
        "ERROR": lambda: QColor("#c81e1e" if parts.worn == "light" else "#ff7a70"),
    }

    def __getattr__(self, name: str) -> str:
        made = self._NAMES.get(name)
        return made().name() if made else getattr(C, name)


P = _Palette()


def sheet() -> str:
    """The style of a window of hers. Made again when she changes her look."""
    fonts = "'Segoe UI Variable Text', 'Segoe UI', 'Inter', 'Noto Sans', sans-serif"
    return f"""
    QDialog {{ background: transparent; }}
    QWidget {{ font-family: {fonts}; }}
    QLabel {{ background: transparent; color: {P.TEXT}; font-size: 13px; }}
    QLabel[role="title"] {{ font-size: 22px; font-weight: 600; }}
    QLabel[role="heading"] {{ font-size: 14px; font-weight: 600; }}
    QLabel[role="hint"] {{ color: {P.TEXT_DIM}; font-size: 12px; }}
    QLabel[role="value"] {{ color: {P.TEXT_DIM}; font-size: 13px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px 4px 2px 0; }}
    QScrollBar::handle:vertical {{ background: {tone(parts.GROOVE).name()}; border-radius: 3px; min-height: 36px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QComboBox, QLineEdit {{
        background: {P.BG3}; color: {P.TEXT}; border: 1px solid {P.BG3}; border-radius: 10px;
        padding: 6px 12px; font-size: 13px; min-height: 18px;
        selection-background-color: {P.PRI}; selection-color: {P.INK};
    }}
    QComboBox:focus, QLineEdit:focus {{ border-color: {P.PRI}; }}
    QComboBox:disabled, QLineEdit:disabled {{ color: {P.FAINT}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: url({_CHEVRON}); width: 12px; height: 12px; margin-right: 10px; }}
    QComboBox QAbstractItemView {{
        background: {P.SURFACE}; color: {P.TEXT}; border: 1px solid {P.EDGE}; outline: none; padding: 4px;
        selection-background-color: {P.BG3}; selection-color: {P.TEXT};
    }}
    QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; }}
    QTextEdit, QPlainTextEdit, QListWidget {{
        background: {P.BG3}; color: {P.TEXT}; border: 1px solid {P.BG3}; border-radius: 10px;
    }}
    QPushButton[role] {{ border: none; border-radius: 16px; padding: 0 18px; min-height: 32px; font-size: 13px; font-weight: 600; }}
    QPushButton[role="quiet"] {{ background: {P.BG3}; color: {P.TEXT}; }}
    QPushButton[role="quiet"]:hover, QPushButton[role="quiet"]:focus {{ background: {tone(parts.GROOVE, tone(parts.RAISED)).name()}; }}
    QPushButton[role="strong"] {{ background: {P.TEXT}; color: {P.INK}; }}
    QPushButton[role="strong"]:hover, QPushButton[role="strong"]:focus {{ background: {P.PRI}; }}
    QPushButton[role="danger"] {{ background: {P.BG3}; color: {P.ERROR}; }}
    QPushButton[role="danger"]:hover, QPushButton[role="danger"]:focus {{ background: {P.ERROR}; color: {P.BG}; }}
    QPushButton[role]:disabled {{ background: {P.SURFACE}; color: {P.FAINT}; }}
    QToolTip {{ background: {P.SURFACE}; color: {P.TEXT}; border: 1px solid {P.EDGE}; padding: 4px 8px; }}
    """


# ── words ────────────────────────────────────────────────────────────────────

def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    made = QLabel(text)
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setWordWrap(wrap)
    if role:
        made.setProperty("role", role)
    return made


def button(text: str, role: str = "quiet") -> QPushButton:
    made = QPushButton(text)
    made.setProperty("role", role)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.setAutoDefault(False)
    return made


# ── controls ─────────────────────────────────────────────────────────────────

class Switch(Sized, QAbstractButton):
    """On or off; it slides."""

    def __init__(self, on: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(42, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._at = 0.0
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(130)
        self._slide.valueChanged.connect(self._to)
        self.toggled.connect(self._go)
        self.setChecked(bool(on))

    def _to(self, at) -> None:
        self._at = float(at)
        self.update()

    def _go(self, on: bool) -> None:
        self._slide.stop()
        if not self.isVisible():
            return self._to(float(on))
        self._slide.setStartValue(self._at)
        self._slide.setEndValue(float(on))
        self._slide.start()

    def paintEvent(self, _event):  # noqa: N802 (Qt name)
        p = self.painter()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(tone(parts.GROOVE))
        p.drawRoundedRect(track, 11, 11)
        p.setOpacity(self._at)
        p.setBrush(accent())
        p.drawRoundedRect(track, 11, 11)
        p.setOpacity(1.0 if self.isEnabled() else 0.4)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(13 + 16 * self._at, self.height() / 2), 8.5, 8.5)
        if self.hasFocus():
            p.setPen(QPen(parts.TEXT, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track, 11, 11)
        p.end()


class Pick(QComboBox):
    """A list of choices, each with what is saved for it. The wheel moves the page, never the choice."""

    def __init__(self, choices=(), saved=None, wide: int = WIDE, parent=None):
        super().__init__(parent)
        self.setFixedWidth(wide)
        self.setMaxVisibleItems(12)
        for words, value in choices:
            self.addItem(words, value)
        if saved is not None:
            self.choose(saved)

    def value(self):
        return self.currentData()

    def choose(self, value) -> None:
        """Pick ``value``; one that is not in the list (saved by hand, or by her) is added, never lost."""
        at = self.findData(value)
        if at < 0:
            self.addItem(str(value), value)
            at = self.count() - 1
        self.setCurrentIndex(at)

    def wheelEvent(self, event):  # noqa: N802
        event.ignore()


class Entry(QWidget):
    """A field; a secret one hides what it holds until the eye is pressed."""

    def __init__(self, text: str = "", hint: str = "", secret: bool = False, wide: int = WIDE, parent=None):
        super().__init__(parent)
        self.entry = QLineEdit(str(text or ""), self)
        self.entry.setPlaceholderText(hint)
        self.eye = None
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.entry)
        if wide:
            self.setFixedWidth(wide)
        if secret:
            self.entry.setEchoMode(QLineEdit.EchoMode.Password)
            self.entry.setTextMargins(0, 0, 24, 0)
            self.eye = IconButton("eye", "Mostrar", self, 26, 16)
            self.eye.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.eye.clicked.connect(self._reveal)

    def text(self) -> str:
        return self.entry.text().strip()

    def _reveal(self) -> None:
        hidden = self.entry.echoMode() == QLineEdit.EchoMode.Password
        self.entry.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.eye.look("eye_off" if hidden else "eye", tip="Ocultar" if hidden else "Mostrar")

    def resizeEvent(self, _event):  # noqa: N802
        if self.eye:
            self.eye.move(self.width() - 32, (self.height() - self.eye.height()) // 2)
            self.eye.raise_()


class Choices(QWidget):
    """One of several buttons. ``choose`` and ``value`` work like in ``Pick``."""

    chosen = pyqtSignal(str)

    def __init__(self, parent=None, gap: int = 6):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(gap)
        self.buttons: dict = {}

    def add(self, name: str, made: QAbstractButton) -> None:
        made.setCheckable(True)
        made.setAutoExclusive(True)
        made.setCursor(Qt.CursorShape.PointingHandCursor)
        made.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        made.clicked.connect(lambda _=False, n=name: self.chosen.emit(n))
        self.buttons[name] = made
        self._row.addWidget(made)

    def names(self) -> list:
        return list(self.buttons)

    def value(self) -> str:
        return next((name for name, made in self.buttons.items() if made.isChecked()), "")

    def choose(self, name: str) -> None:
        (self.buttons.get(name) or next(iter(self.buttons.values()))).setChecked(True)


class Swatch(QAbstractButton):
    """A theme, as its colour."""

    def __init__(self, theme: str, words: str, parent=None):
        super().__init__(parent)
        self._color = QColor(THEMES[theme]["PRI"])
        self.setFixedSize(34, 34)
        self.setToolTip(words)
        self.setAccessibleName(words)

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QRectF(self.rect()).center()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(middle, 10, 10)
        if self.isChecked() or self.underMouse() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(parts.TEXT if self.isChecked() else parts.FAINT, 2))
            p.drawEllipse(middle, 14.5, 14.5)
        p.end()

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent


class LookCard(QAbstractButton):
    """One way to see her, drawn small: what it is before choosing it."""

    def __init__(self, look: str, words: str, parent=None):
        super().__init__(parent)
        self._look, self._still = look, None
        self.setText(words)
        self.setAccessibleName(words)
        self.setFixedHeight(128)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(140, 128)

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        screen = QRectF(2, 2, self.width() - 4, 94)
        shape = QPainterPath()
        shape.addRoundedRect(screen, 14, 14)
        p.fillPath(shape, tone(parts.RAISED))
        p.save()
        p.setClipPath(shape)
        getattr(self, f"_{self._look}")(p, screen)
        p.restore()
        if self.isChecked() or self.underMouse() or self.hasFocus():
            p.setPen(QPen(accent() if self.isChecked() else parts.FAINT, 2))
            p.drawPath(shape)
        write(p, self.text(), QRectF(0, 100, self.width(), 24), 13, parts.TEXT if self.isChecked() else parts.DIM,
              self.isChecked(), Qt.AlignmentFlag.AlignHCenter)
        p.end()

    def _bar(self, p: QPainter, box: QRectF) -> None:
        middle = box.center().x()
        pill = QPainterPath()
        pill.addRoundedRect(QRectF(middle - 38, box.top() - 12, 76, 34), 11, 11)
        p.fillPath(pill, QColor(0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C.PRI))
        for at, tall in enumerate((4, 8, 13, 7, 11, 5, 3)):
            p.drawRoundedRect(QRectF(middle - 16 + at * 5, box.top() + 10 - tall / 2, 2.6, tall), 1.3, 1.3)

    def _orb(self, p: QPainter, box: QRectF) -> None:
        import math
        p.setPen(Qt.PenStyle.NoPen)
        color = QColor(C.PRI)
        for at in range(150):  # points spread evenly on a sphere
            up = 1 - 2 * (at + 0.5) / 150
            turn, out = at * 2.39996, math.sqrt(1 - up * up)
            deep = math.sin(turn) * out
            color.setAlphaF(0.35 + 0.3 * (deep + 1))
            p.setBrush(color)
            size = 0.8 + 0.5 * (deep + 1)
            p.drawEllipse(QPointF(box.center().x() + math.cos(turn) * out * 32, box.center().y() + up * 32), size, size)

    def _face(self, p: QPainter, box: QRectF) -> None:
        from face_design import draw_face_in, still
        if self._still is None:
            self._still = still("smiling")
        draw_face_in(p, box.adjusted(0, -12, 0, 6), self._still)

    def _vrm(self, p: QPainter, box: QRectF) -> None:
        """A cube in the air: her model in three dimensions."""
        x, y, side = box.center().x(), box.center().y(), 27
        wide, tall = side * 0.87, side * 0.5
        top, middle = QPointF(x, y - side), QPointF(x, y)
        left, right = QPointF(x - wide, y - tall), QPointF(x + wide, y - tall)
        down = QPointF(0, side)
        p.setPen(QPen(tone(parts.RAISED), 1.5, join=Qt.PenJoinStyle.RoundJoin))
        for corners, light in (((top, right, middle, left), 150), ((left, middle, middle + down, left + down), 100),
                               ((middle, right, right + down, middle + down), 70)):
            p.setBrush(QColor(C.PRI).lighter(light) if light >= 100 else QColor(C.PRI).darker(150))
            p.drawPolygon(QPolygonF(corners))

    def _body(self, p: QPainter, box: QRectF) -> None:
        middle, floor = box.center().x(), box.bottom()
        hair, skin, dress = QColor(C.PRI), QColor("#f3cdb4"), QColor(16, 16, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hair)
        p.drawRoundedRect(QRectF(middle - 19, floor - 78, 38, 54), 17, 17)
        p.setBrush(dress)
        body = QPainterPath(QPointF(middle - 11, floor - 40))
        body.lineTo(middle + 11, floor - 40)
        body.lineTo(middle + 22, floor + 2)
        body.lineTo(middle - 22, floor + 2)
        body.closeSubpath()
        p.drawPath(body)
        p.setBrush(skin)
        p.drawRoundedRect(QRectF(middle - 4, floor - 48, 8, 12), 3, 3)
        p.drawEllipse(QPointF(middle, floor - 58), 13, 14)
        p.setBrush(hair)
        p.drawChord(QRectF(middle - 15, floor - 76, 30, 32), 10 * 16, 160 * 16)
        p.setBrush(dress)
        for side in (-1, 1):
            p.drawEllipse(QPointF(middle + side * 5, floor - 56), 1.7, 2.6)


class NavPill(QAbstractButton):
    """A section in the column of the left: the open one is a light pill, like the open page of the bar."""

    def __init__(self, drawing: str, words: str, parent=None):
        super().__init__(parent)
        self._drawing = drawing
        self.setText(words)
        self.setCheckable(True)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def enterEvent(self, _event):  # noqa: N802
        self.update()

    leaveEvent = enterEvent

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        over = self.underMouse() or self.hasFocus()
        if self.isChecked() or over:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parts.TEXT if self.isChecked() else tone(parts.CARD))
            p.drawRoundedRect(QRectF(self.rect()), 18, 18)
        ink = parts.INK if self.isChecked() else parts.TEXT if over else parts.DIM
        icon(p, self._drawing, QRectF(13, 9, 18, 18), ink)
        write(p, self.text(), QRectF(41, 0, self.width() - 50, self.height()), 13.5, ink, self.isChecked())
        p.end()


# ── the pages of the bar ──────────────────────────────────────────────────────

class PageRow(QWidget):
    """A page of the bar: its drawing, its name, two arrows and, unless it always stays, a switch."""

    TALL = 42

    def __init__(self, drawing: str, words: str, fixed: bool, parent: PageList):
        super().__init__(parent)
        self._drawing, self.words, self.held = drawing, words, None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.up, self.down = IconButton("up", f"Subir {words}", self), IconButton("down", f"Bajar {words}", self)
        self.seen = None if fixed else Switch(True, self)
        if self.seen:
            self.seen.setAccessibleName(f"Mostrar {words}")

    def resizeEvent(self, _event):  # noqa: N802
        right = self.width() - 18
        if self.seen:
            self.seen.move(right - 42, 9)
        self.down.move(right - 42 - 44, 6)
        self.up.move(right - 42 - 74, 6)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.held = event.position().y()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.held is not None:
            self.parentWidget().carry(self, self.mapToParent(event.position()).y() - self.held)

    def mouseReleaseEvent(self, _event):  # noqa: N802
        if self.held is not None:
            self.held = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.parentWidget().drop()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.parentWidget().carried is self:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tone(parts.HOVER))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(8, 1, -8, -1), 12, 12)
        ink = parts.TEXT if self.seen is None or self.seen.isChecked() else parts.FAINT
        icon(p, self._drawing, QRectF(18, 12, 18, 18), ink)
        write(p, self.words, QRectF(48, 0, self.width() - 200, self.height()), 13.5, ink)
        if self.seen is None:
            write(p, "Siempre", QRectF(self.width() - 68, 0, 50, self.height()), 12, parts.FAINT, align=Qt.AlignmentFlag.AlignRight)
        p.end()


class PageList(QWidget):
    """Which pages the bar shows, and in what order: with the arrows, or carrying a row with the mouse."""

    changed = pyqtSignal()

    def __init__(self, pages: list, order: list, off: list, fixed=(), parent=None):
        super().__init__(parent)
        self.rows = {name: PageRow(drawing, words, name in fixed, self) for name, drawing, words in pages}
        self.carried: PageRow | None = None
        self._order, self._before = list(order), None
        for name, row in self.rows.items():
            row.up.clicked.connect(lambda _=False, n=name: self._step(n, -1))
            row.down.clicked.connect(lambda _=False, n=name: self._step(n, 1))
            if row.seen:
                row.seen.setChecked(name not in off)
                row.seen.toggled.connect(lambda _on, r=row: (r.update(), self.changed.emit()))
        self.setFixedHeight(PageRow.TALL * len(self.rows))
        self._place()

    def names(self) -> list:
        return list(self._order)

    def off(self) -> list:
        return [name for name, row in self.rows.items() if row.seen and not row.seen.isChecked()]

    def resizeEvent(self, _event):  # noqa: N802
        self._place()

    def _place(self) -> None:
        for at, name in enumerate(self._order):
            row = self.rows[name]
            row.resize(self.width(), row.TALL)
            row.up.setEnabled(at > 0)
            row.down.setEnabled(at < len(self._order) - 1)
            if row is not self.carried:
                row.move(0, at * row.TALL)

    def _step(self, name: str, way: int) -> None:
        at = self._order.index(name)
        self._order.insert(at + way, self._order.pop(at))
        self._place()
        self.changed.emit()

    def carry(self, row: PageRow, y: float) -> None:
        """The row goes with the mouse and the others make room for it."""
        if self.carried is None:
            if abs(y - row.y()) < 5:
                return
            self.carried, self._before = row, self.names()
            row.raise_()
        row.move(0, round(min(max(y, 0), self.height() - row.TALL)))
        name = next(n for n, r in self.rows.items() if r is row)
        self._order.remove(name)
        self._order.insert(round(row.y() / row.TALL), name)
        self._place()
        above = self.parentWidget()
        while above and not isinstance(above, QScrollArea):
            above = above.parentWidget()
        if above:  # the list goes on under the edge of the window
            above.ensureWidgetVisible(row, 0, 12)

    def drop(self) -> None:
        if self.carried is None:
            return
        self.carried.update()
        self.carried, before = None, self._before
        self._place()
        if self._order != before:
            self.changed.emit()


# ── cards and rows ───────────────────────────────────────────────────────────

class Row(QWidget):
    """What it is (and what it does) at the left, its control at the right."""

    def __init__(self, title: str, hint: str = "", control: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.control = control
        box = QHBoxLayout(self)
        box.setContentsMargins(18, 11, 18, 11)
        box.setSpacing(20)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.title, self.hint = label(title, wrap=True), label(hint, "hint", wrap=True)
        words.addWidget(self.title)
        words.addWidget(self.hint)
        self.hint.setVisible(bool(hint))
        box.addLayout(words, 1)
        if control is not None:
            box.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
            spoken = getattr(control, "entry", control)
            if not spoken.accessibleName():
                spoken.setAccessibleName(title)
        if isinstance(control, Switch):  # the whole row turns it
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def say(self, hint: str) -> None:
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))

    def mousePressEvent(self, event):  # noqa: N802
        if not isinstance(self.control, Switch):
            event.ignore()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if isinstance(self.control, Switch) and self.rect().contains(event.position().toPoint()):
            self.control.click()


class _Box(QWidget):
    """The surface of a group, with a thin line between its rows."""

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tone(parts.CARD))
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        p.setBrush(tone(parts.RAISED))
        shown = [row for at in range(self.layout().count()) if (row := self.layout().itemAt(at).widget()) and not row.isHidden()]
        for row in shown[1:]:
            p.drawRect(QRectF(18, row.y(), self.width() - 36, 1))
        p.end()


class Group(QWidget):
    """A few rows about one thing, under its name."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(9)
        self.heading = label(title, "heading")
        self.heading.setContentsMargins(4, 0, 0, 0)
        whole.addWidget(self.heading)
        self.heading.setVisible(bool(title))
        self.box = _Box()
        self._rows = QVBoxLayout(self.box)
        self._rows.setContentsMargins(0, 3, 0, 3)
        self._rows.setSpacing(0)
        whole.addWidget(self.box)

    def row(self, title: str, hint: str = "", control: QWidget | None = None) -> Row:
        made = Row(title, hint, control)
        self._rows.addWidget(made)
        return made

    def put(self, inside: QWidget, margins=(18, 12, 18, 14)) -> QWidget:
        """Something that takes the whole width of the card."""
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(*margins)
        box.addWidget(inside)
        self._rows.addWidget(holder)
        return holder


class Page(QScrollArea):
    """One section: its groups, one under the other."""

    def __init__(self, *groups: QWidget, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        box = QVBoxLayout(inside)
        box.setContentsMargins(28, 6, 22, 24)
        box.setSpacing(24)
        self.verticalScrollBar().rangeChanged.connect(  # the cards stay as wide with the scroll bar and without it
            lambda _low, high: box.setContentsMargins(28, 6, 12 if high else 22, 24))
        for group in groups:
            box.addWidget(group)
        box.addStretch()
        self.setWidget(inside)
