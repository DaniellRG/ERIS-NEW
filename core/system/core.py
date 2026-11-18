"""
core/system/core.py — Núcleo del sistema de Eris.

Gestiona el estado global del sistema, componentes registrados y su ciclo
de vida básico (inicio, parada, salud).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class ComponentInfo:
    """Información de un componente registrado en el sistema."""

    name: str
    component_type: str
    status: str = "stopped"  # stopped, starting, running, stopping, error
    started_at: Optional[float] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class SystemCore:
    """
    Núcleo del sistema. Mantiene el registro de componentes y su estado.

    Es el punto central para consultar el estado del sistema y gestionar
    el ciclo de vida de los componentes registrados.
    """

    def __init__(self) -> None:
        self._components: dict[str, ComponentInfo] = {}
        self._lock = threading.RLock()
        self._system_started = False
        self._start_time: Optional[float] = None

    def register_component(
        self, name: str, component_type: str, metadata: dict[str, Any] | None = None
    ) -> None:
        """Registra un componente en el núcleo."""
        with self._lock:
            self._components[name] = ComponentInfo(
                name=name,
                component_type=component_type,
                metadata=metadata or {},
            )

    def start_component(self, name: str) -> bool:
        """Marca un componente como iniciado."""
        with self._lock:
            comp = self._components.get(name)
            if comp is None:
                return False
            comp.status = "running"
            comp.started_at = time.time()
            return True

    def stop_component(self, name: str) -> bool:
        """Marca un componente como detenido."""
        with self._lock:
            comp = self._components.get(name)
            if comp is None:
                return False
            comp.status = "stopped"
            comp.started_at = None
            return True

    def get_component(self, name: str) -> Optional[ComponentInfo]:
        """Devuelve la información de un componente."""
        with self._lock:
            return self._components.get(name)

    def list_components(self) -> list[ComponentInfo]:
        """Devuelve todos los componentes registrados."""
        with self._lock:
            return list(self._components.values())

    def get_running_components(self) -> list[ComponentInfo]:
        """Devuelve solo los componentes en ejecución."""
        with self._lock:
            return [c for c in self._components.values() if c.status == "running"]

    def start_system(self) -> None:
        """Marca el sistema como iniciado."""
        with self._lock:
            self._system_started = True
            self._start_time = time.time()

    def stop_system(self) -> None:
        """Marca el sistema como detenido."""
        with self._lock:
            self._system_started = False
            self._start_time = None

    def is_system_running(self) -> bool:
        """Devuelve True si el sistema está en ejecución."""
        return self._system_started

    def get_uptime(self) -> Optional[float]:
        """Devuelve el tiempo de actividad del sistema en segundos."""
        if self._start_time is None:
            return None
        return time.time() - self._start_time

    def health_check(self) -> dict[str, Any]:
        """Devuelve un reporte de salud del sistema."""
        with self._lock:
            running = len(self.get_running_components())
            total = len(self._components)
            error = len(
                [c for c in self._components.values() if c.status == "error"]
            )
        return {
            "system_running": self._system_started,
            "uptime_seconds": self.get_uptime(),
            "components_total": total,
            "components_running": running,
            "components_error": error,
            "healthy": error == 0 and self._system_started,
        }


__all__ = ["SystemCore", "ComponentInfo"]
