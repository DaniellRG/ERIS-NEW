"""
core/telemetry/energy_rapl.py — Monitoreo de energía vía RAPL (Intel).

Lee el consumo de energía de CPUs Intel a través de la interfaz RAPL
(Running Average Power Limit) en Linux.
"""

from __future__ import annotations

from typing import Any


class EnergyRAPL:
    """Monitorea energía vía RAPL (Intel CPUs en Linux)."""

    def __init__(self) -> None:
        self._disponible = self._detectar_rapl()

    def _detectar_rapl(self) -> bool:
        """Detecta si RAPL está disponible en el sistema."""
        try:
            import os
            return os.path.exists("/sys/class/powercap/intel-rapl")
        except Exception:
            return False

    def leer_energia(self) -> float | None:
        """Lee el consumo de energía de la CPU en vatios."""
        if not self._disponible:
            return None
        try:
            with open("/sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj", "r") as f:
                energia_uj = int(f.read().strip())
            return energia_uj / 1_000_000  # Convertir microjulios a julios
        except Exception:
            return None

    def esta_disponible(self) -> bool:
        """Devuelve True si RAPL está disponible."""
        return self._disponible


__all__ = ["EnergyRAPL"]
