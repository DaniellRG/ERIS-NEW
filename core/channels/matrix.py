"""
core/channels/matrix.py — Conector de Matrix para ERIS.

Permite enviar y recibir mensajes de Matrix usando la API cliente-servidor de Matrix.
Requiere un access token y el homeserver URL.

Uso típico:
    from core.channels import MatrixChannel
    matrix = MatrixChannel(homeserver="https://matrix.org", token="tu_access_token")
    matrix.send_message("!sala:matrix.org", "Hola desde Eris en Matrix")
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class MatrixChannel(ChannelConnector):
    """Conector de Matrix usando la API cliente-servidor."""

    def __init__(
        self,
        name: str = "matrix",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.homeserver = self.config.get("homeserver", "https://matrix.org")

    def authenticate(self) -> bool:
        """Verifica el access token llamando a /account/whoami."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.homeserver}/_matrix/client/r0/account/whoami",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("user_id"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a una sala de Matrix."""
        if not self._authenticated:
            raise ChannelError("Matrix no está autenticado. Llama a authenticate() primero.")

        import time
        txn_id = str(int(time.time() * 1000))
        data = json.dumps({"msgtype": "m.text", "body": text}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.homeserver}/_matrix/client/r0/rooms/{channel_id}/send/m.room.message/{txn_id}",
            data=data,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            return result.get("event_id", "")
        except Exception as exc:
            raise ChannelError(f"Error enviando a Matrix: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes sincronizados de Matrix (/sync)."""
        if not self._authenticated:
            return []
        try:
            req = urllib.request.Request(
                f"{self.homeserver}/_matrix/client/r0/sync?timeout=0",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            messages: list[ChannelMessage] = []
            rooms = data.get("rooms", {}).get("join", {})
            for room_id, room_data in rooms.items():
                for event in room_data.get("timeline", {}).get("events", []):
                    if event.get("type") == "m.room.message":
                        messages.append(
                            ChannelMessage(
                                channel_id=room_id,
                                user_id=event.get("sender", ""),
                                text=event.get("content", {}).get("body", ""),
                                timestamp=float(event.get("origin_server_ts", 0)) / 1000.0,
                                message_id=event.get("event_id", ""),
                            )
                        )
            return messages
        except Exception:
            return []


__all__ = ["MatrixChannel"]
