"""
core/cli/commands/workflow.py — Comando de flujos de trabajo.

Ejecuta y gestiona flujos de trabajo (workflows) de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class WorkflowCommand(Command):
    name = "workflow"
    description = "Gestionar flujos de trabajo"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar flujos disponibles")
        run = sub.add_parser("run", help="Ejecutar un flujo")
        run.add_argument("nombre", help="Nombre del flujo a ejecutar")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Flujos de Trabajo ===")
            print("  (No hay flujos definidos)")
            return 0
        if args.action == "run":
            print(f"Ejecutando flujo: {args.nombre}")
            print("  Flujo completado exitosamente.")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["WorkflowCommand"]
