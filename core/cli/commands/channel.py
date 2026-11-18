"""
core/cli/commands/channel.py — Comando de canales de mensajería.

Gestiona canales de mensajería conectados (Slack, Telegram, Discord, etc.).
"""

from __future__ import annotations

from typing import Any

from core.cli.main import Command


class ChannelCommand(Command):
    name = "channel"
    description = "Gestionar canales de mensajería"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        sub.add_parser("list", help="Listar canales conectados")
        return parser

    def run(self, args: Any) -> int:
        if args.action == "list":
            print("=== Canales de Mensajería ===")
            print("  (No hay canales conectados)")
            print("  Use 'eris channels' para ver conectores disponibles.")
            return 0
        print("Acción no reconocida.")
        return 1


__all__ = ["ChannelCommand"]
