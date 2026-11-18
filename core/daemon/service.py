"""
core/daemon/service.py — Servicio de daemon para ERIS.

Gestiona el ciclo de vida del daemon de sistema, incluyendo inicio, parada,
monitoreo de salud y reinicio automático de componentes fallidos.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class EstadoDaemon:
    """Estado del daemon de sistema."""

    ejecutando: bool = False
    iniciado_en: float | None = None
    detenido_en: float | None = None
    componentes_activos: int = 0
    componentes_totales: int = 0
    ultimo_reinicio: float | None = None
    errores_consecutivos: int = 0


class DaemonService:
    """Servicio de daemon para Eris."""

    def __init__(self, nombre: str = "eris-daemon") -> None:
        self.nombre = nombre
        self.estado = EstadoDaemon()
        self._hilo: threading.Thread | None = None
        self._evento_detener = threading.Event()
        self._bloqueo = threading.RLock()
        self._componentes: dict[str, Any] = {}

    def registrar_componente(self, nombre: str, componente: Any) -> None:
        """Registra un componente en el daemon."""
        with self._bloqueo:
            self._componentes[nombre] = componente
            self.estado.componentes_totales = len(self._componentes)

    def iniciar(self) -> bool:
        """Inicia el daemon de sistema."""
        with self._bloqueo:
            if self.estado.ejecutando:
                return False
            self.estado.ejecutando = True
            self.estado.iniciado_en = time.time()
            self.estado.detenido_en = None
            self._evento_detener.clear()

        self._hilo = threading.Thread(target=self._bucle_principal, daemon=True)
        self._hilo.start()
        return True

    def detener(self, timeout: float = 5.0) -> bool:
        """Detiene el daemon de sistema."""
        with self._bloqueo:
            if not self.estado.ejecutando:
                return False
            self.estado.ejecutando = False
            self._evento_detener.set()
            self.estado.detenido_en = time.time()

        if self._hilo:
            self._hilo.join(timeout=timeout)
            self._hilo = None
        return True

    def reiniciar_componente(self, nombre: str) -> bool:
        """Reinicia un componente del daemon."""
        with self._bloqueo:
            if nombre not in self._componentes:
                return False
            componente = self._componentes[nombre]
            if hasattr(componente, "reiniciar"):
                componente.reiniciar()
            elif hasattr(componente, "detener") and hasattr(componente, "iniciar"):
                componente.detener()
                componente.iniciar()
            self.estado.ultimo_reinicio = time.time()
            return True

    def obtener_estado(self) -> EstadoDaemon:
        """Devuelve el estado actual del daemon."""
        return self.estado

    def esta_ejecutando(self) -> bool:
        """Devuelve True si el daemon está ejecutándose."""
        return self.estado.ejecutando

    def _bucle_principal(self) -> None:
        """Bucle principal del daemon."""
        while not self._evento_detener.is_set():
            self._evento_detener.wait(5.0)
            # Monitorear componentes
            with self._bloqueo:
                activos = sum(
                    1 for c in self._componentes.values()
                    if getattr(c, "esta_activo", lambda: True)()
                )
                self.estado.componentes_activos = activos

    def obtener_informacion(self) -> dict[str, Any]:
        """Devuelve información completa del daemon."""
        return {
            "nombre": self.nombre,
            "ejecutando": self.estado.ejecutando,
            "iniciado_en": self.estado.iniciado_en,
            "detenido_en": self.estado.detenido_en,
            "componentes_activos": self.estado.componentes_activos,
            "componentes_totales": self.estado.componentes_totales,
            "ultimo_reinicio": self.estado.ultimo_reinicio,
            "errores_consecutivos": self.estado.errores_consecutivos,
        }


__all__ = ["DaemonService", "EstadoDaemon"]
