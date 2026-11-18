"""
core/cli/commands/config.py — Comando de configuración.

Permite ver y modificar la configuración de Eris (config/api_keys.json).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.cli.main import Command


class ConfigCommand(Command):
    name = "config"
    description = "Gestionar configuración de Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        sub = parser.add_subparsers(dest="action")
        view = sub.add_parser("view", help="Ver configuración actual")
        view.add_argument("--clave", help="Clave específica a mostrar")
        set_cmd = sub.add_parser("set", help="Establecer una configuración")
        set_cmd.add_argument("clave", help="Clave a establecer")
        set_cmd.add_argument("valor", help="Valor para la clave")
        return parser

    def run(self, args: Any) -> int:
        config_path = Path("config/api_keys.json")
        try:
            if config_path.exists():
                config = json.loads(config_path.read_text(encoding="utf-8"))
            else:
                config = {}
        except Exception as exc:
            print(f"Error leyendo configuración: {exc}")
            return 1

        if args.action == "view":
            if args.clave:
                valor = config.get(args.clave, "<no definida>")
                print(f"{args.clave} = {valor}")
            else:
                print(json.dumps(config, indent=2, ensure_ascii=False))
        elif args.action == "set":
            config[args.clave] = args.valor
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Configurado: {args.clave} = {args.valor}")
        else:
            print("Acción no reconocida. Use 'view' o 'set'.")
            return 1
        return 0


__all__ = ["ConfigCommand"]
