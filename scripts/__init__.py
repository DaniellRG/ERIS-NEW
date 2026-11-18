"""
scripts/ — Scripts de utilidad para ERIS.

Proporciona scripts de utilidad para desarrollo, pruebas y mantenimiento.

Estructura:
- scripts/ci_seed.py - Sembrar datos de prueba
- scripts/metrics_ssot.py - Métricas SSOT
- scripts/validate_tools.py - Validar sincronización de herramientas
- scripts/deploy.py - Script de despliegue

Uso típico:
    python scripts/ci_seed.py
    python scripts/metrics_ssot.py
    python scripts/validate_tools.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class ScriptInfo:
    """Información de un script de utilidad."""

    name: str
    description: str
    path: str
    arguments: List[str] = field(default_factory=list)
    example: str = ""


# Información de scripts disponibles
SCRIPTS: Dict[str, ScriptInfo] = {
    "ci_seed": ScriptInfo(
        name="ci_seed",
        description="Sembrar datos de prueba para clon fresco",
        path="scripts/ci_seed.py",
        example="python scripts/ci_seed.py",
    ),
    "metrics_ssot": ScriptInfo(
        name="metrics_ssot",
        description="Generar métricas SSOT (fuente única de verdad)",
        path="scripts/metrics_ssot.py",
        example="python scripts/metrics_ssot.py",
    ),
    "validate_tools": ScriptInfo(
        name="validate_tools",
        description="Validar sincronización de herramientas",
        path="scripts/validate_tools.py",
        example="python scripts/validate_tools.py",
    ),
    "deploy": ScriptInfo(
        name="deploy",
        description="Desplegar Eris",
        path="deploy/scripts/deploy.sh",
        arguments=["entorno", "versión"],
        example="./deploy.sh production 4.0.1",
    ),
}


def list_scripts() -> List[str]:
    """Devuelve los nombres de todos los scripts disponibles."""
    return list(SCRIPTS.keys())


def get_script_info(name: str) -> Optional[ScriptInfo]:
    """Devuelve la información de un script por su nombre."""
    return SCRIPTS.get(name)


__all__ = ["ScriptInfo", "SCRIPTS", "list_scripts", "get_script_info"]
