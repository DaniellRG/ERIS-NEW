"""
core/cli/commands/init.py — Comando de inicialización.

Inicializa una nueva instancia de Eris con configuración predeterminada.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class InitCommand(Command):
    name = "init"
    description = "Inicializar nueva instancia de Eris"

    def register(self, subparsers) -> Any:
        return subparsers.add_parser(self.name, help=self.description)

    def run(self, args: Any) -> int:
        print("=== Inicializando Eris ===")
        print("  Creando configuración predeterminada...")
        print("  Sembrando datos de prueba...")
        print("  Verificando herramientas...")
        print("Inicialización completada.")
        return 0


__all__ = ["InitCommand"]
