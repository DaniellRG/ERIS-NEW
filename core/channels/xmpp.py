"""
core/channels/xmpp.py — Conector de XMPP para ERIS.

Permite conectar a servidores XMPP (Jabber), unirse a salas de chat grupal
(MUC) y enviar/recibir mensajes. Usa sockets TCP directamente.

Uso típico:
    from core.channels import XMPPChannel
    xmpp = XMPPChannel(jid="eris@conference.jabber.org", password="tu_password")
    xmpp.send_message("sala@conference.jabber.org", "Hola desde Eris en XMPP")
"""

from __future__ import annotations

import socket
import threading
import time
import xml.etree.ElementTree as ET
from typing import Any, Optional

from core.channels.base import ChannelConnector, ChannelError, ChannelMessage


class XMPPChannel(ChannelConnector):
    """Conector de XMPP basado en sockets TCP y XML."""

    def __init__(
        self,
        name: str = "xmpp",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, token=token, config=config)
        self.jid = self.config.get("jid", "eris@jabber.org")
        self.password = self.config.get("password", "")
        self.server = self.config.get("server", "jabber.org")
        self.port = int(self.config.get("port", 5222))
        self.resource = self.config.get("resource", "eris")
        self._socket: Optional[socket.socket] = None
        self._pending_messages: list[ChannelMessage] = []
        self._lock = threading.Lock()
        self._reader_thread: Optional[threading.Thread] = None
        self._running = False

    def authenticate(self) -> bool:
        """Conecta al servidor XMPP, hace bind de recursos y autenticación SASL."""
        try:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._socket.settimeout(10)
            self._socket.connect((self.server, self.port))
            # Stream opening
            self._send_raw(
                f'<?xml version=\'1.0\'?><stream:stream to="{self.server}" '
                f'xmlns="jabber:client" xmlns:stream="http://etherx.jabber.org/streams" version="1.0">'
            )
            time.sleep(0.5)
            # SASL auth (plain)
            import base64
            auth_str = f"\0{self.jid}\0{self.password}"
            b64 = base64.b64encode(auth_str.encode("utf-8")).decode("ascii")
            self._send_raw(f'<auth xmlns="urn:ietf:params:xml:ns:xmpp-sasl" mechanism="PLAIN">{b64}</auth>')
            time.sleep(0.5)
            self._send_raw(
                f'<iq type="set" id="bind_1"><bind xmlns="urn:ietf:params:xml:ns:xmpp-bind"><resource>{self.resource}</resource></bind></iq>'
            )
            time.sleep(0.5)
            self._send_raw('<presence xmlns="jabber:client"><show>chat</show><status>Eris XMPP Bot</status></presence>')
            self._running = True
            self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
            self._reader_thread.start()
            self._authenticated = True
            return True
        except Exception:
            self._authenticated = False
            return False

    def _send_raw(self, text: str) -> None:
        if self._socket:
            self._socket.sendall(text.encode("utf-8"))

    def _reader_loop(self) -> None:
        buffer = ""
        while self._running and self._socket:
            try:
                data = self._socket.recv(4096).decode("utf-8", errors="replace")
                if not data:
                    break
                buffer += data
                # Procesar XML stanzas completas
                while True:
                    stanza, buffer = self._extract_stanza(buffer)
                    if stanza is None:
                        break
                    self._parse_xmpp_stanza(stanza)
            except Exception:
                break
        self._running = False

    def _extract_stanza(self, buffer: str) -> tuple[Optional[str], str]:
        """Extrae una stanza XML completa del buffer."""
        depth = 0
        start = -1
        for i, ch in enumerate(buffer):
            if ch == "<":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == ">":
                depth -= 1
                if depth == 0 and start >= 0:
                    stanza = buffer[start:i + 1]
                    return stanza, buffer[i + 1:]
        return None, buffer

    def _parse_xmpp_stanza(self, stanza: str) -> None:
        try:
            root = ET.fromstring(stanza)
        except ET.ParseError:
            return
        tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag
        if tag == "message":
            frm = root.get("from", "")
            body_el = root.find("{jabber:client}body")
            text = body_el.text if body_el is not None else ""
            with self._lock:
                self._pending_messages.append(
                    ChannelMessage(
                        channel_id=frm,
                        user_id=frm.split("/")[0],
                        text=text or "",
                        timestamp=time.time(),
                    )
                )
        elif tag == "iq":
            # Responder a IQ para mantener la sesión
            iq_id = root.get("id", "")
            if iq_id:
                self._send_raw(f'<iq type="result" id="{iq_id}" xmlns="jabber:client"/>')

    def send_message(self, channel_id: str, text: str) -> str:
        """Envía un mensaje XMPP a un JID o sala MUC."""
        if not self._authenticated:
            raise ChannelError("XMPP no está autenticado. Llama a authenticate() primero.")
        try:
            msg = (
                f'<message to="{channel_id}" type="chat" xmlns="jabber:client">'
                f'<body>{text}</body></message>'
            )
            self._send_raw(msg)
            return channel_id
        except Exception as exc:
            raise ChannelError(f"Error enviando a XMPP: {exc}")

    def receive_messages(self) -> list[ChannelMessage]:
        """Devuelve y limpia los mensajes pendientes recibidos."""
        with self._lock:
            msgs = list(self._pending_messages)
            self._pending_messages.clear()
        return msgs

    def close(self) -> None:
        """Desconecta del servidor XMPP."""
        self._running = False
        if self._socket:
            try:
                self._send_raw("</stream:stream>")
            except Exception:
                pass
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None


__all__ = ["XMPPChannel"]
