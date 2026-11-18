"""
core/mcp/protocol.py — Tipos y códigos de error del protocolo MCP (Model Context Protocol).

Modelo: OpenJarvis core/mcp/protocol.py. Define MCPRequest, MCPResponse, MCPError
y los códigos de error estándar de JSON-RPC 2.0 usados por MCP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Códigos de error JSON-RPC 2.0 (estándar MCP)
# ---------------------------------------------------------------------------

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class MCPError(Exception):
    """Error levantado por el protocolo MCP."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data

    def __str__(self) -> str:
        return f"MCPError(code={self.code}, message={self.message!r}, data={self.data!r})"


# ---------------------------------------------------------------------------
# Tipos de mensaje
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class MCPRequest:
    """Solicitud o notificación JSON-RPC 2.0."""

    method: str
    params: dict[str, Any] = field(default_factory=dict)
    id: Optional[Any] = None  # None → notificación (sin respuesta esperada)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"jsonrpc": "2.0", "method": self.method}
        if self.params:
            d["params"] = self.params
        if self.id is not None:
            d["id"] = self.id
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MCPRequest":
        return cls(
            method=d["method"],
            params=d.get("params", {}),
            id=d.get("id"),
        )


@dataclass(slots=True)
class MCPResponse:
    """Respuesta JSON-RPC 2.0 (éxito o error)."""

    jsonrpc: str = "2.0"
    id: Optional[Any] = None
    result: Optional[dict[str, Any]] = None
    error: Optional[dict[str, Any]] = None

    @classmethod
    def success(cls, request_id: Any, result: dict[str, Any]) -> "MCPResponse":
        return cls(id=request_id, result=result)

    @classmethod
    def error_response(cls, request_id: Any, code: int, message: str, data: Any = None) -> "MCPResponse":
        err: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            err["data"] = data
        return cls(id=request_id, error=err)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"jsonrpc": self.jsonrpc, "id": self.id}
        if self.error is not None:
            d["error"] = self.error
        else:
            d["result"] = self.result
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "MCPResponse":
        return cls(
            jsonrpc=d.get("jsonrpc", "2.0"),
            id=d.get("id"),
            result=d.get("result"),
            error=d.get("error"),
        )


__all__ = [
    "PARSE_ERROR",
    "INVALID_REQUEST",
    "METHOD_NOT_FOUND",
    "INVALID_PARAMS",
    "INTERNAL_ERROR",
    "MCPError",
    "MCPRequest",
    "MCPResponse",
]
