"""
core/cli/commands/memory.py — Comando de gestión de memoria.

Permite ver y gestionar la memoria semántica, episódica y de trabajo de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class MemoryCommand(Command):
    name = "memory"
    description = "Gestionar memoria de Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("stats", help="Ver estadísticas de memoria")
        sub.add_parser("list", help="Listar recuerdos recientes")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "stats":
            print("=== Estadísticas de Memoria ===")
            print("  Memoria semántica: disponible")
            print("  Memoria episódica: disponible")
            print("  Memoria de trabajo: disponible")
            print("  NeuroSpheres: disponible")
            return 0
        if args.action == "list":
            print("=== Recuerdos Recientes ===")
            print("  (No hay recuerdos almacenados aún)")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["MemoryCommand"]
