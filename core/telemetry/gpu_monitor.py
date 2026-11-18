"""
core/telemetry/gpu_monitor.py — Monitoreo de GPU.

Monitorea el uso, temperatura, memoria y energía de GPUs del sistema.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class GPUMetric:
    """Una métrica de GPU."""

    timestamp: float
    gpu_id: int
    nombre: str
    utilizacion_porcentaje: float
    memoria_usada_mb: float
    memoria_total_mb: float
    temperatura_celsius: float
    energia_watts: float


class GPUMonitor:
    """Monitorea GPUs del sistema."""

    def __init__(self) -> None:
        self._gpus: dict[int, str] = {}
        self._metricas: list[GPUMetric] = []
        self._disponible = self._detectar_gpu()

    def _detectar_gpu(self) -> bool:
        """Detecta si hay GPUs disponibles en el sistema."""
        try:
            import subprocess
            result = subprocess.run(
                ["which", "nvidia-smi"], capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def leer_metricas(self) -> list[GPUMetric]:
        """Lee las métricas actuales de todas las GPUs."""
        import time

        metricas: list[GPUMetric] = []
        if self._disponible:
            try:
                import subprocess
                result = subprocess.run(
                    [
                        "nvidia-smi",
                        "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    for linea in result.stdout.strip().split("\n"):
                        if not linea.strip():
                            continue
                        partes = [p.strip() for p in linea.split(",")]
                        if len(partes) >= 7:
                            gpu_id = int(partes[0])
                            nombre = partes[1]
                            utilizacion = float(partes[2])
                            memoria_usada = float(partes[3])
                            memoria_total = float(partes[4])
                            temperatura = float(partes[5])
                            energia = float(partes[6])

                            metrica = GPUMetric(
                                timestamp=time.time(),
                                gpu_id=gpu_id,
                                nombre=nombre,
                                utilizacion_porcentaje=utilizacion,
                                memoria_usada_mb=memoria_usada,
                                memoria_total_mb=memoria_total,
                                temperatura_celsius=temperatura,
                                energia_watts=energia,
                            )
                            metricas.append(metrica)
                            self._metricas.append(metrica)
            except Exception:
                pass
        return metricas

    def obtener_ultima_por_gpu(self, gpu_id: int) -> GPUMetric | None:
        """Devuelve la última métrica para una GPU específica."""
        for metrica in reversed(self._metricas):
            if metrica.gpu_id == gpu_id:
                return metrica
        return None

    def esta_disponible(self) -> bool:
        """Devuelve True si el monitoreo de GPU está disponible."""
        return self._disponible


__all__ = ["GPUMonitor", "GPUMetric"]
