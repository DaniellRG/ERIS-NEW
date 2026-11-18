"""
core/evals/__init__.py — Framework de evaluación y benchmarks para ERIS.

Modelo: OpenJarvis core/evals/. Proporciona un sistema completo para evaluar
la calidad de respuestas de agentes, herramientas y flujos de trabajo.

Incluye:
  * Tipos de datos (EvalCase, EvalResult, EvalRun)
  * Scorers (exact_match, contains, llm_judge, fuzzy_match)
  * Datasets (carga de casos de evaluación)
  * Trackers (registro de resultados)
  * Runner (ejecución de evaluaciones)
  * CLI (línea de comandos para ejecutar evals)

Uso típico:
    from core.evals import EvalRunner, EvalCase, exact_match_scorer

    case = EvalCase(input="¿Cuánto es 2+2?", expected="4")
    runner = EvalRunner(scorers=[exact_match_scorer])
    result = runner.evaluate_case(case, agent_response="4")
"""

from core.evals.types import EvalCase, EvalResult, EvalRun, EvalStatus
from core.evals.scorers import (
    Scorer,
    ScorerResult,
    exact_match_scorer,
    contains_scorer,
    fuzzy_match_scorer,
    llm_judge_scorer,
)
from core.evals.datasets import Dataset, EvalDataset
from core.evals.trackers import EvalTracker, ConsoleTracker
from core.evals.runner import EvalRunner

__all__ = [
    # Types
    "EvalCase",
    "EvalResult",
    "EvalRun",
    "EvalStatus",
    # Scorers
    "Scorer",
    "ScorerResult",
    "exact_match_scorer",
    "contains_scorer",
    "fuzzy_match_scorer",
    "llm_judge_scorer",
    # Datasets
    "Dataset",
    "EvalDataset",
    # Trackers
    "EvalTracker",
    "ConsoleTracker",
    # Runner
    "EvalRunner",
]
