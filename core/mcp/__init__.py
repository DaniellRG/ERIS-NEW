"""
core/mcp — Implementación del Modelo de Contexto (MCP) para ERIS.

Proporciona cliente y servidor MCP para conectar Eris a servidores MCP
externos y exponer las herramientas de Eris como servicios MCP.
"""

from core.mcp.protocol import (
    MCPError,
    MCPRequest,
    MCPResponse,
    PARSE_ERROR,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    INVALID_PARAMS,
    INTERNAL_ERROR,
)
from core.mcp.transport import MCPTransport, StdioTransport, MemoryTransport
from core.mcp.client import MCPClient
from core.mcp.server import ToolSpec, MCPServer

__all__ = [
    "MCPError",
    "MCPRequest",
    "MCPResponse",
    "PARSE_ERROR",
    "INVALID_REQUEST",
    "METHOD_NOT_FOUND",
    "INVALID_PARAMS",
    "INTERNAL_ERROR",
    "MCPTransport",
    "StdioTransport",
    "MemoryTransport",
    "MCPClient",
    "ToolSpec",
    "MCPServer",
]
