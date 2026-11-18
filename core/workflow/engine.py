"""
core/workflow/engine.py — Motor de ejecución de workflows para ERIS.

Modelo: OpenJarvis core/workflow/engine.py. Ejecuta un WorkflowGraph nodo por
nodo siguiendo el orden topológico, soportando los tipos:
  * agent   → ejecuta un agente registrado
  * tool    → ejecuta una herramienta registrada
  * condition → enrutado condicional
  * parallel → ejecuta ramas en paralelo
  * loop    → repite hasta condición o máximo de iteraciones
  * transform → transforma datos entre nodos

Uso típico:
    from core.workflow.engine import WorkflowEngine
    from core.workflow.builder import WorkflowBuilder

    engine = WorkflowEngine(tool_executor=mi_executor, agent_executor=mi_agente)
    result = engine.run(graph, input_data={"query": "..."})
"""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from core.workflow.graph import WorkflowGraph
from core.workflow.types import (
    NodeType,
    WorkflowResult,
    WorkflowStepResult,
)


class WorkflowEngine:
    """
    Motor de ejecución de workflows.

    Parámetros:
        tool_executor: callable que ejecuta herramientas (nombre, argumentos) -> resultado
        agent_executor: callable que ejecuta agentes (nombre, entrada) -> resultado
        max_parallel_workers: número máximo de workers para nodos parallel
    """

    def __init__(
        self,
        tool_executor: Optional[Callable[[str, dict[str, Any]], Any]] = None,
        agent_executor: Optional[Callable[[str, Any], Any]] = None,
        max_parallel_workers: int = 4,
    ) -> None:
        self.tool_executor = tool_executor
        self.agent_executor = agent_executor
        self.max_parallel_workers = max_parallel_workers

    def run(
        self,
        graph: WorkflowGraph,
        input_data: Optional[dict[str, Any]] = None,
    ) -> WorkflowResult:
        """
        Ejecuta el workflow representado por *graph*.

        *input_data* son los datos iniciales que se pasan al primer nodo.
        Devuelve un WorkflowResult con el resultado de cada paso.
        """
        start_time = time.time()
        order = graph.topological_order()
        steps: list[WorkflowStepResult] = []
        context: dict[str, Any] = dict(input_data or {})
        final_output = ""

        for node_id in order:
            node = graph.get_node(node_id)
            if node is None:
                continue

            step_start = time.time()
            step = WorkflowStepResult(node_id=node_id)
            success = True
            output = ""

            try:
                output = self._execute_node(node, context, graph)
                context[node_id] = output
                final_output = output
            except Exception as exc:  # noqa: BLE001
                success = False
                output = f"Error: {exc}"
                final_output = output

            step.success = success
            step.output = output
            step.duration_seconds = time.time() - step_start
            steps.append(step)

            if not success:
                # Si un nodo falla, detenemos el workflow
                break

        return WorkflowResult(
            workflow_name=graph.name,
            success=all(s.success for s in steps),
            steps=steps,
            final_output=final_output,
            total_duration_seconds=time.time() - start_time,
            metadata={"nodes_executed": len(steps)},
        )

    # ------------------------------------------------------------------
    # Ejecución de nodos individuales
    # ------------------------------------------------------------------

    def _execute_node(
        self,
        node: Any,
        context: dict[str, Any],
        graph: WorkflowGraph,
    ) -> str:
        """Ejecuta un nodo según su tipo y devuelve el output como string."""
        node_type = node.node_type

        if node_type == NodeType.AGENT:
            return self._execute_agent_node(node, context)

        if node_type == NodeType.TOOL:
            return self._execute_tool_node(node, context)

        if node_type == NodeType.CONDITION:
            return self._execute_condition_node(node, context, graph)

        if node_type == NodeType.PARALLEL:
            return self._execute_parallel_node(node, context, graph)

        if node_type == NodeType.LOOP:
            return self._execute_loop_node(node, context, graph)

        if node_type == NodeType.TRANSFORM:
            return self._execute_transform_node(node, context)

        return f"Tipo de nodo desconocido: {node_type.value}"

    def _execute_agent_node(self, node: Any, context: dict[str, Any]) -> str:
        if self.agent_executor is None:
            return f"Agente '{node.agent}' no ejecutado: no hay agent_executor configurado"
        input_data = context.get("input", context)
        result = self.agent_executor(node.agent, input_data)
        return str(result)

    def _execute_tool_node(self, node: Any, context: dict[str, Any]) -> str:
        if self.tool_executor is None:
            return f"Herramienta '{node.tools}' no ejecutada: no hay tool_executor configurado"
        # Si hay múltiples herramientas, ejecutar la primera con contexto
        tool_name = node.tools[0] if node.tools else ""
        if not tool_name:
            return "Nodo tool sin herramientas definidas"
        arguments = dict(context)
        arguments.pop("input", None)
        result = self.tool_executor(tool_name, arguments)
        return str(result)

    def _execute_condition_node(
        self, node: Any, context: dict[str, Any], graph: WorkflowGraph
    ) -> str:
        """Evalúa la condición y retorna el output del nodo destino si coincide."""
        condition = node.condition_expr or ""
        if not condition:
            return "Nodo condition sin expresión"
        # Evaluación simple: comparaciones de igualdad en el contexto
        try:
            result = self._evaluate_condition(condition, context)
        except Exception as exc:
            return f"Error evaluando condición: {exc}"

        if result:
            # Buscar la arista de salida con condición vacía o coincidente
            for edge in graph.get_edges():
                if edge.source == node.id and (not edge.condition or edge.condition == condition):
                    target = graph.get_node(edge.target)
                    if target:
                        return self._execute_node(target, context, graph)
        return "Condición no cumplida"

    def _execute_parallel_node(
        self, node: Any, context: dict[str, Any], graph: WorkflowGraph
    ) -> str:
        """Ejecuta todos los nodos de salida en paralelo (secuencial en esta implementación)."""
        outputs = []
        for edge in graph.get_edges():
            if edge.source == node.id:
                target = graph.get_node(edge.target)
                if target:
                    out = self._execute_node(target, dict(context), graph)
                    outputs.append(f"[{target.id}]: {out}")
        return "\n".join(outputs)

    def _execute_loop_node(
        self, node: Any, context: dict[str, Any], graph: WorkflowGraph
    ) -> str:
        """Ejecuta el sub-workflow del nodo loop hasta máximo de iteraciones."""
        max_iters = node.max_iterations or 10
        outputs = []
        for i in range(max_iters):
            loop_context = dict(context)
            loop_context["iteration"] = i
            for edge in graph.get_edges():
                if edge.source == node.id:
                    target = graph.get_node(edge.target)
                    if target:
                        out = self._execute_node(target, loop_context, graph)
                        outputs.append(f"[iter {i}] {out}")
        return "\n".join(outputs)

    def _execute_transform_node(self, node: Any, context: dict[str, Any]) -> str:
        """Aplica una expresión de transformación al contexto."""
        expr = node.transform_expr or ""
        if not expr:
            return str(context)
        # Transformación simple: extraer campos del contexto
        try:
            fields = [f.strip() for f in expr.split(",")]
            result = {f: context.get(f) for f in fields}
            return str(result)
        except Exception as exc:
            return f"Error en transform: {exc}"

    def _evaluate_condition(self, expr: str, context: dict[str, Any]) -> bool:
        """Evalúa una expresión de condición simple contra el contexto.

        Soporta: "campo == valor", "campo != valor", "campo contains valor"
        """
        expr = expr.strip()
        if " ==" in expr:
            field, _, value = expr.partition("==")
            return str(context.get(field.strip(), "")) == value.strip()
        if " !=" in expr:
            field, _, value = expr.partition("!=")
            return str(context.get(field.strip(), "")) != value.strip()
        if " contains " in expr:
            field, _, value = expr.partition(" contains ")
            return value.strip() in str(context.get(field.strip(), ""))
        # Por defecto, evaluar verdad del campo en contexto
        return bool(context.get(expr, False))


__all__ = ["WorkflowEngine"]
