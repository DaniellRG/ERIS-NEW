"""
core/a2a/tool.py — Herramienta A2A para ERIS.

Permite que el sistema de herramientas de Eris invoque a agentes remotos
vía protocolo A2A. Se registra como una herramienta llamada "a2a_send_task".
"""

from __future__ import annotations

from typing import Any, Dict

from core.a2a.client import A2AClient
from core.a2a.protocol import TaskState


class A2ASendTaskTool:
    """
    Herramienta para enviar una tarea a un agente remoto vía A2A.

    tool_id: "a2a_send_task"
    Parámetros:
        agent_url: URL del agente remoto
        input_text: texto de entrada para la tarea
        metadata: metadatos opcionales (dict)
    """

    tool_id = "a2a_send_task"

    @property
    def spec(self) -> Dict[str, Any]:
        return {
            "name": "a2a_send_task",
            "description": (
                "Envía una tarea a un agente remoto vía protocolo A2A "
                "(Agent-to-Agent). Útil para delegar trabajo a otros agentes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "agent_url": {
                        "type": "string",
                        "description": "URL del agente remoto (ej: http://localhost:8080)",
                    },
                    "input_text": {
                        "type": "string",
                        "description": "Texto de entrada para la tarea",
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Metadatos opcionales para la tarea",
                        "default": {},
                    },
                },
                "required": ["agent_url", "input_text"],
            },
            "category": "communication",
            "timeout_seconds": 60.0,
        }

    def execute(self, **params: Any) -> Dict[str, Any]:
        agent_url = params.get("agent_url", "")
        input_text = params.get("input_text", "")
        metadata = params.get("metadata", {})

        if not agent_url:
            return {
                "tool_name": "a2a_send_task",
                "content": "No se proporcionó agent_url",
                "success": False,
            }

        if not input_text:
            return {
                "tool_name": "a2a_send_task",
                "content": "No se proporcionó input_text",
                "success": False,
            }

        try:
            client = A2AClient(agent_url=agent_url)
            task = client.send_task(input_text=input_text, metadata=metadata)
            return {
                "tool_name": "a2a_send_task",
                "content": task.output_text or f"Tarea {task.task_id} completada (estado: {task.state.value})",
                "success": task.state == TaskState.COMPLETED,
                "metadata": {
                    "task_id": task.task_id,
                    "state": task.state.value,
                    "agent_url": agent_url,
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "tool_name": "a2a_send_task",
                "content": f"Error enviando tarea A2A: {exc}",
                "success": False,
            }


__all__ = ["A2ASendTaskTool"]
