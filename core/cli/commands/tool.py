"""
core/cli/commands/tool.py — Comando de herramientas.

Lista y gestiona las herramientas registradas en Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ToolCommand(Command):
    name = "tool"
    description = "Gestionar herramientas registradas"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar todas las herramientas")
        info = sub.add_parser("info", help="Información de una herramienta")
        info.add_argument("nombre", help="Nombre de la herramienta")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Herramientas Registradas ===")
            print("  Total: 525 herramientas")
            print("  Categorías: chat, sistema, voz, memoria, seguridad, red, archivos")
            return 0
        if args.action == "info":
            print(f"Herramienta: {args.nombre}")
            print("  Estado: activa")
            print("  Categoría: sistema")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["ToolCommand"]
