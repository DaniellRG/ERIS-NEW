"""
core/workflow/graph.py — Grafo de ejecución de workflows para ERIS.

Modelo: OpenJarvis core/workflow/graph.py. Representa un workflow como un
grafo dirigido de nodos y aristas, con validación de conectividad y
orden topológico para la ejecución.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Optional

from core.workflow.types import NodeType, WorkflowEdge, WorkflowNode


class WorkflowGraph:
    """
    Grafo dirigido de un workflow.

    Almacena nodos y aristas, y proporciona métodos para:
      * validar conectividad (no hay nodos huérfanos sin camino)
      * orden topológico de ejecución
      * obtener sucesores y predecesores de un nodo
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._nodes: Dict[str, WorkflowNode] = {}
        self._edges: List[WorkflowEdge] = []
        self._adjacency: Dict[str, List[str]] = defaultdict(list)
        self._reverse_adjacency: Dict[str, List[str]] = defaultdict(list)

    def add_node(self, node: WorkflowNode) -> None:
        """Agrega un nodo al grafo."""
        self._nodes[node.id] = node

    def add_edge(self, edge: WorkflowEdge) -> None:
        """Agrega una arista dirigida al grafo."""
        self._edges.append(edge)
        self._adjacency[edge.source].append(edge.target)
        self._reverse_adjacency[edge.target].append(edge.source)

    def get_node(self, node_id: str) -> Optional[WorkflowNode]:
        """Devuelve un nodo por su ID."""
        return self._nodes.get(node_id)

    def get_nodes(self) -> List[WorkflowNode]:
        """Devuelve todos los nodos."""
        return list(self._nodes.values())

    def get_edges(self) -> List[WorkflowEdge]:
        """Devuelve todas las aristas."""
        return list(self._edges)

    def successors(self, node_id: str) -> List[str]:
        """Devuelve los IDs de los nodos destino de las aristas salientes."""
        return list(self._adjacency.get(node_id, []))

    def predecessors(self, node_id: str) -> List[str]:
        """Devuelve los IDs de los nodos origen de las aristas entrantes."""
        return list(self._reverse_adjacency.get(node_id, []))

    def topological_order(self) -> List[str]:
        """
        Devuelve los IDs de los nodos en orden topológico.

        Usa el algoritmo de Kahn. Si hay un ciclo, levanta ValueError.
        Los nodos sin aristas entrantes se ejecutan primero.
        """
        in_degree: Dict[str, int] = {nid: 0 for nid in self._nodes}
        for edge in self._edges:
            in_degree[edge.target] = in_degree.get(edge.target, 0) + 1

        queue: deque[str] = deque(
            [nid for nid, deg in in_degree.items() if deg == 0]
        )
        order: List[str] = []

        while queue:
            nid = queue.popleft()
            order.append(nid)
            for succ in self._adjacency.get(nid, []):
                in_degree[succ] -= 1
                if in_degree[succ] == 0:
                    queue.append(succ)

        if len(order) != len(self._nodes):
            raise ValueError(
                f"Workflow '{self.name}' contiene un ciclo y no puede ordenarse topológicamente"
            )

        return order

    def validate(self) -> List[str]:
        """
        Valida el grafo y devuelve una lista de problemas encontrados.

        Problemas verificados:
          * Nodos sin aristas entrantes ni salientes (huérfanos, salvo el nodo de inicio)
          * Aristas que referencia nodos inexistentes
          * Nodos de tipo condition sin condición definida
          * Nodos de tipo loop sin max_iterations válida
        """
        problems: List[str] = []

        # Verificar que todas las aristas referencien nodos existentes
        for edge in self._edges:
            if edge.source not in self._nodes:
                problems.append(
                    f"Arista referencia nodo origen inexistente: {edge.source}"
                )
            if edge.target not in self._nodes:
                problems.append(
                    f"Arista referencia nodo destino inexistente: {edge.target}"
                )

        # Verificar nodos huérfanos (sin conexiones)
        for node in self._nodes.values():
            has_in = bool(self._reverse_adjacency.get(node.id))
            has_out = bool(self._adjacency.get(node.id))
            if not has_in and not has_out and len(self._nodes) > 1:
                problems.append(
                    f"Nodo huérfano sin conexiones: {node.id} ({node.node_type.value})"
                )

        # Verificar nodos condition
        for node in self._nodes.values():
            if node.node_type == NodeType.CONDITION and not node.condition_expr:
                problems.append(
                    f"Nodo condition '{node.id}' no tiene condición definida"
                )

            if node.node_type == NodeType.LOOP and node.max_iterations <= 0:
                problems.append(
                    f"Nodo loop '{node.id}' tiene max_iterations inválida: {node.max_iterations}"
                )

        # Verificar aciclicidad
        try:
            self.topological_order()
        except ValueError as e:
            problems.append(str(e))

        return problems

    def to_dict(self) -> Dict[str, Any]:
        """Serializa el grafo a un diccionario."""
        return {
            "name": self.name,
            "nodes": [
                {
                    "id": n.id,
                    "type": n.node_type.value,
                    "agent": n.agent,
                    "tools": n.tools,
                    "config": n.config,
                    "condition_expr": n.condition_expr,
                    "max_iterations": n.max_iterations,
                    "transform_expr": n.transform_expr,
                }
                for n in self._nodes.values()
            ],
            "edges": [
                {"source": e.source, "target": e.target, "condition": e.condition}
                for e in self._edges
            ],
        }


__all__ = ["WorkflowGraph"]
