"""
core/telemetry/wrapper.py — Wrapper de telemetría para envolver funciones y clases.

Proporcional decoradores y wrappers para agregar telemetría automática a
cualquier función o método sin modificar su código original.
"""

from __future__ import annotations

import functools
import time
from typing import Any, Callable


class TelemetryWrapper:
    """
    Wrapper para agregar telemetría automática a funciones y métodos.

    Registra el tiempo de ejecución, éxito/fallo y opcionalmente métricas
    personalizadas para cada llamada.
    """

    def __init__(self, nombre: str = "funcion") -> None:
        self.nombre = nombre
        self._llamadas: int = 0
        self._errores: int = 0
        self._tiempo_total: float = 0.0

    def envolver(self, func: Callable) -> Callable:
        """Envuelve una función con telemetría automática."""
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            inicio = time.time()
            exito = True
            try:
                resultado = func(*args, **kwargs)
                return resultado
            except Exception:
                exito = False
                raise
            finally:
                duracion = time.time() - inicio
                self._llamadas += 1
                self._tiempo_total += duracion
                if not exito:
                    self._errores += 1

        return wrapper

    def envolver_metodo(self, obj: Any, nombre_metodo: str) -> None:
        """Envuelve un método de un objeto con telemetría."""
        metodo_original = getattr(obj, nombre_metodo)
        metodo_envuelto = self.envolver(metodo_original)
        setattr(obj, nombre_metodo, metodo_envuelto)

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas de las funciones envueltas."""
        tasa_error = self._errores / self._llamadas if self._llamadas > 0 else 0.0
        tiempo_promedio = self._tiempo_total / self._llamadas if self._llamadas > 0 else 0.0
        return {
            "nombre": self.nombre,
            "llamadas_totales": self._llamadas,
            "errores": self._errores,
            "tasa_error": tasa_error,
            "tiempo_total_segundos": self._tiempo_total,
            "tiempo_promedio_segundos": tiempo_promedio,
        }


def telemetrizar(nombre: str | None = None) -> Callable:
    """
    Decorador para agregar telemetría automática a una función.

    Uso:
        @telemetrizar("mi_funcion")
        def mi_funcion():
            ...
    """

    def decorador(func: Callable) -> Callable:
        nombre_telemetria = nombre or func.__name__
        wrapper = TelemetryWrapper(nombre_telemetria)
        return wrapper.envolver(func)

    return decorador


__all__ = ["TelemetryWrapper", "telemetrizar"]
