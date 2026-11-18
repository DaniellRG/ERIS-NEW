"""
core/daemon/gateway.py — Gateway del daemon para ERIS.

Proporciona un gateway de red para el daemon, permitiendo enrutar
peticiones entre componentes internos y externos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RutaGateway:
    """Una ruta del gateway."""

    ruta_id: str
    origen: str
    destino: str
    metodo: str = "ANY"
    activo: bool = True
    metadatos: dict[str, Any] = field(default_factory=dict)


class DaemonGateway:
    """Gateway de red para el daemon de Eris."""

    def __init__(self, nombre: str = "eris-gateway") -> None:
        self.nombre = nombre
        self._rutas: dict[str, RutaGateway] = {}
        self._activo = False

    def agregar_ruta(self, ruta: RutaGateway) -> None:
        """Agrega una ruta al gateway."""
        self._rutas[ruta.ruta_id] = ruta

    def eliminar_ruta(self, ruta_id: str) -> bool:
        """Elimina una ruta del gateway."""
        if ruta_id in self._rutas:
            del self._rutas[ruta_id]
            return True
        return False

    def obtener_ruta(self, ruta_id: str) -> RutaGateway | None:
        """Devuelve una ruta por su ID."""
        return self._rutas.get(ruta_id)

    def listar_rutas(self) -> list[RutaGateway]:
        """Devuelve todas las rutas registradas."""
        return list(self._rutas.values())

    def iniciar(self) -> bool:
        """Inicia el gateway."""
        self._activo = True
        return True

    def detener(self) -> bool:
        """Detiene el gateway."""
        self._activo = False
        return True

    def esta_activo(self) -> bool:
        """Devuelve True si el gateway está activo."""
        return self._activo

    def enrutar(self, origen: str, destino: str, metodo: str = "ANY") -> bool:
        """Verifica si existe una ruta que coincida con origen, destino y método."""
        for ruta in self._rutas.values():
            if (
                ruta.origen == origen
                and ruta.destino == destino
                and (ruta.metodo == "ANY" or ruta.metodo == metodo)
                and ruta.activo
            ):
                return True
        return False

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas del gateway."""
        return {
            "nombre": self.nombre,
            "activo": self._activo,
            "total_rutas": len(self._rutas),
            "rutas_activas": sum(1 for r in self._rutas.values() if r.activo),
        }


__all__ = ["DaemonGateway", "RutaGateway"]
