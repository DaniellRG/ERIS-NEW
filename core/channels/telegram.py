"""
core/channels/telegram.py — Conector de Telegram para ERIS.

Permite enviar y recibir mensajes de Telegram usando la API de Bot de Telegram.
Requiere un token de bot de Telegram (obtenido de @BotFather).

Uso típico:
    from core.channels import TelegramChannel
    tg = TelegramChannel(token="123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11")
    tg.authenticate()
    tg.send_message("-1001234567890", "Hola desde Eris en Telegram")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class TelegramChannel(ChannelConnector):
    """Conector de Telegram Bot API."""

    def __init__(
        self,
        name: str = "telegram",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.api_base = f"https://api.telegram.org/bot{self.token}" if self.token else ""

    def authenticate(self) -> bool:
        """Verifica el token llamando a getMe."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(f"{self.api_base}/getMe")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("ok"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a un chat de Telegram (chat_id puede ser numérico o @username)."""
        if not self._authenticated:
            raise ChannelError("Telegram no está autenticado. Llama a authenticate() primero.")

        data = json.dumps({"chat_id": channel_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.api_base}/sendMessage",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            if not result.get("ok"):
                raise ChannelError(f"Error enviando mensaje a Telegram: {result.get('description')}")
            return str(result.get("result", {}).get("message_id", ""))
        except ChannelError:
            raise
        except Exception as exc:
            raise ChannelError(f"Error de red enviando a Telegram: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes pendientes usando getUpdates."""
        if not self._authenticated:
            return []

        messages: list[ChannelMessage] = []
        try:
            req = urllib.request.Request(f"{self.api_base}/getUpdates?limit=50&timeout=0")
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            if not data.get("ok"):
                return []

            for update in data.get("result", []):
                msg = update.get("message") or update.get("edited_message") or {}
                chat = msg.get("chat", {})
                messages.append(
                    ChannelMessage(
                        channel_id=str(chat.get("id", "")),
                        user_id=str(msg.get("from", {}).get("id", "")),
                        text=msg.get("text", ""),
                        timestamp=float(msg.get("date", 0)),
                        message_id=str(msg.get("message_id", "")),
                        metadata={"chat_type": chat.get("type", "")},
                    )
                )
        except Exception:
            pass

        return messages


__all__ = ["TelegramChannel"]
