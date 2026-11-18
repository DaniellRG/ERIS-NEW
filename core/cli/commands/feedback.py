"""
core/cli/commands/feedback.py — Comando de retroalimentación.

Permite enviar retroalimentación sobre el sistema Eris.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class FeedbackCommand(Command):
    name = "feedback"
    description = "Enviar retroalimentación sobre Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("mensaje", nargs="*", help="Mensaje de retroalimentación")
        parser.add_argument("--calificacion", type=int, choices=range(1, 6), default=5, help="Calificación 1-5")
        return parser

    def run(self, args: Any) -> int:
        mensaje = " ".join(args.mensaje) if args.mensaje else ""
        print("=== Retroalimentación de Eris ===")
        print(f"Calificación: {args.calificacion}/5")
        if mensaje:
            print(f"Mensaje: {mensaje}")
        print("Gracias por su retroalimentación.")
        return 0


__all__ = ["FeedbackCommand"]
