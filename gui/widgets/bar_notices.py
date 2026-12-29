"""Opt-in Windows notices. No chat, desk snapshot, notification history or replay."""
import json
import os
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from core import focus_mode
from gui.widgets.form_parts import Group, P, Switch, button, label

WINDOWS = os.name == "nt"
AGAIN_S = 60  # the reader broke or hung: a new one after this long


def selected(cfg):
    apps = cfg.get("bar_notice_apps")
    if not isinstance(apps, dict):
        return {}
    return {key: name for key, name in apps.items()
            if isinstance(key, str) and key.strip() and isinstance(name, str) and name.strip()}


class NoticeSettings(Group):
    loaded = pyqtSignal(list)

    def __init__(self, cfg):
        super().__init__("Avisos de programas")
        self.enabled = Switch(cfg.get("bar_notices") is True)
        self.names = Switch(cfg.get("bar_notice_names_only") is not False)
        self.enabled.setAccessibleName("Mostrar avisos en la barra")
        self.names.setAccessibleName("Mostrar solo el nombre del programa")
        self.row("Mostrar en la barra", "Solo los avisos nuevos. Se pausan mientras te concentrás o si pediste silencio.", self.enabled)
        self.row("Solo el nombre", "Si lo apagás, también se ve parte del mensaje.", self.names)
        self.pick = button("Elegir")
        self.row("Programas", "Elegí al menos uno y guardá los cambios.", self.pick)
        self.summary = label("", "hint", True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.put(self.summary, (18, 10, 18, 10))
        self.choose(selected(cfg))
        self.pick.clicked.connect(self._open)
        self.loaded.connect(self._fill)
        self.listing = None

    def values(self):
        return dict(bar_notices=self.enabled.isChecked() and bool(self.apps),
                    bar_notice_names_only=self.names.isChecked(), bar_notice_apps=self.apps.copy())

    def choose(self, apps):
        self.apps = apps
        self.summary.setText(", ".join(sorted(apps.values())) or "Ningún programa elegido.")

    def _open(self):
        if self.listing is not None:
            self.listing.setVisible(self.listing.isHidden())
            self.pick.setText("Elegir" if self.listing.isHidden() else "Cerrar")
            return
        self.pick.setEnabled(False)
        self.pick.setText("Buscando…")

        def load():
            try:
                from actions.open_app import _start_apps
                apps = _start_apps()
            except Exception:
                apps = []
            try:
                self.loaded.emit(apps)
            except RuntimeError:
                pass  # Settings closed meanwhile

        threading.Thread(target=load, daemon=True, name="notice-apps").start()

    def _fill(self, apps):
        self.pick.setEnabled(True)
        if not apps and not self.apps:
            self.pick.setText("Reintentar")
            self.summary.setText("No se pudo leer la lista de programas de Windows.")
            return
        self.pick.setText("Cerrar")
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        search = QLineEdit()
        search.setPlaceholderText("Buscar un programa")
        search.setAccessibleName("Buscar un programa")
        items = QListWidget()
        items.setAccessibleName("Programas que pueden mostrar avisos")
        items.setFixedHeight(180)
        items.setStyleSheet(f"QListWidget {{color:{P.TEXT}; background:{P.SURFACE}; border:0;}}"
                            "QListWidget::item {padding:5px;}"
                            "QListWidget::indicator {width:12px; height:12px; border-radius:4px;"
                            f"border:2px solid {P.FAINT};}}"
                            f"QListWidget::indicator:checked {{background:{P.PRI}; border-color:{P.PRI};}}")
        options = {**self.apps, **{key: name for name, key in apps if name and key}}
        for key, name in sorted(options.items(), key=lambda pair: (pair[0] not in self.apps, pair[1].casefold())):
            item = QListWidgetItem(name, items)
            item.setToolTip(key)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setCheckState(Qt.CheckState.Checked if key in self.apps else Qt.CheckState.Unchecked)

        def check(item):
            key = item.data(Qt.ItemDataRole.UserRole)
            if item.checkState() == Qt.CheckState.Checked:
                self.apps[key] = item.text()
            else:
                self.apps.pop(key, None)
            self.choose(self.apps)

        def narrow(words):
            for row in range(items.count()):
                item = items.item(row)
                item.setHidden(words.casefold() not in item.text().casefold())

        items.itemChanged.connect(check)
        search.textChanged.connect(narrow)
        layout.addWidget(search)
        layout.addWidget(items)
        self.listing = self.put(panel, (18, 0, 18, 12))
        search.setFocus()


class AppNotice(tuple):
    """Identifies the temporary painted line so it can be cleared without losing other notices."""


class NoticeFeed(QObject):
    _line = pyqtSignal(object, bytes)  # the reader it comes from, and b"" when that one ended

    def __init__(self, bar):
        super().__init__(bar)
        self._line.connect(self._hear)
        self.bar = bar
        self.process = None
        self.apps = {}
        self.protected = False
        self.failed, self.again = 0, 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        QApplication.instance().aboutToQuit.connect(self.stop)

    def _protect(self, on):
        """WDA_EXCLUDEFROMCAPTURE for this top-level window while a preview is visible."""
        import ctypes
        try:
            hwnd = ctypes.c_void_p(int(self.bar.winId()))
            return bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11 if on else 0))
        except (OSError, AttributeError):
            return False

    def refresh(self):
        if isinstance(self.bar._notice, AppNotice) and self.suppressed():
            self.clear()
        elif self.protected and not isinstance(self.bar._notice, AppNotice):
            self._restore()

    def _restore(self):
        if self.protected:
            self.bar.repaint()  # remove the last private frame before allowing captures again
            self._protect(False)
            self.protected = False

    def clear(self):
        if isinstance(self.bar._notice, AppNotice):
            self.bar._notice = None
            self.bar._told_for.stop()
            self.bar._next_notice()
        self._restore()

    def stop(self):
        self.timer.stop()
        self.apps = {}
        self.clear()
        self._drop()

    def _drop(self):
        proc, self.process = self.process, None
        if proc is not None:
            proc.kill()
            try:
                proc.stdin.close()
            except OSError:
                pass

    def apply(self, cfg):
        self.stop()
        if not WINDOWS or not self.bar._wanted or cfg.get("bar_notices") is not True:
            return
        self.apps = selected(cfg)
        if self.apps:
            self.preview = cfg.get("bar_notice_names_only") is False
            self.after = time.time_ns() // 1_000_000
            self.paused = self.suppressed()
            self.pending = None
            self.failed, self.again = 0, 0.0
            self._start()
            self.timer.start(1500)

    def _start(self):
        from core.bar_notices import FILTER, POWERSHELL, READER
        # Not QProcess: a PowerShell already waiting on its pipe never sees what is written later.
        try:
            proc = self.process = subprocess.Popen(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", READER + FILTER],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self._unavailable()
            return
        threading.Thread(target=self._listen, args=(proc,), name="eris-app-notices", daemon=True).start()

    def _listen(self, proc):
        try:
            with proc.stdout as out:
                while line := out.readline():
                    self._line.emit(proc, line)
            proc.wait()
            self._line.emit(proc, b"")
        except (OSError, RuntimeError):  # RuntimeError: the bar is gone
            pass

    def _unavailable(self, refused=False):
        """Refused by Windows, it stops; anything else is tried again, and he is told once when that fails too."""
        self.failed += 1
        if refused:
            self.stop()
            words = "Windows no deja leer los avisos: Configuración, Privacidad, Notificaciones"
        else:
            self.clear()
            self._drop()
            self.pending, self.again = None, time.monotonic() + AGAIN_S
            words = "No puedo leer los avisos de los programas: pruebo cada un minuto"
        if (refused or self.failed == 2) and not self.suppressed():
            self.bar.tell_now("bell", words, 5)

    def suppressed(self):
        return not self.bar.isVisible() or focus_mode.quiet()

    def poll(self):
        now = time.time_ns() // 1_000_000
        quiet = self.suppressed()
        if quiet or self.paused:
            self.after = now  # discard everything that arrived during focus or a full-screen game
            self.paused = quiet
            self.clear()
        if self.pending is not None:
            if time.monotonic() - self.pending > 12:
                self._unavailable()
            return
        if self.again and time.monotonic() >= self.again:
            self.again = 0.0
            self._start()
        if quiet or self.process is None:
            return
        request = dict(apps=list(self.apps), preview=self.preview, after=max(self.after, now - 6000), until=now)
        self.pending, self.until = time.monotonic(), now
        try:
            self.process.stdin.write((json.dumps(request) + "\n").encode("ascii"))
        except OSError:
            self._unavailable()

    def _hear(self, proc, line):
        if self.process is None or proc is not self.process:
            return
        try:
            result = json.loads(line)
        except ValueError:
            result = None
        if not isinstance(result, dict) or "error" in result:
            self._unavailable(refused=isinstance(result, dict) and result["error"] == "access")
            return
        self.pending, self.failed = None, 0
        if self.until > self.after:
            self.after = self.until
            self.receive(result)

    def receive(self, event):
        key = event.get("id")
        if not isinstance(key, str) or key not in self.apps or self.paused or self.suppressed():
            return
        text = event.get("text") if self.preview else None
        words = " ".join(text.split())[:160] if isinstance(text, str) else ""
        if words and not self.protected:
            self.protected = self._protect(True)
            if not self.protected:
                words = ""
        title = self.apps[key]
        self.bar._notice = AppNotice(("bell", f"{title} · {words}" if words else title))
        self.bar._told_for.start(4500)
        self.bar._let_fall()
