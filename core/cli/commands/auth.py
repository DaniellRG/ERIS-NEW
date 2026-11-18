"""
core/cli/commands/auth.py — Comando de autenticación.

Gestiona la autenticación con servicios externos y proveedores de IA.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class AuthCommand(Command):
    name = "auth"
    description = "Gestionar autenticación con servicios externos"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("status", help="Ver estado de autenticación")
        login = sub.add_parser("login", help="Iniciar sesión en un servicio")
        login.add_argument("servicio", help="Nombre del servicio")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "status":
            print("=== Estado de Autenticación ===")
            print("  Ollama: local (no requiere auth)")
            print("  Gemini: requiere API key en config/api_keys.json")
            print("  Voicebox: requiere app local en puerto 17493")
            return 0
        if args.action == "login":
            print(f"Iniciando sesión en {args.servicio}...")
            print("Use config --set para guardar credenciales.")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["AuthCommand"]
