"""
core/learning/learning_orchestrator.py — Orquestador de auto-aprendizaje.

Coordina el ciclo de aprendizaje de Eris: recopila feedback de usuarios,
registra métricas de rendimiento, detecta patrones de mejora y dispara
reentrenamiento incremental cuando es necesario.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class FeedbackRecord:
    """Registro de feedback de un usuario sobre una respuesta del agente."""

    session_id: str
    user_id: str
    agent_response: str
    user_rating: float  # 1.0 a 5.0
    user_comment: str = ""
    timestamp: float = field(default_factory=time.time)
    intent: str = ""
    tool_used: str = ""


class LearningOrchestrator:
    """
    Orquestador principal del sistema de auto-aprendizaje.

    Recopila feedback, registra métricas y decide cuándo disparar
    optimización o reentrenamiento incremental.
    """

    def __init__(self) -> None:
        self._feedback: list[FeedbackRecord] = []
        self._performance_metrics: dict[str, list[float]] = {}
        self._learning_enabled = True
        self._min_feedback_for_optimize = 10

    def record_feedback(
        self,
        session_id: str,
        user_id: str,
        agent_response: str,
        user_rating: float,
        user_comment: str = "",
        intent: str = "",
        tool_used: str = "",
    ) -> None:
        """Registra una pieza de feedback de usuario."""
        if not self._learning_enabled:
            return
        record = FeedbackRecord(
            session_id=session_id,
            user_id=user_id,
            agent_response=agent_response,
            user_rating=max(1.0, min(5.0, user_rating)),
            user_comment=user_comment,
            intent=intent,
            tool_used=tool_used,
        )
        self._feedback.append(record)
        print(f"[LEARNING] Feedback registrado: rating={record.user_rating} (sesión {session_id})")

    def record_metric(self, name: str, value: float) -> None:
        """Registra una métrica de rendimiento."""
        self._performance_metrics.setdefault(name, []).append(value)

    def get_average_rating(self, intent: str | None = None) -> float:
        """Devuelve la calificación promedio, opcionalmente filtrada por intención."""
        ratings = [
            r.user_rating for r in self._feedback
            if intent is None or r.intent == intent
        ]
        return sum(ratings) / len(ratings) if ratings else 0.0

    def should_optimize(self) -> bool:
        """Devuelve True si hay suficiente feedback para disparar optimización."""
        return len(self._feedback) >= self._min_feedback_for_optimize

    def optimize(self) -> dict[str, Any]:
        """
        Ejecuta el ciclo de optimización basado en feedback acumulado.

        Devuelve un diccionario con los hallazgos y acciones recomendadas.
        """
        if not self.should_optimize():
            return {"status": "insufficient_feedback", "count": len(self._feedback)}

        avg_rating = self.get_average_rating()
        low_rated_intents = self._find_low_rated_intents()
        frequent_tools = self._most_frequent_tools()

        findings = {
            "status": "optimized",
            "feedback_count": len(self._feedback),
            "average_rating": round(avg_rating, 2),
            "low_rated_intents": low_rated_intents,
            "most_frequent_tools": frequent_tools,
            "recommendations": self._generate_recommendations(avg_rating, low_rated_intents),
        }

        print(f"[LEARNING] Optimización completada: rating promedio {avg_rating:.2f}")
        return findings

    def _find_low_rated_intents(self) -> list[dict[str, Any]]:
        """Identifica intenciones con calificación promedio baja (< 3.0)."""
        intent_ratings: dict[str, list[float]] = {}
        for r in self._feedback:
            if r.intent:
                intent_ratings.setdefault(r.intent, []).append(r.user_rating)

        low = []
        for intent, ratings in intent_ratings.items():
            avg = sum(ratings) / len(ratings)
            if avg < 3.0:
                low.append({"intent": intent, "average_rating": round(avg, 2), "count": len(ratings)})
        return sorted(low, key=lambda x: x["average_rating"])

    def _most_frequent_tools(self) -> list[dict[str, Any]]:
        """Devuelve las herramientas más usadas."""
        tool_counts: dict[str, int] = {}
        for r in self._feedback:
            if r.tool_used:
                tool_counts[r.tool_used] = tool_counts.get(r.tool_used, 0) + 1
        return sorted(
            [{"tool": t, "count": c} for t, c in tool_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )[:10]

    def _generate_recommendations(
        self, avg_rating: float, low_rated_intents: list[dict[str, Any]]
    ) -> list[str]:
        """Genera recomendaciones de mejora basadas en el feedback."""
        recommendations = []
        if avg_rating < 3.0:
            recommendations.append("Calificación promedio baja: revisar respuestas del agente")
        if low_rated_intents:
            intents = ", ".join(i["intent"] for i in low_rated_intents[:3])
            recommendations.append(f"Mejorar manejo de intenciones: {intents}")
        if not recommendations:
            recommendations.append("Rendimiento satisfactorio: continuar monitoreando")
        return recommendations

    def enable(self) -> None:
        self._learning_enabled = True

    def disable(self) -> None:
        self._learning_enabled = False

    def stats(self) -> dict[str, Any]:
        return {
            "feedback_count": len(self._feedback),
            "average_rating": round(self.get_average_rating(), 2),
            "learning_enabled": self._learning_enabled,
        }


__all__ = ["LearningOrchestrator", "FeedbackRecord"]
