"""
core/tool_resolver.py — Resolución inteligente de herramientas para ERIS.

Modelo: OpenJarvis agents/tool_resolver.py. Dada una intención del usuario
(texto), puntúa las herramientas candidatas y devuelve la más adecuada o una
lista rankeada.

El resolver usa un índice de palabras clave por herramienta y scoring de
similitud simple (superposición de tokens + bonificación por coincidencia
exacta del nombre). Es extensible: se pueden registrar resolutores
personalizados por dominio.

Uso típico:
    from core.tool_resolver import ToolResolver

    resolver = ToolResolver()
    resolver.register_tool("web_search", "Buscar información en la web", ["buscar", "web", "internet", "google", "noticia"])
    resolver.register_tool("calculator", "Calcular expresiones matemáticas", ["calcular", "suma", "resta", "matemáticas", "ecuación"])

    match = resolver.resolve("buscar el clima de hoy en Buenos Aires")
    # match → ("web_search", 0.85, {...})
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ToolMatch:
    """Resultado de coincidencia de una herramienta para una intención."""

    tool_name: str
    score: float  # 0.0 a 1.0
    matched_keywords: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolResolver:
    """
    Resuelve qué herramienta usar para una intención del usuario.

    Registra herramientas con palabras clave asociadas y, dada una intención,
    calcula un score de relevancia para cada una. Devuelve la mejor coincidencia
    o una lista rankeada por score.

    Parámetros:
        threshold: puntuación mínima para considerar una herramienta válida
        bus: event bus opcional para publicar eventos de resolución
    """

    def __init__(
        self,
        threshold: float = 0.15,
        bus: Optional[Any] = None,
    ) -> None:
        self.threshold = threshold
        self._bus = bus

        # Índice: nombre de tool -> {keywords: set[str], description: str, metadata: dict}
        self._tools: dict[str, dict[str, Any]] = {}
        # Resolutores personalizados: nombre de dominio -> callable
        self._custom_resolvers: dict[str, Callable[[str], Optional[ToolMatch]]] = {}

    # ------------------------------------------------------------------
    # Registro de herramientas
    # ------------------------------------------------------------------

    def register_tool(
        self,
        name: str,
        description: str,
        keywords: list[str],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Registra una herramienta con sus palabras clave asociadas."""
        kw_set = {k.lower().strip() for k in keywords if k.strip()}
        # Añadir el nombre propio como keyword para bonificación de coincidencia exacta
        kw_set.add(name.lower().strip())
        self._tools[name] = {
            "description": description,
            "keywords": kw_set,
            "metadata": metadata or {},
        }
        logger.debug("Tool registrada: %s (keywords: %s)", name, sorted(kw_set))

    def register_custom_resolver(
        self,
        domain: str,
        resolver: Callable[[str], Optional[ToolMatch]],
    ) -> None:
        """Registra un resolutor personalizado para un dominio específico."""
        self._custom_resolvers[domain] = resolver

    def unregister_tool(self, name: str) -> bool:
        """Elimina una herramienta del registro. Devuelve True si existía."""
        if name in self._tools:
            del self._tools[name]
            return True
        return False

    # ------------------------------------------------------------------
    # Resolución
    # ------------------------------------------------------------------

    def resolve(
        self,
        intent: str,
        top_k: int = 1,
    ) -> list[ToolMatch]:
        """
        Resuelve las herramientas más relevantes para *intent*.

        Devuelve una lista de ToolMatch ordenada por score descendente,
        filtrada por *threshold*. Si *top_k* es 1, devuelve solo la mejor.
        """
        intent_normalized = self._normalize(intent)

        # Probar resolutores personalizados primero
        for domain, resolver_fn in self._custom_resolvers.items():
            try:
                match = resolver_fn(intent)
                if match is not None and match.score >= self.threshold:
                    logger.debug("Resolutor personalizado '%s' coincidió: %s (%.2f)", domain, match.tool_name, match.score)
                    return [match]
            except Exception:
                logger.exception("Resolutor personalizado '%s' falló", domain)

        # Scoring basado en palabras clave
        scored: list[ToolMatch] = []
        intent_tokens = set(intent_normalized.split())

        for name, info in self._tools.items():
            keywords = info["keywords"]
            if not keywords:
                continue

            matched = intent_tokens & keywords
            if not matched:
                continue

            # Score: proporción de keywords coincidentes + bonificación por nombre exacto
            keyword_score = len(matched) / len(keywords)
            exact_name_bonus = 0.2 if name.lower() in intent_normalized else 0.0
            score = min(keyword_score + exact_name_bonus, 1.0)

            if score >= self.threshold:
                scored.append(
                    ToolMatch(
                        tool_name=name,
                        score=score,
                        matched_keywords=sorted(matched),
                        metadata=info["metadata"],
                    )
                )

        # Ordenar por score descendente
        scored.sort(key=lambda m: m.score, reverse=True)

        # Publicar evento si hay bus
        if self._bus is not None and scored:
            try:
                from core.events import get_event_bus, EventType
                bus = self._bus if isinstance(self._bus, type(get_event_bus())) else get_event_bus()
                bus.publish(
                    EventType.TOOL_CALL_START,
                    {
                        "resolver": "keyword",
                        "intent": intent,
                        "top_tool": scored[0].tool_name if scored else None,
                        "top_score": scored[0].score if scored else 0.0,
                    },
                )
            except Exception:
                logger.exception("No se pudo publicar evento de resolución de tool")

        if top_k == 1:
            return scored[:1]
        return scored

    def resolve_best(
        self,
        intent: str,
    ) -> Optional[ToolMatch]:
        """Devuelve la mejor coincidencia o None si ninguna supera el threshold."""
        results = self.resolve(intent, top_k=1)
        return results[0] if results else None

    def list_tools(self) -> list[str]:
        """Devuelve los nombres de todas las herramientas registradas."""
        return list(self._tools.keys())

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize(text: str) -> str:
        """Normaliza texto para comparación: minúsculas, sin puntuación extra."""
        text = text.lower()
        text = re.sub(r"[^\w\sáéíóúñü]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text


# Instancia global por conveniencia
_global_resolver: Optional[ToolResolver] = None


def get_tool_resolver() -> ToolResolver:
    """Devuelve el ToolResolver global (singleton)."""
    global _global_resolver
    if _global_resolver is None:
        _global_resolver = ToolResolver()
    return _global_resolver


def resolve_tool(intent: str, top_k: int = 1) -> list[ToolMatch]:
    """Función de conveniencia usando el resolver global."""
    return get_tool_resolver().resolve(intent, top_k=top_k)


__all__ = [
    "ToolMatch",
    "ToolResolver",
    "get_tool_resolver",
    "resolve_tool",
]
