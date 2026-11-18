"""
core/telemetry/energy_amd.py — Monitoreo de energía de GPUs AMD.

Lee el consumo de energía de GPUs AMD a través de interfaces del sistema.
"""

from __future__ import annotations

from typing import Any


class EnergyAMD:
    """Monitorea energía de GPUs AMD."""

    def __init__(self) -> None:
        self._disponible = self._detectar_amd()

    def _detectar_amd(self) -> bool:
        """Detecta si hay una GPU AMD disponible."""
        try:
            import subprocess
            result = subprocess.run(
                ["which", "rocm-smi"], capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def leer_energia(self) -> float | None:
        """Lee el consumo de energía de la GPU AMD en vatios."""
        if not self._disponible:
            return None
        try:
            import subprocess
            result = subprocess.run(
                ["rocm-smi", "--showpower", "--csv"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                lineas = result.stdout.strip().split("\n")
                if len(lineas) > 1:
                    valores = [float(l.split(",")[-1]) for l in lineas[1:] if l.strip()]
                    if valores:
                        return sum(valores) / len(valores)
        except Exception:
            pass
        return None

    def esta_disponible(self) -> bool:
        """Devuelve True si el monitoreo de AMD está disponible."""
        return self._disponible


__all__ = ["EnergyAMD"]
