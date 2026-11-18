"""
core/learning/__init__.py — Sistema de auto-aprendizaje para ERIS.

Modelo: OpenJarvis core/learning/. Proporciona capacidades de auto-aprendizaje
basadas en feedback de usuarios, métricas de rendimiento y patrones de uso.

Incluye:
  * learning_orchestrator: orquestador principal del ciclo de aprendizaje
  * routing: enrutamiento de intenciones adaptativo
  * optimize: optimización de hiperparámetros basada en métricas
  * training: entrenamiento incremental con datos de sesiones
  * spec_search: búsqueda de especificaciones y patrones en el conocimiento

Uso típico:
    from core.learning import LearningOrchestrator
    orchestrator = LearningOrchestrator()
    orchestrator.record_feedback(session_id, user_rating, agent_response)
    orchestrator.optimize()
"""

from core.learning.learning_orchestrator import LearningOrchestrator
from core.learning.routing import AdaptiveRouter, RouteSuggestion
from core.learning.optimize import ParameterOptimizer, OptimizationResult
from core.learning.training import IncrementalTrainer, TrainingExample
from core.learning.spec_search import SpecSearch, SpecMatch

__all__ = [
    "LearningOrchestrator",
    "AdaptiveRouter",
    "RouteSuggestion",
    "ParameterOptimizer",
    "OptimizationResult",
    "IncrementalTrainer",
    "TrainingExample",
    "SpecSearch",
    "SpecMatch",
]
