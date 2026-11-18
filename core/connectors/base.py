"""
core/connectors/base.py — Clase base para conectores de servicios externos.

Modelo: OpenJarvis connectors/. Define la interfaz común que todos los
conectores deben implementar: autenticación, solicitud de datos y manejo de
errores.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ConnectorError(Exception):
    """Error levantado por un conector al fallar una operación."""


@dataclass(slots=True)
class ConnectorToken:
    """Token de autenticación de un conector."""

    access_token: str
    refresh_token: str | None = None
    expires_at: float = 0.0  # timestamp de expiración
    token_type: str = "Bearer"
    scope: str = ""

    def is_expired(self, skew: int = 60) -> bool:
        """True si el token está expirado o está por expirar (con skew)."""
        return time.time() >= (self.expires_at - skew)

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "token_type": self.token_type,
            "scope": self.scope,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConnectorToken":
        return cls(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token"),
            expires_at=data.get("expires_at", 0.0),
            token_type=data.get("token_type", "Bearer"),
            scope=data.get("scope", ""),
        )


class Connector(ABC):
    """Clase base para conectores de servicios externos.

    Subclases deben implementar:
        - authenticate(): realizar el flujo de autenticación
        - request(method, url, **kwargs): hacer una petición autenticada
    """

    def __init__(
        self,
        name: str,
        token_path: str | None = None,
        auto_refresh: bool = True,
    ) -> None:
        self.name = name
        self._token_path = Path(token_path) if token_path else None
        self.auto_refresh = auto_refresh
        self._token: ConnectorToken | None = None
        self._load_token()

    # -- Token persistence --------------------------------------------------

    def _load_token(self) -> None:
        if self._token_path and self._token_path.exists():
            try:
                data = json.loads(self._token_path.read_text(encoding="utf-8"))
                self._token = ConnectorToken.from_dict(data)
            except Exception:
                self._token = None

    def _save_token(self) -> None:
        if self._token_path and self._token:
            self._token_path.parent.mkdir(parents=True, exist_ok=True)
            self._token_path.write_text(
                json.dumps(self._token.to_dict(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def set_token(self, token: ConnectorToken) -> None:
        """Establece el token de autenticación y lo persiste."""
        self._token = token
        self._save_token()

    def get_token(self) -> ConnectorToken | None:
        """Devuelve el token actual, refrescando si es necesario y auto_refresh está activo."""
        if not self._token:
            return None
        if self.auto_refresh and self._token.is_expired():
            self._refresh_token()
        return self._token

    @abstractmethod
    def authenticate(self) -> ConnectorToken:
        """Realiza el flujo de autenticación y devuelve el token."""
        raise NotImplementedError

    @abstractmethod
    def _refresh_token(self) -> None:
        """Refresca el token de acceso usando el refresh token."""
        raise NotImplementedError

    @abstractmethod
    def request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> Any:
        """Hace una petición autenticada al servicio externo."""
        raise NotImplementedError

    def is_authenticated(self) -> bool:
        """True si hay un token válido."""
        token = self.get_token()
        return token is not None and not token.is_expired()

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


__all__ = ["Connector", "ConnectorError", "ConnectorToken"]
