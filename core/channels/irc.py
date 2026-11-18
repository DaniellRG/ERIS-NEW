"""
core/channels/irc.py — Conector de IRC para ERIS.

Permite conectar a redes IRC, unirse a canales y enviar/recibir mensajes.
Usa sockets TCP directamente (no depende de librerías externas).

Uso típico:
    from core.channels import IRCChannel
    irc = IRCChannel(server="irc.libera.chat", port=6667, nickname="ErisBot")
    irc.authenticate()
    irc.send_message("#eris", "Hola desde Eris en IRC")
"""

from __future__ import annotations

import socket
import threading
import time
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class IRCChannel(ChannelConnector):
    """Conector de IRC basado en sockets TCP."""

    def __init__(
        self,
        name: str = "irc",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.server = self.config.get("server", "irc.libera.chat")
        self.port = int(self.config.get("port", 6667))
        self.nickname = self.config.get("nickname", "ErisBot")
        self.channel = self.config.get("channel", "#eris")
        self._socket: Optional[socket.socket] = None
        self._pending_messages: list[ChannelMessage] = []
        self._lock = threading.Lock()
        self._reader_thread: Optional[threading.Thread] = None
        self._running = False

    def authenticate(self) -> bool:
        """Conecta al servidor IRC, se une al canal y configura el lector."""
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.settimeout(10)
            self._socket.connect((self.server, self.port))
            self._send_raw(f"NICK {self.nickname}")
            self._send_raw(f"USER {self.nickname} 0 * :Eris IRC Bot")
            time.sleep(1)
            self._send_raw(f"JOIN {self.channel}")
            self._running = True
            self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
            self._reader_thread.start()
            self._authenticated = True
            return True
        except Exception:
            self._authenticated = False
            return False

    def _send_raw(self, line: str) -> None:
        if self._socket:
            self._socket.sendall((line + "\r\n").encode("utf-8", errors="replace"))

    def _reader_loop(self) -> None:
        buffer = ""
        while self._running and self._socket:
            try:
                data = self._socket.recv(4096).decode("utf-8", errors="replace")
                if not data:
                    break
                buffer += data
                while "\r\n" in buffer:
                    line, buffer = buffer.split("\r\n", 1)
                    self._parse_irc_line(line)
            except Exception:
                break
        self._running = False

    def _parse_irc_line(self, line: str) -> None:
        # Manejo PING
        if line.startswith("PING "):
            self._send_raw(f"PONG {line[5:]}")
            return
        # Parsear PRIVMSG: :nick!user@host PRIVMSG #canal :texto
        if " PRIVMSG " in line:
            try:
                prefix = line.split(" PRIVMSG ")[0]
                user = prefix.lstrip(":").split("!")[0]
                rest = line.split(" PRIVMSG ", 1)[1]
                target, _, text = rest.partition(" :")
                with self._lock:
                    self._pending_messages.append(
                        ChannelMessage(
                            channel_id=target,
                            user_id=user,
                            text=text,
                            timestamp=time.time(),
                        )
                    )
            except Exception:
                pass

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje a un canal o usuario de IRC."""
        if not self._authenticated:
            raise ChannelError("IRC no está autenticado. Llama a authenticate() primero.")
        try:
            self._send_raw(f"PRIVMSG {channel_id} :{text}")
            return channel_id
        except Exception as exc:
            raise ChannelError(f"Error enviando a IRC: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Devuelve y limpia los mensajes pendientes recibidos."""
        with self._lock:
            msgs = list(self._pending_messages)
            self._pending_messages.clear()
        return msgs

    def close(self) -> None:
        """Desconecta del servidor IRC."""
        self._running = False
        if self._socket:
            try:
                self._send_raw("QUIT :Eris bot shutting down")
            except Exception:
                pass
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None


__all__ = ["IRCChannel"]
