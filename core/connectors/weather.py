"""
core/connectors/weather.py — Conector de clima para ERIS.

Obtiene información meteorológica usando OpenWeatherMap API.
Requiere una API key de OpenWeatherMap.

Uso típico:
    from core.connectors import WeatherConnector
    weather = WeatherConnector(api_key="...")
    docs = weather.fetch(limit=10)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class WeatherConnector(DataConnector):
    """Conector de OpenWeatherMap API."""

    API_BASE = "https://api.openweathermap.org/data/2.5"

    def __init__(
        self,
        name: str = "weather",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.api_key = token or self.config.get("api_key", "")
        self.city = self.config.get("city", "Buenos Aires")

    def authenticate(self) -> bool:
        """Verifica la API key llamando al endpoint de clima."""
        if not self.api_key:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/weather?q={self.city}&appid={self.api_key}",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = data.get("cod") == 200
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def fetch(
        self,
        limit: int = 10,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        """Obtiene el clima actual de la ciudad configurada."""
        if not self._authenticated:
            raise RuntimeError("Weather no está autenticado.")

        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/weather?q={self.city}&appid={self.api_key}&units=metric&lang=es",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            weather = data.get("weather", [{}])[0]
            main = data.get("main", {})
            documents.append(
                Document(
                    doc_id=f"weather:{self.city}:{int(datetime.utcnow().timestamp())}",
                    source="weather",
                    title=f"Clima en {self.city}",
                    content=f"{weather.get('description', '')}. Temperatura: {main.get('temp', '')}°C, Humedad: {main.get('humidity', '')}%",
                    url=f"https://openweathermap.org/city/{data.get('id', '')}",
                    created_at=datetime.utcnow(),
                    metadata={"city": self.city, "temperature": main.get("temp"), "humidity": main.get("humidity")},
                )
            )
        except Exception:
            pass

        return documents

    def sync(self) -> ConnectorResult:
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(success=True, items_processed=len(docs), items_added=len(docs), data=docs)
        except Exception as exc:
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["WeatherConnector"]
