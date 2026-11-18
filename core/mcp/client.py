"""
core/mcp/client.py — Cliente MCP para conectar a servidores MCP.

Modelo: OpenJarvis core/mcp/client.py. Permite a Eris conectarse a cualquier
servidor MCP (stdio o HTTP), realizar el handshake de initialize, listar
herramientas y ejecutarlas.
"""

from __future__ import annotations

import itertools
import threading
from typing import Any, Dict, List, Optional

from core.mcp.protocol import (
    MCPError,
    MCPRequest,
    MCPResponse,
    INTERNAL_ERROR,
)
from core.mcp.transport import MCPTransport
from core.mcp.server import ToolSpec  # re-export desde server


class MCPClient:
    """Cliente que se comunica con un servidor MCP vía un transporte.

    Un cliente puede ser compartido por varios agentes. Cada petición
    request/response es atómica para que lectores concurrentes no consuman
    la respuesta de otro hilo.
    """

    def __init__(self, transport: MCPTransport) -> None:
        self._transport = transport
        self._initialized = False
        self._capabilities: Dict[str, Any] = {}
        self._id_counter = itertools.count(1)
        self._request_lock = threading.RLock()
        self._closed = threading.Event()
        self._transport_closed = threading.Event()
        self._close_lock = threading.Lock()

    def _next_id(self) -> int:
        return next(self._id_counter)

    def _send(self, method: str, params: Optional[Dict[str, Any]] = None) -> MCPResponse:
        """Envía una solicitud y verifica errores."""
        with self._request_lock:
            self._raise_if_closed()
            request = MCPRequest(
                method=method,
                params=params or {},
                id=self._next_id(),
            )
            response = self._transport.send(request)
        if response.error is not None:
            raise MCPError(
                code=response.error.get("code", -1),
                message=response.error.get("message", "Unknown error"),
                data=response.error.get("data"),
            )
        return response

    def _raise_if_closed(self) -> None:
        if self._closed.is_set():
            raise RuntimeError("MCP client cerrado")

    def initialize(self) -> Dict[str, Any]:
        """Ejecuta el handshake de initialize del protocolo MCP.

        Devuelve las capacidades del servidor.
        """
        params = {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "eris", "version": "4.0.1"},
        }
        response = self._send("initialize", params)
        self._initialized = True
        self._capabilities = response.result.get("capabilities", {})
        # Notificación obligatoria "initialized" por la especificación MCP
        self.notify("notifications/initialized")
        return response.result

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        """Envía una notificación JSON-RPC 2.0 (sin respuesta esperada)."""
        request = MCPRequest(
            method=method,
            params=params or {},
            id=None,  # None → sin campo id (notificación)
        )
        with self._request_lock:
            self._raise_if_closed()
            self._transport.send_notification(request)

    def list_tools(self) -> List[ToolSpec]:
        """Descubre las herramientas disponibles en el servidor.

        Devuelve una lista de ToolSpec.
        """
        response = self._send("tools/list")
        tools = response.result.get("tools", [])
        return [
            ToolSpec(
                name=t["name"],
                description=t.get("description", ""),
                parameters=t.get("inputSchema", {}),
                timeout_seconds=600.0,
                annotations=t.get("annotations"),
            )
            for t in tools
        ]

    def call_tool(
        self,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Ejecuta una herramienta en el servidor MCP.

        Devuelve el diccionario resultante con campos ``content`` e ``isError``.
        """
        response = self._send(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        return response.result

    def close(self) -> None:
        """Cierra la conexión de transporte."""
        with self._close_lock:
            if self._transport_closed.is_set():
                return
            self._closed.set()
            self._transport.close()
            self._transport_closed.set()

    def __enter__(self) -> "MCPClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


__all__ = ["MCPClient"]
