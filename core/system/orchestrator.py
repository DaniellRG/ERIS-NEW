"""
core/system/orchestrator.py — Orquestador de sistema de Eris.

Gestiona el ciclo de vida de los componentes del sistema, coordinando su
inicio, parada y monitoreo de salud.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

from core.system.core import SystemCore


class SystemOrchestrator:
    """
    Orquestador del sistema Eris.

    Gestiona el ciclo de vida completo de los componentes registrados:
    inicio ordenado, parada ordenada, monitoreo de salud y reinicio
    automático de componentes fallidos.
    """

    def __init__(self, core: Optional[SystemCore] = None) -> None:
        self._core = core or SystemCore()
        self._lock = threading.RLock()
        self._running = False
        _thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        """Inicia el orquestador y todos los componentes registrados."""
        with self._lock:
            if self._running:
                return
            self._running = True
            self._stop_event.clear()
            self._core.start_system()

            # Iniciar todos los componentes registrados
            for comp in self._core.list_components():
                self._core.start_component(comp.name)

            # Iniciar hilo de monitoreo
            self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Detiene el orquestador y todos los componentes."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._stop_event.set()

            # Detener componentes
            for comp in self._core.list_components():
                self._core.stop_component(comp.name)

            self._core.stop_system()

            if self._thread:
                self._thread.join(timeout=5.0)
                self._thread = None

    def restart_component(self, name: str) -> bool:
        """Reinicia un componente específico."""
        with self._lock:
            self._core.stop_component(name)
            return self._core.start_component(name)

    def get_component(self, name: str) -> Any:
        """Devuelve la información de un componente."""
        return self._core.get_component(name)

    def list_components(self) -> list[Any]:
        """Devuelve todos los componentes."""
        return self._core.list_components()

    def health(self) -> dict[str, Any]:
        """Devuelve un reporte de salud del sistema."""
        return self._core.health_check()

    def is_running(self) -> bool:
        """Devuelve True si el orquestador está en ejecución."""
        return self._running

    def _monitor_loop(self) -> None:
        """Bucle de monitoreo que verifica la salud de los componentes."""
        while not self._stop_event.is_set():
            self._stop_event.wait(5.0)
            # Verificar componentes en error y tentar reinicio
            for comp in self._core.list_components():
                if comp.status == "error":
                    try:
                        self._core.start_component(comp.name)
                    except Exception:
                        pass


__all__ = ["SystemOrchestrator"]
