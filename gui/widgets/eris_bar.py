"""Eris as a bar: a pill that hangs from the top edge of the screen, and nothing else.

Closed it says little: what plays, her sound bars, the time (or what is left of a focus round), and
for a moment what just happened. A press opens ten pages (`PAGES`): the day at a glance, music,
calendar, files at hand, what was copied, focus with tasks and notes, the controls of the PC, its
programs, the talk and herself; under all of them, a line to ask her anything, which also offers what he
may be naming (`core/bar_find.py`). While it is closed, what she hears and says is written under it. It is one more way to see her,
chosen in Settings → Apariencia (``floating_visual: "bar"``) next to the orb, the body and the 3D model.

The keyboard stays with the program in use until a line is pressed (or it is opened with Alt+Q), and
goes back to it afterwards. ``core/bar_desk.py`` brings what it shows, ``gui/widgets/bar_pages.py``
draws it. See odd/tasks/eris-bar.md.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QEasingCurve, QEvent, QPointF, QRect, QRectF, Qt, QTimer, QUrl, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QDesktopServices, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PyQt6.QtWidgets import QApplication, QFileDialog, QGraphicsOpacityEffect, QStyle, QWidget

from core import bar_desk, bar_find, bar_keep, bar_pc, captions, voice_meter
from gui.widgets import bar_parts, quick_menu
from gui.widgets.bar_pages import (
    AgendaCard, AppsPage, BigMusic, ClipboardPage, ControlsPage, DayCard, FilesPage, MonthCard, NotesCard, NotesPanel, WordsCard,
)
from gui.widgets.bar_search import Finds
from gui.widgets.bar_self import HerselfPage
from gui.widgets.bar_parts import (
    CARD, DIM, EDGE, PANEL, TEXT, Card, FocusCard, FocusPanel, IconButton, Line, MusicCard, ReminderCard, SoundBars,
    TalkPanel, TasksCard, TasksPanel, WeatherCard, accent, clock, draw_cover, font, icon, squared, time_left, write,
)

PLACE = Path(__file__).resolve().parents[2] / "data" / "eris_bar.json"
EAR = 10                             # the curve that joins the pill with the edge of the screen
CLOSED, TALKING, TALL = 210, 262, 32  # the closed bar: at rest, when something moves in it, and its height
OPEN_W, INNER = 820, 788             # the open bar, and what is left for the pages
HEAD, FOOT = 54, 64                  # above and below a page: the tabs, and the line to ask her
NOTICE_W, NOTICE_TALL = 360, 30      # the row that drops for a moment with something that happened, or with what is said
HIS_FOR, STALE = 7.0, 90.0           # seconds what he said stays written, and how old a reply may be when her voice begins
KNOWN_FOR = 600.0                    # how long the list of programs is good
GONE_FOR = 0.9                       # seconds the mouse may be away before it closes by itself
_DRAG = 5
_NOT_ACTIVE, _EX_STYLE = 0x08000000, -20  # WS_EX_NOACTIVATE, GWL_EXSTYLE
PAGES = {  # name: (its drawing, its words, how tall it is)
    "home": ("home", "Inicio", 184), "music": ("note", "Música", 194), "calendar": ("calendar", "Calendario", 238),
    "files": ("folder", "Archivos", 172), "clipboard": ("copied", "Portapapeles", 178), "timer": ("timer", "Concentración", 190),
    "controls": ("sliders", "Controles", 208), "apps": ("grid", "Aplicaciones", 236), "chat": ("chat", "Charla", 224),
    "eris": ("bars", "Eris", 208),
}
TALLEST = HEAD + FOOT + max(tall for _, _, tall in PAGES.values())
_ALERT, _LIVE = QColor(255, 99, 88), QColor(255, 159, 10)
_TAGS = {"RECORDATORIO": "bell", "AVISO": "bell", "IA": "check", "GPT": "check", "CLIP": "clip", "IMAGEN": "camera", "WEB": "bell",
         "CONCENTRACIÓN": "timer"}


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
        self.setFixedSize(OPEN_W + 2 * EAR, TALLEST + 2)
        self.setAcceptDrops(True)
        bar_parts.wear(bar_desk.style())
        self._open_settings = open_settings
        self.state, self.facts = "IDLE", {"track": None, "focus": {"on": False, "done": 0}, "clip": False, "listening": {}}
        self.opened = self.pinned = self._wanted = self._muted = False
        self._clock_said = ""
        self._previous = None        # the window that had the keyboard before
        self._keyboard = False
        self._part = 0.0             # 0 closed, 1 open
        self._wide = float(CLOSED)
        self._cover, self._picture = QPixmap(), None
        self._left_at = None
        self._held = False           # a window of the PC is open for him (choosing files): do not close
        self._tall = float(HEAD + FOOT + PAGES["home"][2])  # how tall it is when open: each page has its own
        self._drop = 0.0             # how much of the notice is out
        self._notice, self._notices = None, []
        self._heard_song, self._behind = None, QPixmap()
        self._grip = self._from = None
        self._dragged = self._over = False
        self._to_say: list = []      # (what she is about to say, when it was written)
        self._captions, self._reading, self._ticked, self._his_until = None, False, 0.0, 0.0
        self._caption, self._drawn, self._light = ("", False), ("", False), 1.0  # (words, are they his)
        self._named = ""             # the page under the mouse
        self._known, self._known_at, self._faces = None, -KNOWN_FOR, {}  # his programs and their pictures
        self._rolled = 0             # what the wheel turned and was not used yet

        self._bars = SoundBars(self, count=23)
        self.desk = desk or bar_desk.Desk(self.arrived.emit)
        self._move = QVariantAnimation(self)
        self._move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._move.valueChanged.connect(self._grow)
        self._move.finished.connect(self._settled)
        self._swell = QVariantAnimation(self)
        self._swell.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._swell.valueChanged.connect(self._widen)
        self._stretch = QVariantAnimation(self)
        self._stretch.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._stretch.valueChanged.connect(self._grow_page)
        self._fall = QVariantAnimation(self)
        self._fall.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fall.valueChanged.connect(self._drop_notice)
        self._shine = QVariantAnimation(self)
        self._shine.setStartValue(0.35)
        self._shine.setEndValue(1.0)
        self._shine.valueChanged.connect(self._light_caption)
        self._follow = QTimer(self)
        self._follow.timeout.connect(self._follow_voice)
        self._told_for = QTimer(self)
        self._told_for.setSingleShot(True)
        self._told_for.timeout.connect(self._next_notice)
        QApplication.clipboard().dataChanged.connect(self._copied)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._each_moment)
        self._build_inside()
        self.arrived.connect(self._put)
        self._place()
        self._settled()

    # ── what is inside when it is open ──

    def _build_inside(self) -> None:
        self.setStyleSheet(f"QToolTip{{background:{'#fff' if bar_parts.worn == 'light' else '#1c1c20'};color:{TEXT.name()};"
                           "border:1px solid #555;padding:4px 7px;}")
        self._inside = QWidget(self)
        self._inside.setGeometry(EAR, 0, OPEN_W, round(self._tall))
        self._tabs, self._pages = {}, {}
        wide = 34 * len(PAGES)
        for at, (name, (drawing, words, tall)) in enumerate(PAGES.items()):
            tab = IconButton(drawing, words, self._inside, 32, 17, tab=True)
            tab.setCheckable(True)
            tab.move((OPEN_W - wide) // 2 + 1 + at * 34, 11)
            tab.clicked.connect(lambda _=False, n=name: self.turn_to(n))
            tab.setToolTip("")  # its name takes the place of the title at once
            tab.installEventFilter(self)
            self._tabs[name] = tab
            self._pages[name] = page = QWidget(self._inside)
            page.setGeometry(16, HEAD, INNER, tall)
        self._mic = IconButton("mic", "Silenciar a Eris", self._inside)
        self._moon = IconButton("moon", "Que no me hable si no le hablo", self._inside)
        self._pin = IconButton("pin", "Dejar abierta", self._inside)
        self._gear = IconButton("gear", "Configuración de Eris", self._inside)
        for at, button in enumerate((self._mic, self._moon, self._pin, self._gear)):
            button.move(OPEN_W - 14 - 32 * (4 - at), 12)
        self._mic.clicked.connect(lambda: self._press("toggle_mute"))
        self._moon.clicked.connect(lambda: self._press("toggle_quiet"))
        self._pin.clicked.connect(self._toggle_pin)
        self._gear.clicked.connect(self._settings)

        self._build_home(self._pages["home"])
        self._build_music(self._pages["music"])
        self._build_month(self._pages["calendar"])
        self._build_files(self._pages["files"])
        self._build_work(self._pages["timer"])
        self._build_pc()
        self.talk = TalkPanel(self._pages["chat"])
        self.talk.setGeometry(0, 0, INNER, PAGES["chat"][2])
        self.herself = HerselfPage(self._pages["eris"])
        self.herself.setGeometry(0, 0, INNER, PAGES["eris"][2])
        self.herself.pressed.connect(self._of_her)
        self.herself.changed.connect(self._switch)
        self._build_line()
        for line in self._lines:
            line.installEventFilter(self)
        self.page = "home"
        self.turn_to("home")

    def _order(self, work, *args) -> None:
        self.desk.do(work, *args)

    def _build_home(self, home) -> None:
        self.music, self.weather, self.reminder = MusicCard(home), WeatherCard(home), ReminderCard(home)
        self.day, self.focus, self.tasks, self.jotted = DayCard(home), FocusCard(home), TasksCard(home), NotesCard(home)
        self.music.setGeometry(0, 0, 296, 184)
        for at, card in enumerate((self.day, self.weather, self.reminder, self.focus, self.tasks, self.jotted)):
            card.setGeometry(306 + at % 3 * 162, at // 3 * 97, 158 if at % 3 == 2 else 152, 87)
        self.music.wanted.connect(lambda: self.begin("Poné "))
        self._join_music(self.music)
        self.weather.pressed.connect(lambda: self.ask("¿Qué clima va a hacer hoy?"))
        self.day.pressed.connect(lambda: self.turn_to("calendar"))
        self.reminder.pressed.connect(lambda: self.begin("Recordame ") if not self.reminder.entry else self.turn_to("calendar"))
        for card in (self.focus, self.tasks, self.jotted):
            card.pressed.connect(lambda: self.turn_to("timer"))
        self.focus.button.clicked.connect(lambda: self._focus(None if self.facts["focus"]["on"] else 25))

    def _join_music(self, card) -> None:
        card.order.connect(lambda name, source: self._order(bar_desk.press, name, source))
        card.moved.connect(lambda seconds, source: self._order(bar_desk.seek, seconds, source))

    def _build_music(self, page) -> None:
        self.song, self.words = BigMusic(page), WordsCard(page)
        self.song.setGeometry(0, 0, 490, 194)
        self.words.setGeometry(500, 0, INNER - 500, 194)
        self.song.wanted.connect(lambda: self.begin("Poné "))
        self._join_music(self.song)
        self._join_sound(self.song, self.words)

    def _join_sound(self, card, list_) -> None:
        """Volume, mute and the speakers, the same in the music and in the controls."""
        card.volume.moved.connect(lambda level: self.desk.do_last(bar_pc.set_volume, level))
        card.mute.clicked.connect(lambda: self._order(bar_pc.set_mute, not card.muted))
        card.out.clicked.connect(lambda: self.desk.bring("outputs", bar_pc.outputs))
        list_.chosen.connect(lambda device: self._order(bar_pc.set_output, device))

    def _build_month(self, page) -> None:
        self.month, self.agenda = MonthCard(page), AgendaCard(page)
        self.month.setGeometry(0, 0, 330, 238)
        self.agenda.setGeometry(340, 0, INNER - 340, 238)
        self.month.turned.connect(self._ask_month)
        self.month.picked.connect(self.agenda.show_day)
        self.agenda.added.connect(lambda day, words: self._order(bar_keep.add_to_day, day, words))
        self.agenda.removed.connect(lambda source, ident: self._order(bar_keep.drop_from_day, source, ident))
        self._ask_month()

    def _ask_month(self) -> None:
        days = self.month.days()
        self.desk.month = (days[0], days[-1])
        self.desk.look_now()

    def _build_files(self, page) -> None:
        self.files = FilesPage(page)
        self.files.setGeometry(0, 0, INNER, 172)
        self.files.chosen.connect(self._choose_files)
        self.files.cleared.connect(lambda: self._order(bar_keep.clear_files))
        self.files.opened.connect(lambda path: self._order(bar_pc.open_path, path))
        self.files.gone.connect(lambda path: self._order(bar_keep.drop_file, path))
        self.files.give.connect(lambda path: self.begin(f'Con el archivo "{path}": '))
        self.files.phone.connect(self._to_phone)
        self.clips = ClipboardPage(self._pages["clipboard"])
        self.clips.setGeometry(0, 0, INNER, 178)
        self.clips.copied.connect(self._copy_again)
        self.clips.link.connect(lambda link: QDesktopServices.openUrl(QUrl(link if "://" in link else f"https://{link}")))

    def _build_work(self, page) -> None:
        self.round, self.list, self.notes = FocusPanel(page), TasksPanel(page), NotesPanel(page)
        self.round.setGeometry(0, 0, 322, 190)
        self.list.setGeometry(332, 0, 236, 190)
        self.notes.setGeometry(578, 0, INNER - 578, 190)
        self.round.begin.connect(self._focus)
        self.round.end.connect(lambda: self._focus(None))
        self.list.added.connect(lambda title: self._order(bar_desk.add_task, title))
        self.list.marked.connect(lambda task, done: self._order(bar_desk.mark_task, task, done))
        self.list.cleared.connect(lambda: self._order(bar_desk.clear_done))
        self.notes.written.connect(lambda text: self._order(bar_keep.write_notes, text))

    def _build_pc(self) -> None:
        self.controls, self.apps = ControlsPage(self._pages["controls"]), AppsPage(self._pages["apps"])
        self.controls.setGeometry(0, 0, INNER, PAGES["controls"][2])
        self.apps.setGeometry(0, 0, INNER, PAGES["apps"][2])
        self._join_sound(self.controls.sound, self.controls.programs)
        self.controls.sound.light.moved.connect(lambda level: self.desk.do_last(self.desk.set_brightness, level))
        self.controls.programs.moved.connect(lambda name, level: self.desk.do_last(bar_pc.set_program, name, level))
        self.controls.sound.worn.connect(self.dress)
        self.controls.pressed.connect(self._tile)
        self.apps.opened.connect(self._launch)
        self.apps.star.connect(lambda app: self._order(bar_pc.favourite, app))
        self.apps.wanted.connect(self._want_pictures)

    def _build_line(self) -> None:
        self._ask = Card(self._inside)
        self._ask.setGeometry(16, round(self._tall) - 54, INNER, 40)
        self._voice = SoundBars(self._ask, count=9, thick=2.6, gap=2.6)
        self._voice.setGeometry(12, 10, 50, 20)
        self.line = Line("Pedile algo a Eris", self._ask, 13.5)
        self.line.setGeometry(72, 5, INNER - 72 - 120, 30)
        self._clip = IconButton("clip", "Grabar la pantalla", self._ask)
        self._mark = IconButton("mark", "Que te marque algo en la pantalla", self._ask)
        self._send = IconButton("send", "Enviar", self._ask, 28, 16, solid=True)
        for button, x in ((self._clip, 112), (self._mark, 78), (self._send, 40)):
            button.move(INNER - x, 5 if button is not self._send else 6)
        self.finds = Finds(self._inside)
        self.finds.faces = self._faces
        self.finds.setGeometry(16, HEAD, INNER, round(self._tall) - HEAD - FOOT)
        self.finds.asked.connect(self._say)
        self.finds.picked.connect(self._pick)
        self.line.textChanged.connect(self._seek)
        self.line.returnPressed.connect(lambda: self._say() if self.finds.isHidden() else self.finds.take())
        self._send.clicked.connect(self._say_or_hush)
        self._clip.clicked.connect(lambda: self._press("toggle_clip"))
        self._mark.clicked.connect(lambda: self.begin("Marcame "))
        self._lines = (self.line, self.list.line, self.agenda.line, self.clips.line, self.apps.line, self.notes.edit)
        self.notes.edit.viewport().installEventFilter(self)

    def turn_to(self, page: str) -> None:
        self.page = self.desk.page = page
        for name, tab in self._tabs.items():
            tab.setChecked(name == page)
            self._pages[name].setVisible(name == page)
        self.finds.hide()
        if self._keyboard and not self.line.hasFocus():  # the line he was in may have gone with its page
            self.line.setFocus()
        if page == "clipboard":
            self.clips.fresh()
        tall = float(HEAD + FOOT + PAGES[page][2])
        if tall != self._tall and tall != self._stretch.endValue():
            self._stretch.stop()
            self._stretch.setDuration(self._lasts(190) if self.opened else 0)
            self._stretch.setStartValue(self._tall)
            self._stretch.setEndValue(tall)
            self._stretch.start()
        self.desk.look_now()
        self.update()

    def _grow_page(self, tall) -> None:
        self._tall = float(tall)
        self._inside.setFixedHeight(round(self._tall))
        self._ask.move(16, round(self._tall) - 54)
        self.finds.resize(INNER, round(self._tall) - HEAD - FOOT)
        if self.opened and self._move.state() != QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def dress(self, look: str) -> None:
        """Put on another look, and keep it."""
        self._order(bar_desk.wear, look)
        self.redress(look)

    def redress(self, look: str = "") -> None:
        """Everything inside is made again with the colours of now; the talk, the page and what he was writing stay."""
        said, page, text = list(self.talk.said), self.page, self.line.text()
        bar_parts.wear(look or bar_desk.style())
        old = self._inside
        old.hide()
        old.deleteLater()
        self._build_inside()
        for hers, words in said:
            self.talk.add(hers, words)
        self.line.setText(text)
        self._behind = QPixmap()
        self._inside.setVisible(self.opened)
        self.turn_to(page)
        self.set_state(self.state)
        self._picture = None
        self._put(dict(self.facts))

    # ── his orders ──

    def _press(self, name: str) -> None:
        quick_menu._ask(name)
        self._switches()
        self.desk.look_now()

    def _switches(self) -> None:
        muted, quiet = bool(quick_menu._ask("is_muted")), bool(quick_menu._ask("is_quiet"))
        self._muted = muted
        self._mic.hot = _ALERT
        self._mic.look("mic_off" if muted else "mic", muted, "Activar la voz de Eris" if muted else "Silenciar a Eris")
        self._moon.look(lit=quiet, tip="Que me hable cuando quiera" if quiet else "Que no me hable si no le hablo")
        self._pin.look(lit=self.pinned, tip="Que se cierre sola" if self.pinned else "Dejar abierta")
        self._clip.hot = _ALERT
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

    def _of_her(self, name: str) -> None:
        """A button of her own page. Her windows open over the PC, so the bar gets out of their way."""
        if name == "check":
            self.turn_to("chat")
            self.tell("pulse", "Probando cada parte de Eris", 6)
            self.desk.bring("checked", _check)
            return
        if not self.pinned:
            self.close_up()
        quick_menu._ask("order", name)

    def _switch(self, key: str, on: bool) -> None:
        self._order(bar_desk.set_switch, key, on)
        quick_menu._ask("switched", key, on)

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
        self.turn_to("chat")
        quick_menu._ask("send", text)

    # ── what he may be naming ──

    def _seek(self, text: str) -> None:
        """Offer programs, pages, buttons and files while he writes; a longer text is only for her."""
        if bar_find.names_something(text) and time.monotonic() - self._known_at > KNOWN_FOR:
            self._known_at = time.monotonic()
            self.desk.bring("known", bar_pc.apps)
        offers = bar_find.find(text, self._known or (), self.facts.get("files") or ())
        self._pages[self.page].setVisible(not offers)
        self.finds.setVisible(bool(offers))
        if offers:
            self.finds.put(text.strip(), offers)
            self.finds.raise_()
            missing = [o.what for o in offers if o.kind == "app" and o.what not in self._faces]
            if missing:
                self._faces.update(dict.fromkeys(missing))
                self.desk.bring("faces", lambda: {app: bar_desk.Desk._safe(lambda app=app: bar_pc.app_picture(app)) for app in missing})

    def _pick(self, offer) -> None:
        self.line.clear()
        kind, what = offer.kind, offer.what
        if kind == "app":
            self._launch(what)
        elif kind == "page":
            self.turn_to(what)
        elif kind == "file":
            self._order(bar_pc.open_path, what)
            if not self.pinned:
                self.close_up()
        elif kind == "sum":
            QApplication.clipboard().setText(what)
            self.tell("copied", f"Copiado: {what}")
        elif kind == "order" or what == "check":
            self._of_her(what)
        elif what in ("mute", "quiet"):
            self._press(f"toggle_{what}")
            self.tell("mic", "Eris está en silencio" if quick_menu._ask(f"is_{'muted' if what == 'mute' else 'quiet'}") else "Eris puede hablar")
        elif what == "focus":
            self._focus(25)
            self.turn_to("timer")
        else:
            self._tile(what)

    def begin(self, text: str) -> None:
        """Leave the order begun in the line, for him to finish."""
        self.line.setText(text)
        self.take_keyboard(self.line)

    def _tile(self, name: str) -> None:
        if name == "clip":
            self._press("toggle_clip")
            return
        if name in ("capture", "desktop", "lock"):  # it would be in the picture, or in the way
            self.close_up()
        self._order(bar_pc.press, name)

    def _launch(self, app: str) -> None:
        self._order(bar_pc.launch, app)
        if not self.pinned:
            self.close_up()

    def _want_pictures(self, apps: list) -> None:
        self.desk.wanted = apps
        self.desk.look_now()

    def _to_phone(self, path: str) -> None:
        self.tell("phone", f"Mandando {os.path.basename(path)}")
        self.desk.bring("sent", lambda: bar_keep.to_phone(path))

    def _choose_files(self) -> None:
        self._held = True
        try:
            paths, _ = QFileDialog.getOpenFileNames(self, "Elegir archivos")
        finally:
            self._held = False
        self.take_files(paths)

    def take_files(self, paths: list) -> None:
        if paths:
            self._order(bar_keep.add_files, paths)
            self.turn_to("files")

    # ── what he copies ──

    def _copied(self) -> None:
        """Something new on the clipboard; what a password manager marks as private is not even read."""
        data = QApplication.clipboard().mimeData()
        if not self._wanted or data is None:
            return
        private = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "Clipboard Viewer Ignore",
                   "x-kde-passwordManagerHint")
        if any(name in kind for kind in data.formats() for name in private):
            return
        if data.hasImage() and not data.hasText():
            image, raw = QApplication.clipboard().image(), QByteArray()
            if image.isNull() or image.width() * image.height() > 40_000_000:
                return
            buffer = QBuffer(raw)
            buffer.open(QBuffer.OpenModeFlag.WriteOnly)
            image.save(buffer, "PNG", 80)
            bar_keep.clips().add_picture(bytes(raw))
        elif data.hasText() and not data.hasUrls():
            bar_keep.clips().add_text(data.text())
        if self.opened and self.page == "clipboard":
            self.clips.fresh()

    def _copy_again(self, ident: int) -> None:
        if put_on_clipboard(ident):
            self.tell("copied", "Copiado")

    # ── what just happened ──

    def tell(self, drawing: str, words: str, seconds: float = 4.0) -> None:
        """Drop a row under the bar for a moment. Open, the same words are at the left of the tabs."""
        words = " ".join(words.split())
        if words and (drawing, words) != self._notice:
            self._notices = [n for n in self._notices if n[1] != words][-3:] + [(drawing, words, seconds)]
            if not self._told_for.isActive():
                self._next_notice()

    def _next_notice(self) -> None:
        if self._notices:
            drawing, words, seconds = self._notices.pop(0)
            self._notice = (drawing, words)
            self._told_for.start(round(seconds * 1000))
        elif self._caption[0]:
            self._notice = None  # what is being said takes the row back
        self._let_fall()

    def tell_now(self, drawing: str, words: str, seconds: float = 1.4) -> None:
        """Over whatever is there: what the wheel is turning cannot wait for its turn."""
        self._notice = (drawing, words)
        self._told_for.start(round(seconds * 1000))
        self._let_fall()

    def _let_fall(self) -> None:
        fall_to = 1.0 if self._told_for.isActive() or self._caption[0] else 0.0
        if fall_to != (self._fall.endValue() if self._fall.state() == QVariantAnimation.State.Running else self._drop):
            self._fall.stop()
            self._fall.setDuration(self._lasts(240))
            self._fall.setStartValue(self._drop)
            self._fall.setEndValue(fall_to)
            self._fall.start()
        self.update()

    def _drop_notice(self, part) -> None:
        self._drop = float(part)
        if not self._told_for.isActive() and (not self._drop or self._caption[0]):
            self._notice = None
        if not self._drop:
            self._drawn = self._caption
        self._lay_bars()
        if self._move.state() != QVariantAnimation.State.Running:
            self._cut()
        self.update()

    # ── what they are saying, under the closed bar ──

    def _write_caption(self, words: str, his: bool = False) -> None:
        if (words, his) == self._caption:
            return
        self._caption = (words, his)
        if words:
            self._drawn = self._caption
            self._shine.setDuration(self._lasts(140))
            self._shine.start()
        self._let_fall()

    def _light_caption(self, light) -> None:
        self._light = float(light)
        self.update()

    def _caption_on(self, text: str, reading: bool) -> None:
        """Begin to write a reply: with her voice, or at the pace of who reads when she is muted."""
        words = re.sub(r"https?://\S+|[*_`#]", "", text)
        ruler = QFontMetrics(font(13))
        self._captions = captions.Captions(words, lambda line: ruler.horizontalAdvance(line) <= NOTICE_W - 32)
        self._reading, self._ticked = reading, time.monotonic()
        self._write_caption(self._captions.now())
        self._follow.start(80)

    def _follow_voice(self) -> None:
        now = time.monotonic()
        gone, self._ticked = min(now - self._ticked, 0.5), now
        if self._captions is None:
            if now > self._his_until:
                self._end_caption()
            return
        if self._reading and self._captions.over():
            if now > self._his_until:
                self._end_caption()
            return
        if self._reading or voice_meter.level(now) > 0:
            self._captions.go_on(gone)
            self._his_until = now + 1.5  # the last words stay a moment
        self._write_caption(self._captions.now())

    def _end_caption(self) -> None:
        self._captions = None
        self._follow.stop()
        self._write_caption("")

    def saying(self, text: str) -> None:
        """She is about to say this: it is written when her voice begins."""
        now = time.monotonic()
        self._to_say = [said for said in self._to_say if now - said[1] < STALE and said[0] != text][-2:] + [(text, now)]

    # ── what she and the PC tell it ──

    def set_state(self, state: str) -> None:
        before, self.state = self.state, state
        if state == "SPEAKING" != before:
            now = time.monotonic()
            self._to_say = [said for said in self._to_say if now - said[1] < STALE]
            if self._to_say and self._captioned():
                self._caption_on(self._to_say.pop(0)[0], reading=False)
        elif before == "SPEAKING" != state and self._captions is not None:
            self._captions.finish()
            self._end_caption()
        self.talk.think(state == "THINKING")
        self._bars.set_state(state)
        self._voice.set_state(state)
        self.herself.set_state(state)
        self._switches()
        self._rest()

    def _rest(self) -> None:
        """As wide as what happens asks for, and a little more under the mouse."""
        wanted = (TALKING if self.state in ("SPEAKING", "THINKING") else CLOSED) + 12 * self._over
        if wanted != self._swell.endValue():
            self._swell.stop()
            self._swell.setDuration(self._lasts(260))
            self._swell.setStartValue(self._wide)
            self._swell.setEndValue(float(wanted))
            self._swell.start()
        self.update()

    def said(self, hers: bool, text: str) -> None:
        self.talk.add(hers, text)
        if hers and self._muted and self._captioned():
            self._caption_on(text, reading=True)
        elif hers:
            self.saying(text)
        else:
            self._to_say = []
            if self._captioned() and text.strip():
                self._captions, self._his_until = None, time.monotonic() + HIS_FOR
                self._write_caption(" ".join(text.split()), his=True)
                self._follow.start(80)

    @staticmethod
    def _captioned() -> bool:
        return bool(bar_desk.config().get("bar_captions", True))

    def _put(self, facts: dict) -> None:
        if not self._wanted:
            return
        if "outputs" in facts:
            now = (self.facts.get("volume") or {}).get("name", "")
            (self.controls.programs if self.page == "controls" else self.words).show_outputs(facts["outputs"], now)
            return
        if "known" in facts:
            self._known = facts["known"]
            if self.line.text().strip():
                self._seek(self.line.text())
            return
        if "faces" in facts:
            self._faces.update(facts["faces"])
            self.finds.update()
            return
        if "turned" in facts:
            if facts["turned"] is not None:
                self.tell_now("volume" if facts["turned"] else "volume_off", f"Volumen {facts['turned']} %")
            return
        if "sent" in facts:
            self.tell("phone", facts["sent"], 5)
            return
        if "checked" in facts:
            self.said(True, facts["checked"])
            return
        self._what_changed(facts)
        self.facts.update(facts)
        track, picture = self.facts["track"], self.facts.get("picture", b"")
        if picture != self._picture:
            self._picture, self._cover = picture, squared(picture, 22, self.devicePixelRatioF())
        for card in (self.music, self.song):
            card.put(track, picture)
        for card in (self.focus, self.round):
            card.put(self.facts["focus"])
        if "tasks" in facts:
            self.tasks.put(facts["tasks"])
            self.list.put(facts["tasks"])
            self.reminder.put(facts["reminder"])
            self.weather.put(facts["weather"])
        if "files" in facts:
            self.files.put(facts["files"])
            self._tabs["files"].count(len(facts["files"]))
        if "notes" in facts:
            self.jotted.put(facts["notes"])
            self.notes.put(facts["notes"])
        if "words" in facts:
            self.words.put(track, facts["words"])
            self.song.put_volume(facts.get("volume"))
        if "agenda" in facts:
            self.month.full = {entry["day"] for entry in facts["agenda"] or []}
            self.month.update()
            self.agenda.put(facts["agenda"])
        if "apps" in facts:
            self.apps.put(facts["apps"], facts.get("pictures"))
        if "herself" in facts:
            self.herself.put(facts["herself"] or {})
        self.controls.put(facts)
        self._switches()
        if "hidden" in facts:
            hidden = bool(facts["hidden"]) and not self._keyboard  # a game or a film has the whole screen
            if hidden == self.isVisible():
                self.setVisible(not hidden)
        self.update()

    def _what_changed(self, facts: dict) -> None:
        """A song that begins and a program that opens the microphone or the camera are worth a word."""
        track = facts.get("track")
        song = (track.title, track.artist) if track and track.playing else None
        if song and song != self._heard_song:
            if self._heard_song is not None and not self.opened:
                self.tell("note", " de ".join(part for part in song if part), 3.5)
            self._heard_song = song
        elif song is None and self._heard_song is None:
            self._heard_song = ()
        for what, drawing, words in (("microphone", "mic", "tu micrófono"), ("webcam", "camera", "tu cámara")):
            before, now = self.facts["listening"].get(what), facts.get("listening", {}).get(what)
            for name in set(now or []) - set(before or []) if before is not None else ():
                self.tell(drawing, f"{name} usa {words}")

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
            self._look_behind()
            self._switches()
            if self.page == "clipboard":
                self.clips.fresh()
            self.desk.look_now()
            self._run(1.0, 280)
        self.show()
        if keyboard:
            self.take_keyboard(self.line)

    def close_up(self) -> None:
        if not self.opened:
            return
        self.opened = self.desk.open = False
        self.notes.keep()
        self.finds.hide()
        self._pages[self.page].show()
        self.give_back_keyboard()
        self._run(0.0, 200)

    def stay(self, seconds: float) -> None:
        """She opened it: his mouse is somewhere else, so give him time to look."""
        self._left_at = time.monotonic() + seconds

    def toggle(self) -> None:
        self.close_up() if self.opened else self.open_up(keyboard=True)

    def _look_behind(self) -> None:
        """For the glass look: a blurred picture of what the open bar covers, taken just before it opens."""
        self._behind = QPixmap()
        screen = self.screen()
        if bar_parts.worn != "glass" or screen is None or not self.isVisible():
            return
        area = screen.geometry()
        seen = screen.grabWindow(0, self.x() - area.x(), self.y() - area.y(), self.width(), self.height())
        if seen.isNull():
            return
        ratio, pill = seen.devicePixelRatio(), self._box()
        p = QPainter(seen)  # the closed bar is in the picture: what is right under it takes its place
        row = QRectF(pill.left() * ratio, (pill.bottom() + 3) * ratio, pill.width() * ratio, 4 * ratio)
        p.drawPixmap(QRectF(pill), seen.copy(row.toRect()), QRectF(0, 0, row.width(), row.height()))
        p.end()
        self._behind = blurred(seen)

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
        room = self._closed_width() - 2 * (68 if any(self.facts["listening"].values()) else 54)
        self._bars.setGeometry(round(middle - room / 2), round((TALL + (self._tall - TALL) * self._part - tall) / 2), round(room), tall)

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

    def _closed_width(self) -> float:
        return self._wide + (max(NOTICE_W, self._wide) - self._wide) * self._drop

    def _width(self) -> float:
        closed = self._closed_width()
        return closed + (OPEN_W - closed) * self._part

    def _height(self) -> float:
        closed = TALL + NOTICE_TALL * self._drop
        return closed + (self._tall - closed) * self._part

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
        if isinstance(line, Line):
            line.end(False)

    def give_back_keyboard(self, to_him: bool = True) -> None:
        if not self._keyboard:
            return
        self._keyboard = False
        ours = self.isActiveWindow()
        for line in self._lines:
            line.clearFocus()
        self._can_be_active(False)
        if to_him and ours:
            quick_menu._restore_foreground(self._previous)
        self._previous = None

    def eventFilter(self, watched, event):  # noqa: N802 (Qt name)
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave) and watched in self._tabs.values():
            over = event.type() == QEvent.Type.Enter
            self._named = next(PAGES[name][1] for name, tab in self._tabs.items() if tab is watched) if over else ""
            self.update()
        if event.type() == QEvent.Type.MouseButtonPress:
            line = self.notes.edit if watched is self.notes.edit.viewport() else watched
            if line in self._lines:
                self.take_keyboard(line)
        return super().eventFilter(watched, event)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self._keyboard and not self.isActiveWindow():
            QTimer.singleShot(120, self._maybe_elsewhere)

    def _maybe_elsewhere(self) -> None:
        if self._keyboard and not self.isActiveWindow():  # he went on with something else
            self.give_back_keyboard(to_him=False)
            if not self.pinned and not self._held:
                self.close_up()

    def keyPressEvent(self, event):  # noqa: N802
        key, names = event.key(), list(PAGES)
        if key == Qt.Key.Key_Escape:
            self.line.clear() if not self.finds.isHidden() else self.close_up()
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and not self.finds.isHidden():
            self.finds.move_by(1 if key == Qt.Key.Key_Down else -1)
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self._next_page(-1 if key == Qt.Key.Key_Backtab else 1)
                return
            if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
                self.turn_to(names[(key - Qt.Key.Key_1) % len(names)])
                return
        super().keyPressEvent(event)

    def _next_page(self, step: int) -> None:
        names = list(PAGES)
        self.turn_to(names[(names.index(self.page) + step) % len(names)])

    # ── files dropped on it, open or closed ──

    def dragEnterEvent(self, event):  # noqa: N802
        if event.mimeData().hasUrls() and event.source() is None:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.open_up()
            self.turn_to("files")
            self.files.light_up(True)

    def dragMoveEvent(self, event):  # noqa: N802
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, _event):  # noqa: N802
        self.files.light_up(False)

    def dropEvent(self, event):  # noqa: N802
        self.files.light_up(False)
        self.take_files([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    # ── the mouse ──

    def enterEvent(self, event):  # noqa: N802
        self._over = True
        self._rest()

    def leaveEvent(self, event):  # noqa: N802
        self._over = False
        self._rest()

    def wheelEvent(self, event):  # noqa: N802
        """Closed it turns the volume of the PC; open, over the tabs, the pages."""
        if self.opened and event.position().y() > HEAD:
            return
        self._rolled += event.angleDelta().y()
        steps = int(self._rolled / 120)
        self._rolled -= steps * 120
        if steps and self.opened:
            self._next_page(-1 if steps > 0 else 1)
        elif steps:
            self.desk.turn_volume(steps * 2)
        event.accept()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._grip, self._from, self._dragged = event.globalPosition().x(), self.x(), False

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._grip is None:
            return
        gone = event.globalPosition().x() - self._grip
        if self._dragged or abs(gone) > _DRAG:
            self._dragged = True
            self._behind = QPixmap()  # what was behind stayed behind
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
            for card in (self.music, self.song, self.focus, self.round):
                card.update()
        elif self._hour() != self._clock_said:
            self._clock_said = self._hour()
            self.update()
        if not self.opened or self.pinned or self._keyboard or self._held or self._grip is not None:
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
        low, high = area.left() + half - EAR, area.right() + 1 - half + EAR
        if abs(middle - area.center().x()) < 24 or low > high:  # it likes the middle, and a small screen has no other place
            middle = low = high = area.center().x()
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
        if not self._behind.isNull() and self._part > 0:
            p.setClipPath(shape)
            p.drawPixmap(0, 0, self._behind)
            p.setClipping(False)
        elif PANEL.alpha() < 255:  # nothing blurred under it: denser, so it can be read on anything
            p.fillPath(shape, PANEL)
        p.fillPath(shape, PANEL)
        p.setClipRect(QRectF(0, 1.5, self.width(), self.height()))  # no line where it meets the edge
        p.setPen(QPen(EDGE, 1))
        p.drawPath(shape)
        p.setClipping(False)
        if self._part < 0.35:
            p.setOpacity(1 - self._part / 0.35)
            self._draw_closed(p)
        if self._part > 0.55:
            p.setOpacity((self._part - 0.55) / 0.45)
            self._draw_head(p)
        p.end()

    def _draw_head(self, p: QPainter) -> None:
        wide = 34 * len(PAGES) + 6
        capsule = QPainterPath()
        capsule.addRoundedRect(QRectF((self.width() - wide) / 2, 8, wide, 38), 19, 19)
        p.fillPath(capsule, CARD)
        room = (OPEN_W - wide) / 2 - 34
        if self._named:
            write(p, self._named, QRectF(EAR + 22, 12, room, 30), 17, TEXT if self._named == PAGES[self.page][1] else DIM, True)
        elif self._notice and self._drop > 0:
            icon(p, self._notice[0], QRectF(EAR + 20, 18, 18, 18), accent())
            write(p, self._notice[1], QRectF(EAR + 46, 12, room - 26, 30), 13, TEXT)
        else:
            write(p, PAGES[self.page][1], QRectF(EAR + 22, 12, room, 30), 17, TEXT, True)

    def _hour(self) -> str:
        focus = self.facts["focus"]
        return clock(time_left(focus)) if focus["on"] else time.strftime("%H:%M")

    def _draw_closed(self, p: QPainter) -> None:
        middle = TALL / 2 - 1
        wide = self._closed_width()
        left, right = (self.width() - wide) / 2, (self.width() + wide) / 2
        track, focus = self.facts["track"], self.facts["focus"]
        spot = QRectF(left + 9, middle - 11, 22, 22)
        if self.facts.get("clip"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 69, 58))
            p.drawEllipse(spot.center(), 5, 5)
        elif self._muted or self.state == "MUTED":
            icon(p, "mic_off", spot.adjusted(2, 2, -2, -2), _ALERT)
        elif track:
            draw_cover(p, self._cover, spot, 6)
        else:
            write(p, "Eris", QRectF(left + 13, 0, 40, TALL - 2), 12.5, TEXT if self.state != "IDLE" else DIM, True)
        color = TEXT if not focus["on"] else accent() if focus["phase"] == "work" else DIM
        write(p, self._hour(), QRectF(right - 66, 0, 53, TALL - 2), 12.5, color, True, Qt.AlignmentFlag.AlignRight)
        if any(self.facts["listening"].values()):  # another program has his microphone or his camera
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_LIVE)
            p.drawEllipse(QPointF(right - 9 if len(self._hour()) > 5 else right - 59, middle), 2.6, 2.6)
        if self._notice and self._drop > 0.4:
            p.setOpacity(p.opacity() * (self._drop - 0.4) / 0.6)
            icon(p, self._notice[0], QRectF(left + 13, TALL + 3, 17, 17), accent())
            write(p, self._notice[1], QRectF(left + 38, TALL, self._closed_width() - 52, 23), 13, TEXT)
        elif self._drawn[0] and self._drop > 0.4:
            words, his = self._drawn
            p.setOpacity(p.opacity() * (self._drop - 0.4) / 0.6 * self._light)
            write(p, words, QRectF(left + 14, TALL, wide - 28, 23), 13, DIM if his else TEXT, align=Qt.AlignmentFlag.AlignHCenter)


def blurred(picture: QPixmap) -> QPixmap:
    """Shrinking and growing it with care does the work of a wide blur, at once."""
    ratio, wide, tall = picture.devicePixelRatio(), picture.width(), picture.height()
    smooth = Qt.TransformationMode.SmoothTransformation
    whole = Qt.AspectRatioMode.IgnoreAspectRatio
    for part in (48, 20):
        picture = picture.scaled(max(2, wide // part), max(2, tall // part), whole, smooth).scaled(wide, tall, whole, smooth)
    picture.setDevicePixelRatio(ratio)
    return picture


def _check() -> str:
    """Every part of hers tried for real, in words."""
    from core import self_check
    try:
        return self_check.report(self_check.run())
    except Exception as exc:
        return f"No pude terminar la prueba: {type(exc).__name__}."


def put_on_clipboard(ident: int) -> bool:
    """Copy again something of the history (Qt thread)."""
    item = bar_keep.clips().get(ident)
    if item is None:
        return False
    if item["picture"]:
        picture = QPixmap()
        picture.loadFromData(item["picture"])
        QApplication.clipboard().setPixmap(picture)
    else:
        QApplication.clipboard().setText(item["text"])
    return True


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


def saying(text: str) -> None:
    """A line she starts on her own, which her log does not hold."""
    bar = current()
    if bar:
        bar.saying(text)


def heard(line: str) -> None:
    """A line of her log: what they say to each other goes to the talk, and what she announces drops as a notice."""
    bar = current()
    if not bar:
        return
    who, _, text = line.partition(":")
    if who in ("Tú", "Tú (voz local)", "ERIS", "ERIS (offline)"):
        bar.said(who.startswith("ERIS"), text)
        return
    tag = re.match(r"\W*\[([A-ZÁÉÍÓÚÑ]+)\]\s*(.+)", line, re.S)
    if tag and tag[1] in _TAGS:
        bar.tell(_TAGS[tag[1]], tag[2], 6)


def toggle() -> bool:
    """Alt+Q while the bar is her: open it with the keyboard, or close it. False when there is no bar."""
    bar = current()
    if bar is None:
        return False
    bar.toggle()
    return True
