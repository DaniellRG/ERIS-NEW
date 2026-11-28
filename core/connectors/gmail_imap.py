"""
core/connectors/gmail_imap.py — Conector de Gmail IMAP para ERIS.

Obtiene emails de Gmail usando IMAP.
Requiere credenciales de cuenta de Gmail y contraseña de aplicación.

Uso típico:
    from core.connectors import GmailIMAPConnector
    gmail = GmailIMAPConnector(email="usuario@gmail.com", password="contraseña_de_app")
    gmail.authenticate()
    docs = gmail.fetch(limit=50)
"""

from __future__ import annotations

import imaplib
import email
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class GmailIMAPConnector(DataConnector):
    """Conector de Gmail via IMAP."""

    def __init__(
        self,
        name: str = "gmail_imap",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.email = self.config.get("email", "")
        self.password = self.config.get("password", "")
        self.imap_server = self.config.get("imap_server", "imap.gmail.com")

    def authenticate(self) -> bool:
        if not self.email or not self.password:
            self._authenticated = False
            return False
        try:
            self._imap = imaplib.IMAP4_SSL(self.imap_server)
            self._imap.login(self.email, self.password)
            self._authenticated = True
            return True
        except Exception:
            self._authenticated = False
            return False

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        if not self._authenticated:
            raise RuntimeError("Gmail IMAP no está autenticado.")
        documents: list[Document] = []
        try:
            self._imap.select("INBOX")
            _, messages = self._imap.search(None, "ALL")
            for num in messages[0].split()[-limit:]:
                _, data = self._imap.fetch(num, "(RFC822)")
                msg = email.message_from_bytes(data[0][1])
                subject = msg.get("subject", "Sin asunto")
                from_ = msg.get("from", "Desconocido")
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                            break
                else:
                    body = msg.get_payload(decode=True).decode("utf-8", errors="replace")
                documents.append(
                    Document(
                        doc_id=f"gmail_imap:{num.decode()}",
                        source="gmail_imap",
                        title=subject,
                        content=f"De: {from_}\n{body[:1000]}",
                        created_at=datetime.utcnow(),
                        metadata={"from": from_},
                    )
                )
        except Exception:
            pass
        return documents

    def sync(self) -> ConnectorResult:
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(success=True, items_processed=len(docs), items_added=len(docs), data=docs)
        except Exception as exc:
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["GmailIMAPConnector"]
