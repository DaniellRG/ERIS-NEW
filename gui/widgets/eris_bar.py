"""Eris as a bar: a black pill that hangs from the top edge of the screen, and nothing else.

Closed it says little: what plays, her sound bars, the time (or what is left of a focus round).
A press opens it: music, weather, reminders, focus, tasks, the last things they said and a line
to ask her anything. It is one more way to see her, chosen in Settings → Apariencia
(``floating_visual: "bar"``) next to the orb, the body and the 3D model.

The keyboard stays with the program he is using until he presses the line (or opens it with
Alt+Q), and goes back to it afterwards. ``core/bar_desk.py`` brings what it shows.
See odd/tasks/eris-bar.md.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QEvent, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QStyle, QWidget

from core import bar_desk
from gui.widgets import quick_menu
from gui.widgets.bar_parts import (
    DIM, PANEL, TEXT, Card, FocusCard, FocusPanel, IconButton, Line, MusicCard, ReminderCard, SoundBars,
    TalkPanel, TasksCard, TasksPanel, WeatherCard, accent, clock, draw_cover, icon, squared, time_left, write,
)

PLACE = Path(__file__).resolve().parents[2] / "data" / "eris_bar.json"
EAR = 10                             # the curve that joins the pill with the edge of the screen
CLOSED, TALKING, TALL = 210, 262, 32  # the closed bar: at rest, when something moves in it, and its height
OPEN_W, OPEN_H = 720, 294
GONE_FOR = 0.9                       # seconds the mouse may be away before it closes by itself
_DRAG = 5
_NOT_ACTIVE, _EX_STYLE = 0x08000000, -20  # WS_EX_NOACTIVATE, GWL_EXSTYLE
PAGES = (("home", "Inicio"), ("timer", "Concentración"), ("chat", "Charla"))


def outline(middle: float, wide: float, tall: float, corner: float, ear: float = EAR) -> QPainterPath:
    """A shape that grows out of the top edge: outward curves above, round corners below."""
    left, right = middle - wide / 2, middle + wide / 2
    path = QPainterPath(QPointF(left - ear, 0))
    path.quadTo(left, 0, left, ear)
    path.lineTo(left, tall - corner)
    path.quadTo(left, tall, left + corner, tall)
    path.lineTo(right - corner, tall)
    path.quadTo(right, tall, right, tall - corner)
    path.lineTo(right, ear)
    path.quadTo(right, 0, right + ear, 0)
    path.closeSubpath()
    return path


class ErisBar(QWidget):
    arrived = pyqtSignal(dict)  # from the desk's thread

    def __init__(self, open_settings=lambda: None, desk=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Eris")
        self.setFixedSize(OPEN_W + 2 * EAR, OPEN_H + 2)
        self.setStyleSheet(f"QToolTip{{background:#1c1c20;color:{TEXT.name()};border:1px solid #333;padding:4px 7px;}}")
        self._open_settings = open_settings
        self.state, self.facts = "IDLE", {"track": None, "focus": {"on": False, "done": 0}, "clip": False}
        self.opened = self.pinned = self._wanted = self._muted = False
        self._clock_said = ""
        self._previous = None        # the window that had the keyboard before
        self._keyboard = False
        self._part = 0.0             # 0 closed, 1 open
        self._wide = float(CLOSED)
        self._cover, self._picture = QPixmap(), None
        self._left_at = None
        self._grip = self._from = None
        self._dragged = False

        self._bars = SoundBars(self, count=23)
        self._build_inside()
        self._move = QVariantAnimation(self)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._move.valueChanged.connect(self._grow)
        self._move.finished.connect(self._settled)
        self._swell = QVariantAnimation(self)
        self._swell.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._swell.valueChanged.connect(self._widen)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._each_moment)
        self.desk = desk or bar_desk.Desk(self.arrived.emit)
        self.arrived.connect(self._put)
        self._place()
        self._settled()

    # ── what is inside when it is open ──

    def _build_inside(self) -> None:
        self._inside = QWidget(self)
        self._inside.setGeometry(EAR, 0, OPEN_W, OPEN_H)
        self._tabs = []
        for at, (name, words) in enumerate(PAGES):
            tab = IconButton(name, words, self._inside, 34, 18)
            tab.setCheckable(True)
            tab.move(OPEN_W // 2 - 57 + at * 40, 9)
            tab.clicked.connect(lambda _=False, n=at: self.turn_to(n))
            self._tabs.append(tab)
        self._mic = IconButton("mic", "Silenciar a Eris", self._inside)
        self._moon = IconButton("moon", "Que no me hable si no le hablo", self._inside)
        self._pin = IconButton("pin", "Dejar abierta", self._inside)
        self._gear = IconButton("gear", "Configuración", self._inside)
        for at, button in enumerate((self._mic, self._moon, self._pin, self._gear)):
            button.move(OPEN_W - 16 - 30 * (4 - at) - 4 * (3 - at), 11)
        self._mic.clicked.connect(lambda: self._press("toggle_mute"))
        self._moon.clicked.connect(lambda: self._press("toggle_quiet"))
        self._pin.clicked.connect(self._toggle_pin)
        self._gear.clicked.connect(self._settings)

        self._pages = [QWidget(self._inside) for _ in PAGES]
        for page in self._pages:
            page.setGeometry(16, 50, OPEN_W - 32, 180)
        home, work, talk = self._pages
        self.music, self.weather, self.reminder = MusicCard(home), WeatherCard(home), ReminderCard(home)
        self.focus, self.tasks = FocusCard(home), TasksCard(home)
        self.music.setGeometry(0, 0, 312, 180)
        self.weather.setGeometry(322, 0, 178, 85)
        self.reminder.setGeometry(510, 0, 178, 85)
        self.focus.setGeometry(322, 95, 178, 85)
        self.tasks.setGeometry(510, 95, 178, 85)
        self.round, self.list = FocusPanel(work), TasksPanel(work)
        self.round.setGeometry(0, 0, 334, 180)
        self.list.setGeometry(344, 0, 344, 180)
        self.talk = TalkPanel(talk)
        self.talk.setGeometry(0, 0, OPEN_W - 32, 180)

        self._ask = Card(self._inside)
        self._ask.setGeometry(16, 240, OPEN_W - 32, 40)
        self._voice = SoundBars(self._ask, count=9, thick=2.6, gap=2.6)
        self._voice.setGeometry(12, 10, 50, 20)
        self.line = Line("Pedile algo a Eris", self._ask, 13.5)
        self.line.setGeometry(72, 5, OPEN_W - 32 - 72 - 120, 30)
        self._clip = IconButton("clip", "Grabar la pantalla", self._ask)
        self._mark = IconButton("mark", "Que te marque algo en la pantalla", self._ask)
        self._send = IconButton("send", "Enviar", self._ask, 28, 16, solid=True)
        for button, x in ((self._clip, 112), (self._mark, 78), (self._send, 40)):
            button.move(OPEN_W - 32 - x, 5 if button is not self._send else 6)

        desk = lambda work, *args: self.desk.do(work, *args)  # noqa: E731
        self.music.order.connect(lambda name, source: desk(bar_desk.press, name, source))
        self.music.moved.connect(lambda seconds, source: desk(bar_desk.seek, seconds, source))
        self.music.wanted.connect(lambda: self.begin("Poné "))
        self.weather.pressed.connect(lambda: self.ask("¿Qué clima va a hacer hoy?"))
        self.reminder.pressed.connect(lambda: self.begin("Recordame "))
        self.focus.pressed.connect(lambda: self.turn_to(1))
        self.focus.button.clicked.connect(lambda: self._focus(None if self.facts["focus"]["on"] else 25))
        self.tasks.pressed.connect(lambda: self.turn_to(1))
        self.round.begin.connect(self._focus)
        self.round.end.connect(lambda: self._focus(None))
        self.list.added.connect(lambda title: desk(bar_desk.add_task, title))
        self.list.marked.connect(lambda task, done: desk(bar_desk.mark_task, task, done))
        self.list.cleared.connect(lambda: desk(bar_desk.clear_done))
        self.line.returnPressed.connect(self._say)
        self._send.clicked.connect(self._say_or_hush)
        self._clip.clicked.connect(lambda: self._press("toggle_clip"))
        self._mark.clicked.connect(lambda: self.begin("Marcame "))
        for line in (self.line, self.list.line):
            line.installEventFilter(self)
        self.page = 0
        self.turn_to(0)

    def turn_to(self, page: int) -> None:
        self.page = page
        for at, (tab, sheet) in enumerate(zip(self._tabs, self._pages)):
            tab.setChecked(at == page)
            sheet.setVisible(at == page)
        self.update()

    # ── his orders ──

    def _press(self, name: str) -> None:
        quick_menu._ask(name)
        self._switches()
        self.desk.look_now()

    def _switches(self) -> None:
        muted, quiet = bool(quick_menu._ask("is_muted")), bool(quick_menu._ask("is_quiet"))
        self._muted = muted
        self._mic.hot = QColor(255, 99, 88)
        self._mic.look("mic_off" if muted else "mic", muted, "Activar la voz de Eris" if muted else "Silenciar a Eris")
        self._moon.look(lit=quiet, tip="Que me hable cuando quiera" if quiet else "Que no me hable si no le hablo")
        self._pin.look(lit=self.pinned, tip="Que se cierre sola" if self.pinned else "Dejar abierta")
        self._clip.hot = QColor(255, 99, 88)
        clip = bool(self.facts.get("clip"))
        self._clip.look("stop" if clip else "clip", clip, "Parar la grabación" if clip else "Grabar la pantalla")
        speaking = self.state == "SPEAKING"
        self._send.look("stop" if speaking else "send", tip="Que se calle" if speaking else "Enviar")

    def _toggle_pin(self) -> None:
        self.pinned = not self.pinned
        self._switches()

    def _settings(self) -> None:
        self.close_up()
        self._open_settings()

    def _focus(self, minutes) -> None:
        from core import focus_mode
        self.desk.do(focus_mode.start, minutes) if minutes else self.desk.do(focus_mode.stop)

    def _say_or_hush(self) -> None:
        self._press("stop_speaking") if self.state == "SPEAKING" else self._say()

    def _say(self) -> None:
        text = self.line.text().strip()
        if text:
            self.line.clear()
            self.ask(text)

    def ask(self, text: str) -> None:
        """Hand it to her, and stay on the talk: with her voice off the answer is only read."""
        self.turn_to(2)
        quick_menu._ask("send", text)

    def begin(self, text: str) -> None:
        """Leave the order begun in the line, for him to finish."""
        self.line.setText(text)
        self.take_keyboard(self.line)

    # ── what she and the PC tell it ──

    def set_state(self, state: str) -> None:
        self.state = state
        self._bars.set_state(state)
        self._voice.set_state(state)
        self._switches()
        wanted = TALKING if state in ("SPEAKING", "THINKING") else CLOSED
        if wanted != self._swell.endValue():
            self._swell.stop()
            self._swell.setDuration(self._lasts(260))
            self._swell.setStartValue(self._wide)
            self._swell.setEndValue(float(wanted))
            self._swell.start()
        self.update()

    def said(self, hers: bool, text: str) -> None:
        self.talk.add(hers, text)

    def _put(self, facts: dict) -> None:
        if not self._wanted:
            return
        self.facts.update(facts)
        track, picture = self.facts["track"], self.facts.get("picture", b"")
        if picture != self._picture:
            self._picture, self._cover = picture, squared(picture, 22, self.devicePixelRatioF())
        self.music.put(track, picture)
        self.focus.put(self.facts["focus"])
        self.round.put(self.facts["focus"])
        if "tasks" in facts:
            self.tasks.put(facts["tasks"])
            self.list.put(facts["tasks"])
            self.reminder.put(facts["reminder"])
            self.weather.put(facts["weather"])
        self._switches()
        hidden = bool(facts.get("hidden")) and not self._keyboard  # a game or a film has the whole screen
        if hidden == self.isVisible():
            self.setVisible(not hidden)
        self.update()

    # ── open and close ──

    def show_bar(self) -> None:
        self._wanted = True
        self.show()
        self._can_be_active(False)
        self.raise_()
        self._tick.start(200)
        self.desk.start()

    def hide_bar(self) -> None:
        self._wanted = False
        self._tick.stop()
        self.desk.stop()
        self.hide()

    def open_up(self, keyboard: bool = False) -> None:
        if not self.opened:
            self.opened = self.desk.open = True
            self._left_at = None
            self._switches()
            self.desk.look_now()
            self._run(1.0, 280)
        self.show()
        if keyboard:
            self.take_keyboard(self.line)

    def close_up(self) -> None:
        if not self.opened:
            return
        self.opened = self.desk.open = False
        self.give_back_keyboard()
        self._run(0.0, 200)

    def toggle(self) -> None:
        self.close_up() if self.opened else self.open_up(keyboard=True)

    def _lasts(self, ms: int) -> int:
        """Nothing slides on a PC whose animations are turned off."""
        return ms if self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) else 0

    def _run(self, to: float, ms: int) -> None:
        self._move.stop()
        self.clearMask()
        self._veil = QGraphicsOpacityEffect(self._inside)
        self._inside.setGraphicsEffect(self._veil)
        self._inside.setVisible(True)
        self._move.setDuration(self._lasts(ms))
        self._move.setStartValue(self._part)
        self._move.setEndValue(to)
        self._grow(self._part)
        self._move.start()

    def _grow(self, part) -> None:
        self._part = float(part)
        if self._inside.graphicsEffect() is not None:
            self._veil.setOpacity(max(0.0, (self._part - 0.55) / 0.45))
        self._bars.setVisible(self._part < 0.35)
        self._lay_bars()
        self.update()

    def _widen(self, wide) -> None:
        self._wide = float(wide)
        self._lay_bars()
        if not self._move.state() == QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def _lay_bars(self) -> None:
        middle, tall = self.width() / 2, 20
        room = self._wide - 2 * 54
        self._bars.setGeometry(round(middle - room / 2), round((self._height() - tall) / 2), round(room), tall)

    def _settled(self) -> None:
        """At rest: no veil, and only the shape takes the mouse."""
        self._inside.setGraphicsEffect(None)
        self._inside.setVisible(self.opened)
        self._bars.setVisible(not self.opened)
        self._lay_bars()
        self._cut()
        self.update()

    def _cut(self) -> None:
        self.setMask(QRegion(self._box()))

    def _box(self) -> QRect:
        wide = self._width() + 2 * EAR + 2
        return QRectF((self.width() - wide) / 2, 0, wide, self._height() + 2).toAlignedRect().intersected(self.rect())

    def _width(self) -> float:
        return self._wide + (OPEN_W - self._wide) * self._part

    def _height(self) -> float:
        return TALL + (OPEN_H - TALL) * self._part

    # ── the keyboard ──

    def _can_be_active(self, may: bool) -> None:
        """A press on the bar must not take the keyboard from the game or the text he is in."""
        if os.name != "nt" or QGuiApplication.platformName() != "windows":
            return
        import ctypes
        user32, hwnd = ctypes.windll.user32, int(self.winId())
        style = user32.GetWindowLongW(hwnd, _EX_STYLE)
        user32.SetWindowLongW(hwnd, _EX_STYLE, style & ~_NOT_ACTIVE if may else style | _NOT_ACTIVE)

    def take_keyboard(self, line) -> None:
        if not self._keyboard:
            self._previous = quick_menu._foreground()
            self._keyboard = True
            self._can_be_active(True)
        self.activateWindow()
        line.setFocus()
        line.end(False)

    def give_back_keyboard(self, to_him: bool = True) -> None:
        if not self._keyboard:
            return
        self._keyboard = False
        ours = self.isActiveWindow()
        for line in (self.line, self.list.line):
            line.clearFocus()
        self._can_be_active(False)
        if to_him and ours:
            quick_menu._restore_foreground(self._previous)
        self._previous = None

    def eventFilter(self, watched, event):  # noqa: N802 (Qt name)
        if event.type() == QEvent.Type.MouseButtonPress and watched in (self.line, self.list.line):
            self.take_keyboard(watched)
        return super().eventFilter(watched, event)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self._keyboard and not self.isActiveWindow():
            QTimer.singleShot(120, self._maybe_elsewhere)

    def _maybe_elsewhere(self) -> None:
        if self._keyboard and not self.isActiveWindow():  # he went on with something else
            self.give_back_keyboard(to_him=False)
            if not self.pinned:
                self.close_up()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close_up()
            return
        super().keyPressEvent(event)

    # ── the mouse ──

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._grip, self._from, self._dragged = event.globalPosition().x(), self.x(), False

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._grip is None:
            return
        gone = event.globalPosition().x() - self._grip
        if self._dragged or abs(gone) > _DRAG:
            self._dragged = True
            self._put_at(self._from + gone + self.width() / 2, event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._grip is None:
            return
        self._grip = None
        if self._dragged:
            self._keep_place()
        elif not self.opened:
            self.open_up()

    def _each_moment(self) -> None:
        if self.opened:
            for card in (self.music, self.focus, self.round):
                card.update()
        elif self._hour() != self._clock_said:
            self._clock_said = self._hour()
            self.update()
        if not self.opened or self.pinned or self._keyboard or self._grip is not None:
            self._left_at = None
            return
        near = self._box().adjusted(-14, -14, 14, 14).contains(self.mapFromGlobal(QCursor.pos()))
        if near:
            self._left_at = None
        elif self._left_at is None:
            self._left_at = time.monotonic()
        elif time.monotonic() - self._left_at > GONE_FOR:
            self.close_up()

    # ── its place on the edge ──

    def _place(self) -> None:
        """Where he left it on the edge, or the middle of the main screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        middle = screen.geometry().center()
        try:
            kept = json.loads(PLACE.read_text(encoding="utf-8"))
            where = next((s for s in QGuiApplication.screens() if s.name() == kept["screen"]), screen)
            area = where.geometry()
            middle = area.center()
            middle.setX(round(area.left() + area.width() * float(kept["part"])))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._put_at(middle.x(), middle)

    def _put_at(self, middle: float, near) -> None:
        screen = QGuiApplication.screenAt(near) or QGuiApplication.primaryScreen()
        area = screen.geometry()
        half = self.width() / 2
        if abs(middle - area.center().x()) < 24:  # it likes the middle
            middle = area.center().x()
        low, high = area.left() + half - EAR, area.right() + 1 - half + EAR
        self.move(round(max(low, min(high, middle)) - half), area.top())

    def _keep_place(self) -> None:
        middle = self.geometry().center()
        screen = QGuiApplication.screenAt(middle) or QGuiApplication.primaryScreen()
        area = screen.geometry()
        try:
            PLACE.parent.mkdir(parents=True, exist_ok=True)
            PLACE.write_text(json.dumps({"screen": screen.name(), "part": (middle.x() - area.left()) / area.width()}), encoding="utf-8")
        except OSError as exc:
            print(f"[ERIS] [BARRA] No pude guardar su lugar: {type(exc).__name__}")

    # ── the drawing ──

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        shape = outline(self.width() / 2, self._width(), self._height(), 15 + 11 * self._part)
        p.fillPath(shape, PANEL)
        p.setClipRect(QRectF(0, 1.5, self.width(), self.height()))  # no line where it meets the edge
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(shape)
        p.setClipping(False)
        if self._part < 0.35:
            p.setOpacity(1 - self._part / 0.35)
            self._draw_closed(p)
        if self._part > 0.55:
            p.setOpacity((self._part - 0.55) / 0.45)
            write(p, PAGES[self.page][1], QRectF(EAR + 22, 11, 200, 30), 16, TEXT, True)
        p.end()

    def _hour(self) -> str:
        focus = self.facts["focus"]
        return clock(time_left(focus)) if focus["on"] else time.strftime("%H:%M")

    def _draw_closed(self, p: QPainter) -> None:
        middle = TALL / 2 - 1
        left, right = (self.width() - self._wide) / 2, (self.width() + self._wide) / 2
        track, focus = self.facts["track"], self.facts["focus"]
        spot = QRectF(left + 9, middle - 11, 22, 22)
        if self.facts.get("clip"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 69, 58))
            p.drawEllipse(spot.center(), 5, 5)
        elif self._muted or self.state == "MUTED":
            icon(p, "mic_off", spot.adjusted(2, 2, -2, -2), QColor(255, 99, 88))
        elif track:
            draw_cover(p, self._cover, spot, 6)
        else:
            write(p, "Eris", QRectF(left + 13, 0, 40, TALL - 2), 12.5, TEXT if self.state != "IDLE" else DIM, True)
        color = TEXT if not focus["on"] else accent() if focus["phase"] == "work" else DIM
        write(p, self._hour(), QRectF(right - 66, 0, 53, TALL - 2), 12.5, color, True, Qt.AlignmentFlag.AlignRight)


