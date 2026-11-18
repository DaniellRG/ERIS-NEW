"""
deploy/ — Configuración de despliegue para ERIS.

Proporciona scripts y configuraciones para desplegar Eris en diferentes
entornos (local, Docker, CI/CD).

Estructura:
- deploy/docker/ - Archivos de Docker (Dockerfile, docker-compose.yml)
- deploy/scripts/ - Scripts de despliegue (deploy.sh, setup.sh)
- deploy/config/ - Archivos de configuración de despliegue

Uso típico:
    cd deploy
    docker-compose up -d
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class DeployConfig:
    """Configuración de despliegue de Eris."""

    app_name: str = "eris"
    version: str = "4.0.1"
    port: int = 8080
    host: str = "127.0.0.1"
    workers: int = 1
    log_level: str = "info"
    environment: str = "production"
    tls_enabled: bool = False
    tls_cert: Optional[str] = None
    tls_key: Optional[str] = None
    environment_variables: Dict[str, str] = field(default_factory=dict)

    def to_docker_env(self) -> Dict[str, str]:
        """Convierte a variables de entorno para Docker."""
        env = {
            "ERIS_APP_NAME": self.app_name,
            "ERIS_VERSION": self.version,
            "ERIS_PORT": str(self.port),
            "ERIS_HOST": self.host,
            "ERIS_WORKERS": str(self.workers),
            "ERIS_LOG_LEVEL": self.log_level,
            "ERIS_ENVIRONMENT": self.environment,
            "ERIS_TLS_ENABLED": str(self.tls_enabled).lower(),
        }
        if self.tls_cert:
            env["ERIS_TLS_CERT"] = self.tls_cert
        if self.tls_key:
            env["ERIS_TLS_KEY"] = self.tls_key
        env.update(self.environment_variables)
        return env


__all__ = ["DeployConfig"]
