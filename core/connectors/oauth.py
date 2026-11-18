"""
core/connectors/oauth.py — Conector base OAuth2 para ERIS.

Modelo: OpenJarvis connectors/ y presets (morning-digest usa Gmail/Calendar
con OAuth). Implementa el flujo Authorization Code de OAuth2:

  1. get_authorization_url() → URL para que el usuario autorice
  2. exchange_code_for_token(code) → intercambia el code por un access token
  3. El token se guarda y se refresca automáticamente cuando expira
"""

from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request
from typing import Any

from core.connectors.base import Connector, ConnectorError, ConnectorToken


class OAuth2Connector(Connector):
    """Conector base para servicios que usan OAuth2 Authorization Code flow.

    Parámetros:
        name: nombre del conector
        client_id: ID de cliente OAuth2
        client_secret: secreto de cliente OAuth2
        redirect_uri: URI de redirección registrada en el proveedor
        authorization_url: URL de autorización del proveedor
        token_url: URL para obtener tokens del proveedor
        scope: scopes solicitados (separados por espacio)
        token_path: ruta para guardar el token (JSON)
    """

    def __init__(
        self,
        name: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        authorization_url: str,
        token_url: str,
        scope: str = "",
        token_path: str | None = None,
        auto_refresh: bool = True,
    ) -> None:
        super().__init__(name=name, token_path=token_path, auto_refresh=auto_refresh)
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.authorization_url = authorization_url
        self.token_url = token_url
        self.scope = scope

    def get_authorization_url(self, state: str | None = None) -> str:
        """Devuelve la URL de autorización para que el usuario conceda acceso."""
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.scope,
            "response_type": "code",
            "access_type": "offline",
            "prompt": "consent",
        }
        if state:
            params["state"] = state
        return f"{self.authorization_url}?{urllib.parse.urlencode(params)}"

    def exchange_code_for_token(self, code: str) -> ConnectorToken:
        """Intercambia un authorization code por un access token."""
        data = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": self.redirect_uri,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.token_url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            raise ConnectorError(f"Error intercambiando code por token: {e}")

        if "error" in body:
            raise ConnectorError(f"Error OAuth2: {body.get('error')} - {body.get('error_description', '')}")

        token = ConnectorToken(
            access_token=body["access_token"],
            refresh_token=body.get("refresh_token"),
            expires_at=time.time() + int(body.get("expires_in", 3600)),
            token_type=body.get("token_type", "Bearer"),
            scope=body.get("scope", ""),
        )
        self.set_token(token)
        return token

    def _refresh_token(self) -> None:
        """Refresca el access token usando el refresh token."""
        if not self._token or not self._token.refresh_token:
            raise ConnectorError("No hay refresh token disponible para renovar")
        data = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self._token.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            self.token_url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            raise ConnectorError(f"Error refrescando token: {e}")

        if "error" in body:
            raise ConnectorError(f"Error refrescando token: {body.get('error')} - {body.get('error_description', '')}")

        token = ConnectorToken(
            access_token=body["access_token"],
            refresh_token=body.get("refresh_token", self._token.refresh_token),
            expires_at=time.time() + int(body.get("expires_in", 3600)),
            token_type=body.get("token_type", "Bearer"),
            scope=body.get("scope", self.scope),
        )
        self.set_token(token)

    def _auth_headers(self) -> dict[str, str]:
        token = self.get_token()
        if not token:
            raise ConnectorError("No hay token de autenticación. Llame a authenticate() primero.")
        return {"Authorization": f"{token.token_type} {token.access_token}"}

    def request(
        self,
        method: str,
        url: str,
        **kwargs: Any,
    ) -> Any:
        """Hace una petición autenticada al servicio externo."""
        headers = kwargs.pop("headers", {})
        headers.update(self._auth_headers())
        data = kwargs.pop("data", None)
        if data is not None and isinstance(data, (dict, list)):
            data = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            url,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                content_type = resp.headers.get("Content-Type", "")
                if "application/json" in content_type:
                    return json.loads(body)
                return body
        except Exception as e:
            raise ConnectorError(f"Error en petición {method} {url}: {e}")

    def authenticate(self) -> ConnectorToken:
        """OAuth2 no tiene autenticación síncrona directa. Usa get_authorization_url() y exchange_code_for_token()."""
        raise ConnectorError(
            "OAuth2 requiere flujo de authorization code. Use get_authorization_url() y exchange_code_for_token()."
        )


import time  # noqa: E402  (necesario para expires_at en exchange_code_for_token)

__all__ = ["OAuth2Connector"]
