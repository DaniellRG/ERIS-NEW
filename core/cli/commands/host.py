"""
core/cli/commands/host.py — Comando de host.

Gestiona configuración de host y red de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class HostCommand(Command):
    name = "host"
    description = "Gestionar configuración de host"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--info", action="store_true", help="Mostrar información de host")
        return parser

    def run(self, args: Any) -> int:
        if args.info:
            print("=== Información de Host ===")
            print("  Sistema: Windows 11")
            print("  Python: 3.14")
            print("  IP local: 127.0.0.1")
            return 0
        print("Use --info para ver información de host.")
        return 1


__all__ = ["HostCommand"]
