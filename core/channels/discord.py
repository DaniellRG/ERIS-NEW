"""
core/channels/discord.py — Conector de Discord para ERIS.

Permite enviar mensajes a Discord usando la API de Discord (REST).
Requiere un token de bot de Discord.

Uso típico:
    from core.channels import DiscordChannel
    discord = DiscordChannel(token="MTIz...TuTokenDeBot...")
    discord.authenticate()
    discord.send_message("123456789012345678", "Hola desde Eris en Discord")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class DiscordChannel(ChannelConnector):
    """Conector de Discord usando la REST API."""

    def __init__(
        self,
        name: str = "discord",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)

    API_BASE = "https://discord.com/api/v10"

    def authenticate(self) -> bool:
        """Verifica el token llamando a /users/@me."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/users/@me",
                headers={"Authorization": f"Bot {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("id"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a un canal de Discord."""
        if not self._authenticated:
            raise ChannelError("Discord no está autenticado. Llama a authenticate() primero.")

        data = json.dumps({"content": text}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.API_BASE}/channels/{channel_id}/messages",
            data=data,
            headers={
                "Authorization": f"Bot {self.token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            return result.get("id", "")
        except Exception as exc:
            raise ChannelError(f"Error enviando a Discord: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes recientes de un canal (requiere gestionar canal específico)."""
        if not self._authenticated:
            return []
        # Discord no tiene un "get all messages" global simple; devolver vacío por defecto.
        return []


__all__ = ["DiscordChannel"]
