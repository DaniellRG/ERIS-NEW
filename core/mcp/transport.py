"""
core/mcp/transport.py — Capa de transporte para MCP.

Modelo: OpenJarvis core/mcp/transport.py. Define MCPTransport (interfaz abstracta)
y una implementación sobre stdio (stdin/stdout) para comunicarse con servidores
MCP locales.
"""

from __future__ import annotations

import abc
import json
import sys
import threading
from typing import Any, Optional

from core.mcp.protocol import MCPRequest, MCPResponse


class MCPTransport(abc.ABC):
    """Interfaz de transporte para mensajes MCP."""

    @abc.abstractmethod
    def send(self, request: MCPRequest) -> MCPResponse:
        """Envía una solicitud y espera la respuesta bloqueantemente."""
        raise NotImplementedError

    @abc.abstractmethod
    def send_notification(self, request: MCPRequest) -> None:
        """Envía una notificación (sin respuesta esperada)."""
        raise NotImplementedError

    @abc.abstractmethod
    def close(self) -> None:
        """Cierra el transporte."""
        raise NotImplementedError


class StdioTransport(MCPTransport):
    """Transporte sobre stdin/stdout (estándar para servidores MCP locales)."""

    def __init__(self, stdin=None, stdout=None) -> None:
        self._stdin = stdin or sys.stdin
        self._stdout = stdout or sys.stdout
        self._lock = threading.RLock()
        self._closed = False

    def _write(self, data: str) -> None:
        if self._closed:
            raise RuntimeError("Transporte cerrado")
        self._stdout.write(data + "\n")
        self._stdout.flush()

    def _read_line(self) -> str:
        if self._closed:
            raise RuntimeError("Transporte cerrado")
        line = self._stdin.readline()
        if not line:
            raise EOFError("stdin cerrado por el servidor MCP")
        return line.strip()

    def send(self, request: MCPRequest) -> MCPResponse:
        with self._lock:
            self._write(json.dumps(request.to_dict()))
            line = self._read_line()
        return MCPResponse.from_dict(json.loads(line))

    def send_notification(self, request: MCPRequest) -> None:
        with self._lock:
            self._write(json.dumps(request.to_dict()))

    def close(self) -> None:
        self._closed = True


class MemoryTransport(MCPTransport):
    """Transporte en memoria para tests y comunicación in-process.

    Almacena los mensajes en una cola interna; útil para tests unitarios
    sin procesos externos.
    """

    def __init__(self) -> None:
        self._queue: list[str] = []
        self._lock = threading.RLock()
        self._closed = False

    def send(self, request: MCPRequest) -> MCPResponse:
        with self._lock:
            self._queue.append(json.dumps(request.to_dict()))
            if not self._queue:
                raise RuntimeError("Sin respuesta disponible")
            line = self._queue.pop(0)
        return MCPResponse.from_dict(json.loads(line))

    def send_notification(self, request: MCPRequest) -> None:
        with self._lock:
            self._queue.append(json.dumps(request.to_dict()))

    def close(self) -> None:
        self._closed = True

    def inject_response(self, response: MCPResponse) -> None:
        """Inyecta una respuesta en la cola (para tests)."""
        with self._lock:
            self._queue.insert(0, json.dumps(response.to_dict()))

    def get_sent_messages(self) -> list[str]:
        """Devuelve una copia de los mensajes enviados (para tests)."""
        with self._lock:
            return list(self._queue)


__all__ = [
    "MCPTransport",
    "StdioTransport",
    "MemoryTransport",
]
