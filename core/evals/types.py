"""
core/evals/types.py — Tipos de datos para el framework de evaluación.

Define EvalCase (caso de evaluación), EvalResult (resultado de un scorer),
EvalRun (ejecución completa) y EvalStatus (estado de una evaluación).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class EvalStatus(str, Enum):
    """Estado de una ejecución de evaluación."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(slots=True)
class EvalCase:
    """Un caso individual de evaluación."""

    case_id: str
    input: str
    expected: str
    metadata: dict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class EvalResult:
    """Resultado de aplicar un scorer a una respuesta."""

    scorer_name: str
    score: float  # 0.0 a 1.0
    passed: bool
    details: str = ""
    metadata: dict = field(default_factory=dict)


@dataclass(slots=True)
class EvalRun:
    """Ejecución completa de evaluación sobre un conjunto de casos."""

    run_id: str
    name: str
    status: EvalStatus = EvalStatus.PENDING
    cases: list[EvalCase] = field(default_factory=list)
    results: dict[str, list[EvalResult]] = field(default_factory=dict)  # case_id -> scorers
    summary: dict = field(default_factory=dict)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None


__all__ = ["EvalCase", "EvalResult", "EvalRun", "EvalStatus"]
