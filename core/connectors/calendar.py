"""
core/connectors/calendar.py — Conector de Google Calendar para ERIS.

Permite listar eventos del calendario usando la API de Google Calendar
con OAuth2. Modelo: OpenJarvis connectors/ y preset morning-digest.
"""

from __future__ import annotations

from typing import Any

from core.connectors.oauth import OAuth2Connector


class CalendarConnector(OAuth2Connector):
    """Conector de Google Calendar."""

    CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        token_path: str | None = None,
        auto_refresh: bool = True,
    ) -> None:
        super().__init__(
            name="calendar",
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            authorization_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            scope="https://www.googleapis.com/auth/calendar.readonly",
            token_path=token_path,
            auto_refresh=auto_refresh,
        )

    def list_events(
        self,
        calendar_id: str = "primary",
        max_results: int = 10,
        time_min: str | None = None,
        time_max: str | None = None,
        query: str | None = None,
    ) -> list[dict[str, Any]]:
        """Lista eventos del calendario."""
        from urllib.parse import urlencode

        params = {
            "maxResults": max_results,
            "singleEvents": "true",
            "orderBy": "startTime",
        }
        if time_min:
            params["timeMin"] = time_min
        if time_max:
            params["timeMax"] = time_max
        if query:
            params["q"] = query

        url = f"{self.CALENDAR_API_BASE}/calendars/{calendar_id}/events?{urlencode(params)}"
        data = self.request("GET", url)
        return data.get("items", []) if data else []

    def get_calendar_list(self) -> list[dict[str, Any]]:
        """Obtiene la lista de calendarios del usuario."""
        url = f"{self.CALENDAR_API_BASE}/users/me/calendarList"
        data = self.request("GET", url)
        return data.get("items", []) if data else []


__all__ = ["CalendarConnector"]
