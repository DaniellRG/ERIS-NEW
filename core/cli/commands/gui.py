"""
core/cli/commands/gui.py — Comando de GUI.

Inicia la interfaz gráfica de Eris.
"""

from __future__ import annotations

import sys
from typing import Any

from core.cli.main import Command


class GuiCommand(Command):
    name = "gui"
    description = "Iniciar interfaz gráfica de Eris"

    def register(self, subparsers) -> Any:
        return subparsers.add_parser(self.name, help=self.description)

    def run(self, args: Any) -> int:
        print("Iniciando interfaz gráfica de Eris...")
        try:
            import subprocess
            subprocess.run([sys.executable if "sys" in dir() else "python", "main.py"])
        except Exception as exc:
            print(f"Error iniciando GUI: {exc}")
            return 1
        return 0


__all__ = ["GuiCommand"]
