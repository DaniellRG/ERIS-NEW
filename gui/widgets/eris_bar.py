"""Eris as a bar: a pill stuck to an edge of the screen, or loose where he leaves it, and nothing else.

Closed it says little: what plays, her sound bars, the time (or what is left of a focus round), and
for a moment what just happened. A press opens eleven pages (`PAGES`): the day at a glance, music,
calendar, files at hand, what was copied, focus with tasks and notes, the controls of the PC, its
programs, the talk, the camera and herself; under all of them, a line to ask her anything, which also offers what he
may be naming (`core/bar_find.py`). While it is closed, what she hears and says is written under it. It is one more way to see her,
chosen in Settings → Apariencia (``floating_visual: "bar"``) next to the orb, the body and the 3D model.

Dragged away from its edge it floats, and near another one it sticks to it: at the sides it stands up. It
opens towards the inside of the screen. Loose and with something playing it is a small player, and on an edge
the same buttons take the place of the sound bars under the mouse. While something plays the sound bars dance
with it in the colour of its cover. The right button has where it goes, how it is dressed, its size, its pages,
silence and Settings.

It has three sizes (`bar_desk.SIZES`): everything here counts in the pixels of the normal one, and
``bar_parts.Sized`` makes them real ones. Which pages have a button, and in what order, is the owner's;
a hidden one still opens when it is asked for.

The keyboard stays with the program in use until a line is pressed (or it is opened with Alt+Q), and
goes back to it afterwards. ``core/bar_desk.py`` brings what it shows, ``gui/widgets/bar_pages.py``
draws it. See odd/tasks/eris-bar.md.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QEasingCurve, QEvent, QPointF, QRect, QRectF, Qt, QTimer, QUrl, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QDesktopServices, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion, QTransform
from PyQt6.QtWidgets import QApplication, QFileDialog, QGraphicsOpacityEffect, QMenu, QStyle, QWidget

from core import bar_desk, bar_find, bar_jobs, bar_keep, bar_pc, camera, captions, mic_mute, radios, screen_clip, voice_meter
from gui.widgets import bar_parts, quick_menu
from gui.widgets.bar_camera import CameraPage
from gui.widgets.bar_notices import AppNotice, NoticeFeed
from gui.widgets.bar_pages import (
    AgendaCard, AppsPage, BigMusic, ClipboardPage, ControlsPage, DayCard, FilesPage, JobsRow, MonthCard, NotesCard, NotesPanel,
    WordsCard, mic_look,
)
from gui.widgets.bar_search import Finds
from gui.widgets.bar_self import HerselfPage
from gui.widgets.bar_parts import (
    CARD, DIM, EDGE, GROOVE, PANEL, TEXT, Card, FocusCard, FocusPanel, IconButton, Line, MusicCard, Piece, ReminderCard,
    Sized, SoundBars, TalkPanel, TasksCard, TasksPanel, WeatherCard, accent, clock, css, draw_cover, font, icon, lively, music_buttons, pass_time,
    squared, time_left, write, write_running,
)

PLACE = Path(__file__).resolve().parents[2] / "data" / "eris_bar.json"
EAR = 10                             # the curve that joins the pill with the edge of the screen
CLOSED, TALKING, TALL = 210, 262, 32  # the closed bar: at rest, when something moves in it, and its height
SIDE, LOOSE = 40, 40                 # how thick it is standing at a side, and floating
PLAYER, PLAYER_TALL = 356, 58        # floating with something playing
NEAR = 44                            # the mouse this close to an edge sticks it there
OPEN_W, INNER = 820, 788             # the open bar, and what is left for the pages
HEAD, FOOT = 54, 64                  # above and below a page: the tabs, and the line to ask her
NOTICE_W, NOTICE_TALL = 360, 30      # the row that drops for a moment with something that happened, or with what is said
HIS_FOR, STALE = 7.0, 90.0           # seconds what he said stays written, and how old a reply may be when her voice begins
KNOWN_FOR = 600.0                    # how long the list of programs is good
GONE_FOR = 0.9                       # seconds the mouse may be away before it closes by itself
POSING_FOR = 10.0                    # the same while he sees himself: he may be far from the mouse
PLAYED_FOR = 600.0                   # what was left paused stays this long on the closed bar
WONDER = 450                         # ms the mouse rests on it before it says the name of what plays
HOPE_FOR = 5.0                       # a button shows what it was pressed for until the program says how it ended
_DRAG = 5
_NOT_ACTIVE, _EX_STYLE = 0x08000000, -20  # WS_EX_NOACTIVATE, GWL_EXSTYLE
PAGES = {  # name: (its drawing, its words, how tall it is)
    "home": ("home", "Inicio", 184), "music": ("note", "Música", 194), "calendar": ("calendar", "Calendario", 238),
    "files": ("folder", "Archivos", 172), "clipboard": ("copied", "Portapapeles", 178), "timer": ("timer", "Concentración", 190),
    "controls": ("sliders", "Controles", 208), "apps": ("grid", "Aplicaciones", 236), "chat": ("chat", "Charla", 224),
    "camera": ("camera", "Cámara", 238), "eris": ("bars", "Eris", 208),
}
EDGES = ("top", "bottom", "left", "right", "free")
_PLACES = {"top": "Arriba", "bottom": "Abajo", "left": "A la izquierda", "right": "A la derecha", "free": "Suelta"}
_LOOKS = {"black": "Negro", "glass": "Cristal", "light": "Claro"}
_SIZES = {"small": "Chica", "normal": "Normal", "large": "Grande"}
TALLEST = HEAD + FOOT + max(tall for _, _, tall in PAGES.values())
_ALERT, _LIVE, _SEEN = QColor(255, 99, 88), QColor(255, 159, 10), QColor(48, 190, 92)  # green: Eris has the camera on
_TAGS = {"RECORDATORIO": "bell", "AVISO": "bell", "IA": "check", "GPT": "check", "CLIP": "clip", "IMAGEN": "camera", "WEB": "bell",
         "CONCENTRACIÓN": "timer", "MICRÓFONO": "mic", "CÁMARA": "camera"}


def outline(box: QRectF, corner: float, edge: str = "top", ear: float = EAR) -> QPainterPath:
    """A shape that grows out of an edge: outward curves where it meets it, round corners at the other side.
    ``free`` is round all over."""
    if edge == "free":
        path = QPainterPath()
        path.addRoundedRect(box, corner, corner)
        return path
    upright = edge in ("left", "right")
    wide, tall = (box.height(), box.width()) if upright else (box.width(), box.height())
    left, right = -wide / 2, wide / 2
    path = QPainterPath(QPointF(left - ear, 0))
    path.quadTo(left, 0, left, ear)
    path.lineTo(left, tall - corner)
    path.quadTo(left, tall, left + corner, tall)
    path.lineTo(right - corner, tall)
    path.quadTo(right, tall, right, tall - corner)
    path.lineTo(right, ear)
    path.quadTo(right, 0, right + ear, 0)
    path.closeSubpath()
    turn = {"top": (1, 0, 0, 1, box.center().x(), box.top()), "bottom": (1, 0, 0, -1, box.center().x(), box.bottom()),
            "left": (0, 1, 1, 0, box.left(), box.center().y()), "right": (0, 1, -1, 0, box.right(), box.center().y())}
    return QTransform(*turn[edge]).map(path)


class ErisBar(Sized, QWidget):
    arrived = pyqtSignal(dict)  # from the desk's thread

    def __init__(self, open_settings=lambda: None, desk=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Eris")
        self._unit = bar_desk.SIZES[bar_desk.size()]  # everything here is counted in the pixels of the normal size
        self._names, self._off = bar_desk.order(), bar_desk.hidden()  # its pages, and the ones without a button
        self.setFixedSize(OPEN_W + 2 * EAR, TALLEST + 2 * EAR)
        self.setAcceptDrops(True)
        bar_parts.wear(bar_desk.style())
        self._open_settings = open_settings
        self.state, self.facts = "IDLE", {"track": None, "focus": {"on": False, "done": 0}, "clip": False, "listening": {},
                                                  "mic": None, "jobs": [], "camera": {"on": False, "who": [], "sees": False}}
        self.opened = self.pinned = self._wanted = self._muted = False
        self._clock_said, self._second = "", 0
        self._previous = None        # the window that had the keyboard before
        self._keyboard = False
        self._part = 0.0             # 0 closed, 1 open
        self._wide = float(CLOSED)
        self._cover, self._big_cover, self._picture = QPixmap(), QPixmap(), None
        self._left_at = None
        self._held = False           # a window of the PC is open for him (choosing files): do not close
        self._tall = float(HEAD + FOOT + PAGES["home"][2])  # how tall it is when open: each page has its own
        self._drop = 0.0             # how much of the notice is out
        self._notice, self._notices = None, []
        self._heard_song, self._behind = None, QPixmap()
        self.edge, self._at = "top", QPointF()  # where it is stuck, and the middle of the closed bar on the screen
        self._area, self._on = QRect(), ""      # what it may use of that screen, in real pixels, and its name
        self._frame = QRectF()                  # the place the open bar has, at its tallest
        self._grip = None                       # (where he took it, how far from its middle)
        self._dragged = self._over = self._reopen = False
        self._hoped, self._played = None, -PLAYED_FOR  # (what a button should bring, until when), when something last played
        self._to_say: list = []      # (what she is about to say, when it was written)
        self._captions, self._reading, self._ticked, self._his_until = None, False, 0.0, 0.0
        self._caption, self._drawn, self._light = ("", False), ("", False), 1.0  # (words, are they his)
        self._named = ""             # the page under the mouse
        self._known, self._known_at, self._faces = None, -KNOWN_FOR, {}  # his programs and their pictures
        self._rolled = 0             # what the wheel turned and was not used yet
        self._tint = QColor(TEXT)    # the colour of the cover of what plays
        self._slip, self._slid = (0.0,) * 4, 1.0  # how far from its new place it began, and how much of the way is done
        self._to, self._near = None, False        # where he drags the line of the small player to, and is the mouse over it
        self._named_song, self._ran, self._title = None, 0.0, ""  # its name, told under the mouse; when its title began to run
        self._menu = None

        self._bars = SoundBars(self, count=23)
        self._minis = {name: IconButton(name, tip, self, 28, 20 if name in ("back", "ahead") else 17) for name, tip in MusicCard.BUTTONS.items()}
        for name, button in self._minis.items():
            button.hide()
            button.clicked.connect(lambda _=False, n=name: self.music._press(n))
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
        self._slide = QVariantAnimation(self)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.setStartValue(0.0)
        self._slide.setEndValue(1.0)
        self._slide.valueChanged.connect(self._slip_by)
        self._shine = QVariantAnimation(self)
        self._shine.setStartValue(0.35)
        self._shine.setEndValue(1.0)
        self._shine.valueChanged.connect(self._light_caption)
        self._follow = QTimer(self)
        self._follow.timeout.connect(self._follow_voice)
        self._told_for = QTimer(self)
        self._told_for.setSingleShot(True)
        self._told_for.timeout.connect(self._next_notice)
        self.app_notices = NoticeFeed(self)
        self._wonder = QTimer(self)
        self._wonder.setSingleShot(True)
        self._wonder.setInterval(WONDER)
        self._wonder.timeout.connect(self._name_song)
        self._runner = QTimer(self)
        self._runner.setInterval(33)
        self._runner.timeout.connect(self._run_title)
        self.setMouseTracking(True)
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
        self._inside = Piece(self)
        self._inside.setGeometry(self._open_box())
        self._tabs, self._pages = {}, {}
        for name, (_, _, tall) in PAGES.items():  # the hidden ones too: they open when they are asked for
            self._pages[name] = page = Piece(self._inside)
            page.setGeometry(16, HEAD, INNER, tall)
        shown = self._shown()
        wide = 34 * len(shown)
        for at, name in enumerate(shown):
            drawing, words, _ = PAGES[name]
            tab = IconButton(drawing, words, self._inside, 32, 17, tab=True)
            tab.setCheckable(True)
            tab.move((OPEN_W - wide) // 2 + 1 + at * 34, 11)
            tab.clicked.connect(lambda _=False, n=name: self.turn_to(n))
            tab.setToolTip("")  # its name takes the place of the title at once
            tab.installEventFilter(self)
            self._tabs[name] = tab
        self._ear = IconButton("mic", "Silenciar el micrófono", self._inside)
        self._mic = IconButton("bars", "Silenciar a Eris", self._inside)
        self._moon = IconButton("moon", "Que no me hable si no le hablo", self._inside)
        self._pin = IconButton("pin", "Dejar abierta", self._inside)
        self._gear = IconButton("gear", "Configuración de Eris", self._inside)
        for at, button in enumerate((self._ear, self._mic, self._moon, self._pin, self._gear)):
            button.move(OPEN_W - 14 - 32 * (5 - at), 12)
        self._ear.clicked.connect(self._toggle_mic)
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
        self.camera = CameraPage(self._pages["camera"])
        self.camera.setGeometry(0, 0, INNER, PAGES["camera"][2])
        self.camera.asked.connect(self._of_camera)
        self.herself = HerselfPage(self._pages["eris"])
        self.herself.setGeometry(0, 0, INNER, PAGES["eris"][2])
        self.herself.pressed.connect(self._of_her)
        self.herself.changed.connect(self._switch)
        self._build_line()
        for line in self._lines:
            line.installEventFilter(self)
        self.page = "home"
        self.turn_to("home")

    def _shown(self) -> list:
        return [name for name in self._names if name not in self._off]

    def _order(self, work, *args) -> None:
        self.desk.do(work, *args)

    def _build_home(self, home) -> None:
        self.music, self.weather, self.reminder = MusicCard(home), WeatherCard(home), ReminderCard(home)
        self.day, self.focus, self.tasks, self.jotted = DayCard(home), FocusCard(home), TasksCard(home), NotesCard(home)
        self.music.setGeometry(0, 0, 296, 184)
        self.jobs = JobsRow(home)
        self.jobs.setGeometry(0, 194, INNER, JobsRow.TALL)
        self.jobs.stop.connect(lambda key: self.desk.bring("stopped", lambda: bar_jobs.stop(key)))
        home.resize(INNER, 194 + JobsRow.TALL)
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
        card.order.connect(self._play_or_pause)
        card.moved.connect(self._move_to)

    def _play_or_pause(self, name: str, source: str) -> None:
        if name in ("play", "pause"):
            self._hope(source, playing=name == "play")
        self.desk.answer(bar_desk.press, name, source)

    def _move_to(self, seconds: float, source: str) -> None:
        self._hope(source, position=seconds)
        self.desk.answer(bar_desk.seek, seconds, source)

    def _hope(self, source: str, **change) -> None:
        """Show at once what he pressed; how it really ended comes with the next look."""
        track = self.music.track
        if track and track.source == source:
            track = replace(track, **{"position": self.music.position(), **change})
            self._hoped = (track, time.monotonic() + HOPE_FOR)
            self.facts["track"] = track
            for card in (self.music, self.song):
                card.put(track, self._picture or b"")
            self._arrange()
            self.update()

    def _hoping(self, track) -> bool:
        """Is this still how it was before he pressed?"""
        if self._hoped is None:
            return False
        wanted, until = self._hoped
        same = track is not None and (track.source, track.title) == (wanted.source, wanted.title)
        if same and time.monotonic() < until and (track.playing != wanted.playing or abs(track.position - self.music.position()) > 6):
            return True
        self._hoped = None
        return False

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
        self.clips.grab_text.clicked.connect(lambda: self._tile("text"))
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
        self.controls.turned.connect(lambda name, on: self.desk.answer(radios.turn, name, on))
        self.apps.opened.connect(self._launch)
        self.apps.star.connect(lambda app: self._order(bar_pc.favourite, app))
        self.apps.wanted.connect(self._want_pictures)

    def _of_camera(self, name: str, value) -> None:
        """What he pressed on the camera page. Everything there may take seconds, so its end is told later."""
        if name == "prefer":
            self._order(camera.prefer, *value)
        elif name in ("on", "switch", "see"):
            work = {"on": lambda: camera.hold("page"), "switch": lambda: camera.switch_to(value), "see": lambda: camera.see(value)}[name]
            self.desk.bring("camera_ready", lambda: _tried(work)["why"])
        elif name == "leave":
            self._order(camera.let_go, "page")
        elif name == "off":
            self._order(camera.turn_off)
        elif name == "photo":
            self.desk.bring("photo", lambda: _tried(camera.photo))
        elif name == "record":
            if value["mode"] != "camera" and not self.pinned:  # it would be in the video
                self.close_up()
            self.desk.bring("recorded", lambda: _tried(lambda: screen_clip.start(**value)))
        elif name == "stop":
            self.desk.bring("recorded", lambda: _tried(screen_clip.stop))
        elif name == "open":
            self._order(bar_pc.open_path, value)
            if not self.pinned:
                self.close_up()

    def _camera_ended(self, facts: dict) -> None:
        """How something of the camera page ended, in its line of words or, closed, next to the bar."""
        name, how = next(iter(facts.items()))
        failed = how if name == "camera_ready" else how.get("why", "") if how["status"] == "error" else ""
        words = failed[:1].upper() + failed[1:]
        if not failed and name == "photo":
            words = "Foto guardada: tocala para verla"
        elif not failed and name == "recorded":
            words = {"saved": "Video guardado: tocalo para verlo", "already": "Ya había una grabación en curso",
                     "recording": ", ".join(how.get("missing") or ())}.get(how["status"], "")
            words = words[:1].upper() + words[1:]
        self.camera.done(words)
        if words and not (self.opened and self.page == "camera"):
            self.tell("camera", words, 5)
        self.desk.look_now()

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
        if page != "camera":
            self._leave_camera()
        self.page = self.desk.page = page
        for name, tab in self._tabs.items():
            tab.setChecked(name == page)
        for name, one in self._pages.items():
            one.setVisible(name == page)
        self.finds.hide()
        if self._keyboard and not self.line.hasFocus():  # the line he was in may have gone with its page
            self.line.setFocus()
        if page == "clipboard":
            self.clips.fresh()
        self._fit()
        self.desk.look_now()
        self.update()

    def _leave_camera(self) -> None:
        """Nobody looks at its page now: unless a clip or Eris is using it, the camera goes off."""
        if self.page == "camera":
            self.camera.leave()
            self._order(camera.let_go, "page")

    def _fit(self) -> None:
        """As tall as the page asks for; the first one makes room for the jobs while there are."""
        tall = float(HEAD + FOOT + PAGES[self.page][2])
        if self.page == "home" and self.facts["jobs"]:
            tall += 10 + JobsRow.TALL
        going = self._stretch.state() == QVariantAnimation.State.Running
        if tall != (self._stretch.endValue() if going else self._tall):
            self._stretch.stop()
            self._stretch.setDuration(self._lasts(190) if self.opened else 0)
            self._stretch.setStartValue(self._tall)
            self._stretch.setEndValue(tall)
            self._stretch.start()
            if not self._stretch.duration():  # one of no time may tell nothing
                self._grow_page(tall)

    def _grow_page(self, tall) -> None:
        self._tall = float(tall)
        self._inside.setGeometry(self._open_box())
        self._ask.move(16, round(self._tall) - 54)
        self.finds.resize(INNER, round(self._tall) - HEAD - FOOT)
        if self.opened and self._move.state() != QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def dress(self, look: str) -> None:
        """Put on another look, and keep it."""
        self._order(bar_desk.wear, look)
        self.redress(look)

    def grow_to(self, size: str) -> None:
        """Another size, and keep it."""
        self._order(bar_desk.set_size, size)
        self.redress(size=size)

    def show_page(self, name: str, on: bool) -> None:
        """Give a page its button, or take it away."""
        off = [p for p in self._off if p != name] + ([] if on else [name])
        self._order(bar_desk.keep_pages, self._names, off)
        self.redress(pages=(self._names, off))

    def redress(self, look: str = "", size: str = "", pages: tuple | None = None) -> None:
        """Everything inside is made again; the talk, the page and what he was writing stay. What is given changes now,
        before it is saved (``pages``: their order, and the ones that are hidden); with nothing, all is as the settings say."""
        if not (look or size or pages):
            look, size, pages = bar_desk.style(), bar_desk.size(), (bar_desk.order(), bar_desk.hidden())
        said, page, text = list(self.talk.said), self.page, self.line.text()
        if look:
            bar_parts.wear(look)
        if pages:
            self._names, self._off = pages
            page = "home" if page in self._off else page
        if size:
            self._take_size(bar_desk.SIZES[size])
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

    def _take_size(self, unit: float) -> None:
        """The same place of the screen with another size: what is inside is made again after this."""
        if unit == self._unit:
            return
        at, self._unit = self._at * (self._unit / unit), unit
        for piece in (self._bars, *self._minis.values()):
            piece._unit = None  # they ask again
        self.setFixedSize(OPEN_W + 2 * EAR, TALLEST + 2 * EAR)
        screen = next((s for s in QGuiApplication.screens() if s.name() == self._on), None) or QGuiApplication.primaryScreen()
        if screen is not None:
            self._put_at(screen, self.edge, at)

    # ── his orders ──

    def _press(self, name: str) -> None:
        quick_menu._ask(name)
        self._switches()
        self.desk.look_now()

    def _switches(self) -> None:
        muted, quiet = bool(quick_menu._ask("is_muted")), bool(quick_menu._ask("is_quiet"))
        self._muted = muted
        self._mic.hot = _ALERT
        self._ear.hot = _ALERT
        self._ear.setVisible(self.facts["mic"] is not None)
        self._ear.look(*mic_look(self.facts["mic"]))
        self._mic.look("bars_off" if muted else "bars", muted, "Activar la voz de Eris" if muted else "Silenciar a Eris")
        self._moon.look(lit=quiet, tip="Que me hable cuando quiera" if quiet else "Que no me hable si no le hablo")
        self._pin.look(lit=self.pinned, tip="Que se cierre sola" if self.pinned else "Dejar abierta")
        self._clip.hot = _ALERT
        clip = bool(self.facts.get("clip"))
        self._clip.look("stop" if clip else "clip", clip, "Parar la grabación" if clip else "Grabar la pantalla")
        speaking = self.state == "SPEAKING"
        self._send.look("stop" if speaking else "send", tip="Que se calle" if speaking else "Enviar")

    def _toggle_mic(self) -> None:
        self.desk.bring("mic_now", mic_mute.toggle)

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
            self.tell("bars" if what == "mute" else "moon", "Eris está en silencio" if quick_menu._ask(f"is_{'muted' if what == 'mute' else 'quiet'}") else "Eris puede hablar")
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
        if name == "mic":
            self._toggle_mic()
            return
        if name == "text":  # the bar must be closed in the picture where he marks
            self.close_up()
            QTimer.singleShot(self._lasts(320), lambda: self._press("grab_text"))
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
        """Drop a row next to the bar for a moment. Open, the same words are at the left of the tabs."""
        words = " ".join(words.split())
        if words and (drawing, words) != self._notice:
            self._notices = [n for n in self._notices if n[1] != words][-3:] + [(drawing, words, seconds)]
            if not self._told_for.isActive():
                self._next_notice()

    def _next_notice(self) -> None:
        if isinstance(self._notice, AppNotice):
            self._notice = None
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
        self._arrange()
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
        if self._playing_out():
            wanted = PLAYER
        else:
            wanted = (TALKING if self.state in ("SPEAKING", "THINKING") else CLOSED) + 12 * self._over
        self._arrange()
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
        if "answered" in facts:
            self._hoped = None
            if facts["answered"]:
                self.controls.refused()
                self.tell_now("note", facts["answered"], 4)
            return
        if "mic_now" in facts:
            short = {mic_mute.SILENCED: ("mic_off", "Nadie te oye, Eris tampoco"), mic_mute.OPEN: ("mic", "Ya te oyen")}
            self.tell_now(*short.get(facts["mic_now"], ("mic", facts["mic_now"])), 3.5)
            return
        if "stopped" in facts:
            self.tell_now("stop", facts["stopped"], 4)
            return
        if "checked" in facts:
            self.said(True, facts["checked"])
            return
        if facts.keys() & {"camera_ready", "photo", "recorded"}:
            self._camera_ended(facts)
            return
        self._what_changed(facts)
        if "track" in facts and self._hoping(facts["track"]):
            facts = {**facts, "track": replace(self._hoped[0], position=self.music.position())}
        self.facts.update(facts)
        if self.facts["track"] and self.facts["track"].playing:
            self._played = time.monotonic()
        track, picture = self.facts["track"], self.facts.get("picture", b"")
        if picture != self._picture:
            ratio = self.sharp()
            self._picture, self._cover, self._big_cover = picture, squared(picture, 24, ratio), squared(picture, 40, ratio)
            self._tint = lively(self._cover) if picture else accent()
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
            if "files" in self._tabs:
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
        if "chosen" in facts:
            self.camera.put({**(facts.get("camera") or {}), "deaf": self._silent()}, facts["chosen"], facts.get("record"))
        if "herself" in facts:
            self.herself.put(facts["herself"] or {})
        self.jobs.put(self.facts["jobs"])
        if self.page == "home":
            self._fit()
        self.controls.put(facts)
        self._switches()
        title = track.title if track else ""
        if title != self._title:
            self._title = title
            self._begin_title()
        if "hidden" in facts:
            hidden = bool(facts["hidden"]) and not self._keyboard  # a game or a film has the whole screen
            if hidden == self.isVisible():
                self.setVisible(not hidden)
                if hidden:
                    self.app_notices.clear()
        self._rest()

    def _what_changed(self, facts: dict) -> None:
        """A song that begins and a program that opens the microphone or the camera are worth a word."""
        track = facts.get("track")
        song = (track.title, track.artist) if track and track.playing else None
        if song and song != self._heard_song:
            if self._heard_song is not None and not self.opened and self.edge != "free":  # floating, the player shows it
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
        self.app_notices.apply(bar_desk.config())
        self.desk.start()

    def hide_bar(self) -> None:
        self._wanted = False
        self.app_notices.stop()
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
        self._leave_camera()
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
        if bar_parts.worn != "glass" or screen is None or not self.isVisible() or isinstance(self._notice, AppNotice):
            return
        area = screen.geometry()
        corner, size = self.pos() - area.topLeft(), self.size()  # real ones
        seen = screen.grabWindow(0, corner.x(), corner.y(), size.width(), size.height())
        inward = {"bottom": (0, -1), "left": (1, 0), "right": (-1, 0)}.get(self.edge, (0, 1))
        if seen.isNull():
            return
        ratio, pill = seen.devicePixelRatio() * self.unit, self._box()
        seen.setDevicePixelRatio(ratio)
        p = QPainter(seen)  # the closed bar is in the picture: what is right next to it takes its place
        row = QRectF(pill.left(), pill.bottom() + 3 if inward[1] > 0 else pill.top() - 7, pill.width(), 4)
        if inward[0]:
            row = QRectF(pill.right() + 3 if inward[0] > 0 else pill.left() - 7, pill.top(), 4, pill.height())
        row = QRectF(row.left() * ratio, row.top() * ratio, row.width() * ratio, row.height() * ratio)
        p.drawPixmap(pill, seen.copy(row.toRect()), QRectF(0, 0, row.width(), row.height()))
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
        self._arrange()
        self.update()

    def _widen(self, wide) -> None:
        self._wide = float(wide)
        self._arrange()
        if not self._move.state() == QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def _on_pill(self):
        """What plays, or what he left paused a moment ago."""
        track = self.facts["track"]
        return track if track and (track.playing or time.monotonic() - self._played < PLAYED_FOR) else None

    def _listened(self) -> bool:
        """Another program has his microphone or his camera."""
        return any(self.facts["listening"].values())

    def _silent(self) -> bool:
        """His microphone is silenced: nobody hears him."""
        return bool(self.facts["mic"] and self.facts["mic"]["muted"])

    def _seen(self) -> bool:
        """Eris has his camera on, for whatever it is."""
        return bool(self.facts["camera"]["on"])

    def _playing_out(self) -> bool:
        """Floating with something that plays, it is a small player."""
        return self.edge == "free" and self._on_pill() is not None

    def _arrange(self) -> None:
        """What is inside of the closed bar: her sound bars, or the buttons of what plays."""
        row, track, player = self._row(), self.facts["track"], self._playing_out()
        closed = self._part < 0.35 and self._slid > 0.6
        there = music_buttons(track, few=True) if closed and track and (player or self._over and not self._dragged) else ()
        self._bars.play(self._tint if track and track.playing else None)
        talks = self.state in ("SPEAKING", "THINKING")
        self._bars.setVisible(closed and (talks if player else not there))
        self._bars.upright = self._upright()
        if self._upright():
            top, bottom = row.top() + (54 if self._seen() else 48 if self.facts["jobs"] else 40), row.bottom() - (50 if self._silent() else 44 if self._listened() else 36)
            self._bars.setGeometry(round(row.center().x() - 10), round(top), 20, round(bottom - top))
        elif player:
            self._bars.setGeometry(round(row.left() + 60), round(row.top() + 14), round(row.width() - 60 - 126), 26)
        else:
            room = row.width() - 2 * (74 if self._silent() else 68 if self._listened() else 58 if self._seen() else 54)
            self._bars.setGeometry(round(row.center().x() - room / 2), round(row.center().y() - 11), round(room), 20)
        sizes = [(36 if name == "play" else 30) if player else 28 for name in there]
        if track:
            self._minis["play"].look("pause" if track.playing else "play", tip="Pausar" if track.playing else "Reproducir")
        for name, button in self._minis.items():
            button.setVisible(name in there)
        long = sum(sizes) + 4 * (len(there) - 1)
        middle = row.right() - 14 - long / 2 if player else row.center().y() + 2 if self._upright() else row.center().x() - 8 * self._silent()
        at, across = middle - long / 2, row.center().y() - (4 if player else 1)
        for name, size in zip(there, sizes):
            button = self._minis[name]
            button.setFixedSize(size, size)
            button._solid = player and name == "play"
            x, y = (row.center().x() - size / 2, at) if self._upright() else (at, across - size / 2)
            button.move(round(x), round(y))
            at += size + 4

    def _settled(self) -> None:
        """At rest: no veil, and only the shape takes the mouse."""
        self._inside.setGraphicsEffect(None)
        self._inside.setVisible(self.opened)
        self._arrange()
        self._cut()
        self.update()

    def _cut(self) -> None:
        shape = QRegion(self._real(self._box()))
        if self._upright() and self._drop > 0 and not self.opened:
            shape += QRegion(self._real(QRectF(self._bubble().toAlignedRect()).adjusted(-1, -1, 1, 1)))
        self.setMask(shape)

    # ── its shape, inside of the window ──

    def _real(self, box: QRectF) -> QRect:
        """A box of its own in the pixels of the window."""
        return QRectF(box.topLeft() * self.unit, box.size() * self.unit).toAlignedRect()

    def _room(self, area: QRect | None = None) -> QRectF:
        """What it may use of its screen (or of another one) in its own pixels."""
        area = QRectF(self._area if area is None else area)
        return QRectF(area.topLeft() / self.unit, area.size() / self.unit)

    def _corner(self) -> QPointF:
        """Where its window begins on the screen."""
        return QPointF(self.pos()) / self.unit

    def _upright(self) -> bool:
        return self.edge in ("left", "right")

    def _hangs(self) -> bool:
        """Does it grow downwards? At the bottom, or loose in the lower half of the screen, it grows upwards."""
        return self.edge == "top" or self.edge == "free" and self._at.y() <= self._room().center().y()

    def _thick(self) -> float:
        return SIDE if self._upright() else TALL if self.edge != "free" else PLAYER_TALL if self._playing_out() else LOOSE

    def _closed_box(self) -> QRectF:
        """The closed bar with its notice."""
        area, thick = self._room(), self._thick()
        if self._upright():
            top = _within(self._at.y() - self._wide / 2, self._wide, area.top() + EAR, area.bottom() - EAR)
            box = QRectF(area.left() if self.edge == "left" else area.right() - thick, top, thick, self._wide)
        else:
            wide = self._wide + (max(NOTICE_W, self._wide) - self._wide) * self._drop
            tall, gap = thick + NOTICE_TALL * self._drop, EAR if self.edge != "free" else 8
            top = {"top": area.top(), "bottom": area.bottom() - tall}.get(
                self.edge, self._at.y() - thick / 2 if self._hangs() else self._at.y() + thick / 2 - tall)
            box = QRectF(_within(self._at.x() - wide / 2, wide, area.left() + gap, area.right() - gap), top, wide, tall)
        return box.translated(-self._corner())

    def _row(self) -> QRectF:
        """The closed bar without its notice."""
        box = self._closed_box()
        if self._upright():
            return box
        thick = self._thick()
        return QRectF(box.left(), box.top() if self._hangs() else box.bottom() - thick, box.width(), thick)

    def _open_box(self) -> QRectF:
        frame, top = self._frame, self._frame.top()
        if self._upright():
            top = _within(self._at.y() - self._tall / 2, self._tall, frame.top(), frame.bottom())
        elif not self._hangs():
            top = frame.bottom() - self._tall
        return QRectF(frame.left(), top, OPEN_W, self._tall).translated(-self._corner())

    def _shape(self) -> QRectF:
        a, b, part, left = self._closed_box(), self._open_box(), self._part, 1 - self._slid
        if left:
            x, y, wide, tall = (more * left for more in self._slip)
            a = QRectF(a.left() + x, a.top() + y, a.width() + wide, a.height() + tall)
        return QRectF(*(x + (y - x) * part for x, y in zip((a.left(), a.top(), a.width(), a.height()),
                                                          (b.left(), b.top(), b.width(), b.height()))))

    def _slip_from(self, old: QRectF) -> None:
        """Begin to go from that place of the screen to the new one: it comes out of the edge it is stuck to, never through the air."""
        self._slide.stop()
        self._slid = 1.0
        long = self._lasts(230)
        if not long:  # an animation of no time, already at its end, tells nothing
            return
        old, new, room = old.translated(-self._corner()), self._closed_box(), self.rect()
        turned = (old.height() > old.width()) != self._upright()
        wide, tall = (new.width() * 0.4, new.height()) if turned and not self._upright() else (
            new.width(), new.height() * 0.4) if turned else (old.width(), old.height())
        if self._upright():
            reach = old.right() - new.left() if self.edge == "left" else new.right() - old.left()
            wide = max(new.width(), min(reach, new.width() * 2.2))
        elif self.edge != "free":
            reach = old.bottom() - new.top() if self.edge == "top" else new.bottom() - old.top()
            tall = max(new.height(), min(reach, new.height() * 2.2))
        x = _within(old.center().x() - wide / 2, wide, room.left(), room.right())
        y = _within(old.center().y() - tall / 2, tall, room.top(), room.bottom())
        x = {"left": new.left(), "right": new.right() - wide}.get(self.edge, x)
        y = {"top": new.top(), "bottom": new.bottom() - tall}.get(self.edge, y)
        self._slip = (x - new.left(), y - new.top(), wide - new.width(), tall - new.height())
        self._slid = 0.0
        self._slide.setDuration(long)
        self._slide.start()

    def _slip_by(self, done) -> None:
        self._slid = float(done)
        self._arrange()
        if self._move.state() != QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def _bubble(self) -> QRectF:
        """Standing at a side there is no room for words in it: they go next to it."""
        box = self._closed_box()
        left = box.right() + 10 if self.edge == "left" else box.left() - 10 - NOTICE_W
        return QRectF(left, box.center().y() - 18, NOTICE_W, 36)

    def _box(self) -> QRectF:
        """What takes the mouse."""
        more = {"top": (-EAR - 1, 0, EAR + 1, 2), "bottom": (-EAR - 1, -2, EAR + 1, 0), "left": (0, -EAR - 1, 2, EAR + 1),
                "right": (-2, -EAR - 1, 0, EAR + 1), "free": (-2, -2, 2, 2)}[self.edge]
        return QRectF(self._shape().adjusted(*more).toAlignedRect()).intersected(self.rect())

    def _width(self) -> float:
        return self._shape().width()

    def _height(self) -> float:
        return self._shape().height()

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
        key, names = event.key(), self._shown()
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
                at = key - Qt.Key.Key_1  # 0 is the last one
                if at < len(names):
                    self.turn_to(names[at])
                return
        super().keyPressEvent(event)

    def _next_page(self, step: int) -> None:
        names = self._shown()
        at = names.index(self.page) if self.page in names else -1 if step > 0 else 0  # from a hidden one, to an end
        self.turn_to(names[(at + step) % len(names)])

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
        self._begin_title()
        if not self.opened and (self.edge != "free" and self._on_pill() or self.facts["jobs"] and not self._on_pill()):
            self._wonder.start()

    def leaveEvent(self, event):  # noqa: N802
        self._over = self._near = False
        self._wonder.stop()
        if self._notice and self._notice == self._named_song:
            self._told_for.stop()
            self._next_notice()
        self._named_song = None
        self._rest()

    def _name_song(self) -> None:
        """The mouse stays on the closed bar: what is that?"""
        track, jobs = self._on_pill(), self.facts["jobs"]
        if (track or jobs) and self._over and not (self.opened or self._dragged or self._notice or self._caption[0]):
            self._named_song = ("note", " de ".join(part for part in (track.title, track.artist) if part)) if track else (
                jobs[0]["drawing"], f"{jobs[0]['who']}: {jobs[0]['what']}" if len(jobs) == 1 else f"{len(jobs)} trabajos en curso")
            self.tell_now(*self._named_song, 6)

    def contextMenuEvent(self, event):  # noqa: N802
        """Its menu needs the keyboard for a moment: that is how Windows closes it when he presses somewhere else."""
        self._menu, self._held, lent = self.menu(), True, not self._keyboard
        before = quick_menu._foreground() if lent else None

        def gone():
            self._held = False
            if lent:
                self._can_be_active(False)
                if self.isActiveWindow():
                    quick_menu._restore_foreground(before)
        self._menu.aboutToHide.connect(lambda: QTimer.singleShot(0, gone))
        if lent:
            self._can_be_active(True)
            self.activateWindow()
        self._menu.popup(event.globalPos())

    def menu(self) -> QMenu:
        """Where it goes, how it looks, its size and its pages, silence and Settings."""
        menu = QMenu(self)
        solid = QColor(PANEL.red(), PANEL.green(), PANEL.blue())
        lit = bar_parts.RAISED if bar_parts.RAISED.alpha() == 255 else QColor(70, 72, 82)
        menu.setStyleSheet(
            f"QMenu{{background:{css(solid)};color:{css(TEXT)};border:1px solid {css(GROOVE)};padding:{self.px(6)}px;font-size:{self.px(13)}px;}}"
            f"QMenu::item{{padding:{self.px(7)}px {self.px(26)}px {self.px(7)}px {self.px(30)}px;border-radius:7px;}}QMenu::item:selected{{background:{css(lit)};}}"
            f"QMenu::separator{{height:1px;background:{css(GROOVE)};margin:{self.px(5)}px {self.px(8)}px;}}"
            f"QMenu::indicator{{width:7px;height:7px;left:12px;border-radius:3px;}}QMenu::indicator:checked{{background:{css(accent())};}}")

        def add(to, words, do, checked=None):
            action = to.addAction(words)
            action.setCheckable(checked is not None)
            action.setChecked(bool(checked))
            action.triggered.connect(lambda _=False: do())
        for edge, words in _PLACES.items():
            add(menu, words, lambda e=edge: self.put_on(e), self.edge == edge)
        menu.addSeparator()
        looks, sizes, pages = menu.addMenu("Aspecto"), menu.addMenu("Tamaño"), menu.addMenu("Páginas")
        for one in (looks, sizes, pages):
            one.setStyleSheet(menu.styleSheet())
        for look, words in _LOOKS.items():
            add(looks, words, lambda n=look: self.dress(n), bar_parts.worn == look)
        for size, words in _SIZES.items():
            add(sizes, words, lambda n=size: self.grow_to(n), bar_desk.SIZES[size] == self.unit)
        for name in self._names:
            if name not in bar_desk.FIXED:
                add(pages, PAGES[name][1], lambda n=name: self.show_page(n, n in self._off), name not in self._off)
        menu.addSeparator()
        if self._seen():
            add(menu, "Apagar la cámara", lambda: self._order(camera.turn_off))
        if self.facts["mic"] is not None:
            add(menu, "Activar el micrófono" if self._silent() else "Silenciar el micrófono", self._toggle_mic)
        add(menu, "Activar la voz de Eris" if quick_menu._ask("is_muted") else "Silenciar a Eris", lambda: self._press("toggle_mute"))
        add(menu, "Que no me hable si no le hablo", lambda: self._press("toggle_quiet"), quick_menu._ask("is_quiet"))
        menu.addSeparator()
        add(menu, "Configuración", self._settings)
        return menu

    # ── the small player: its line, and a title that does not fit ──

    def _line(self) -> QRectF:
        row = self._row()
        return QRectF(row.left() + 60, row.bottom() - 9, row.width() - 86, 2.5)

    def _on_line(self, at) -> bool:
        track = self.facts["track"]
        return bool(self._playing_out() and self._part == 0 and track.length and "seek" in track.can
                    and self._line().adjusted(-5, -6, 5, 7).contains(at))

    def _drag_line(self, x: float) -> None:
        line = self._line()
        self._to = max(0.0, min(1.0, (x - line.left()) / line.width()))
        self.update()

    def _title_room(self) -> QRectF:
        row = self._row()
        return QRectF(row.left() + 60, row.top() + 9, row.width() - 60 - 126, 19)

    def _begin_title(self) -> None:
        """A long title runs once: when it begins to play and when the mouse comes."""
        track = self._on_pill()
        if track and self._playing_out() and not self.opened and not self._runner.isActive() and self._lasts(1) and pass_time(
                track.title, PLAYER - 60 - 126, 13, True):
            self._ran = time.monotonic()
            self._runner.start()

    def _run_title(self) -> None:
        room = self._title_room()
        if self.opened or not self._playing_out() or time.monotonic() - self._ran > pass_time(self._title, room.width(), 13, True):
            self._runner.stop()
        self.update(self._real(room))

    def wheelEvent(self, event):  # noqa: N802
        """Closed it turns the volume of the PC; open, over the tabs, the pages."""
        if self.opened and self.spot(event).y() - self._inside.y() > HEAD:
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
            if self._on_line(self.spot(event)):
                self._drag_line(self.spot(event).x())
                return
            at = event.globalPosition() / self.unit
            self._grip, self._dragged = (at, at - self._at), False

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._to is not None:
            self._drag_line(self.spot(event).x())
            return
        if self._grip is None:
            near = self._on_line(self.spot(event))
            if near != self._near:
                self._near = near
                self.setCursor(Qt.CursorShape.PointingHandCursor if near else Qt.CursorShape.ArrowCursor)
                self.update()
            return
        at, (taken, away) = event.globalPosition() / self.unit, self._grip
        if not self._dragged and (at - taken).manhattanLength() > _DRAG:
            self._dragged, self._reopen = True, self.opened
            self.close_up()  # it is carried closed, and opens again where he leaves it
            self._behind = QPixmap()  # what was behind stayed behind
        if self._dragged:
            self._carry(at, away)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._to is not None:
            to, self._to, track = self._to, None, self.music.track
            if track and track.length:
                self._move_to(min(track.length - 1, to * track.length), track.source)
            self.update()
            return
        if self._grip is None:
            return
        self._grip = None
        if self._dragged:
            self._dragged = False
            self._keep_place()
            self._rest()
            if self._reopen:
                self.open_up()
        elif not self.opened:
            self.open_up()

    def _each_moment(self) -> None:
        self.app_notices.refresh()
        if self.opened:
            for card in (self.music, self.song, self.focus, self.round):
                card.update()
        elif self._playing_out() and self.music.track and int(self.music.position()) != self._second:
            self._second = int(self.music.position())  # its line goes on
            self.update()
        elif self._hour() != self._clock_said:
            self._clock_said = self._hour()
            self.update()
        if self._grip is None and self._area != self._now_area():  # another resolution, or that screen was unplugged
            self._place()
        if not self.opened or self.pinned or self._keyboard or self._held or self._grip is not None or self.camera.waits():
            self._left_at = None
            return
        near = self._box().adjusted(-14, -14, 14, 14).contains(QPointF(self.mapFromGlobal(QCursor.pos())) / self.unit)
        if near:
            self._left_at = None
        elif self._left_at is None:
            self._left_at = time.monotonic()
        elif time.monotonic() - self._left_at > (POSING_FOR if self.page == "camera" and self.facts["camera"]["on"] else GONE_FOR):
            self.close_up()

    # ── its place on the screen ──

    @staticmethod
    def _area_of(screen) -> QRect:
        """What it may use of a screen: up to its very top, but over the taskbar."""
        whole, area = screen.geometry(), QRect(screen.availableGeometry())
        area.setTop(whole.top())
        return area

    def _now_area(self) -> QRect:
        screen = next((s for s in QGuiApplication.screens() if s.name() == self._on), None)
        return self._area_of(screen) if screen else QRect()

    def _place(self) -> None:
        """Where he left it, or the middle of the top of the main screen."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        edge, part, high = "top", 0.5, 0.5
        try:
            kept = json.loads(PLACE.read_text(encoding="utf-8"))
            screen = next((s for s in QGuiApplication.screens() if s.name() == kept["screen"]), screen)
            part, high = float(kept["part"]), float(kept.get("high", 0.5))
            edge = kept.get("edge") if kept.get("edge") in EDGES else "top"
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        self._stick(screen, edge, part, high)

    def _stick(self, screen, edge: str, part: float, high: float) -> None:
        area = self._room(self._area_of(screen))
        self._put_at(screen, edge, QPointF(area.left() + area.width() * part, area.top() + area.height() * high))

    def put_on(self, edge: str) -> None:
        """Stuck to the middle of an edge, or loose a little away from where it is."""
        screen = QGuiApplication.screenAt((self._at * self.unit).toPoint()) or QGuiApplication.primaryScreen()
        if self.opened:
            self.close_up()
        self._stick(screen, edge, 0.5, 0.18 if edge == "free" else 0.5)
        self._keep_place()

    def _carry(self, mouse: QPointF, away: QPointF) -> None:
        """It follows the mouse: loose in the middle of the screen, stuck when it comes near an edge."""
        screen = QGuiApplication.screenAt((mouse * self.unit).toPoint()) or QGuiApplication.primaryScreen()
        area = self._room(self._area_of(screen))
        far = {"top": mouse.y() - area.top(), "bottom": area.bottom() - mouse.y(),
               "left": mouse.x() - area.left(), "right": area.right() - mouse.x()}
        edge = min(far, key=far.get)
        if far[edge] > NEAR:
            edge = "free"
        elif far.get(self.edge, NEAR + 1) <= NEAR:  # round a corner it stays on the edge it was sliding along
            edge = self.edge
        wide, tall = (SIDE, self._wide) if edge in ("left", "right") else (self._wide, self._thick())
        grip = QPointF(max(12 - wide / 2, min(wide / 2 - 12, away.x())), max(8 - tall / 2, min(tall / 2 - 8, away.y())))
        self._put_at(screen, edge, mouse - grip)

    def _put_at(self, screen, edge: str, at: QPointF) -> None:
        old = self._shape().translated(self._corner()) if edge != self.edge and self.isVisible() and not self._part else None
        self._on, self._area, before = screen.name(), self._area_of(screen), self.edge
        self.edge = edge
        area = self._room()
        if edge in ("left", "right"):
            half = self._wide / 2 + EAR
            y = area.center().y() if abs(at.y() - area.center().y()) < 24 else _within(at.y(), 0, area.top() + half, area.bottom() - half)
            at = QPointF(area.left() if edge == "left" else area.right(), y)
        else:
            half, gap = self._wide / 2, EAR if edge != "free" else 8
            x = _within(at.x(), 0, area.left() + half + gap, area.right() - half - gap)
            if abs(at.x() - area.center().x()) < 24 and edge != "free":  # it likes the middle
                x = area.center().x()
            y = {"top": area.top(), "bottom": area.bottom()}.get(edge, _within(at.y(), 0, area.top() + 32, area.bottom() - 32))
            at = QPointF(x, y)
        self._at = at
        left = _within(at.x() - OPEN_W / 2, OPEN_W, area.left() + 8 * (edge == "free"), area.right() - 8 * (edge == "free"))
        left = {"left": area.left(), "right": area.right() - OPEN_W}.get(edge, left)
        thick = self._thick()
        top = {"top": area.top(), "bottom": area.bottom() - TALLEST, "free": at.y() - thick / 2 if self._hangs() else at.y() + thick / 2 - TALLEST}.get(
            edge, at.y() - TALLEST / 2)
        if edge not in ("top", "bottom"):
            top = _within(top, TALLEST, area.top() + EAR, area.bottom() - EAR)
        self._frame = QRectF(left, top, OPEN_W, TALLEST)
        x = left if edge == "left" else left - 2 * EAR if edge == "right" else left - EAR
        y = top if edge == "top" else top - 2 * EAR if edge == "bottom" else top - EAR
        self.move(x, y)
        self._inside.setGeometry(self._open_box())
        if edge != before:
            self._rest()
            if old is not None:
                self._slip_from(old)
        self._arrange()
        if self._move.state() != QVariantAnimation.State.Running:
            self._cut()
        self.update()

    def _keep_place(self) -> None:
        area = self._room()
        try:
            PLACE.parent.mkdir(parents=True, exist_ok=True)
            PLACE.write_text(json.dumps({"screen": self._on, "edge": self.edge, "part": (self._at.x() - area.left()) / area.width(),
                                         "high": (self._at.y() - area.top()) / area.height()}), encoding="utf-8")
        except OSError as exc:
            print(f"[ERIS] [BARRA] No pude guardar su lugar: {type(exc).__name__}")

    # ── the drawing ──

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        rest = 15 if self.edge in ("top", "bottom") else 17 if self._upright() else self._thick() / 2
        box = self._shape()
        shape = outline(box, min(rest + (26 - rest) * self._part, box.width() / 2, box.height() / 2), self.edge)
        if not self._behind.isNull() and self._part > 0:
            p.setClipPath(shape)
            p.drawPixmap(0, 0, self._behind)
            p.setClipping(False)
        elif PANEL.alpha() < 255:  # nothing blurred under it: denser, so it can be read on anything
            p.fillPath(shape, PANEL)
        p.fillPath(shape, PANEL)
        line = {"top": (0, 1.5, 0, 0), "bottom": (0, 0, 0, -1.5), "left": (1.5, 0, 0, 0), "right": (0, 0, -1.5, 0)}.get(self.edge, (0, 0, 0, 0))
        p.setClipRect(box.adjusted(-EAR - 1, -EAR - 1, EAR + 1, EAR + 1).intersected(box.adjusted(
            *(edge or more for edge, more in zip(line, (-EAR - 1, -EAR - 1, EAR + 1, EAR + 1))))))  # no line where it meets the edge
        p.setPen(QPen(EDGE, 1))
        p.drawPath(shape)
        p.setClipping(False)
        if self._part < 0.35:
            p.setOpacity((1 - self._part / 0.35) * self._slid ** 2)
            if self._slid < 1:
                p.setClipPath(shape)
            self._draw_closed(p)
            p.setClipping(False)
        if self._part > 0.55:
            p.setOpacity((self._part - 0.55) / 0.45)
            p.translate(self._inside.x() - EAR, self._inside.y())
            self._draw_head(p)
        p.end()

    def _draw_head(self, p: QPainter) -> None:
        wide = 34 * len(self._tabs) + 6
        capsule = QPainterPath()
        capsule.addRoundedRect(QRectF(EAR + (OPEN_W - wide) / 2, 8, wide, 38), 19, 19)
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
        row = self._row()
        if self._upright():
            self._draw_standing(p, row)
        elif self._playing_out():
            self._draw_player(p, row)
        else:
            self._draw_lying(p, row)
        if self._drop > 0.4:
            self._draw_said(p, row)

    def _draw_sign(self, p: QPainter, spot: QRectF) -> None:
        """What matters most now: it records, she is muted, the cover of what plays, or her name."""
        if self.facts.get("clip"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 69, 58))
            p.drawEllipse(spot.center(), 5, 5)
        elif self._muted or self.state == "MUTED":
            icon(p, "bars_off", spot.adjusted(2, 2, -2, -2), _ALERT)
        elif self._on_pill():
            light = p.opacity()
            p.setOpacity(light * (1 if self.facts["track"].playing else 0.55))  # paused, it waits
            draw_cover(p, self._cover, spot, 6)
            p.setOpacity(light)
        else:
            write(p, "Eris", QRectF(spot.center().x() - 20, spot.top() - 3, 40, 28), 12.5 if not self._upright() else 13,
                  TEXT if self.state != "IDLE" else DIM, True, Qt.AlignmentFlag.AlignHCenter)

    def _hour_color(self) -> QColor:
        focus = self.facts["focus"]
        return TEXT if not focus["on"] else accent() if focus["phase"] == "work" else DIM

    def _draw_live(self, p: QPainter, at: QPointF, size: float = 2.6, badge: QPointF | None = None) -> None:
        """His microphone is silenced (in the corner of the cover, ``badge``, on the small player), or another program has it or his camera."""
        if self._silent() and badge is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PANEL)
            p.drawEllipse(badge, 10, 10)
            icon(p, "mic_off", QRectF(badge.x() - 7.5, badge.y() - 7.5, 15, 15), _ALERT, 2.2)
        elif self._silent():
            icon(p, "mic_off", QRectF(at.x() - 7.5, at.y() - 7.5, 15, 15), _ALERT, 2.2)
            at, size = at + QPointF(7, -6), 2.0
        if self.facts["listening"].get("webcam") if self._silent() else self._listened():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_LIVE)
            p.drawEllipse(at, size, size)

    def _draw_work(self, p: QPainter, at: QPointF, badge: QPointF | None = None) -> None:
        """Eris has the camera on (on the small player, in a corner of the cover: ``badge``), or something is being worked on."""
        if self._seen():
            if badge is not None:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(PANEL)
                p.drawEllipse(badge, 10, 10)
            spot = badge or at
            icon(p, "camera", QRectF(spot.x() - 7.5, spot.y() - 7.5, 15, 15), _SEEN, 2.2)
            if badge is None:
                return
        if self.facts["jobs"]:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent())
            p.drawEllipse(at, 2.6, 2.6)

    def _done(self) -> float:
        """How much of what plays is gone, 0 to 1."""
        track = self.music.track
        return self._to if self._to is not None else min(1.0, self.music.position() / track.length) if track and track.length else 0.0

    def _draw_done(self, p: QPainter, line: QRectF) -> None:
        """How far what plays has gone, in the small player."""
        done, thin = QRectF(line), line.height()
        done.setWidth(max(thin, line.width() * self._done()))
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        for box, color in ((line, GROOVE), (done, self._tint)):
            p.setBrush(color)
            p.drawRoundedRect(box, thin / 2, thin / 2)
        p.restore()

    def _draw_lying(self, p: QPainter, row: QRectF) -> None:
        middle = row.center().y() - (1 if self.edge != "free" else 0)
        self._draw_sign(p, QRectF(row.left() + 9 + 3 * (self.edge == "free"), middle - 11, 22, 22))
        right = row.right() - 3 * (self.edge == "free")
        write(p, self._hour(), QRectF(right - 66, middle - 15, 53, 30), 12.5, self._hour_color(), True, Qt.AlignmentFlag.AlignRight)
        self._draw_live(p, QPointF(right - 9 if len(self._hour()) > 5 else right - 59 - 4 * self._silent(), middle))
        self._draw_work(p, QPointF(row.left() + 46 + 3 * (self.edge == "free"), middle))

    def _draw_standing(self, p: QPainter, row: QRectF) -> None:
        self._draw_sign(p, QRectF(row.center().x() - 12, row.top() + 10, 24, 24))
        write(p, self._hour(), QRectF(row.left(), row.bottom() - 30, row.width(), 20), 11.5 if len(self._hour()) < 6 else 9.5,
              self._hour_color(), True, Qt.AlignmentFlag.AlignHCenter)
        self._draw_live(p, QPointF(row.center().x(), row.bottom() - 37 - 4 * self._silent()))
        self._draw_work(p, QPointF(row.center().x(), row.top() + 41 + 2 * self._seen()))

    def _draw_player(self, p: QPainter, row: QRectF) -> None:
        track, focus = self._on_pill(), self.facts["focus"]
        cover = QRectF(row.left() + 10, row.top() + 9, 40, 40)
        draw_cover(p, self._big_cover, cover, 11)
        if self.facts.get("clip") or self._muted or self.state == "MUTED":
            dark = QPainterPath()
            dark.addRoundedRect(cover, 11, 11)
            p.fillPath(dark, QColor(0, 0, 0, 150))
            if self.facts.get("clip"):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 69, 58))
                p.drawEllipse(cover.center(), 6, 6)
            else:
                icon(p, "bars_off", cover.adjusted(10, 10, -10, -10), _ALERT)
        left, wide = row.left() + 60, row.width() - 60 - 126
        if self.state not in ("SPEAKING", "THINKING"):  # her sound bars take the place of the words
            if self._runner.isActive():
                write_running(p, track.title, self._title_room(), 13, TEXT, True, time.monotonic() - self._ran)
            else:
                write(p, track.title, self._title_room(), 13, TEXT, True)
            under = f"Te quedan {self._hour()}" if focus["on"] else track.artist or track.app
            if track.length and (self._over or self._to is not None):
                under = f"{clock(self._done() * track.length)} de {clock(track.length)}"
            write(p, under, QRectF(left, row.top() + 27, wide, 16), 11.5, self._hour_color() if focus["on"] else DIM)
        self._draw_live(p, QPointF(row.right() - 10, row.top() + 17), 3, cover.bottomRight() - QPointF(4, 4))
        self._draw_work(p, QPointF(row.right() - 10, row.bottom() - 17), cover.bottomLeft() + QPointF(4, -4))
        if track.length:
            line, held = self._line(), self._near or self._to is not None
            self._draw_done(p, line.adjusted(0, -0.75, 0, 0.75) if held else line)
            if held:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(TEXT)
                p.drawEllipse(QPointF(line.left() + line.width() * self._done(), line.center().y()), 5, 5)

    def _draw_said(self, p: QPainter, row: QRectF) -> None:
        """The row of what happened or of what is said, next to the closed bar."""
        if not (self._notice or self._drawn[0]):
            return
        light = p.opacity() * (self._drop - 0.4) / 0.6
        p.setOpacity(light)
        if self._upright():
            place = self._bubble()
            shape = QPainterPath()
            shape.addRoundedRect(place, 18, 18)
            for _ in range(2 if PANEL.alpha() < 255 else 1):
                p.fillPath(shape, PANEL)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(EDGE, 1))
            p.drawPath(shape)
            words = place.adjusted(14, 6, -14, -7)
        else:
            top = row.bottom() if self._hangs() else row.top() - NOTICE_TALL + 6
            words = QRectF(row.left() + 14, top, row.width() - 28, 23)
        if self._notice:
            icon(p, self._notice[0], QRectF(words.left() - 1, words.top() + 3, 17, 17), accent())
            write(p, self._notice[1], words.adjusted(24, 0, 0, 0), 13, TEXT)
            return
        said, his = self._drawn
        p.setOpacity(light * self._light)
        write(p, said, words, 13, DIM if his else TEXT, align=Qt.AlignmentFlag.AlignHCenter)


