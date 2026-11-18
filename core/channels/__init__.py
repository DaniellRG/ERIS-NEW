"""
core/channels/__init__.py — Canales de mensajería multi-plataforma para ERIS.

Proporciona conectores unificados para enviar y recibir mensajes a través de
múltiples plataformas de chat y comunicación: Slack, Telegram, Discord,
WhatsApp, Matrix, IRC, XMPP, email, webhook, etc.

Modelo: OpenJarvis core/channels/. Cada conector implementa la interfaz común
de ChannelConnector con send_message, receive_messages e is_authenticated.

Uso típico:
    from core.channels import SlackChannel, TelegramChannel
    slack = SlackChannel(token="xoxb-...")
    slack.send_message("Canal general", "Hola desde Eris")
"""

from core.channels.base import ChannelConnector, ChannelMessage, ChannelError
from core.channels.slack import SlackChannel
from core.channels.telegram import TelegramChannel
from core.channels.discord import DiscordChannel
from core.channels.whatsapp import WhatsAppChannel
from core.channels.matrix import MatrixChannel
from core.channels.irc import IRCChannel
from core.channels.xmpp import XMPPChannel
from core.channels.email import EmailChannel
from core.channels.webhook import WebhookChannel

__all__ = [
    "ChannelConnector",
    "ChannelMessage",
    "ChannelError",
    "SlackChannel",
    "TelegramChannel",
    "DiscordChannel",
    "WhatsAppChannel",
    "MatrixChannel",
    "IRCChannel",
    "XMPPChannel",
    "EmailChannel",
    "WebhookChannel",
]
