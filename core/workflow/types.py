"""
core/workflow/types.py — Definiciones de tipos para el motor de workflows de ERIS.

Modelo: OpenJarvis core/workflow/types.py. Define los nodos, aristas y
resultados de un workflow. Los tipos de nodo soportados son:
  * agent   → ejecuta un agente especializado
  * tool    → ejecuta una herramienta registrada
  * condition → enrutado condicional basado en una expresión
  * parallel → ejecuta varias ramas en paralelo
  * loop    → repite un sub-workflow hasta una condición o máximo de iteraciones
  * transform → transforma el flujo de datos entre nodos
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List


class NodeType(str, Enum):
    """Tipos de nodo soportados en un workflow."""

    AGENT = "agent"
    TOOL = "tool"
    CONDITION = "condition"
    PARALLEL = "parallel"
    LOOP = "loop"
    TRANSFORM = "transform"


@dataclass(slots=True)
class WorkflowNode:
    """Un nodo dentro de un workflow."""

    id: str
    node_type: NodeType
    agent: str = ""
    tools: List[str] = field(default_factory=list)
    config: Dict[str, Any] = field(default_factory=dict)
    # Para nodos condition
    condition_expr: str = ""
    # Para nodos loop
    max_iterations: int = 10
    # Para nodos transform
    transform_expr: str = ""


@dataclass(slots=True)
class WorkflowEdge:
    """Una arista dirigida entre dos nodos."""

    source: str
    target: str
    condition: str = ""  # condición opcional para enrutado condicional


@dataclass(slots=True)
class WorkflowStepResult:
    """Resultado de la ejecución de un paso (nodo) del workflow."""

    node_id: str
    success: bool = True
    output: str = ""
    duration_seconds: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class WorkflowResult:
    """Resultado completo de la ejecución de un workflow."""

    workflow_name: str = ""
    success: bool = True
    steps: List[WorkflowStepResult] = field(default_factory=list)
    final_output: str = ""
    total_duration_seconds: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


__all__ = [
    "NodeType",
    "WorkflowEdge",
    "WorkflowNode",
    "WorkflowResult",
    "WorkflowStepResult",
]
