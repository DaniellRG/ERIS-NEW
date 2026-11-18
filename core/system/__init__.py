"""
core/system/__init__.py — Orquestador de sistema para ERIS.

Modelo: OpenJarvis core/system/. Proporciona un orquestador que gestiona el
ciclo de vida de componentes del sistema (agentes, herramientas, conexiones,
servicios) y permite construir y desplegar configuraciones completas.

Incluye:
  * SystemBuilder: construye configuraciones de sistema
  * SystemCore: núcleo de ejecución y estado
  * Bundles: paquetes de configuración predefinidos
  * Protocols: definiciones de protocolos de comunicación
  * Orchestrator: gestiona el ciclo de vida de componentes

Uso típico:
    from core.system import SystemOrchestrator, SystemBuilder
    orchestrator = SystemOrchestrator()
    orchestrator.start()
    # ... ejecutar ...
    orchestrator.stop()
"""

from core.system.builder import SystemBuilder
from core.system.core import SystemCore
from core.system.bundles import SystemBundle, BundleRegistry
from core.system.protocols import Protocol, ProtocolRegistry
from core.system.orchestrator import SystemOrchestrator

__all__ = [
    "SystemBuilder",
    "SystemCore",
    "SystemBundle",
    "BundleRegistry",
    "Protocol",
    "ProtocolRegistry",
    "SystemOrchestrator",
]
