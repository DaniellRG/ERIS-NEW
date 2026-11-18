"""
core/cli/commands/quickstart.py — Comando de inicio rápido.

Guía al usuario por la configuración inicial de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class QuickstartCommand(Command):
    name = "quickstart"
    description = "Guía de inicio rápido de Eris"

    def register(self, subparsers) -> Any:
        return subparsers.add_parser(self.name, help=self.description)

    def run(self, args: Any) -> int:
        print("=== ERIS Quickstart ===\n")
        print("1. Configurar API keys:")
        print("   eris config --set tts_backend voicebox")
        print("   eris config --set tts_voice <profile_id>")
        print("\n2. Probar el chat:")
        print("   eris chat \"Hola Eris\"")
        print("\n3. Ejecutar diagnóstico:")
        print("   eris doctor")
        print("\n4. Iniciar la GUI:")
        print("   python main.py")
        print("\n¡Eris está listo para usar!")
        return 0


__all__ = ["QuickstartCommand"]
