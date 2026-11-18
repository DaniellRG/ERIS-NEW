"""
core/workflow/builder.py — Constructor de workflows para ERIS.

Modelo: OpenJarvis core/workflow/builder.py. Permite construir un workflow
paso a paso usando un API fluido, agregando nodos y aristas.

Uso típico:
    from core.workflow.builder import WorkflowBuilder
    from core.workflow.types import NodeType

    builder = WorkflowBuilder("mi_workflow")
    builder.add_node("n1", NodeType.AGENT, agent="search_agent")
    builder.add_node("n2", NodeType.TOOL, tools=["web_search"])
    builder.add_edge("n1", "n2")
    graph = builder.build()
"""

from __future__ import annotations

from typing import Any, Optional

from core.workflow.graph import WorkflowGraph
from core.workflow.types import NodeType, WorkflowEdge, WorkflowNode


class WorkflowBuilder:
    """Constructor fluido de workflows."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._graph = WorkflowGraph(name)

    def add_node(
        self,
        node_id: str,
        node_type: NodeType,
        *,
        agent: str = "",
        tools: Optional[list[str]] = None,
        config: Optional[dict[str, Any]] = None,
        condition_expr: str = "",
        max_iterations: int = 10,
        transform_expr: str = "",
    ) -> "WorkflowBuilder":
        """Agrega un nodo al workflow y devuelve el builder para encadenar."""
        self._graph.add_node(
            WorkflowNode(
                id=node_id,
                node_type=node_type,
                agent=agent,
                tools=tools or [],
                config=config or {},
                condition_expr=condition_expr,
                max_iterations=max_iterations,
                transform_expr=transform_expr,
            )
        )
        return self

    def add_edge(
        self, source: str, target: str, condition: str = ""
    ) -> "WorkflowBuilder":
        """Agrega una arista dirigida y devuelve el builder para encadenar."""
        self._graph.add_edge(WorkflowEdge(source=source, target=target, condition=condition))
        return self

    def build(self) -> WorkflowGraph:
        """Valida y devuelve el grafo del workflow."""
        problems = self._graph.validate()
        if problems:
            raise ValueError(
                f"Workflow '{self.name}' tiene errores de validación:\n"
                + "\n".join(f"  - {p}" for p in problems)
            )
        return self._graph


__all__ = ["WorkflowBuilder"]
