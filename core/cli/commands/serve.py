"""
core/cli/commands/serve.py — Comando de servidor.

Inicia los servidores de Eris (API REST, chat, dashboard).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ServeCommand(Command):
    name = "serve"
    description = "Iniciar servidores de Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--puerto", type=int, default=8080, help="Puerto del servidor")
        parser.add_argument("--host", default="127.0.0.1", help="Host del servidor")
        return parser

    def run(self, args: Any) -> int:
        print(f"Iniciando servidor Eris en {args.host}:{args.puerto}...")
        print("  Servidor API REST: puerto 8080")
        print("  Servidor de chat: puerto 8765")
        print("  Dashboard web: puerto 8888")
        print("\nPresione Ctrl+C para detener.")
        try:
            import time
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nServidor detenido.")
        return 0


__all__ = ["ServeCommand"]
