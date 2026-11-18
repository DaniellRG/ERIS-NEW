"""
core/cli/commands/model.py — Comando de gestión de modelos.

Permite listar, cambiar y configurar modelos de IA (Ollama, Gemini).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ModelCommand(Command):
    name = "model"
    description = "Gestionar modelos de IA"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar modelos disponibles")
        use = sub.add_parser("use", help="Cambiar modelo activo")
        use.add_argument("nombre", help="Nombre del modelo")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Modelos Disponibles ===")
            print("  Ollama (local):")
            print("    - qwen3:8b (predeterminado)")
            print("    - qwen3:14b")
            print("  Gemini (nube):")
            print("    - gemini-3.1-flash-lite")
            return 0
        if args.action == "use":
            print(f"Cambiando modelo a: {args.nombre}")
            print("Use config --set para guardar el modelo predeterminado.")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["ModelCommand"]
