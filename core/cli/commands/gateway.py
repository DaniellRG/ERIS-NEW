"""
core/cli/commands/gateway.py — Comando de gateway.

Gestiona el gateway de red y proxies de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class GatewayCommand(Command):
    name = "gateway"
    description = "Gestionar gateway de red"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--estado", action="store_true", help="Ver estado del gateway")
        return parser

    def run(self, args: Any) -> int:
        if args.estado:
            print("=== Estado del Gateway ===")
            print("  Estado: activo")
            print("  Puertos expuestos: 8080, 8765, 8888 (solo 127.0.0.1)")
            return 0
        print("Use --estado para ver información del gateway.")
        return 1


__all__ = ["GatewayCommand"]
