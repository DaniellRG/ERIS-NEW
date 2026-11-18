"""
core/evals/runner.py — Ejecutor de evaluaciones.

Coordina la ejecución de casos de evaluación contra un agente (o función
que genere respuestas) y aplica los scorers configurados.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable, Optional

from core.evals.datasets import Dataset
from core.evals.scorers import Scorer, ScorerResult
from core.evals.trackers import EvalTracker
from core.evals.types import EvalCase, EvalResult, EvalRun, EvalStatus


class EvalRunner:
    """
    Ejecuta evaluaciones sobre un agente.

    Parámetros:
        scorers: lista de funciones scorer (agent_response, expected, context) -> ScorerResult
        tracker: tracker opcional para registrar progreso
    """

    def __init__(self, scorers: list[Scorer], tracker: Optional[EvalTracker] = None) -> None:
        self.scorers = scorers
        self.tracker = tracker

    def evaluate_case(
        self,
        case: EvalCase,
        agent_fn: Callable[[str, dict], str],
        context: Optional[dict] = None,
    ) -> list[EvalResult]:
        """
        Ejecuta un caso individual contra el agente y aplica todos los scorers.

        agent_fn recibe (input, context) y devuelve la respuesta del agente.
        """
        context = context or {}
        start = time.time()
        try:
            agent_response = agent_fn(case.input, context)
        except Exception as exc:
            agent_response = f"[ERROR: {exc}]"

        results: list[EvalResult] = []
        for scorer in self.scorers:
            scorer_result = scorer(agent_response, case.expected, context)
            results.append(
                EvalResult(
                    scorer_name=getattr(scorer, "__name__", "scorer"),
                    score=scorer_result.score,
                    passed=scorer_result.passed,
                    details=scorer_result.details,
                    metadata=scorer_result.metadata,
                )
            )

        return results

    def evaluate_dataset(
        self,
        dataset: Dataset,
        agent_fn: Callable[[str, dict], str],
        context: Optional[dict] = None,
    ) -> EvalRun:
        """
        Ejecuta evaluación sobre todo un dataset.

        Devuelve un EvalRun con todos los resultados y un resumen.
        """
        context = context or {}
        run = EvalRun(
            run_id=str(uuid.uuid4())[:8],
            name=dataset.name,
            status=EvalStatus.RUNNING,
            cases=list(dataset.cases),
        )
        run.started_at = time.time()

        if self.tracker:
            self.tracker.on_run_start(run)

        for case in dataset.cases:
            results = self.evaluate_case(case, agent_fn, context)
            run.results[case.case_id] = results

            if self.tracker:
                self.tracker.on_case_complete(run, case, results)

        # Resumen
        total = len(dataset.cases)
        all_passed = sum(1 for results in run.results.values() if all(r.passed for r in results))
        scorer_avg: dict[str, float] = {}
        for scorer in self.scorers:
            name = getattr(scorer, "__name__", "scorer")
            scores = [
                r.score
                for results in run.results.values()
                for r in results
                if r.scorer_name == name
            ]
            scorer_avg[name] = sum(scores) / len(scores) if scores else 0.0

        run.summary = {
            "total_cases": total,
            "all_passed": all_passed,
            "pass_rate": all_passed / total if total else 0.0,
            "scorer_averages": scorer_avg,
        }
        run.status = EvalStatus.COMPLETED
        run.completed_at = time.time()

        if self.tracker:
            self.tracker.on_run_complete(run)

        return run


__all__ = ["EvalRunner"]
