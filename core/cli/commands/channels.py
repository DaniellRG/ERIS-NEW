"""
core/cli/commands/channels.py — Comando de conectores de canales.

Lista y configura conectores de canales de mensajería (Slack, Telegram, etc.).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ChannelsCommand(Command):
    name = "channels"
    description = "Gestionar conectores de canales de mensajería"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--conectar", help="Conectar a un servicio específico")
        return parser

    def run(self, args: Any) -> int:
        print("=== Conectores de Canales ===")
        print("  Slack, Telegram, Discord, WhatsApp, Matrix, IRC, XMPP, Email, Webhook")
        if args.conectar:
            print(f"Conectando a: {args.conectar}")
            print("  Use 'eris auth login <servicio>' para autenticar.")
        return 0


__all__ = ["ChannelsCommand"]
