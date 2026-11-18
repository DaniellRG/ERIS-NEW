"""
core/channels/base.py — Clase base para conectores de canales de mensajería.

Define la interfaz común que todos los conectores de canal deben implementar:
  * send_message(destino, texto) -> envía un mensaje
  * receive_messages() -> recibe mensajes entrantes
  * is_authenticated() -> verifica si el conector está autenticado
  * authenticate() -> realiza el flujo de autenticación
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class ChannelMessage:
    """Un mensaje de canal entrante o saliente."""

    channel_id: str
    user_id: str
    text: str
    timestamp: Optional[float] = None
    message_id: Optional[str] = None
    metadata: dict = field(default_factory=dict)


class ChannelError(Exception):
    """Error levantado por un conector de canal."""


class ChannelConnector:
    """
    Clase base para conectores de canales de mensajería.

    Subclases deben implementar:
        - send_message(channel_id, text) -> str (message_id)
        - receive_messages() -> list[ChannelMessage]
        - authenticate() -> bool
    """

    def __init__(
        self,
        name: str,
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        self.name = name
        self.token = token
        self.config = config or {}
        self._authenticated = False

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a un canal/usuario. Devuelve el message_id."""
        raise NotImplementedError

    def receive_messages(self) -> list[ChannelMessage]:
        """Recibe mensajes entrantes pendientes."""
        raise NotImplementedError

    def authenticate(self) -> bool:
        """Realiza el flujo de autenticación. Devuelve True si tuvo éxito."""
        raise NotImplementedError

    def is_authenticated(self) -> bool:
        """Devuelve True si el conector está autenticado."""
        return self._authenticated

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r})"


__all__ = ["ChannelConnector", "ChannelMessage", "ChannelError"]
