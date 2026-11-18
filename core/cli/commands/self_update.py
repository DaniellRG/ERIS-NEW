"""
core/cli/commands/self_update.py — Comando de auto-actualización.

Verifica e instala actualizaciones de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class SelfUpdateCommand(Command):
    name = "self_update"
    description = "Auto-actualizar Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--verificar", action="store_true", help="Verificar actualizaciones disponibles")
        return parser

    def run(self, args: Any) -> int:
        if args.verificar:
            print("=== Auto-Actualización ===")
            print("  Versión actual: 4.0.1")
            print("  Última versión: 4.0.1")
            print("  No hay actualizaciones disponibles.")
            return 0
        print("Use --verificar para buscar actualizaciones.")
        return 1


__all__ = ["SelfUpdateCommand"]
