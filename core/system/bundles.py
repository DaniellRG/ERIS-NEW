"""
core/system/bundles.py — Bundles de configuración predefinidos.

Los bundles son paquetes de componentes y configuración que se pueden
aplicar al sistema para configuraciones comunes (básico, seguridad, voz,
etc.).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class SystemBundle:
    """Un bundle de configuración predefinido."""

    name: str
    description: str
    components: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)


class BundleRegistry:
    """Registro de bundles disponibles."""

    def __init__(self) -> None:
        self._bundles: dict[str, SystemBundle] = {}
        self._register_default_bundles()

    def _register_default_bundles(self) -> None:
        """Registra los bundles predeterminados de Eris."""
        self.register(SystemBundle(
            name="basic",
            description="Configuración básica de Eris",
            components=[
                ("controller", "core", {}),
                ("events", "event_bus", {}),
                ("tts", "voice", {"backend": "kokoro"}),
            ],
            config={"log_level": "INFO"},
        ))
        self.register(SystemBundle(
            name="security",
            description="Configuración con endurecimiento de seguridad",
            components=[
                ("permission_gate", "security", {"mode": "fail_closed"}),
                ("prompt_injection_scanner", "security", {}),
                ("guardrails", "security", {"mode": "warn"}),
            ],
            config={"security_level": "high"},
        ))
        self.register(SystemBundle(
            name="voice_full",
            description="Configuración completa de voz (STT + TTS)",
            components=[
                ("tts", "voice", {"backend": "voicebox"}),
                ("stt", "speech", {"backend": "faster_whisper", "language": "es"}),
            ],
            config={"voice_enabled": True},
        ))

    def register(self, bundle: SystemBundle) -> None:
        """Registra un bundle en el registro."""
        self._bundles[bundle.name] = bundle

    def get(self, name: str) -> SystemBundle | None:
        """Devuelve un bundle por su nombre."""
        return self._bundles.get(name)

    def list_bundles(self) -> list[str]:
        """Devuelve los nombres de todos los bundles registrados."""
        return list(self._bundles.keys())


__all__ = ["SystemBundle", "BundleRegistry"]
