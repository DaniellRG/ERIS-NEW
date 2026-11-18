"""
core/connectors/gmail.py — Conector de Gmail para ERIS.

Permite listar, leer y buscar mensajes de Gmail usando la API de Gmail
con OAuth2. Modelo: OpenJarvis connectors/ y preset morning-digest.
"""

from __future__ import annotations

from typing import Any

from core.connectors.oauth import OAuth2Connector


class GmailConnector(OAuth2Connector):
    """Conector de Gmail (Google Workspace / Gmail API)."""

    GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        token_path: str | None = None,
        auto_refresh: bool = True,
    ) -> None:
        super().__init__(
            name="gmail",
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            authorization_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            scope="https://www.googleapis.com/auth/gmail.readonly",
            token_path=token_path,
            auto_refresh=auto_refresh,
        )

    def list_messages(
        self,
        max_results: int = 10,
        query: str | None = None,
        user_id: str = "me",
    ) -> list[dict[str, Any]]:
        """Lista mensajes de Gmail."""
        params = {"maxResults": max_results}
        if query:
            params["q"] = query
        url = f"{self.GMAIL_API_BASE}/users/{user_id}/messages"
        data = self.request("GET", url, params=params) if False else self._get_with_params(url, params)
        return data.get("messages", []) if data else []

    def _get_with_params(self, url: str, params: dict[str, Any]) -> Any:
        """GET con parámetros de query (urllib no los maneja directamente en Request)."""
        from urllib.parse import urlencode
        full_url = f"{url}?{urlencode(params)}"
        return self.request("GET", full_url)

    def get_message(self, message_id: str, user_id: str = "me") -> dict[str, Any]:
        """Obtiene un mensaje de Gmail por su ID."""
        url = f"{self.GMAIL_API_BASE}/users/{user_id}/messages/{message_id}"
        return self.request("GET", url)

    def get_profile(self, user_id: str = "me") -> dict[str, Any]:
        """Obtiene el perfil del usuario de Gmail."""
        url = f"{self.GMAIL_API_BASE}/users/{user_id}/profile"
        return self.request("GET", url)


__all__ = ["GmailConnector"]
