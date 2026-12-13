"""
core/a2a/client.py — Cliente A2A para ERIS.

Permite a un agente de Eris enviar tareas a otro agente remoto vía
protocolo A2A (JSON-RPC 2.0 sobre HTTP).
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Dict, Optional

from core.a2a.protocol import A2ARequest, A2AResponse, A2ATask, AgentCard, TaskState


class A2AClient:
    """Cliente para comunicarse con un agente remoto vía A2A."""

    def __init__(self, agent_url: str, timeout: float = 30.0) -> None:
        self.agent_url = agent_url.rstrip("/")
        self.timeout = timeout

    def get_agent_card(self) -> AgentCard:
        """Obtiene la tarjeta de descubrimiento del agente remoto."""
        card_url = f"{self.agent_url}/.well-known/agent.json"
        req = urllib.request.Request(card_url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return AgentCard(
            name=data.get("name", "unknown"),
            description=data.get("description", ""),
            url=data.get("url", self.agent_url),
            version=data.get("version", "0.1.0"),
            capabilities=data.get("capabilities", []),
            skills=data.get("skills", []),
            authentication=data.get("authentication", {}),
        )

    def send_task(
        self,
        input_text: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> A2ATask:
        """
        Envía una tarea al agente remoto y espera a que se complete.

        Llama al método 'tasks/send' del agente remoto.
        """
        request = A2ARequest(
            method="tasks/send",
            params={
                "input": input_text,
                "metadata": metadata or {},
            },
        )
        response = self._send_request(request)
        if response.error:
            raise RuntimeError(
                f"Error A2A: {response.error.get('message', 'unknown error')}"
            )
        result = response.result or {}
        return A2ATask(
            task_id=result.get("id", ""),
            state=TaskState(result.get("state", "completed")),
            input_text=result.get("input", input_text),
            output_text=result.get("output", ""),
            history=result.get("history", []),
            metadata=result.get("metadata", {}),
        )

    def _send_request(self, request: A2ARequest) -> A2AResponse:
        """Envía una solicitud JSON-RPC 2.0 al agente remoto."""
        data = json.dumps(request.to_dict()).encode("utf-8")
        req = urllib.request.Request(
            f"{self.agent_url}/",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = resp.read().decode("utf-8")
        return A2AResponse.from_json(body)


__all__ = ["A2AClient"]
