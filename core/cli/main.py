"""
core/cli/main.py — CLI principal de ERIS.

Define el parser de argumentos y registra todos los subcomandos disponibles.
"""

from __future__ import annotations

import argparse
import sys
from typing import Optional

from core.cli.commands.doctor import DoctorCommand
from core.cli.commands.scan import ScanCommand
from core.cli.commands.chat import ChatCommand
from core.cli.commands.config import ConfigCommand
from core.cli.commands.auth import AuthCommand
from core.cli.commands.model import ModelCommand
from core.cli.commands.voice import VoiceCommand
from core.cli.commands.memory import MemoryCommand
from core.cli.commands.bench import BenchCommand
from core.cli.commands.telemetry import TelemetryCommand
from core.cli.commands.eval import EvalCommand
from core.cli.commands.scheduler import SchedulerCommand
from core.cli.commands.workflow import WorkflowCommand
from core.cli.commands.tool import ToolCommand
from core.cli.commands.channel import ChannelCommand
from core.cli.commands.channels import ChannelsCommand
from core.cli.commands.serve import ServeCommand
from core.cli.commands.host import HostCommand
from core.cli.commands.gateway import GatewayCommand
from core.cli.commands.operators import OperatorsCommand
from core.cli.commands.optimize import OptimizeCommand
from core.cli.commands.tunnel import TunnelCommand
from core.cli.commands.vault import VaultCommand
from core.cli.commands.registry import RegistryCommand
from core.cli.commands.self_update import SelfUpdateCommand
from core.cli.commands.quickstart import QuickstartCommand
from core.cli.commands.feedback import FeedbackCommand
from core.cli.commands.dashboard import DashboardCommand
from core.cli.commands.gui import GuiCommand
from core.cli.commands.init import InitCommand
from core.cli.commands.log_config import LogConfigCommand
from core.cli.commands.mine import MineCommand
from core.cli.commands.mine_cmd import MineCmdCommand
from core.cli.commands.pearl import PearlCommand
from core.cli.commands.connect import ConnectCommand


class Command:
    """Interfaz base para comandos del CLI."""

    name: str = ""
    description: str = ""

    def register(self, subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
        raise NotImplementedError

    def run(self, args: argparse.Namespace) -> int:
        raise NotImplementedError


class CLI:
    """CLI principal de Eris con 40+ subcomandos."""

    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}
        self._register_commands()

    def _register_commands(self) -> None:
        """Registra todos los comandos disponibles."""
        commands = [
            DoctorCommand(),
            ScanCommand(),
            ChatCommand(),
            ConfigCommand(),
            AuthCommand(),
            ModelCommand(),
            VoiceCommand(),
            MemoryCommand(),
            BenchCommand(),
            TelemetryCommand(),
            EvalCommand(),
            SchedulerCommand(),
            WorkflowCommand(),
            ToolCommand(),
            ChannelCommand(),
            ChannelsCommand(),
            ServeCommand(),
            HostCommand(),
            GatewayCommand(),
            OperatorsCommand(),
            OptimizeCommand(),
            TunnelCommand(),
            VaultCommand(),
            RegistryCommand(),
            SelfUpdateCommand(),
            QuickstartCommand(),
            FeedbackCommand(),
            DashboardCommand(),
            GuiCommand(),
            InitCommand(),
            LogConfigCommand(),
            MineCommand(),
            MineCmdCommand(),
            PearlCommand(),
            ConnectCommand(),
        ]
        for cmd in commands:
            self._commands[cmd.name] = cmd

    def create_parser(self) -> argparse.ArgumentParser:
        """Crea el parser de argumentos principal."""
        parser = argparse.ArgumentParser(
            prog="eris",
            description="ERIS - Asistente de escritorio agéntico (v4.0.1)",
        )
        subparsers = parser.add_subparsers(dest="command", help="Comandos disponibles")

        for name, cmd in self._commands.items():
            sub_parser = cmd.register(subparsers)
            sub_parser.set_defaults(command_name=name)

        return parser

    def run(self, args: Optional[list[str]] = None) -> int:
        """Ejecuta el CLI con los argumentos dados."""
        parser = self.create_parser()
        parsed = parser.parse_args(args)

        if not parsed.command:
            parser.print_help()
            return 1

        command_name = parsed.command_name
        command = self._commands.get(command_name)
        if command is None:
            print(f"Comando desconocido: {command_name}")
            return 1

        return command.run(parsed)


def main() -> int:
    """Punto de entrada principal del CLI."""
    cli = CLI()
    return cli.run()


if __name__ == "__main__":
    sys.exit(main())
