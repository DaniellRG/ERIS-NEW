"""
core/workflow — Motor de workflows para ERIS.

Proporciona tipos, builder, grafo y engine para encadenar agentes y
herramientas en flujos de trabajo complejos (condicionales, paralelos,
loops, transformaciones).
"""

from core.workflow.builder import WorkflowBuilder
from core.workflow.engine import WorkflowEngine
from core.workflow.graph import WorkflowGraph
from core.workflow.types import (
    NodeType,
    WorkflowEdge,
    WorkflowNode,
    WorkflowResult,
    WorkflowStepResult,
)

__all__ = [
    "NodeType",
    "WorkflowEdge",
    "WorkflowNode",
    "WorkflowResult",
    "WorkflowStepResult",
    "WorkflowBuilder",
    "WorkflowEngine",
    "WorkflowGraph",
]
