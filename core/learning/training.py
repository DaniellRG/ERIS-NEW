"""
core/learning/training.py — Entrenamiento incremental con datos de sesiones.

Permite agregar ejemplos de entrenamiento (input -> output esperado) y
disparar reentrenamiento incremental de componentes del sistema cuando se
acumulan suficientes ejemplos nuevos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class TrainingExample:
    """Un ejemplo de entrenamiento: input y output esperado."""

    example_id: str
    input_text: str
    expected_output: str
    intent: str = ""
    source: str = "user_feedback"  # user_feedback, eval_correction, manual
    timestamp: float = field(default_factory=lambda: __import__("time").time())
    metadata: dict = field(default_factory=dict)


class IncrementalTrainer:
    """
    Entrenador incremental que acumula ejemplos de entrenamiento y
    dispara reentrenamiento cuando se alcanza un umbral.
    """

    def __init__(self, min_examples_for_retrain: int = 50) -> None:
        self.min_examples_for_retrain = min_examples_for_retrain
        self._examples: list[TrainingExample] = []
        self._retrain_count = 0

    def add_example(
        self,
        input_text: str,
        expected_output: str,
        intent: str = "",
        source: str = "user_feedback",
        metadata: Optional[dict] = None,
    ) -> str:
        """Agrega un ejemplo de entrenamiento y devuelve su ID."""
        import uuid

        example_id = str(uuid.uuid4())[:8]
        example = TrainingExample(
            example_id=example_id,
            input_text=input_text,
            expected_output=expected_output,
            intent=intent,
            source=source,
            metadata=metadata or {},
        )
        self._examples.append(example)
        return example_id

    def should_retrain(self) -> bool:
        """Devuelve True si hay suficientes ejemplos nuevos para reentrenar."""
        return len(self._examples) >= self.min_examples_for_retrain

    def retrain(self) -> dict[str, Any]:
        """
        Ejecuta el ciclo de reentrenamiento incremental.

        Devuelve un diccionario con el resultado del reentrenamiento.
        """
        if not self.should_retrain():
            return {
                "status": "insufficient_examples",
                "count": len(self._examples),
                "needed": self.min_examples_for_retrain,
            }

        # Simular reentrenamiento (en producción aquí se entrenaría un modelo)
        examples_used = len(self._examples)
        self._retrain_count += 1
        # Mantener solo los ejemplos más recientes para no crecer indefinidamente
        self._examples = self._examples[-self.min_examples_for_retrain:]

        return {
            "status": "retrained",
            "examples_used": examples_used,
            "retrain_count": self._retrain_count,
        }

    def get_examples_count(self) -> int:
        return len(self._examples)

    def get_stats(self) -> dict[str, Any]:
        return {
            "examples_count": len(self._examples),
            "retrain_count": self._retrain_count,
            "min_for_retrain": self.min_examples_for_retrain,
        }


__all__ = ["IncrementalTrainer", "TrainingExample"]
