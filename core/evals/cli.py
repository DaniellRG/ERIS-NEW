"""
core/evals/cli.py — CLI para ejecutar evaluaciones desde la línea de comandos.

Uso:
    python -m core.evals.cli --dataset data/eval_cases.json --scorers exact_match,contains
    python -m core.evals.cli --dataset data/eval_cases.jsonl --scorers fuzzy_match,llm_judge
"""

from __future__ import annotations

import argparse
import sys
from typing import Callable, Optional

from core.evals.datasets import EvalDataset
from core.evals.runner import EvalRunner
from core.evals.scorers import (
    contains_scorer,
    exact_match_scorer,
    fuzzy_match_scorer,
    llm_judge_scorer,
)
from core.evals.trackers import ConsoleTracker

_SCORERS = {
    "exact_match": exact_match_scorer,
    "contains": contains_scorer,
    "fuzzy_match": fuzzy_match_scorer,
    "llm_judge": llm_judge_scorer,
}


def _mock_agent_fn(input_text: str, context: dict) -> str:
    """Agente de ejemplo para pruebas del CLI. Devuelve una respuesta simple."""
    return f"Respuesta simulada para: {input_text}"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Ejecutar evaluaciones de ERIS")
    parser.add_argument("--dataset", required=True, help="Ruta al archivo JSON o JSONL del dataset")
    parser.add_argument(
        "--scorers",
        default="exact_match,contains",
        help="Scorers separados por coma (exact_match,contains,fuzzy_match,llm_judge)",
    )
    parser.add_argument("--no-tracker", action="store_true", help="Desactivar el tracker de consola")
    args = parser.parse_args(argv)

    # Cargar dataset
    if args.dataset.endswith(".jsonl"):
        dataset = EvalDataset.load_jsonl(args.dataset)
    else:
        dataset = EvalDataset.load_json(args.dataset)

    # Seleccionar scorers
    scorer_names = [s.strip() for s in args.scorers.split(",") if s.strip()]
    scorers = []
    for name in scorer_names:
        if name in _SCORERS:
            scorers.append(_SCORERS[name])
        else:
            print(f"Scorer desconocido: {name}. Opciones: {', '.join(_SCORERS)}")
            return 1

    if not scorers:
        print("No se seleccionaron scorers válidos.")
        return 1

    tracker = None if args.no_tracker else ConsoleTracker()
    runner = EvalRunner(scorers=scorers, tracker=tracker)

    run = runner.evaluate_dataset(dataset, _mock_agent_fn)
    print(f"\nResumen: {run.summary['pass_rate']*100:.1f}% de casos aprobados "
          f"({run.summary['all_passed']}/{run.summary['total_cases']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
