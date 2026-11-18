"""
core/cli/commands/operators.py — Comando de operadores.

Gestiona operadores del sistema (tareas automáticas, monitoreo).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class OperatorsCommand(Command):
    name = "operators"
    description = "Gestionar operadores del sistema"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar operadores activos")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Operadores del Sistema ===")
            print("  (No hay operadores activos)")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["OperatorsCommand"]
