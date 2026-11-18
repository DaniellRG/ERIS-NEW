"""
core/loop_guard.py — Prevención de bucles infinitos en agentes autónomos.

Modelo: OpenJarvis agents/loop_guard.py. Detecta cuándo un agente está
repitiendo la misma acción una y otra vez (bucle infinito) y detiene la
ejecución antes de que consuma recursos o entre en un ciclo sin salida.

Uso típico:
    from core.loop_guard import LoopGuard, LoopDetectedError

    guard = LoopGuard(max_iterations=10, agent_id="agente1")
    guard.check("web_search", {"query": "..."})  # registra la acción
    # ... ejecutar ...
    guard.check("web_search", {"query": "..."})  # misma acción → posible bucle
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Optional

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class LoopGuardEvent:
    """Evento registrado por el loop guard."""

    timestamp: float
    action: str
    arguments_hash: str
    iteration: int


class LoopDetectedError(Exception):
    """Se levanta cuando el loop guard detecta un bucle infinito."""

    def __init__(self, agent_id: str, action: str, iterations: int) -> None:
        super().__init__(
            f"Loop detected for agent '{agent_id}': action '{action}' repeated "
            f"{iterations} times — possible infinite loop"
        )
        self.agent_id = agent_id
        self.action = action
        self.iterations = iterations


class LoopGuard:
    """
    Guarda contra bucles infinitos en agentes autónomos.

    Rastrea las acciones ejecutadas por un agente (nombre de la herramienta
    + hash de argumentos). Si la misma acción se repite más de
    ``max_repeats`` veces consecutivas, o si el total de iteraciones excede
    ``max_iterations``, se considera un bucle y se levanta LoopDetectedError
    (o se devuelve False si ``raise_on_loop`` es False).

    Parámetros:
        agent_id: identificador del agente (para logs y eventos)
        max_iterations: número máximo total de iteraciones permitidas
        max_repeats: máximo de repeticiones consecutivas de la misma acción
        raise_on_loop: si True levanta LoopDetectedError; si False devuelve False
        bus: event bus opcional para publicar evento LOOP_GUARD_TRIGGERED
    """

    def __init__(
        self,
        agent_id: str,
        max_iterations: int = 50,
        max_repeats: int = 5,
        raise_on_loop: bool = True,
        bus: Optional[Any] = None,
    ) -> None:
        self.agent_id = agent_id
        self.max_iterations = max_iterations
        self.max_repeats = max_repeats
        self.raise_on_loop = raise_on_loop
        self._bus = bus

        self._iteration_count = 0
        self._last_action: Optional[str] = None
        self._last_args_hash: Optional[str] = None
        self._repeat_count = 0
        self._history: Deque[LoopGuardEvent] = deque(maxlen=1000)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------

    def check(self, action: str, arguments: Optional[dict[str, Any]] = None) -> bool:
        """
        Registra una acción y verifica si se está formando un bucle.

        Devuelve True si la acción es válida (no hay bucle).
        Devuelve False o levanta LoopDetectedError si se detecta bucle.
        """
        args_hash = self._hash_arguments(arguments or {})
        with self._lock:
            self._iteration_count += 1

            # Límite de iteraciones totales
            if self._iteration_count > self.max_iterations:
                self._record(action, args_hash)
                return self._handle_loop(action, self._iteration_count)

            # Detección de repetición consecutiva
            if (
                action == self._last_action
                and args_hash == self._last_args_hash
            ):
                self._repeat_count += 1
            else:
                self._repeat_count = 1
                self._last_action = action
                self._last_args_hash = args_hash

            self._record(action, args_hash)

            if self._repeat_count > self.max_repeats:
                return self._handle_loop(action, self._repeat_count)

            return True

    def reset(self) -> None:
        """Reinicia el contador del loop guard."""
        with self._lock:
            self._iteration_count = 0
            self._last_action = None
            self._last_args_hash = None
            self._repeat_count = 0
            self._history.clear()

    def stats(self) -> dict[str, Any]:
        """Devuelve estadísticas del loop guard."""
        with self._lock:
            return {
                "agent_id": self.agent_id,
                "iteration_count": self._iteration_count,
                "repeat_count": self._repeat_count,
                "max_iterations": self.max_iterations,
                "max_repeats": self.max_repeats,
                "last_action": self._last_action,
                "history_length": len(self._history),
            }

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    @staticmethod
    def _hash_arguments(arguments: dict[str, Any]) -> str:
        """Calcula un hash determinista de los argumentos."""
        serialized = json.dumps(arguments, sort_keys=True, default=str)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]

    def _record(self, action: str, args_hash: str) -> None:
        self._history.append(
            LoopGuardEvent(
                timestamp=time.time(),
                action=action,
                arguments_hash=args_hash,
                iteration=self._iteration_count,
            )
        )

    def _handle_loop(self, action: str, count: int) -> bool:
        msg = (
            f"LoopDetected for agent '{self.agent_id}': action '{action}' "
            f"repeated {count} times (total iterations: {self._iteration_count})"
        )
        logger.warning(msg)

        # Publicar evento en el bus si está disponible
        if self._bus is not None:
            try:
                from core.events import get_event_bus, EventType
                bus = self._bus if isinstance(self._bus, type(get_event_bus())) else get_event_bus()
                bus.publish(
                    EventType.LOOP_GUARD_TRIGGERED,
                    {
                        "agent_id": self.agent_id,
                        "action": action,
                        "repeat_count": count,
                        "total_iterations": self._iteration_count,
                    },
                )
            except Exception:
                logger.exception("No se pudo publicar evento LOOP_GUARD_TRIGGERED")

        if self.raise_on_loop:
            raise LoopDetectedError(self.agent_id, action, count)
        return False


__all__ = [
    "LoopGuard",
    "LoopDetectedError",
    "LoopGuardEvent",
]
