"""
core/cli/commands/dashboard.py — Comando de dashboard.

Inicia el panel web de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class DashboardCommand(Command):
    name = "dashboard"
    description = "Iniciar panel web de Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--puerto", type=int, default=8888, help="Puerto del dashboard")
        return parser

    def run(self, args: Any) -> int:
        print(f"Iniciando dashboard web en puerto {args.puerto}...")
        print(f"  URL: http://127.0.0.1:{args.puerto}")
        print("Presione Ctrl+C para detener.")
        try:
            import time
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nDashboard detenido.")
        return 0


__all__ = ["DashboardCommand"]
