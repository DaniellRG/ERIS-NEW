"""
core/intelligence/model_catalog.py — Catálogo de modelos con routing para ERIS.

Modelo: OpenJarvis intelligence/model_catalog.py. Mantiene un catálogo de
modelos de lenguaje con metadatos (proveedor, ventana de contexto, costo,
capacidades) y permite enrutar automáticamente una solicitud al modelo más
adecuado según restricciones (costo, velocidad, capacidad, idioma).

Uso típico:
    from core.intelligence.model_catalog import ModelCatalog, ModelSpec

    catalog = ModelCatalog()
    catalog.register_model(ModelSpec(
        id="qwen3:8b",
        provider="ollama",
        context_window=32768,
        cost_per_1k_tokens=0.0,
        capabilities=["chat", "tools", "spanish"],
        speed="fast",
    ))
    best = catalog.select_model(capabilities=["tools"], max_cost=0.001, language="es")
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ModelSpec:
    """Especificación de un modelo de lenguaje."""

    id: str
    provider: str  # ollama, gemini, openai, local, etc.
    context_window: int
    cost_per_1k_tokens: float = 0.0
    capabilities: list[str] = field(default_factory=list)
    speed: str = "medium"  # fast, medium, slow
    language: str = "multi"  # es, en, multi
    max_output_tokens: int = 4096
    supports_tools: bool = False
    supports_vision: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def matches(
        self,
        capabilities: Optional[list[str]] = None,
        max_cost: Optional[float] = None,
        language: Optional[str] = None,
        require_tools: bool = False,
        require_vision: bool = False,
        min_context: Optional[int] = None,
    ) -> bool:
        """Devuelve True si el modelo cumple todos los filtros dados."""
        if capabilities:
            caps = set(self.capabilities)
            if not all(c in caps for c in capabilities):
                return False
        if max_cost is not None and self.cost_per_1k_tokens > max_cost:
            return False
        if language is not None and self.language not in (language, "multi"):
            return False
        if require_tools and not self.supports_tools:
            return False
        if require_vision and not self.supports_vision:
            return False
        if min_context is not None and self.context_window < min_context:
            return False
        return True


class ModelCatalog:
    """
    Catálogo de modelos con selección automática.

    Registra modelos con metadatos y permite seleccionar el mejor modelo para
    una tarea dada según capacidades, costo, idioma y otros filtros.
    """

    def __init__(self) -> None:
        self._models: dict[str, ModelSpec] = {}
        self._default_model: Optional[str] = None

    def register_model(self, spec: ModelSpec, set_as_default: bool = False) -> None:
        """Registra un modelo en el catálogo."""
        self._models[spec.id] = spec
        if set_as_default or self._default_model is None:
            self._default_model = spec.id
        logger.debug("Modelo registrado: %s (%s)", spec.id, spec.provider)

    def unregister_model(self, model_id: str) -> bool:
        """Elimina un modelo del catálogo. Devuelve True si existía."""
        if model_id in self._models:
            del self._models[model_id]
            if self._default_model == model_id:
                self._default_model = next(iter(self._models)) if self._models else None
            return True
        return False

    def get_model(self, model_id: str) -> ModelSpec:
        """Devuelve el ModelSpec de un modelo registrado."""
        if model_id not in self._models:
            raise KeyError(f"Modelo '{model_id}' no está en el catálogo")
        return self._models[model_id]

    def list_models(self) -> list[ModelSpec]:
        """Devuelve todos los modelos registrados."""
        return list(self._models.values())

    def select_model(
        self,
        *,
        capabilities: Optional[list[str]] = None,
        max_cost: Optional[float] = None,
        language: Optional[str] = None,
        require_tools: bool = False,
        require_vision: bool = False,
        min_context: Optional[int] = None,
        prefer_speed: Optional[str] = None,
    ) -> Optional[ModelSpec]:
        """
        Selecciona el mejor modelo que cumpla los filtros.

        Orden de prioridad:
        1. Coincide con todos los filtros
        2. Preferencia de velocidad (fast > medium > slow)
        3. Menor costo
        4. Mayor ventana de contexto

        Devuelve None si ningún modelo cumple.
        """
        candidates = [
            m for m in self._models.values()
            if m.matches(
                capabilities=capabilities,
                max_cost=max_cost,
                language=language,
                require_tools=require_tools,
                require_vision=require_vision,
                min_context=min_context,
            )
        ]

        if not candidates:
            return None

        speed_order = {"fast": 0, "medium": 1, "slow": 2}

        def sort_key(m: ModelSpec) -> tuple:
            speed_rank = speed_order.get(m.speed, 1)
            if prefer_speed is not None:
                # Bonificar el modelo con la velocidad preferida
                speed_bonus = 0 if m.speed == prefer_speed else 1
            else:
                speed_bonus = speed_rank
            return (
                speed_bonus,
                m.cost_per_1k_tokens,
                -m.context_window,  # mayor contexto primero (negativo para orden ascendente)
                m.id,
            )

        candidates.sort(key=sort_key)
        return candidates[0]

    def select_for_task(
        self,
        task_type: str,
        language: str = "es",
        require_tools: bool = False,
    ) -> Optional[ModelSpec]:
        """
        Selecciona un modelo para un tipo de tarea común.

        task_type puede ser: "chat", "reasoning", "code", "creative", "fast", "summary".
        """
        task_caps: dict[str, list[str]] = {
            "chat": ["chat"],
            "reasoning": ["chat", "reasoning"],
            "code": ["chat", "code"],
            "creative": ["chat", "creative"],
            "fast": ["chat"],
            "summary": ["chat", "summary"],
        }
        caps = task_caps.get(task_type, ["chat"])
        return self.select_model(
            capabilities=caps,
            language=language,
            require_tools=require_tools,
            prefer_speed="fast" if task_type == "fast" else None,
        )

    def get_default(self) -> Optional[ModelSpec]:
        """Devuelve el modelo por defecto."""
        if self._default_model is None:
            return None
        return self._models.get(self._default_model)

    def set_default(self, model_id: str) -> None:
        """Establece el modelo por defecto."""
        if model_id not in self._models:
            raise KeyError(f"Modelo '{model_id}' no está en el catálogo")
        self._default_model = model_id


# Instancia global por conveniencia
_global_catalog: Optional[ModelCatalog] = None


def get_model_catalog() -> ModelCatalog:
    """Devuelve el ModelCatalog global (singleton)."""
    global _global_catalog
    if _global_catalog is None:
        _global_catalog = ModelCatalog()
    return _global_catalog


__all__ = [
    "ModelSpec",
    "ModelCatalog",
    "get_model_catalog",
]