# ── from the main window (Qt thread) ─────────────────────────────────────────

_bar: ErisBar | None = None


def current() -> ErisBar | None:
    """The bar, while he has it chosen and Qt has not deleted it."""
    if _bar is None:
        return None
    from PyQt6 import sip
    return None if sip.isdeleted(_bar) or not _bar._wanted else _bar


def sync(wanted: bool, open_settings=None, state: str = "IDLE") -> None:
    """Put the bar on the screen, or take it away."""
    global _bar
    bar = current()
    if wanted and bar is None:
        from PyQt6 import sip
        if _bar is None or sip.isdeleted(_bar):
            _bar = ErisBar(open_settings or (lambda: None))
        _bar.show_bar()
        _bar.set_state(state)
    elif not wanted and bar is not None:
        bar.hide_bar()


def set_state(state: str) -> None:
    bar = current()
    if bar:
        bar.set_state(state)


def heard(line: str) -> None:
    """A line of her log: only what they say to each other goes to the bar."""
    bar = current()
    who, _, text = line.partition(":")
    if bar and who in ("Tú", "Tú (voz local)", "ERIS", "ERIS (offline)"):
        bar.said(who.startswith("ERIS"), text)


def toggle() -> bool:
    """Alt+Q while the bar is her: open it with the keyboard, or close it. False when there is no bar."""
    bar = current()
    if bar is None:
        return False
    bar.toggle()
    return True
