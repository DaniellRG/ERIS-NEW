"""
core/connectors/__init__.py — Conectores de servicios externos para ERIS.

Modelo: OpenJarvis connectors/. Permite a Eris conectarse a servicios
externos (Gmail, Calendar, etc.) vía OAuth2 y APIs REST.

Uso típico:
    from core.connectors import GmailConnector, CalendarConnector
    gmail = GmailConnector(client_id=..., client_secret=..., redirect_uri=...)
    auth_url = gmail.get_authorization_url()
    # Usuario autoriza y regresa con un code
    token = gmail.exchange_code_for_token(code)
    mensajes = gmail.list_messages(max_results=10)
"""

from core.connectors.base import Connector, ConnectorError
from core.connectors.oauth import OAuth2Connector
from core.connectors.gmail import GmailConnector
from core.connectors.calendar import CalendarConnector

__all__ = [
    "Connector",
    "ConnectorError",
    "OAuth2Connector",
    "GmailConnector",
    "CalendarConnector",
]
