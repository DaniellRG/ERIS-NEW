"""
core/channels/email.py — Conector de email para ERIS.

Permite enviar emails usando SMTP. Requiere credenciales de una cuenta de email.

Uso típico:
    from core.channels import EmailChannel
    email = EmailChannel(smtp_host="smtp.gmail.com", smtp_port=587, username="tu@gmail.com", password="tu_password")
    email.send_message("destinatario@ejemplo.com", "Asunto", "Hola desde Eris por email")
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class EmailChannel(ChannelConnector):
    """Conector de email usando SMTP."""

    def __init__(
        self,
        name: str = "email",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.smtp_host = self.config.get("smtp_host", "localhost")
        self.smtp_port = int(self.config.get("smtp_port", 587))
        self.username = self.config.get("username", "")
        self.password = self.config.get("password", "")
        self.use_tls = self.config.get("use_tls", True)

    def authenticate(self) -> bool:
        """Verifica credenciales de SMTP intentando login."""
        if not self.username or not self.password:
            self._authenticated = False
            return False
        try:
            server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=10)
            if self.use_tls:
                server.starttls()
            server.login(self.username, self.password)
            server.quit()
            self._authenticated = True
            return True
        except Exception:
            self._authenticated = False
            return False

    def send_message(self, channel_id: str, text: str) -> str:
        """
        Envía un email.

        channel_id: destinatario (email)
        text: puede incluir "Asunto\n\nCuerpo" o solo el cuerpo
        """
        if not self._authenticated:
            raise ChannelError("Email no está autenticado. Llama a authenticate() primero.")

        # Permitir asunto opcional en el texto
        lines = text.split("\n", 1)
        subject = lines[0] if len(lines) > 1 else "Mensaje de Eris"
        body = lines[1] if len(lines) > 1 else text

        msg = EmailMessage()
        msg["From"] = self.username
        msg["To"] = channel_id
        msg["Subject"] = subject
        msg.set_content(body)

        try:
            server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15)
            if self.use_tls:
                server.starttls()
            server.login(self.username, self.password)
            server.send_message(msg)
            server.quit()
            return channel_id
        except Exception as exc:
            raise ChannelError(f"Error enviando email: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """El email es un canal saliente; no hay recepción implementada."""
        return []


__all__ = ["EmailChannel"]
