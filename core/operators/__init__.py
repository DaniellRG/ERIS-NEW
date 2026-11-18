"""
core/operators/__init__.py — Sistema de operadores autónomos para ERIS.

Proporciona un sistema de gestión de operadores persistentes que pueden
ejecutar tareas de forma autónoma según una programación (intervalo, cron,
etc.).

Modelo: OpenJarvis core/operators/.

Uso típico:
    from core.operators import OperatorManager, OperatorManifest
    manager = OperatorManager(system)
    manifest = OperatorManifest(...)
    manager.register(manifest)
    task_id = manager.activate(operator_id)
"""

from core.operators.manager import OperatorManager
from core.operators.types import OperatorManifest

__all__ = [
    "OperatorManager",
    "OperatorManifest",
]
