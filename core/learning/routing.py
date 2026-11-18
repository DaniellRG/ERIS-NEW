"""
core/learning/routing.py — Enrutamiento de intenciones adaptativo.

Aprendizaje de qué agente/herramienta es más adecuado para cada intención
del usuario, basado en feedback histórico y tasas de éxito.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class RouteSuggestion:
    """Sugerencia de enrutamiento para una intención."""

    intent: str
    suggested_agent: str
    suggested_tool: str
    confidence: float  # 0.0 a 1.0
    based_on_cases: int


class AdaptiveRouter:
    """
    Router adaptativo que aprende qué agente/herramienta funciona mejor
    para cada intención del usuario, basándose en feedback histórico.
    """

    def __init__(self) -> None:
        # intent -> {agent: {tool: {success: int, total: int}}}
        self._route_stats: dict[str, dict[str, dict[str, dict[str, int]]]] = {}

    def record_route(
        self,
        intent: str,
        agent: str,
        tool: str,
        success: bool,
    ) -> None:
        """Registra el resultado de un enrutamiento para aprendizaje."""
        agent_stats = self._route_stats.setdefault(intent, {})
        tool_stats = agent_stats.setdefault(agent, {})
        stats = tool_stats.setdefault(tool, {"success": 0, "total": 0})
        stats["total"] += 1
        if success:
            stats["success"] += 1

    def suggest_route(self, intent: str) -> Optional[RouteSuggestion]:
        """
        Devuelve la mejor sugerencia de enrutamiento para una intención,
        basada en la tasa de éxito histórica.
        """
        agent_stats = self._route_stats.get(intent)
        if not agent_stats:
            return None

        best_agent = None
        best_tool = None
        best_confidence = 0.0
        best_cases = 0

        for agent, tools in agent_stats.items():
            for tool, stats in tools.items():
                total = stats["total"]
                if total == 0:
                    continue
                success_rate = stats["success"] / total
                confidence = min(1.0, success_rate * (1 + min(total, 10) / 20))
                if confidence > best_confidence:
                    best_confidence = confidence
                    best_agent = agent
                    best_tool = tool
                    best_cases = total

        if best_agent is None:
            return None

        return RouteSuggestion(
            intent=intent,
            suggested_agent=best_agent,
            suggested_tool=best_tool,
            confidence=round(best_confidence, 2),
            based_on_cases=best_cases,
        )

    def get_stats(self) -> dict[str, Any]:
        """Devuelve estadísticas de enrutamiento."""
        return {
            "intents_learned": len(self._route_stats),
            "total_routes": sum(
                len(tools)
                for agents in self._route_stats.values()
                for tools in agents.values()
            ),
        }


__all__ = ["AdaptiveRouter", "RouteSuggestion"]
