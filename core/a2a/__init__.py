"""
core/a2a — Protocolo Agent-to-Agent (A2A) para ERIS.

Permite que agentes de Eris se comuniquen entre sí siguiendo la
especificación Google A2A (JSON-RPC 2.0).
"""

from core.a2a.client import A2AClient
from core.a2a.protocol import (
    A2ARequest,
    A2AResponse,
    A2ATask,
    AgentCard,
    TaskState,
)
from core.a2a.server import A2AServer
from core.a2a.tool import A2ASendTaskTool

__all__ = [
    "A2ARequest",
    "A2AResponse",
    "A2ATask",
    "AgentCard",
    "TaskState",
    "A2AClient",
    "A2AServer",
    "A2ASendTaskTool",
]
