"""
core/telemetry/energy_monitor.py — Monitoreo de energía del sistema.

Monitorea el consumo de energía de CPU, GPU y otros componentes del sistema.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class EnergyReading:
    """Una lectura de consumo de energía."""

    timestamp: float
    cpu_watts: float
    gpu_watts: float
    total_watts: float
    source: str = "estimated"


class EnergyMonitor:
    """
    Monitorea el consumo de energía del sistema.

    Intenta leer de sensores de hardware (RAPL, NVIDIA SMI, etc.).
    Si no están disponibles, usa estimaciones basadas en uso de CPU/GPU.
    """

    def __init__(self) -> None:
        self._readings: list[EnergyReading] = []
        self._sources_available: dict[str, bool] = self._detect_sources()

    def _detect_sources(self) -> dict[str, bool]:
        """Detecta qué fuentes de energía están disponibles."""
        sources = {
            "rapl": False,
            "nvidia_smi": False,
            "apple_smc": False,
            "amd_gpu": False,
        }
        try:
            import subprocess
            result = subprocess.run(["which", "nvidia-smi"], capture_output=True, text=True, timeout=5)
            sources["nvidia_smi"] = result.returncode == 0
        except Exception:
            pass
        return sources

    def leer_energia(self) -> EnergyReading:
        """Lee el consumo de energía actual."""
        import time

        cpu_watts = self._leer_cpu_watts()
        gpu_watts = self._leer_gpu_watts()
        total = cpu_watts + gpu_watts

        reading = EnergyReading(
            timestamp=time.time(),
            cpu_watts=cpu_watts,
            gpu_watts=gpu_watts,
            total_watts=total,
        )
        self._readings.append(reading)
        return reading

    def _leer_cpu_watts(self) -> float:
        """Lee el consumo de energía de la CPU."""
        try:
            import subprocess
            result = subprocess.run(
                ["cat", "/sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                energy_uj = int(result.stdout.strip())
                return energy_uj / 1_000_000  # Convertir a julios (estimación simplificada)
        except Exception:
            pass
        return 15.0  # Estimación por defecto

    def _leer_gpu_watts(self) -> float:
        """Lee el consumo de energía de la GPU."""
        if self._sources_available.get("nvidia_smi"):
            try:
                import subprocess
                result = subprocess.run(
                    ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5,
                )
                if result.returncode == 0:
                    return float(result.stdout.strip())
            except Exception:
                pass
        return 50.0  # Estimación por defecto

    def obtener_historial(self) -> list[EnergyReading]:
        """Devuelve todas las lecturas de energía registradas."""
        return list(self._readings)

    def obtener_promedio(self, ventana_segundos: int = 60) -> EnergyReading | None:
        """Devuelve el promedio de energía en una ventana de tiempo."""
        import time

        ahora = time.time()
        lecturas_recientes = [
            r for r in self._readings
            if ahora - r.timestamp <= ventana_segundos
        ]
        if not lecturas_recientes:
            return None

        cpu_prom = sum(r.cpu_watts for r in lecturas_recientes) / len(lecturas_recientes)
        gpu_prom = sum(r.gpu_watts for r in lecturas_recientes) / len(lecturas_recientes)

        return EnergyReading(
            timestamp=ahora,
            cpu_watts=cpu_prom,
            gpu_watts=gpu_prom,
            total_watts=cpu_prom + gpu_prom,
        )


__all__ = ["EnergyMonitor", "EnergyReading"]
