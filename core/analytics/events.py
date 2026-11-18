"""
core/analytics/events.py — Tipos de eventos de analytics para ERIS.

Define las categorías y nombres de eventos estándar que se pueden
enviar al sistema de analytics.
"""

from __future__ import annotations

from enum import Enum


class EventCategory(str, Enum):
    """Categorías de eventos de analytics."""

    USER_ACTION = "user_action"
    SYSTEM_EVENT = "system_event"
    ERROR = "error"
    PERFORMANCE = "performance"
    SECURITY = "security"
    AGENT_INTERACTION = "agent_interaction"
    TOOL_USAGE = "tool_usage"
    SESSION = "session"


class AnalyticsEvents:
    """Nombres de eventos estándar de analytics."""

    # Sesiones
    SESSION_START = "session.start"
    SESSION_END = "session.end"
    SESSION_MESSAGE = "session.message"

    # Acciones de usuario
    USER_LOGIN = "user.login"
    USER_LOGOUT = "user.logout"
    USER_COMMAND = "user.command"

    # Interacciones con agentes
    AGENT_QUERY = "agent.query"
    AGENT_RESPONSE = "agent.response"
    AGENT_ERROR = "agent.error"

    # Uso de herramientas
    TOOL_CALL = "tool.call"
    TOOL_SUCCESS = "tool.success"
    TOOL_FAILURE = "tool.failure"

    # Errores del sistema
    SYSTEM_ERROR = "system.error"
    SYSTEM_WARNING = "system.warning"

    # Rendimiento
    RESPONSE_TIME = "response.time"
    MEMORY_USAGE = "memory.usage"

    # Seguridad
    SECURITY_ALERT = "security.alert"
    SECURITY_BLOCK = "security.block"
    CAPABILITY_DENIED = "capability.denied"


__all__ = ["EventCategory", "AnalyticsEvents"]
