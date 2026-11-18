"""
core/evals/scorers.py — Scorers para el framework de evaluación.

Un scorer recibe una respuesta del agente y la respuesta esperada, y devuelve
un score entre 0.0 y 1.0 junto con un booleano passed.

Scorers incluidos:
  * exact_match: coincidencia exacta (case-insensitive, sin espacios extra)
  * contains: la respuesta esperada está contenida en la respuesta del agente
  * fuzzy_match: coincidencia aproximada usando difflib
  * llm_judge: usa un LLM para juzgar la calidad de la respuesta
"""

from __future__ import annotations

import difflib
from typing import Any, Callable, Optional

from core.evals.types import EvalResult


class ScorerResult:
    """Resultado de un scorer."""

    def __init__(self, score: float, passed: bool, details: str = "", metadata: dict | None = None) -> None:
        self.score = score
        self.passed = passed
        self.details = details
        self.metadata = metadata or {}


Scorer = Callable[[str, str, dict], ScorerResult]


def exact_match_scorer(agent_response: str, expected: str, context: dict | None = None) -> ScorerResult:
    """Coincidencia exacta (normalizada: minúsculas, sin espacios extra)."""
    context = context or {}
    norm_agent = " ".join(agent_response.lower().split())
    norm_expected = " ".join(expected.lower().split())
    passed = norm_agent == norm_expected
    score = 1.0 if passed else 0.0
    return ScorerResult(
        score=score,
        passed=passed,
        details=f"exact_match: agent='{norm_agent}' expected='{norm_expected}'",
    )


def contains_scorer(agent_response: str, expected: str, context: dict | None = None) -> ScorerResult:
    """La respuesta esperada está contenida en la respuesta del agente."""
    context = context or {}
    norm_agent = agent_response.lower()
    norm_expected = expected.lower()
    passed = norm_expected in norm_agent
    score = 1.0 if passed else 0.0
    return ScorerResult(
        score=score,
        passed=passed,
        details=f"contains: expected='{norm_expected}' in agent='{norm_agent[:80]}...'",
    )


def fuzzy_match_scorer(agent_response: str, expected: str, context: dict | None = None) -> ScorerResult:
    """Coincidencia aproximada usando difflib.SequenceMatcher."""
    context = context or {}
    ratio = difflib.SequenceMatcher(None, agent_response.lower(), expected.lower()).ratio()
    passed = ratio >= 0.8
    return ScorerResult(
        score=ratio,
        passed=passed,
        details=f"fuzzy_match: ratio={ratio:.2f} (threshold=0.8)",
    )


def llm_judge_scorer(
    agent_response: str,
    expected: str,
    context: dict | None = None,
) -> ScorerResult:
    """
    Usa un LLM para juzgar la calidad de la respuesta.

    Requiere que se pase un callable 'llm' en el contexto que reciba
    (system_prompt, user_prompt) y devuelva el texto del juicio.
    """
    context = context or {}
    llm_fn = context.get("llm")
    if not llm_fn:
        return ScorerResult(
            score=0.0,
            passed=False,
            details="llm_judge: no se proporcionó función LLM en el contexto",
        )

    system_prompt = (
        "Eres un juez experto. Evalúa si la respuesta del agente es correcta "
        "en comparación con la respuesta esperada. Responde solo con una "
        "puntuación de 0 a 10 y una breve justificación."
    )
    user_prompt = (
        f"Respuesta del agente: {agent_response}\n"
        f"Respuesta esperada: {expected}\n"
        f"Puntuación (0-10):"
    )

    try:
        judgment = llm_fn(system_prompt, user_prompt)
        # Extraer puntuación del juicio
        import re
        match = re.search(r"(\d+(?:\.\d+)?)", judgment)
        score = float(match.group(1)) / 10.0 if match else 0.5
        score = max(0.0, min(1.0, score))
        passed = score >= 0.7
        return ScorerResult(
            score=score,
            passed=passed,
            details=f"llm_judge: {judgment[:100]}",
        )
    except Exception as exc:
        return ScorerResult(
            score=0.0,
            passed=False,
            details=f"llm_judge error: {exc}",
        )


__all__ = [
    "Scorer",
    "ScorerResult",
    "exact_match_scorer",
    "contains_scorer",
    "fuzzy_match_scorer",
    "llm_judge_scorer",
]
