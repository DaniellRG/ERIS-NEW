"""
core/telemetry/energy_nvidia.py — Monitoreo de energía de GPUs NVIDIA.

Lee el consumo de energía de GPUs NVIDIA a través de nvidia-smi.
"""

from __future__ import annotations

from typing import Any


class EnergyNVIDIA:
    """Monitorea energía de GPUs NVIDIA."""

    def __init__(self) -> None:
        self._disponible = self._detectar_nvidia()

    def _detectar_nvidia(self) -> bool:
        """Detecta si hay una GPU NVIDIA disponible."""
        try:
            import subprocess
            result = subprocess.run(
                ["which", "nvidia-smi"], capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def leer_energia(self) -> float | None:
        """Lee el consumo de energía de la GPU NVIDIA en vatios."""
        if not self._disponible:
            return None
        try:
            import subprocess
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                valor = result.stdout.strip()
                if valor:
                    return float(valor)
        except Exception:
            pass
        return None

    def esta_disponible(self) -> bool:
        """Devuelve True si el monitoreo de NVIDIA está disponible."""
        return self._disponible


__all__ = ["EnergyNVIDIA"]
