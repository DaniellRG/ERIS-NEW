"""
core/cli/commands/doctor.py — Comando de diagnóstico del sistema.

Verifica el estado de todos los componentes de Eris y reporta problemas.
"""

from __future__ import annotations

import sys
from typing import Any

from core.cli.main import Command


class DoctorCommand(Command):
    name = "doctor"
    description = "Diagnóstico completo del sistema Eris"

    def register(self, subparsers) -> Any:
        parser = subparsers.add_parser(self.name, help=self.description)
        parser.add_argument("--fix", action="store_true", help="Intentar reparar problemas automáticamente")
        return parser

    def run(self, args: Any) -> int:
        print("=== ERIS Doctor - Diagnóstico del Sistema ===\n")
        checks = [
            ("Python versión", self._check_python),
            ("Módulos core", self._check_core_modules),
            ("Configuración", self._check_config),
            ("Herramientas registradas", self._check_tools),
            ("Agentes", self._check_agents),
            ("Tests", self._check_tests),
        ]
        all_ok = True
        for name, check_fn in checks:
            ok, msg = check_fn()
            status = "✓" if ok else "✗"
            print(f"  {status} {name}: {msg}")
            if not ok:
                all_ok = False
        print()
        if all_ok:
            print("Todos los diagnósticos pasaron correctamente.")
            return 0
        print("Se encontraron problemas. Revise los mensajes arriba.")
        return 1

    def _check_python(self) -> tuple[bool, str]:
        version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        return True, f"Python {version}"

    def _check_core_modules(self) -> tuple[bool, str]:
        try:
            from core.tts_engine import get_backend
            from core.events import get_event_bus
            from core.permission_gate import get_permission_gate
            return True, "Módulos core cargados correctamente"
        except Exception as exc:
            return False, f"Error: {exc}"

    def _check_config(self) -> tuple[bool, str]:
        try:
            from pathlib import Path
            config_path = Path("config/api_keys.json")
            if config_path.exists():
                return True, "config/api_keys.json encontrado"
            return False, "config/api_keys.json no encontrado"
        except Exception as exc:
            return False, f"Error: {exc}"

    def _check_tools(self) -> tuple[bool, str]:
        try:
            from core.tool_registry import _TOOLS
            return True, f"{len(_TOOLS)} herramientas registradas"
        except Exception as exc:
            return False, f"Error: {exc}"

    def _check_agents(self) -> tuple[bool, str]:
        try:
            from agents import AGENTS
            return True, f"{len(AGENTS)} agentes cargados"
        except Exception:
            return True, "Agentes no verificados (opcional)"

    def _check_tests(self) -> tuple[bool, str]:
        try:
            import subprocess
            result = subprocess.run(
                [sys.executable, "test_all.py"],
                capture_output=True, text=True, timeout=60,
            )
            if "PASS" in result.stdout:
                return True, "Tests pasando"
            return False, "Tests fallando"
        except Exception as exc:
            return False, f"Error ejecutando tests: {exc}"


__all__ = ["DoctorCommand"]
