"""First-start dialog: who ERIS will live with (odd/tasks/eris-new-owner.md, T4, S2).

Shown on Windows and Linux while no owner name is stored on this PC. Asks the
person's name and what they do or need, and, when asked to, the Gemini key
(required) and the OpenRouter key (optional). Everything stays on this PC.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                             QPushButton, QVBoxLayout)

from core import first_day


class FirstDayDialog(QDialog):
    def __init__(self, ask_keys: bool = False, keys: dict | None = None, parent=None):
        super().__init__(parent)
        self._keys = dict(keys or {})
        self.setWindowTitle("Hola, soy Eris")
        self.resize(460, 420 if ask_keys else 330)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        layout = QVBoxLayout(self)

        intro = QLabel("¡Hola! Soy Eris y es mi primer día en esta PC.\n"
                       "Contame un poco de vos para empezar a conocerte.\n"
                       "Todo queda guardado solo en esta computadora.")
        intro.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 8px;")
        layout.addWidget(intro)

        layout.addWidget(QLabel("¿Cómo te llamás? (así te voy a llamar)"))
        self.name_input = QLineEdit()
        layout.addWidget(self.name_input)

        layout.addWidget(QLabel("¿A qué te dedicás y en qué te gustaría que te ayude? (opcional)"))
        self.about_input = QPlainTextEdit()
        self.about_input.setPlaceholderText("Ej: estudio enfermería, quiero que me recuerdes "
                                            "los turnos y me ayudes con inglés.")
        self.about_input.setFixedHeight(90)
        layout.addWidget(self.about_input)

        self.gemini_input = self.openrouter_input = None
        if ask_keys:
            layout.addWidget(QLabel("Gemini API Key (obligatoria):"))
            self.gemini_input = QLineEdit(self._keys.get("gemini_api_key", ""))
            self.gemini_input.setEchoMode(QLineEdit.EchoMode.Password)
            layout.addWidget(self.gemini_input)
            layout.addWidget(QLabel("OpenRouter API Key (opcional):"))
            self.openrouter_input = QLineEdit(self._keys.get("openrouter_api_key", ""))
            self.openrouter_input.setEchoMode(QLineEdit.EchoMode.Password)
            layout.addWidget(self.openrouter_input)

        self.save_button = QPushButton("Empezar")
        self.save_button.setStyleSheet("background-color: #0078D7; color: white; "
                                       "font-weight: bold; padding: 8px; border-radius: 4px;")
        self.save_button.clicked.connect(self.save)
        layout.addWidget(self.save_button)

    def save(self) -> bool:
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Falta tu nombre", "Decime cómo te llamás para empezar.")
            return False
        if self.gemini_input is not None:
            gemini = self.gemini_input.text().strip()
            if not gemini:
                QMessageBox.warning(self, "Falta la clave", "La clave de Gemini es obligatoria.")
                return False
            from memory.config_manager import load_api_keys, save_api_keys
            cfg = load_api_keys()
            cfg["gemini_api_key"] = gemini
            openrouter = self.openrouter_input.text().strip()
            if openrouter:
                cfg["openrouter_api_key"] = openrouter
            save_api_keys(cfg)
        first_day.welcome(name, self.about_input.toPlainText())
        self.accept()
        return True


def ask(ask_keys: bool = False, keys: dict | None = None) -> bool:
    """Show the dialog; False when the person closed it without answering."""
    dialog = FirstDayDialog(ask_keys=ask_keys, keys=keys)
    return dialog.exec() == QDialog.DialogCode.Accepted
