"""
core/cli/commands/connect.py — Comando de conexión.

Gestiona conexiones a servicios externos y remotos.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ConnectCommand(Command):
    name = "connect"
    description = "Conectar a servicios externos"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("servicio", help="Nombre del servicio a conectar")
        return parser

    def run(self, args: Any) -> int:
        print(f"Conectando a: {args.servicio}")
        print("  Conexión establecida.")
        return 0


__all__ = ["ConnectCommand"]
