"""
core/daemon/session_expiry.py — Expiración de sesiones del daemon para ERIS.

Gestiona la expiración automática de sesiones de usuario basándose en
tiempo de inactividad y políticas configurables.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PoliticaExpiracion:
    """Política de expiración de sesiones."""

    ttl_segundos: int = 3600  # Tiempo de vida de la sesión
    umbral_inactividad_segundos: int = 1800  # Tiempo de inactividad antes de expirar
    verificar_cada_segundos: int = 60  # Intervalo de verificación
    habilitado: bool = True


@dataclass(slots=True)
class SesionExpirable:
    """Una sesión con tiempo de expiración."""

    sesion_id: str
    usuario_id: str
    creado_en: float
    ultimo_acceso: float
    ttl_segundos: int
    expirada: bool = False

    def esta_expirada(self, ahora: float | None = None) -> bool:
        """Devuelve True si la sesión ha expirado."""
        if self.expirada:
            return True
        ahora = ahora or time.time()
        return (ahora - self.ultimo_acceso) > self.ttl_segundos

    def actualizar_acceso(self) -> None:
        """Actualiza el tiempo de último acceso."""
        self.ultimo_acceso = time.time()


class SessionExpiry:
    """Gestiona la expiración de sesiones del daemon."""

    def __init__(self, politica: PoliticaExpiracion | None = None) -> None:
        self.politica = politica or PoliticaExpiracion()
        self._sesiones: dict[str, SesionExpirable] = {}
        self._monitoreo_activo = False
        self._hilo_monitoreo: threading.Thread | None = None
        self._evento_detener = threading.Event()

    def registrar_sesion(
        self,
        sesion_id: str,
        usuario_id: str,
        ttl_segundos: int | None = None,
    ) -> SesionExpirable:
        """Registra una nueva sesión para monitoreo de expiración."""
        sesion = SesionExpirable(
            sesion_id=sesion_id,
            usuario_id=usuario_id,
            creado_en=time.time(),
            ultimo_acceso=time.time(),
            ttl_segundos=ttl_segundos or self.politica.ttl_segundos,
        )
        self._sesiones[sesion_id] = sesion
        return sesion

    def actualizar_acceso(self, sesion_id: str) -> bool:
        """Actualiza el tiempo de último acceso de una sesión."""
        sesion = self._sesiones.get(sesion_id)
        if sesion is None:
            return False
        sesion.actualizar_acceso()
        return True

    def eliminar_sesion(self, sesion_id: str) -> bool:
        """Elimina una sesión del monitoreo."""
        if sesion_id in self._sesiones:
            del self._sesiones[sesion_id]
            return True
        return False

    def obtener_sesion(self, sesion_id: str) -> SesionExpirable | None:
        """Devuelve una sesión por su ID."""
        return self._sesiones.get(sesion_id)

    def obtener_sesiones_expiradas(self, ahora: float | None = None) -> list[SesionExpirable]:
        """Devuelve todas las sesiones expiradas."""
        ahora = ahora or time.time()
        return [s for s in self._sesiones.values() if s.esta_expirada(ahora)]

    def expirar_sesiones(self, ahora: float | None = None) -> list[str]:
        """Marca como expiradas todas las sesiones que han vencido."""
        ahora = ahora or time.time()
        expiradas = []
        for sesion in self.obtener_sesiones_expiradas(ahora):
            sesion.expirada = True
            expiradas.append(sesion.sesion_id)
        return expiradas

    def iniciar_monitoreo(self) -> bool:
        """Inicia el hilo de monitoreo de expiración de sesiones."""
        if self._monitoreo_activo:
            return False
        self._monitoreo_activo = True
        self._evento_detener.clear()
        self._hilo_monitoreo = threading.Thread(target=self._bucle_monitoreo, daemon=True)
        self._hilo_monitoreo.start()
        return True

    def detener_monitoreo(self, timeout: float = 5.0) -> bool:
        """Detiene el hilo de monitoreo."""
        if not self._monitoreo_activo:
            return False
        self._monitoreo_activo = False
        self._evento_detener.set()
        if self._hilo_monitoreo:
            self._hilo_monitoreo.join(timeout=timeout)
            self._hilo_monitoreo = None
        return True

    def _bucle_monitoreo(self) -> None:
        """Bucle principal del monitoreo de expiración."""
        while not self._evento_detener.is_set():
            self._evento_detener.wait(self.politica.verificar_cada_segundos)
            self.expirar_sesiones()

    def esta_monitoreando(self) -> bool:
        """Devuelve True si el monitoreo está activo."""
        return self._monitoreo_activo

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas del monitoreo de sesiones."""
        ahora = time.time()
        total = len(self._sesiones)
        expiradas = sum(1 for s in self._sesiones.values() if s.esta_expirada(ahora))
        activas = total - expiradas
        return {
            "total_sesiones": total,
            "sesiones_activas": activas,
            "sesiones_expiradas": expiradas,
            "monitoreo_activo": self._monitoreo_activo,
            "ttl_segundos": self.politica.ttl_segundos,
            "umbral_inactividad_segundos": self.politica.umbral_inactividad_segundos,
        }


__all__ = ["SessionExpiry", "PoliticaExpiracion", "SesionExpirable"]
