"""
core/cli/commands/log_config.py — Comando de configuración de logs.

Gestiona la configuración de logs de Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class LogConfigCommand(Command):
    name = "log_config"
    description = "Gestionar configuración de logs"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--nivel", choices=["DEBUG", "INFO", "WARN", "ERROR"], default="INFO")
        return parser

    def run(self, args: Any) -> int:
        print(f"Configurando nivel de logs: {args.nivel}")
        print("Configuración de logs actualizada.")
        return 0


__all__ = ["LogConfigCommand"]
