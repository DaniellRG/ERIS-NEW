"""
core/channels/slack.py — Conector de Slack para ERIS.

Permite enviar y recibir mensajes de Slack usando la API de Slack (Web API).
Requiere un token de bot de Slack (xoxb-...).

Uso típico:
    from core.channels import SlackChannel
    slack = SlackChannel(token="xoxb-TU_TOKEN")
    slack.authenticate()
    slack.send_message("C01ABCD2EFG", "Hola desde Eris en Slack")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class SlackChannel(ChannelConnector):
    """Conector de Slack usando la Web API."""

    def __init__(
        self,
        name: str = "slack",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)

    API_BASE = "https://slack.com/api"

    def authenticate(self) -> bool:
        """Verifica el token llamando a auth.test."""
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/auth.test",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("ok"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a un canal o usuario de Slack."""
        if not self._authenticated:
            raise ChannelError("Slack no está autenticado. Llama a authenticate() primero.")

        data = json.dumps({"channel": channel_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.API_BASE}/chat.postMessage",
            data=data,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            if not result.get("ok"):
                raise ChannelError(f"Error enviando mensaje a Slack: {result.get('error')}")
            return result.get("message", {}).get("ts", "")
        except ChannelError:
            raise
        except Exception as exc:
            raise ChannelError(f"Error de red enviando a Slack: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes recientes de los canales del bot (vía conversations.list + history)."""
        if not self._authenticated:
            return []

        messages: list[ChannelMessage] = []
        try:
            # Obtener lista de canales
            req = urllib.request.Request(
                f"{self.API_BASE}/conversations.list?types=public_channel,private_channel,im",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            if not data.get("ok"):
                return []

            for channel in data.get("channels", [])[:5]:  # limitar a 5 canales
                channel_id = channel.get("id")
                hist_req = urllib.request.Request(
                    f"{self.API_BASE}/conversations.history?channel={channel_id}&limit=10",
                    headers={"Authorization": f"Bearer {self.token}"},
                )
                with urllib.request.urlopen(hist_req, timeout=15) as hist_resp:
                    hist = json.loads(hist_resp.read().decode("utf-8"))

                for msg in hist.get("messages", []):
                    messages.append(
                        ChannelMessage(
                            channel_id=channel_id,
                            user_id=msg.get("user", ""),
                            text=msg.get("text", ""),
                            timestamp=float(msg.get("ts", 0)),
                            message_id=msg.get("ts", ""),
                            metadata={"channel_name": channel.get("name", "")},
                        )
                    )
        except Exception:
            # Fallar silenciosamente en receive_messages para no romper el flujo
            pass

        return messages


__all__ = ["SlackChannel"]
