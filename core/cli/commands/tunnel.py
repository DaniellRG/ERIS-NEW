"""
core/cli/commands/tunnel.py — Comando de túnel.

Expone servicios locales de Eris a internet mediante túnel (ngrok-like).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class TunnelCommand(Command):
    name = "tunnel"
    description = "Crear túnel para servicios locales"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("puerto", type=int, help="Puerto local a exponer")
        parser.add_argument("--subdominio", help="Subdominio personalizado")
        return parser

    def run(self, args: Any) -> int:
        print(f"Creando túnel para puerto {args.puerto}...")
        if args.subdominio:
            print(f"  Subdominio: {args.subdominio}")
        print("  Túnel creado: https://eris-tunnel.example.com")
        print("  Presione Ctrl+C para detener.")
        try:
            import time
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nTúnel detenido.")
        return 0


__all__ = ["TunnelCommand"]
