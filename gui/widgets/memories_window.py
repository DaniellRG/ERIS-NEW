"""The window with everything ERIS knows about her owner: search, correct, delete, add.

It only shows `core.owner_facts`: a click on a text corrects it, the trash forgets it
("Deshacer" brings it back) and the switch turns off noting by herself. `show` opens it
from any thread (tray, "mostrame lo que sabés de mí"); Settings opens its own over itself.
Idea: Capri desktop, ideas only.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core import owner_facts, owner_notes
from core.program_ui import fold
from gui.widgets.form_parts import Switch
from gui.widgets.settings import _ICON_FONT, _IS_WIN, P, dialog_sheet

_PENCIL, _TRASH, _DONE, _CLOSE = ("\uE70F", "\uE74D", "\uE73E", "\uE8BB") if _IS_WIN else ("✎", "🗑", "✓", "✕")
_BY_HAND = [kind for kind in owner_facts.KINDS if kind not in ("momento", "pregunta")]


def _sheet() -> str:
    """One sheet for the whole window, by the names of its parts."""
    return dialog_sheet() + f"""
        #memories {{ background: {P.BG2}; border: 1px solid {P.EDGE}; border-radius: 12px; }}
        #title {{ color: {P.TEXT_BRIGHT}; font-size: 16px; font-weight: 700; }}
        #small, #when {{ color: {P.TEXT_DIM}; font-size: 11px; }}
        #group {{ color: {P.TEXT_DIM}; font-size: 11px; font-weight: 700; padding: 10px 2px 0 2px; }}
        #empty {{ color: {P.TEXT_DIM}; font-size: 13px; padding: 40px; }}
        #fact {{ background: {P.SURFACE2}; border: 1px solid {P.SURFACE2}; border-radius: 10px; }}
        #fact:hover {{ border-color: {P.EDGE}; }}
        #words {{ color: {P.TEXT_BRIGHT}; font-size: 13px; }}
        #icon, #trash, #close {{ background: transparent; color: {P.TEXT_DIM}; border: none; border-radius: 7px; font-family: {_ICON_FONT}; font-size: 13px; }}
        #icon:hover, #icon:focus {{ background: {P.BG3}; color: {P.TEXT}; }}
        #trash:hover, #trash:focus {{ background: {P.ERROR}; color: {P.BG}; }}
        #close:hover, #close:focus {{ background: #c42b1c; color: #ffffff; }}
        #button, #danger {{ background: transparent; color: {P.TEXT}; border: 1px solid {P.EDGE}; border-radius: 8px; padding: 6px 14px; font-size: 12px; font-weight: 600; }}
        #danger {{ color: {P.ERROR}; border-color: {P.ERROR}; }}
        #button:hover, #danger:hover {{ background: {P.HOVER}; border-color: {P.EDGE}; }}
    """


def _button(text: str, name: str = "button", says: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if says:                    # only a drawing in it
        button.setFixedSize(30, 28)
        button.setToolTip(says)
        button.setAccessibleName(says)
    return button


def _label(name: str, text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class _Edit(QLineEdit):
    """Escape leaves the edit, not the window."""
    left = pyqtSignal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.left.emit()
        else:
            super().keyPressEvent(event)


class _Words(QLabel):
    clicked = pyqtSignal()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class _Row(QFrame):
    """One fact."""

    def __init__(self, fact: owner_facts.Fact, window: MemoriesWindow):
        super().__init__()
        self.fact, self._window = fact, window
        self.setObjectName("fact")
        self.label = _Words(fact.text)
        self.label.setObjectName("words")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setCursor(Qt.CursorShape.IBeamCursor)
        self.label.clicked.connect(self.start)
        self.edit = _Edit(fact.text)
        self.edit.setMaxLength(owner_facts.MAX_TEXT)
        self.edit.hide()
        self.edit.returnPressed.connect(self._save)
        self.edit.left.connect(self.stop)
        self.when = _label("when", self._told())
        if not self.when.text():     # never setVisible(True) here: without a parent it opens a window
            self.when.hide()
        self.pencil = _button(_PENCIL, "icon", "Corregir")
        self.pencil.clicked.connect(lambda: self._save() if self.editing else self.start())
        self.trash = _button(_TRASH, "trash", "Olvidar")
        if fact.fixed:
            self.trash.hide()
        self.trash.clicked.connect(lambda: window.forget(fact))
        words = QVBoxLayout()
        words.setSpacing(3)
        for part in (self.label, self.edit, self.when):
            words.addWidget(part)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 9, 8, 9)
        row.setSpacing(4)
        row.addLayout(words, 1)
        row.addWidget(self.pencil, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.trash, 0, Qt.AlignmentFlag.AlignTop)

    def _told(self) -> str:
        day = "/".join(reversed(self.fact.day.split("-"))) if self.fact.day else ""
        if self.fact.said and self.fact.said != self.fact.text:
            said = self.fact.said if len(self.fact.said) <= 90 else self.fact.said[:89] + "…"
            return f"El {day} dijiste: «{said}»"
        return f"Anotado el {day}" if day else ""

    @property
    def editing(self) -> bool:
        return not self.edit.isHidden()

    def start(self) -> None:
        self._turn(True)
        self.edit.setFocus()
        self.edit.selectAll()

    def stop(self) -> None:
        self.edit.setText(self.fact.text)
        self._turn(False)

    def _turn(self, editing: bool) -> None:
        self.label.setVisible(not editing)
        self.edit.setVisible(editing)
        self.pencil.setText(_DONE if editing else _PENCIL)
        self.pencil.setToolTip("Guardar (Enter)" if editing else "Corregir")

    def _save(self) -> None:
        text = self.edit.text().strip()
        if not text or text == self.fact.text:
            self.stop()
        else:
            self._window.change(self.fact, text)


class MemoriesWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ERIS — Lo que sé de vos")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.rows: list[_Row] = []
        self.groups: list[str] = []
        self._drag, self._seen = None, None
        self._build()
        self.setStyleSheet(_sheet())
        self._place()
        self.reload()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.look_again)
        self._timer.start(3000)

    # ── how it looks ──

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("memories")
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(root)
        box = QVBoxLayout(root)
        box.setContentsMargins(20, 14, 12, 14)
        box.setSpacing(10)

        self.subtitle = _label("small")
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(_label("title", "Lo que sé de vos"))
        titles.addWidget(self.subtitle)
        self.search = _Edit()
        self.search.setPlaceholderText("Buscar…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(190)
        self.search.textChanged.connect(self._fill)
        self.search.left.connect(self.close)
        close = _button(_CLOSE, "close", "Cerrar (Esc)")
        close.clicked.connect(self.close)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addLayout(titles, 1)
        head.addWidget(self.search)
        head.addWidget(close)
        box.addLayout(head)

        self.new = _Edit()
        self.new.setPlaceholderText("Contame algo tuyo y me lo acuerdo (Enter)")
        self.new.setMaxLength(owner_facts.MAX_TEXT)
        self.new.returnPressed.connect(self._add)
        self.new.left.connect(self.close)
        self.kind = QComboBox()
        for kind in _BY_HAND:
            self.kind.addItem(owner_facts.KINDS[kind], kind)
        self.kind.setCurrentIndex(self.kind.findData("cosa"))
        add = QHBoxLayout()
        add.setContentsMargins(0, 0, 8, 0)
        add.setSpacing(8)
        add.addWidget(self.new, 1)
        add.addWidget(self.kind)
        box.addLayout(add)

        self.empty = _label("empty")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.empty, 1)
        box.addWidget(self._scroll, 1)

        self.status = _label("status")
        self.status.setWordWrap(True)
        self.undo = _button("Deshacer")
        self.undo.clicked.connect(self._undo)
        self.sure = _button("Sí, olvidar todo", "danger")
        self.sure.clicked.connect(self._forget_all)
        self.no = _button("No")
        self.no.clicked.connect(lambda: self._say(""))
        told = QHBoxLayout()
        told.setContentsMargins(0, 0, 8, 0)
        told.addWidget(self.status, 1)
        for button in (self.undo, self.sure, self.no):
            button.hide()
            told.addWidget(button)
        box.addLayout(told)

        self.alone, words = Switch(owner_notes.enabled()), "Anotar sola lo importante después de cada charla"
        self.alone.setAccessibleName(words)
        self.alone.clicked.connect(lambda on: owner_notes.turn(on))
        self.all = _button("Olvidar todo…")
        self.all.clicked.connect(lambda: self._say("¿Olvido todo lo que sé de vos, menos tu nombre? No se puede deshacer.", sure=True))
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 8, 0)
        foot.setSpacing(10)
        foot.addWidget(self.alone)
        foot.addWidget(_label("small", words), 1)
        foot.addWidget(self.all)
        box.addLayout(foot)

    def _place(self) -> None:
        """In the middle of its screen, never larger than it."""
        screen = (self.parentWidget().screen() if self.parentWidget() else None) or QApplication.primaryScreen()
        room = screen.availableGeometry()
        self.resize(min(680, room.width() - 24), min(700, room.height() - 24))
        self.move(room.center() - self.rect().center())

    # ── what it shows ──

    @staticmethod
    def _stamp():
        try:
            return owner_facts.PATH.stat().st_mtime_ns
        except OSError:
            return None

    def reload(self) -> None:
        self._seen = self._stamp()
        self._facts = owner_facts.everything()
        many = len(self._facts)
        self.subtitle.setText(f"{many} cosa{'' if many == 1 else 's'} · todo queda guardado solo en esta PC")
        self._fill()

    def look_again(self) -> None:
        """What she notes meanwhile appears here, but never under a text that is being corrected."""
        if self._stamp() != self._seen and not any(row.editing for row in self.rows):
            self.reload()

    def _fill(self) -> None:
        at = self._scroll.verticalScrollBar().value()
        words = fold(self.search.text()).split()
        self.rows, self.groups = [], []
        inside = QWidget()
        box = QVBoxLayout(inside)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(6)
        for kind, title in owner_facts.KINDS.items():
            facts = [f for f in reversed(self._facts) if f.kind == kind and all(w in fold(f.text) for w in words)]
            if not facts:
                continue
            box.addWidget(_label("group", title))
            self.groups.append(title)
            for fact in facts:
                self.rows.append(_Row(fact, self))
                box.addWidget(self.rows[-1])
        box.addStretch()
        before = self._scroll.takeWidget()
        if before is not None:      # a row may still be answering the key or click that brought us here
            before.setParent(self)
            before.hide()
            before.deleteLater()
        self._scroll.setWidget(inside)
        self._scroll.setVisible(bool(self.rows))
        self.empty.setText("Nada con esas palabras." if words else "Todavía no sé nada de vos. Cuando charlemos voy anotando acá lo importante; también lo podés escribir vos arriba.")
        self.empty.setVisible(not self.rows)
        QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(at))

    def _say(self, text: str, wrong: bool = False, undo: bool = False, sure: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {P.ERROR if wrong or sure else P.TEXT_DIM}; font-size: 12px;")
        self.undo.setVisible(undo)
        self.sure.setVisible(sure)
        self.no.setVisible(sure)

    # ── what it does ──

    def _add(self) -> None:
        text = self.new.text().strip()
        if not text:
            return
        kept = owner_facts.add(text, self.kind.currentData())
        if kept is None:
            self._say(owner_facts.refusal(text), wrong=True)
            return
        self.new.clear()
        self._say("Me lo guardé.")
        self.reload()

    def change(self, fact: owner_facts.Fact, text: str) -> None:
        if owner_facts.change(fact.id, text) is None:
            self._say(owner_facts.refusal(text) or "Eso ya no estaba anotado.", wrong=True)
            return
        self._say("Corregido.")
        self.reload()

    def forget(self, fact: owner_facts.Fact) -> None:
        gone = owner_facts.forget(fact.id)
        self._say(f"Olvidé: «{fact.text}»" if gone else "Eso ya no estaba anotado.", undo=bool(gone))
        self.reload()

    def _undo(self) -> None:
        back = owner_facts.undo()
        self._say(f"Lo recuperé: «{back.text}»" if back else "No hay nada para deshacer.")
        self.reload()

    def _forget_all(self) -> None:
        owner_facts.forget_all()
        self._say("Listo, olvidé todo.")
        self.reload()

    # ── moving it by its top ──

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 60:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _event):
        self._drag = None


class _Bridge(QObject):
    open = pyqtSignal()


_window: MemoriesWindow | None = None
_bridge: _Bridge | None = None


def install() -> None:
    """Let `show` open it from any thread; call it on the GUI thread (main window)."""
    global _bridge
    if not _alive(_bridge):
        _bridge = _Bridge()
        _bridge.open.connect(_open)


def _alive(thing) -> bool:
    from PyQt6 import sip
    return thing is not None and not sip.isdeleted(thing)


def _open() -> None:
    global _window
    if not _alive(_window) or not _window.isVisible():
        if _alive(_window):
            _window.deleteLater()
        _window = MemoriesWindow()       # a new one: the theme may have changed
        _window.show()
    _window.raise_()
    _window.activateWindow()


def show() -> bool:
    """Open the window; False when ERIS's own window is not there."""
    if not _alive(_bridge):
        return False
    _bridge.open.emit()
    return True
