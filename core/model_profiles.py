"""
core/model_profiles.py — Perfiles de modelo con fallback automático para ERIS.

Modelo: Gentleman-Programming/gentle-shell (profiles y routing de modelos).

Permite definir perfiles de modelo con orden de fallback. Cuando un modelo
falla (cuota agotada, error de red, timeout), el sistema automáticamente
pasa al siguiente modelo en la lista sin interrumpir el flujo de trabajo.

Uso típico:
    from core.model_profiles import ModelProfile, ModelProfileManager
    manager = ModelProfileManager()
    manager.register_profile("chat_fast", ["qwen3:8b", "gemini-2.5-flash", "kokoro"])
    model = manager.select_model("chat_fast")
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class ModelProfile:
    """Un perfil de modelo con lista de modelos en orden de preferencia."""

    name: str
    models: List[str]  # Lista ordenada de modelos (primero = preferido)
    temperature: float = 0.7
    max_tokens: int = 1024
    timeout_seconds: float = 60.0
    max_retries: int = 3
    metadata: Dict[str, Any] = field(default_factory=dict)


class ModelProfileManager:
    """
    Gestiona perfiles de modelo con fallback automático.

    Cuando un modelo falla (cuota agotada, error de red, timeout), el sistema
    pasa automáticamente al siguiente modelo en la lista sin interrumpir el
    flujo de trabajo.

    Uso típico:
        manager = ModelProfileManager()
        manager.register_profile("chat_fast", ["qwen3:8b", "gemini-2.5-flash"])
        model = manager.select_model("chat_fast")
    """

    def __init__(self) -> None:
        self._profiles: Dict[str, ModelProfile] = {}
        self._failures: Dict[str, float] = {}  # model_id -> timestamp de fallo
        self._failure_counts: Dict[str, int] = {}  # model_id -> conteo de fallos

    def register_profile(
        self,
        name: str,
        models: List[str],
        *,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        """Registra un nuevo perfil de modelo."""
        self._profiles[name] = ModelProfile(
            name=name,
            models=list(models),
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )

    def get_profile(self, name: str) -> Optional[ModelProfile]:
        """Devuelve un perfil por su nombre."""
        return self._profiles.get(name)

    def list_profiles(self) -> List[str]:
        """Devuelve los nombres de todos los perfiles registrados."""
        return list(self._profiles.keys())

    def select_model(
        self,
        profile_name: str,
        *,
        exclude_failed: bool = True,
    ) -> Optional[str]:
        """
        Selecciona el mejor modelo disponible de un perfil.

        Parámetros:
            profile_name: Nombre del perfil
            exclude_failed: Si excluir modelos que hayan fallado recientemente

        Devuelve:
            El nombre del modelo seleccionado, o None si no hay disponibles
        """
        profile = self._profiles.get(profile_name)
        if profile is None:
            return None

        now = time.time()
        for model in profile.models:
            # Si está excluido y falló recientemente, saltarlo
            if exclude_failed and model in self._failures:
                last_failure = self._failures[model]
                # Si pasó más de 5 minutos desde el fallo, volver a probarlo
                if now - last_failure < 300:
                    continue

        # Si todos fallaron, devolver el primero de todos modos (último recurso)
        if profile.models:
            return profile.models[0]

        return None

    def report_failure(self, model: str, reason: str = "") -> None:
        """Registra un fallo de modelo para que no se reintente inmediatamente."""
        import time as _time
        self._failures[model] = _time.time()
        self._failure_counts[model] = self._failure_counts.get(model, 0) + 1

    def report_success(self, model: str) -> None:
        """Marca un modelo como funcionando correctamente."""
        self._failures.pop(model, None)
        self._failure_counts.pop(model, None)

    def get_stats(self) -> dict:
        """Devuelve estadísticas de los perfiles y modelos."""
        return {
            "profiles": list(self._profiles.keys()),
            "failed_models": {
                model: {
                    "failures": count,
                    "last_failure": self._failures.get(model, 0),
                }
                for model, count in self._failure_counts.items()
            },
        }


__all__ = ["ModelProfile", "ModelProfileManager"]
