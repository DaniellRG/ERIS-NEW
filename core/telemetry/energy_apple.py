"""
core/telemetry/energy_apple.py — Monitoreo de energía de chips Apple Silicon.

Lee el consumo de energía de chips Apple M1/M2/M3 a través de powermetrics.
"""

from __future__ import annotations

from typing import Any


class EnergyApple:
    """Monitorea energía de chips Apple Silicon."""

    def __init__(self) -> None:
        self._disponible = self._detectar_apple()

    def _detectar_apple(self) -> bool:
        """Detecta si estamos en un Mac con chip Apple Silicon."""
        try:
            import subprocess
            result = subprocess.run(
                ["uname", "-m"], capture_output=True, text=True, timeout=5,
            )
            return "arm" in result.stdout.lower() and "darwin" in result.stdout.lower()
        except Exception:
            return False

    def leer_energia(self) -> float | None:
        """Lee el consumo de energía del chip Apple en vatios."""
        if not self._disponible:
            return None
        try:
            import subprocess
            result = subprocess.run(
                ["powermetrics", "--samplers", "cpu_power", "-n", "1"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                for linea in result.stdout.split("\n"):
                    if "CPU Power" in linea:
                        partes = linea.split(":")
                        if len(partes) > 1:
                            valor_str = partes[1].strip().replace(" W", "")
                            return float(valor_str)
        except Exception:
            pass
        return None

    def esta_disponible(self) -> bool:
        """Devuelve True si el monitoreo de Apple está disponible."""
        return self._disponible


__all__ = ["EnergyApple"]
