"""
core/a2a/server.py — Servidor A2A para ERIS.

Expone un agente de Eris como servidor A2A (JSON-RPC 2.0) para que otros
agentes puedan enviarle tareas. Incluye endpoints:
  * GET  /.well-known/agent.json → AgentCard
  * POST /                        → JSON-RPC 2.0 (tasks/send, etc.)
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional

from core.a2a.protocol import (
    A2ARequest,
    A2AResponse,
    AgentCard,
    TaskState,
)


class A2AServer:
    """
    Servidor A2A sencillo basado en http.server.

    Parámetros:
        agent_card: tarjeta de descubrimiento del agente
        task_handler: callable(input_text, metadata) -> (output_text, state)
        host: host para escuchar
        port: puerto para escuchar
    """

    def __init__(
        self,
        agent_card: AgentCard,
        task_handler: Callable[[str, Dict[str, Any]], tuple[str, TaskState]],
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self.agent_card = agent_card
        self.task_handler = task_handler
        self.host = host
        self.port = port
        self._server: Optional[ThreadingHTTPServer] = None

    def start(self) -> int:
        """Inicia el servidor y devuelve el puerto asignado."""

        class _Handler(BaseHTTPRequestHandler):
            server_ref: A2AServer = self  # type: ignore[assignment]

            def do_GET(self) -> None:
                if self.path == "/.well-known/agent.json":
                    body = json.dumps(
                        self.server_ref.agent_card.to_dict()
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                try:
                    request_data = json.loads(body.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON"})
                    return

                request = A2ARequest(
                    method=request_data.get("method", ""),
                    params=request_data.get("params", {}),
                    request_id=request_data.get("id", ""),
                )

                if request.method == "tasks/send":
                    input_text = request.params.get("input", "")
                    metadata = request.params.get("metadata", {})
                    try:
                        output_text, state = self.server_ref.task_handler(
                            input_text, metadata
                        )
                        response = A2AResponse(
                            result={
                                "id": request.request_id,
                                "state": state.value,
                                "input": input_text,
                                "output": output_text,
                            },
                            request_id=request.request_id,
                        )
                    except Exception as exc:  # noqa: BLE001
                        response = A2AResponse(
                            error={
                                "code": -32603,
                                "message": str(exc),
                            },
                            request_id=request.request_id,
                        )
                else:
                    response = A2AResponse(
                        error={
                            "code": -32601,
                            "message": f"Method not found: {request.method}",
                        },
                        request_id=request.request_id,
                    )

                self._send_json(200, response.to_dict())

            def _send_json(self, status: int, data: Dict[str, Any]) -> None:
                body = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt: str, *args) -> None:
                # Silenciar logs de acceso HTTP por defecto
                pass

        self._server = ThreadingHTTPServer((self.host, self.port), _Handler)
        self._server.server_ref = self  # type: ignore[assignment]
        actual_port = self._server.server_address[1]
        self._server.serve_forever()
        return actual_port

    def stop(self) -> None:
        """Detiene el servidor."""
        if self._server:
            self._server.shutdown()
            self._server.server_close()


__all__ = ["A2AServer"]
