"""
core/evals/trackers.py — Trackers para registrar resultados de evaluación.

Incluye:
  * EvalTracker: interfaz base
  * ConsoleTracker: imprime resultados en consola
"""

from __future__ import annotations

from typing import Any

from core.evals.types import EvalCase, EvalResult, EvalRun, EvalStatus


class EvalTracker:
    """Interfaz base para trackers de evaluación."""

    def on_run_start(self, run: EvalRun) -> None:
        raise NotImplementedError

    def on_case_complete(self, run: EvalRun, case: EvalCase, results: list[EvalResult]) -> None:
        raise NotImplementedError

    def on_run_complete(self, run: EvalRun) -> None:
        raise NotImplementedError


class ConsoleTracker(EvalTracker):
    """Imprime resultados de evaluación en consola."""

    def on_run_start(self, run: EvalRun) -> None:
        print(f"\n=== Iniciando evaluación: {run.name} ({len(run.cases)} casos) ===\n")

    def on_case_complete(self, run: EvalRun, case: EvalCase, results: list[EvalResult]) -> None:
        statuses = " | ".join(
            f"{r.scorer_name}: {'OK' if r.passed else 'FAIL'} ({r.score:.2f})" for r in results
        )
        print(f"  [{case.case_id}] {case.input[:60]}... -> {statuses}")

    def on_run_complete(self, run: EvalRun) -> None:
        total = len(run.cases)
        passed = sum(
            1 for results in run.results.values() if all(r.passed for r in results)
        )
        print(f"\n=== Evaluación completada: {passed}/{total} casos aprobados ===\n")


__all__ = ["EvalTracker", "ConsoleTracker"]
