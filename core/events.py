# -*- coding: utf-8 -*-
"""
core/events.py — Event bus pub/sub enriquecido para Eris.

Modelo: OpenJarvis core/events.py. Extiende el bus básico de Eris con:
  * Tipos de evento tipados (EventType enum, ~40 categorías)
  * Evento como dataclass (tipo, timestamp, datos)
  * Suscripción por tipo de evento tipado o por string
  * Historial opcional de eventos publicados (útil para depuración y telemetría)
  * Retrocompatibilidad total con la API anterior: on/off/emit funcionan igual

Uso:
    from core.events import get_event_bus, EventType, Event
    bus = get_event_bus(record_history=True)
    bus.subscribe(EventType.TOOL_CALL_START, mi_handler)
    bus.publish(EventType.TOOL_CALL_START, {"tool": "web_search", "args": {...}})
    # API antigua (sigue funcionando):
    bus.on("nueva_respuesta", mi_handler)
    bus.emit("nueva_respuesta", texto="Hola")
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Event taxonomy (modelado en OpenJarvis)
# ---------------------------------------------------------------------------


class EventType(str, Enum):
    """Categorías de evento soportadas por el bus de Eris."""

    # Inferencia LLM
    INFERENCE_START = "inference_start"
    INFERENCE_END = "inference_end"

    # Llamadas a herramientas
    TOOL_CALL_START = "tool_call_start"
    TOOL_CALL_END = "tool_call_end"

    # Memoria
    MEMORY_STORE = "memory_store"
    MEMORY_RETRIEVE = "memory_retrieve"

    # Intercambio de chat
    CHAT_EXCHANGE_COMPLETED = "chat_exchange_completed"

    # Turnos de agente
    AGENT_TURN_START = "agent_turn_start"
    AGENT_TURN_END = "agent_turn_end"

    # Telemetría y trazado
    TELEMETRY_RECORD = "telemetry_record"
    TRACE_STEP = "trace_step"
    TRACE_COMPLETE = "trace_complete"

    # Mensajes de canal
    CHANNEL_MESSAGE_RECEIVED = "channel_message_received"
    CHANNEL_MESSAGE_SENT = "channel_message_sent"

    # Seguridad
    SECURITY_SCAN = "security_scan"
    SECURITY_ALERT = "security_alert"
    SECURITY_BLOCK = "security_block"

    # Scheduler
    SCHEDULER_TASK_START = "scheduler_task_start"
    SCHEDULER_TASK_END = "scheduler_task_end"

    # Batch
    BATCH_START = "batch_start"
    BATCH_END = "batch_end"

    # Fase: endurecimiento de agentes y seguridad
    TOOL_TIMEOUT = "tool_timeout"
    LOOP_GUARD_TRIGGERED = "loop_guard_triggered"
    CAPABILITY_DENIED = "capability_denied"
    TAINT_VIOLATION = "taint_violation"
    RATE_LIMITED = "rate_limited"

    # Fase: flujos, skills, sesiones
    WORKFLOW_START = "workflow_start"
    WORKFLOW_NODE_START = "workflow_node_start"
    WORKFLOW_NODE_END = "workflow_node_end"
    WORKFLOW_END = "workflow_end"
    SKILL_EXECUTE_START = "skill_execute_start"
    SKILL_EXECUTE_END = "skill_execute_end"
    SESSION_START = "session_start"
    SESSION_END = "session_end"

    # Fase: protocolo A2A
    A2A_TASK_RECEIVED = "a2a_task_received"
    A2A_TASK_COMPLETED = "a2a_task_completed"

    # Fase: operadores
    OPERATOR_TICK_START = "operator_tick_start"
    OPERATOR_TICK_END = "operator_tick_end"

    # Ciclo de vida de agentes gestionados
    AGENT_TICK_START = "agent_tick_start"
    AGENT_TICK_END = "agent_tick_end"
    AGENT_TICK_ERROR = "agent_tick_error"
    AGENT_BUDGET_EXCEEDED = "agent_budget_exceeded"
    AGENT_STALL_DETECTED = "agent_stall_detected"
    AGENT_LEARNING_STARTED = "agent_learning_started"
    AGENT_LEARNING_COMPLETED = "agent_learning_completed"
    AGENT_MESSAGE_RECEIVED = "agent_message_received"
    AGENT_CHECKPOINT_SAVED = "agent_checkpoint_saved"

    # Fase: optimización de configuración
    OPTIMIZE_RUN_START = "optimize_run_start"
    OPTIMIZE_TRIAL_START = "optimize_trial_start"
    OPTIMIZE_TRIAL_END = "optimize_trial_end"
    OPTIMIZE_RUN_END = "optimize_run_end"
    FEEDBACK_RECEIVED = "feedback_received"


@dataclass(slots=True)
class Event:
    """Un solo evento publicado en el bus."""

    event_type: EventType | str
    timestamp: float
    data: Dict[str, Any] = field(default_factory=dict)


# Tipo alias para callbacks de suscriptor
Subscriber = Callable[[Event], None]


# ---------------------------------------------------------------------------
# EventBus
# ---------------------------------------------------------------------------


class EventBus:
    """Bus de publicar/suscribir thread-safe.

    Los suscriptores se invocan síncronamente en orden de registro dentro del
    hilo que publica. Un flag opcional ``record_history`` conserva todos los
    eventos publicados para inspección posterior (útil en tests y telemetría).

    La API clásica de Eris (``on``/``off``/``emit``) sigue funcionando como
    alias de ``subscribe``/``unsubscribe``/``publish``.
    """

    def __init__(self, *, record_history: bool = False) -> None:
        self._subscribers: Dict[Any, List[Subscriber]] = defaultdict(list)
        self._lock = threading.RLock()
        self._record_history = record_history
        self._history: List[Event] = []

    # -- suscripción ---------------------------------------------------------

    def subscribe(self, event_type: EventType | str, callback: Subscriber) -> None:
        """Registra *callback* para *event_type*."""
        with self._lock:
            self._subscribers[event_type].append(callback)

    def unsubscribe(self, event_type: EventType | str, callback: Subscriber) -> None:
        """Elimina *callback* de los escuchas de *event_type*."""
        with self._lock:
            listeners = self._subscribers.get(event_type, [])
            try:
                listeners.remove(callback)
            except ValueError:
                pass  # Ya eliminado: idempotente

    # -- publicación ---------------------------------------------------------

    def publish(
        self,
        event_type: EventType | str,
        data: Optional[Dict[str, Any]] = None,
    ) -> Event:
        """Crea y despacha un evento a todos los suscriptores.

        Devuelve la instancia de ``Event`` publicada.
        """
        event = Event(
            event_type=event_type,
            timestamp=time.time(),
            data=data or {},
        )

        with self._lock:
            if self._record_history:
                self._history.append(event)
            listeners = list(self._subscribers.get(event_type, []))

        for callback in listeners:
            try:
                callback(event)
            except Exception:
                # Un suscriptor roto no debe interrumpir al publicador ni
                # impedir que los siguientes suscriptores reciban el evento.
                logger.exception(
                    "Event subscriber %r falló manejando %s",
                    callback,
                    event_type if isinstance(event_type, str) else event_type.value,
                )

        return event

    # -- historial -----------------------------------------------------------

    @property
    def history(self) -> List[Event]:
        """Devuelve una copia de todos los eventos registrados (vacío si el
        historial está desactivado)."""
        with self._lock:
            return list(self._history)

    def clear_history(self) -> None:
        """Descarta todos los eventos registrados."""
        with self._lock:
            self._history.clear()

    # -- API clásica de Eris (retrocompatibilidad) --------------------------

    def on(self, event: str, handler: Callable) -> None:
        """Registra *handler* para *event* (alias de subscribe)."""
        self.subscribe(event, handler)

    def off(self, event: str, handler: Callable) -> None:
        """Elimina *handler* de *event* (alias de unsubscribe)."""
        self.unsubscribe(event, handler)

    def emit(self, event: str, *args, **kwargs) -> None:
        """Emite *event* a todos los handlers registrados con los args/kwargs originales.

        Los handlers reciben exactamente los mismos argumentos pasados a emit().
        """
        with self._lock:
            listeners = list(self._subscribers.get(event, []))

        for callback in listeners:
            try:
                callback(*args, **kwargs)
            except Exception:
                logger.exception(
                    "Event handler %r falló manejando %s",
                    callback,
                    event,
                )


# ---------------------------------------------------------------------------
# Singleton a nivel de módulo
# ---------------------------------------------------------------------------

_bus: Optional[EventBus] = None
_bus_lock = threading.Lock()


def get_event_bus(*, record_history: bool = False) -> EventBus:
    """Devuelve el bus de eventos del proceso (singleton, se crea la primera
    vez)."""
    global _bus
    if _bus is None:
        with _bus_lock:
            if _bus is None:
                _bus = EventBus(record_history=record_history)
    return _bus


def reset_event_bus() -> None:
    """Reemplaza el singleton con una instancia nueva (útil en tests)."""
    global _bus
    with _bus_lock:
        _bus = None


__all__ = [
    "Event",
    "EventBus",
    "EventType",
    "Subscriber",
    "get_event_bus",
    "reset_event_bus",
]
