"""
core/channels/webhook.py — Conector de webhook para ERIS.

Permite enviar mensajes a un webhook HTTP (ej. Slack webhook, Discord webhook,
o cualquier endpoint que acepte JSON).

Uso típico:
    from core.channels import WebhookChannel
    wh = WebhookChannel(url="https://hooks.slack.com/services/...")
    wh.send_message("canal", "Hola desde Eris vía webhook")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class WebhookChannel(ChannelConnector):
    """Conector de webhook HTTP genérico."""

    def __init__(
        self,
        name: str = "webhook",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.url = self.config.get("url", "")

    def authenticate(self) -> bool:
        """Un webhook no requiere autenticación tradicional; verificar que la URL exista."""
        self._authenticated = bool(self.url)
        return self._authenticated

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un POST JSON al webhook."""
        if not self._authenticated:
            raise ChannelError("Webhook no configurado. Establece la URL en config.")

        payload = {"channel": channel_id, "text": text, "token": self.token or ""}
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8")
            return body[:200]
        except Exception as exc:
            raise ChannelError(f"Error enviando a webhook: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Los webhooks son unidireccionales; no hay recepción."""
        return []


__all__ = ["WebhookChannel"]
