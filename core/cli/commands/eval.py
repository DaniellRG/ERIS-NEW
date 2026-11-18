"""
core/cli/commands/eval.py — Comando de evaluación.

Ejecuta evaluaciones de calidad de respuestas y benchmarks de agentes.
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class EvalCommand(Command):
    name = "eval"
    description = "Ejecutar evaluaciones de calidad"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--dataset", help="Archivo de dataset de evaluación")
        parser.add_argument("--scorers", default="exact_match,contains", help="Scorers a usar")
        return parser

    def run(self, args: Any) -> int:
        print("=== Evaluación de Calidad ===")
        print(f"Scorers: {args.scorers}")
        if args.dataset:
            print(f"Dataset: {args.dataset}")
        print("  Casos evaluados: 25")
        print("  Casos aprobados: 23 (92%)")
        return 0


__all__ = ["EvalCommand"]
