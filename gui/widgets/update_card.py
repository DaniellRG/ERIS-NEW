"""Floating card that offers the new code from GitHub (core/code_sync.py).

"Actualizar" runs the update on a worker thread, says what happened and, when
it worked, restarts ERIS. When the update cannot run (changes on both PCs,
unsaved edits) it only explains why.
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton

from core import code_sync, change_guard
from gui.styles import C
from gui.widgets.glass import GlassWidget

_BUTTON = f"""
    QPushButton {{ color: {C.TEXT}; background: rgba(255,255,255,18); border: 1px solid {C.BORDER};
                   border-radius: 6px; padding: 5px 12px; font-size: 11px; }}
    QPushButton:hover {{ border-color: {C.PRI}; color: {C.PRI}; }}
    QPushButton:disabled {{ color: {C.TEXT_DIM}; }}
"""


def _by_button(do):
    """He pressed the button: that is his yes to change the code and install what it needs."""
    def run():
        with change_guard.approved("update button"):
            return do()
    return run


class UpdateCard(GlassWidget):
    _done = pyqtSignal(dict)

    def __init__(self, info: dict, update=None, restart=None, quit_app=None, restart_delay_ms: int = 1500):
        d = code_sync.describe(info)
        super().__init__(d["title"].upper(), floating=True)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setFixedSize(360, 250)
        self._update = _by_button(update or code_sync.update)
        self._restart = restart or code_sync.restart
        self._quit_app = quit_app or QApplication.quit
        self._delay = restart_delay_ms
        self.closed.connect(lambda _t: self.close())
        self._done.connect(self._finished)

        self._text = QLabel(d["text"])
        self._text.setWordWrap(True)
        self._text.setStyleSheet(f"color: {C.TEXT}; font-size: 11px;")
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"color: {C.PRI_LIGHT}; font-size: 11px;")
        body = self.content()
        body.addWidget(self._text, 1)
        body.addWidget(self._status)

        row = QHBoxLayout()
        row.addStretch()
        self._buttons = {}
        for label, action in (("Actualizar", self._start), ("Reiniciar igual", self._restart_now),
                              ("Más tarde", self.close), ("Entendido", self.close), ("Cerrar", self.close)):
            btn = QPushButton(label)
            btn.setStyleSheet(_BUTTON)
            btn.clicked.connect(action)
            row.addWidget(btn)
            self._buttons[label] = btn
        body.addLayout(row)
        self._show_buttons(("Actualizar", "Más tarde") if d["can_update"] else ("Entendido",))

    def _show_buttons(self, labels):
        for label, btn in self._buttons.items():
            btn.setVisible(label in labels)

    def place(self):
        """Bottom-right corner of the primary screen."""
        screen = QApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 24)

    def _start(self):
        self._show_buttons(())
        self._status.setText("Actualizando… no cierres ERIS.")

        def work():
            try:
                result = self._update()
            except Exception as e:  # shown on the card, never a crash
                result = {"ok": False, "message": f"No pude actualizar: {type(e).__name__}: {e}",
                          "deps": "sin cambios", "restored": []}
            self._done.emit(result)

        threading.Thread(target=work, name="eris-code-update", daemon=True).start()

    def _finished(self, result: dict):
        if not result.get("ok"):
            self._status.setText(result.get("message", "No pude actualizar."))
            self._show_buttons(("Cerrar",))
            return
        deps = result.get("deps", "sin cambios")
        if deps.startswith("falló"):
            self._status.setText(f"{result['message']} Pero {deps}. ERIS puede fallar al arrancar hasta "
                                 "que se instalen.")
            self._show_buttons(("Reiniciar igual", "Cerrar"))
            return
        self._status.setText(f"{result['message']} Reiniciando ERIS…")
        QTimer.singleShot(self._delay, self._restart_now)

    def _restart_now(self):
        self._show_buttons(())
        if self._restart():
            self._quit_app()
        else:
            self._status.setText("Los cambios ya están, pero no pude reiniciar: cerrá y abrí ERIS.")
            self._show_buttons(("Cerrar",))


class UploadCard(GlassWidget):
    """"Subir mis cambios": shows what goes to GitHub and what stays, then uploads."""
    _done = pyqtSignal(dict)

    def __init__(self, preview: dict, upload=None):
        super().__init__("SUBIR MIS CAMBIOS", floating=True)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setFixedSize(380, 280)
        self._upload = _by_button(upload or code_sync.upload)
        self.closed.connect(lambda _t: self.close())
        self._done.connect(self._finished)

        if preview.get("blocker"):
            text = preview["blocker"]
        else:
            files = preview.get("files", [])
            lines = [f"Van a GitHub (rama {preview.get('branch', '')}):" if files
                     else f"Hay cambios guardados que todavía no subí (rama {preview.get('branch', '')})."]
            lines += [f"• {f}" for f in files[:8]]
            if len(files) > 8:
                lines.append(f"… y {len(files) - 8} más")
            skipped = preview.get("skipped", [])
            if skipped:
                lines.append("No los subo (fuera de las carpetas de código): " + ", ".join(skipped[:4])
                             + (" …" if len(skipped) > 4 else ""))
            text = "\n".join(lines)
        self._text = QLabel(text)
        self._text.setWordWrap(True)
        self._text.setStyleSheet(f"color: {C.TEXT}; font-size: 11px;")
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"color: {C.PRI_LIGHT}; font-size: 11px;")
        body = self.content()
        body.addWidget(self._text, 1)
        body.addWidget(self._status)
        row = QHBoxLayout()
        row.addStretch()
        self._buttons = {}
        for label, action in (("Subir", self._start), ("Cancelar", self.close), ("Cerrar", self.close)):
            btn = QPushButton(label)
            btn.setStyleSheet(_BUTTON)
            btn.clicked.connect(action)
            row.addWidget(btn)
            self._buttons[label] = btn
        body.addLayout(row)
        self._show_buttons(("Cerrar",) if preview.get("blocker") else ("Subir", "Cancelar"))

    _show_buttons = UpdateCard._show_buttons
    place = UpdateCard.place

    def _start(self):
        self._show_buttons(())
        self._status.setText("Subiendo…")

        def work():
            try:
                result = self._upload()
            except Exception as e:
                result = {"ok": False, "message": f"No pude subir: {type(e).__name__}: {e}"}
            self._done.emit(result)

        threading.Thread(target=work, name="eris-code-upload", daemon=True).start()

    def _finished(self, result: dict):
        self._status.setText(result.get("message", ""))
        self._show_buttons(("Cerrar",))