def _within(start: float, long: float, low: float, high: float) -> float:
    """Where something of that length begins to be between both; in the middle when it does not fit."""
    return (low + high - long) / 2 if high - low < long else max(low, min(high - long, start))


def blurred(picture: QPixmap) -> QPixmap:
    """Shrinking and growing it with care does the work of a wide blur, at once."""
    ratio, wide, tall = picture.devicePixelRatio(), picture.width(), picture.height()
    smooth = Qt.TransformationMode.SmoothTransformation
    whole = Qt.AspectRatioMode.IgnoreAspectRatio
    for part in (48, 20):
        picture = picture.scaled(max(2, wide // part), max(2, tall // part), whole, smooth).scaled(wide, tall, whole, smooth)
    picture.setDevicePixelRatio(ratio)
    return picture


def _tried(work) -> dict:
    """What it gave (words are the reason why not); whatever breaks is told, or the page would wait for ever."""
    try:
        how = work()
        return {"status": "error" if how else "ready", "why": how} if isinstance(how, str) else how
    except Exception as exc:
        print(f"[ERIS] [BARRA] Camera: {type(exc).__name__}: {exc}")
        return {"status": "error", "why": f"No pude: {type(exc).__name__}"}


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
        drawing = "mic_off" if tag[1] == "MICRÓFONO" and "silenciado" in tag[2] else _TAGS[tag[1]]
        (bar.tell_now if tag[1] == "MICRÓFONO" else bar.tell)(drawing, tag[2], 6)  # he just pressed it


def toggle() -> bool:
    """Alt+Q while the bar is her: open it with the keyboard, or close it. False when there is no bar."""
    bar = current()
    if bar is None:
        return False
    bar.toggle()
    return True
