"""
core/cli/commands/scheduler.py — Comando de scheduler.

Gestiona tareas programadas y flujos automatizados.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class SchedulerCommand(Command):
    name = "scheduler"
    description = "Gestionar tareas programadas"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar tareas programadas")
        sub.add_parser("status", help="Ver estado del scheduler")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Tareas Programadas ===")
            print("  (No hay tareas programadas)")
            return 0
        if args.action == "status":
            print("=== Estado del Scheduler ===")
            print("  Estado: activo")
            print("  Tareas activas: 0")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["SchedulerCommand"]
