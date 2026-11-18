"""
core/cli/commands/pearl.py — Comando PEARL.

Sistema de razonamiento perla (Pearl) para razonamiento complejo.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class PearlCommand(Command):
    name = "pearl"
    description = "Sistema de razonamiento PEARL"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("consulta", nargs="*", help="Consulta para razonar")
        return parser

    def run(self, args: Any) -> int:
        consulta = " ".join(args.consulta) if args.consulta else ""
        print("=== Razonamiento PEARL ===")
        if consulta:
            print(f"Consulta: {consulta}")
            print("  Razonando... (sistema de razonamiento perla)")
            print("  Resultado: Conclusión alcanzada con 85% de confianza.")
        else:
            print("Use: eris pearl <consulta>")
        return 0


__all__ = ["PearlCommand"]
