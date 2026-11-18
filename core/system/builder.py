"""
core/system/builder.py — Constructor de configuraciones de sistema.

Permite construir configuraciones completas de Eris de forma declarativa,
registrando componentes, configurando bundles y definiendo protocolos.
"""

from __future__ import annotations

from typing import Any

from core.system.bundles import BundleRegistry
from core.system.core import SystemCore
from core.system.protocols import ProtocolRegistry


class SystemBuilder:
    """
    Constructor fluido de configuraciones de sistema.

    Permite construir una configuración de Eris paso a paso y luego
    inicializar el sistema con esa configuración.

    Uso típico:
        builder = SystemBuilder()
        builder.register_component("tts", "voice", {"backend": "voicebox"})
        builder.register_component("llm", "inference", {"model": "qwen3:8b"})
        builder.apply_bundle("basic_security")
        system = builder.build()
    """

    def __init__(self) -> None:
        self._core = SystemCore()
        self._bundles = BundleRegistry()
        self._protocols = ProtocolRegistry()
        self._config: dict[str, Any] = {}

    def register_component(
        self,
        name: str,
        component_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> "SystemBuilder":
        """Registra un componente en la configuración."""
        self._core.register_component(name, component_type, metadata)
        return self

    def set_config(self, key: str, value: Any) -> "SystemBuilder":
        """Establece un valor de configuración."""
        self._config[key] = value
        return self

    def apply_bundle(self, bundle_name: str) -> "SystemBuilder":
        """Aplica un bundle predefinido a la configuración."""
        bundle = self._bundles.get(bundle_name)
        if bundle:
            for comp_name, comp_type, metadata in bundle.components:
                self.register_component(comp_name, comp_type, metadata)
            for key, val in bundle.config.items():
                self.set_config(key, val)
        return self

    def register_protocol(self, name: str, version: str, handler: Any) -> "SystemBuilder":
        """Registra un protocolo de comunicación."""
        self._protocols.register(name, version, handler)
        return self

    def build(self) -> SystemCore:
        """Construye y devuelve el SystemCore configurado."""
        return self._core

    def get_config(self) -> dict[str, Any]:
        """Devuelve la configuración acumulada."""
        return dict(self._config)


__all__ = ["SystemBuilder"]
