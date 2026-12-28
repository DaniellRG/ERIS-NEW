"""«Voz de ElevenLabs» in Settings: paste the key, connect, hear the voice, keep it.

Nothing is asked to ElevenLabs until a button is pressed, and the key is never written in
a message nor in the log. «Guardar cambios» (gui/widgets/settings.py) keeps ``values()``;
a key pasted and saved without connecting is connected first, so its voice is known.
"""
from __future__ import annotations

import threading
from collections.abc import Callable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from core import eleven_voice as eleven
from gui.widgets.settings import P

HER_NAME = "Eris"
PHRASE = "Hola. Así sueno con esta voz. ¿Te gusta?"  # without her name: the microphone would take it for a call
QUALITY = (("Expresiva (recomendada)", eleven.TURBO), ("La más expresiva (gasta el doble)", eleven.BEST),
           ("Sencilla y rápida", eleven.LIGHT))
_WHERE = ("La clave se crea en elevenlabs.io, en «MCP y API» → «Claves de API», y se muestra una sola vez. "
          "Dale acceso a «Texto a voz» y permiso de lectura a «Voces» y «Usuario». Queda guardada solo en esta PC.")


def _aside(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True, name="eris-eleven-settings").start()


def _button(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setStyleSheet(f"""
        QPushButton {{ background: transparent; color: {P.TEXT}; border: 1px solid #27272a; border-radius: 8px;
                       padding: 7px 16px; font-size: 12px; font-weight: 600; }}
        QPushButton:hover, QPushButton:focus {{ background: #1d1d24; border-color: #3f3f46; }}
        QPushButton:disabled {{ color: #52525b; }}
    """)
    return button


def _label(text: str, color: str = P.TEXT_DIM) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 400; letter-spacing: 0px;")
    return label


class ElevenPanel(QGroupBox):
    connected = pyqtSignal()                # a voice of the account is chosen
    said = pyqtSignal(str)                  # the first sentence of a message, for the window's own line
    _answered = pyqtSignal(object, object)  # from the thread that asks to this one

    def __init__(self, cfg: dict, parent=None):
        super().__init__("VOZ DE ELEVENLABS", parent)
        account = eleven.account_of(cfg)
        self._looked_at = account.key       # the last key whose voices were asked and answered
        self._asked = account.key
        self._key = QLineEdit(account.key)
        self._key.setEchoMode(QLineEdit.EchoMode.Password)
        self._key.setPlaceholderText("Pegá acá la clave de tu cuenta de ElevenLabs")
        self._key.setAccessibleName("Clave de ElevenLabs")
        self._key.textEdited.connect(self._key_changed)
        self._connect_btn = _button("Conectar")
        self._connect_btn.clicked.connect(lambda: self.connect_account())
        self._voice = QComboBox()
        self._voice.setAccessibleName("Voz de ElevenLabs")
        if account.voice:
            self._voice.addItem(str(cfg.get("elevenlabs_voice_name") or "La elegida"), account.voice)
        self._voice.activated.connect(lambda _: self._voice.currentData() and self.connected.emit())
        self._quality = QComboBox()
        self._quality.setAccessibleName("Calidad de la voz")
        for name, model in QUALITY:
            self._quality.addItem(name, model)
        self._quality.setCurrentIndex(self._quality.findData(account.model))
        self._try_btn = _button("▶  Probar")
        self._try_btn.clicked.connect(lambda: self.try_voice())
        self._status = _label("")
        where = _label(_WHERE)
        for label in (self._status, where):
            label.setWordWrap(True)

        first, second = QHBoxLayout(), QHBoxLayout()
        first.addWidget(self._key, 1)
        first.addWidget(self._connect_btn)
        second.addWidget(_label("Voz"))
        second.addWidget(self._voice, 1)
        second.addSpacing(8)
        second.addWidget(_label("Calidad"))
        second.addWidget(self._quality, 1)
        second.addWidget(self._try_btn)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(first)
        layout.addLayout(second)
        layout.addWidget(self._status)
        layout.addWidget(where)
        self._answered.connect(self._finish)
        self._first_words(cfg, account)

    def _first_words(self, cfg: dict, account) -> None:
        if not (account.key and account.voice):
            self._say("Pegá la clave y tocá «Conectar»: busco tu voz «Eris» y hablo con ella.")
        elif cfg.get("tts_backend") == "elevenlabs" and (why := eleven.resting(account)):
            self._say(eleven.words(why), P.WARNING)
        else:
            self._say(f"Conectada con la voz «{self._voice.currentText()}».")

    # ── what Settings asks ──

    def account(self) -> eleven.Account:
        return eleven.Account(self._key.text().strip(), self._voice.currentData() or "", self._quality.currentData())

    def values(self) -> dict:
        """What «Guardar cambios» keeps."""
        account = self.account()
        return {"elevenlabs_api_key": account.key, "elevenlabs_voice_id": account.voice,
                "elevenlabs_voice_name": self._name() if account.voice else "", "elevenlabs_model": account.model}

    def unseen(self) -> bool:
        """A key was pasted and its voices are not known yet."""
        key = self._key.text().strip()
        return bool(key) and key != self._looked_at

    # ── the buttons ──

    def connect_account(self, then: Callable[[], None] | None = None) -> None:
        """Bring the voices of the account and choose hers; ``then`` runs when there is one."""
        key = self._key.text().strip()
        if not key:
            return self._say("Primero pegá la clave de tu cuenta.", P.WARNING)
        self._asked = key

        def look():
            found = eleven.voices(key)
            try:
                return found, eleven.credits_words(eleven.credits(key))
            except eleven.Unavailable as e:
                return found, eleven.words(e.why)

        self._say("Conectando con ElevenLabs…")
        self._work(look, lambda answer: self._show(*answer, then))

    def try_voice(self) -> None:
        account = self.account()
        if not account.key or not account.voice:
            return self._say("Primero conectá tu cuenta y elegí la voz.", P.WARNING)

        def speak():
            from core import voice_clone_client
            voice_clone_client.play_sample(eleven.sample(PHRASE, account))

        self._say("Preparando la voz…")
        self._work(speak, lambda _: self._say("Así suena. Si te gusta, tocá «Guardar cambios».", P.SUCCESS))

    # ── inside ──

    def _key_changed(self) -> None:
        if self.unseen():  # the voice of another account would not work with this key
            self._voice.clear()

    def _name(self) -> str:
        return self._voice.itemData(self._voice.currentIndex(), Qt.ItemDataRole.UserRole + 1) \
            or self._voice.currentText()

    def _show(self, found: list, credits: str, then: Callable[[], None] | None) -> None:
        if not found:
            return self._say("La clave anda, pero esa cuenta todavía no tiene voces.", P.WARNING)
        own = [v for v in found if v.own]
        hers = (next((v for v in found if v.id == self._voice.currentData()), None)
                or eleven.named(found, HER_NAME) or (own[0] if len(own) == 1 else None))
        self._voice.clear()
        if hers is None:
            self._voice.addItem("Elegí una…", "")
        for v in found:
            self._voice.addItem(v.name if v.own else f"{v.name} (de ElevenLabs)", v.id)
            self._voice.setItemData(self._voice.count() - 1, v.name, Qt.ItemDataRole.UserRole + 1)
        if hers is None:
            return self._say(f"Conectada, pero ninguna de tus voces se llama «{HER_NAME}»: elegí en la lista "
                             f"cuál es la suya. {credits}", P.WARNING)
        self._voice.setCurrentIndex(self._voice.findData(hers.id))
        self._say(f"Conectada: encontré la voz «{hers.name}». {credits} Tocá «Probar» para escucharla y "
                  "«Guardar cambios» para que hable con ella.", P.SUCCESS)
        self.connected.emit()
        if then:
            then()

    def _say(self, text: str, color: str = P.TEXT_DIM) -> None:
        self._status.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 400; letter-spacing: 0px;")
        self._status.setText(text)
        self.said.emit(text.split(". ")[0].rstrip(".") + ("" if text.endswith("…") else "."))

    def _work(self, job: Callable[[], object], then: Callable[[object], None]) -> None:
        """Do the job in a thread, and ``then`` with its answer back in this one."""
        self._connect_btn.setEnabled(False)
        self._try_btn.setEnabled(False)

        def run() -> None:
            try:
                answer = job()
            except eleven.Unavailable as e:
                answer = e
            except Exception as e:
                print(f"[Settings] ElevenLabs voice test: {type(e).__name__}: {e}")
                answer = e
            try:
                self._answered.emit(then, answer)
            except RuntimeError:  # Settings was closed meanwhile
                pass
        _aside(run)

    def _finish(self, then: Callable[[object], None], answer: object) -> None:
        self._connect_btn.setEnabled(True)
        self._try_btn.setEnabled(True)
        self._looked_at = self._asked
        if isinstance(answer, eleven.Unavailable):
            self._say(eleven.words(answer.why), P.ERROR)
        elif isinstance(answer, Exception):
            self._say("La voz llegó bien, pero no pude hacerla sonar por el parlante. Mirá la salida elegida "
                      "más abajo.", P.ERROR)
        else:
            then(answer)
