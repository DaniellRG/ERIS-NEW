"""
core/mcp/server.py — Servidor MCP que expone las herramientas de Eris.

Modelo: OpenJarvis core/mcp/server.py. Expone las herramientas registradas
de Eris vía JSON-RPC (initialize, tools/list, tools/call), con anotaciones de
herramienta (readOnlyHint, destructiveHint), policy de capacidades, rate limiter
y agent_id.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from core.mcp.protocol import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    MCPRequest,
    MCPResponse,
)

logger = logging.getLogger(__name__)

_MCP_AGENT_ID = "mcp"


class ToolSpec:
    """Especificación de una herramienta expuesta vía MCP."""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        timeout_seconds: float = 30.0,
        annotations: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.name = name
        self.description = description
        self.parameters = parameters
        self.timeout_seconds = timeout_seconds
        self.annotations = annotations or {}


# Anotaciones de herramienta por hint de seguridad (MCP spec 2025-11-25)
_TOOL_ANNOTATIONS: Dict[str, Dict[str, Any]] = {
    "memory_store": {"destructiveHint": True, "readOnlyHint": False},
    "memory_retrieve": {"readOnlyHint": True, "destructiveHint": False},
    "memory_search": {"readOnlyHint": True, "destructiveHint": False},
    "calculator": {"readOnlyHint": True, "destructiveHint": False},
    "think": {"readOnlyHint": True, "destructiveHint": False},
    "web_search": {"readOnlyHint": True, "destructiveHint": False},
    "code_interpreter": {"destructiveHint": True, "readOnlyHint": False},
    "repl": {"destructiveHint": True, "readOnlyHint": False},
    "channel_send": {"destructiveHint": True, "readOnlyHint": False},
    "channel_list": {"readOnlyHint": True, "destructiveHint": False},
    "channel_status": {"readOnlyHint": True, "destructiveHint": False},
}


class MCPServer:
    """Servidor MCP que expone herramientas de Eris vía JSON-RPC."""

    SERVER_NAME = "eris"
    SERVER_VERSION = "4.0.1"
    PROTOCOL_VERSION = "2025-11-25"

    def __init__(
        self,
        tools: Optional[List[ToolSpec]] = None,
        *,
        bus: Optional[Any] = None,
        capability_policy: Optional[Any] = None,
        rate_limiter: Optional[Any] = None,
        agent_id: str = _MCP_AGENT_ID,
        allowed_dirs: Optional[List[str]] = None,
    ) -> None:
        if tools is None:
            tools = []
        self._tools: Dict[str, ToolSpec] = {t.name: t for t in tools}
        self._bus = bus
        self._capability_policy = capability_policy
        self._rate_limiter = rate_limiter
        self._agent_id = agent_id or _MCP_AGENT_ID
        self._allowed_dirs = allowed_dirs or []
        self._tool_executor: Optional[Any] = None

    def register_tool(self, tool: ToolSpec) -> None:
        """Registra una herramienta en el servidor MCP."""
        self._tools[tool.name] = tool

    def get_tools(self) -> List[ToolSpec]:
        """Devuelve todas las herramientas registradas."""
        return list(self._tools.values())

    def set_tool_executor(self, executor: Any) -> None:
        """Establece un ejecutor externo para las herramientas."""
        self._tool_executor = executor

    def handle(self, request: MCPRequest) -> MCPResponse:
        """Despacha una solicitud MCP y devuelve una respuesta."""
        if request.method == "initialize":
            return self._handle_initialize(request)
        elif request.method == "tools/list":
            return self._handle_tools_list(request)
        elif request.method == "tools/call":
            return self._handle_tools_call(request)
        else:
            return MCPResponse.error_response(
                request.id,
                METHOD_NOT_FOUND,
                f"Método desconocido: {request.method}",
            )

    # -- Handlers ----------------------------------------------------------

    def _handle_initialize(self, req: MCPRequest) -> MCPResponse:
        return MCPResponse(
            result={
                "protocolVersion": self.PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": True},
                },
                "serverInfo": {
                    "name": self.SERVER_NAME,
                    "version": self.SERVER_VERSION,
                    "title": "Eris MCP Server",
                },
            },
            id=req.id,
        )

    def _handle_tools_list(self, req: MCPRequest) -> MCPResponse:
        tool_list: List[Dict[str, Any]] = []
        for tool in self._tools.values():
            entry: Dict[str, Any] = {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.parameters,
            }
            if tool.annotations:
                entry["annotations"] = tool.annotations
            tool_list.append(entry)
        return MCPResponse(result={"tools": tool_list}, id=req.id)

    def _handle_tools_call(self, req: MCPRequest) -> MCPResponse:
        tool_name = req.params.get("name")
        arguments = req.params.get("arguments", {})

        if not tool_name:
            return MCPResponse.error_response(
                req.id, INVALID_PARAMS, "Falta el parámetro requerido: name"
            )

        if tool_name not in self._tools:
            return MCPResponse.error_response(
                req.id, INVALID_PARAMS, f"Herramienta desconocida: {tool_name}"
            )

        # Verificar política de capacidades si está configurada
        if self._capability_policy is not None:
            try:
                allowed = self._capability_policy.check(
                    self._agent_id, f"tool:{tool_name}", ""
                )
                if not allowed:
                    return MCPResponse.error_response(
                        req.id,
                        INVALID_PARAMS,
                        f"Capacidad denegada para tool:{tool_name}",
                    )
            except Exception:
                pass  # Fail-open para no romper

        # Verificar rate limiter si está configurado
        if self._rate_limiter is not None:
            try:
                if not self._rate_limiter.allow(self._agent_id, tool_name):
                    return MCPResponse.error_response(
                        req.id,
                        INVALID_PARAMS,
                        f"Rate limitado para tool:{tool_name}",
                    )
            except Exception:
                pass

        try:
            result = self._execute_tool(tool_name, arguments)
            return MCPResponse(
                result={
                    "content": [{"type": "text", "text": result.get("content", "")}],
                    "isError": not result.get("success", True),
                },
                id=req.id,
            )
        except Exception as exc:
            logger.exception("Error ejecutando herramienta MCP %s", tool_name)
            return MCPResponse.error_response(
                req.id, INTERNAL_ERROR, f"Error ejecutando herramienta: {exc}"
            )

    # -- Extensión: ejecutar herramienta ----------------------------------

    def _execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta una herramienta usando el ejecutor configurado."""
        executor = self._tool_executor
        if executor is None:
            return {
                "content": f"Herramienta '{tool_name}' no implementada en el servidor MCP base",
                "success": False,
            }
        try:
            if hasattr(executor, "execute"):
                result = executor.execute({"id": "mcp", "name": tool_name, "arguments": json.dumps(arguments)})
                if isinstance(result, dict):
                    return result
                return {"content": str(result), "success": True}
            if hasattr(executor, "__call__"):
                result = executor(tool_name, arguments)
                if isinstance(result, dict):
                    return result
                return {"content": str(result), "success": True}
            return {
                "content": f"Ejecutor no soporta herramienta '{tool_name}'",
                "success": False,
            }
        except Exception as exc:
            logger.exception("Error ejecutando herramienta MCP %s", tool_name)
            return {"content": f"Error: {exc}", "success": False}


__all__ = [
    "ToolSpec",
    "MCPServer",
    "_TOOL_ANNOTATIONS",
]
