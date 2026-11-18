"""
core/channels/whatsapp.py — Conector de WhatsApp para ERIS.

Permite enviar mensajes de WhatsApp usando la API de WhatsApp Business o
una conexión puente (ej. WhatsApp Web / Baileys). Requiere configuración
de endpoint y token.

Uso típico:
    from core.channels import WhatsAppChannel
    wa = WhatsAppChannel(endpoint="http://localhost:3000", token="tu_token")
    wa.send_message("+5491123456789", "Hola desde Eris en WhatsApp")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class WhatsAppChannel(ChannelConnector):
    """Conector de WhatsApp Business API o puente personalizado."""

    def __init__(
        self,
        name: str = "whatsapp",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.endpoint = self.config.get("endpoint", "http://localhost:3000")

    def authenticate(self) -> bool:
        """Verifica conectividad con el puente de WhatsApp."""
        try:
            req = urllib.request.Request(f"{self.endpoint}/health")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("status") == "ok")
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje de WhatsApp a un número de teléfono."""
        if not self._authenticated:
            raise ChannelError("WhatsApp no está autenticado. Llama a authenticate() primero.")

        data = json.dumps(
            {"phone": channel_id, "message": text}
        ).encode("utf-8")
        req = urllib.request.Request(
            f"{self.endpoint}/send",
            data=data,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            return str(result.get("messageId", ""))
        except Exception as exc:
            raise ChannelError(f"Error enviando a WhatsApp: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes entrantes del puente de WhatsApp."""
        if not self._authenticated:
            return []
        try:
            req = urllib.request.Request(f"{self.endpoint}/messages?limit=20")
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            messages: list[ChannelMessage] = []
            for m in data.get("messages", []):
                messages.append(
                    ChannelMessage(
                        channel_id=m.get("from", ""),
                        user_id=m.get("from", ""),
                        text=m.get("body", ""),
                        timestamp=float(m.get("timestamp", 0)),
                        message_id=m.get("id", ""),
                    )
                )
            return messages
        except Exception:
            return []


__all__ = ["WhatsAppChannel"]
