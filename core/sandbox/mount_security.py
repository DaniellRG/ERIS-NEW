"""
core/sandbox/mount_security.py — Control de montaje de sistemas de archivos para sandbox.

Define políticas de montaje que restringen el acceso a rutas del sistema
de archivos desde código ejecutado en el sandbox.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional, Set


class MountPolicy(str, Enum):
    """Políticas de montaje disponibles."""

    ALLOW_ALL = "allow_all"
    READ_ONLY = "read_only"
    NO_WRITE = "no_write"
    ISOLATED = "isolated"  # Solo directorio temporal del sandbox


@dataclass(slots=True)
class MountRule:
    """Regla de montaje para un camino específico."""

    path: str
    policy: MountPolicy
    recursive: bool = True


class MountSecurity:
    """
    Controla el acceso al sistema de archivos desde el sandbox.

    Permite definir reglas de montaje que restringen qué rutas pueden ser
    leídas o escritas por código ejecutado en el sandbox.
    """

    def __init__(self) -> None:
        self._rules: list[MountRule] = []
        self._default_policy = MountPolicy.ALLOW_ALL
        self._sandbox_temp_dir: Optional[str] = None

    def add_rule(self, path: str, policy: MountPolicy, recursive: bool = True) -> None:
        """Agrega una regla de montaje."""
        self._rules.append(MountRule(path=path, policy=policy, recursive=recursive))

    def set_default_policy(self, policy: MountPolicy) -> None:
        """Establece la política por defecto para rutas no coincidentes."""
        self._default_policy = policy

    def set_sandbox_temp_dir(self, path: str) -> None:
        """Establece el directorio temporal del sandbox."""
        self._sandbox_temp_dir = path

    def check_path(self, path: str, operation: str = "read") -> bool:
        """
        Verifica si una operación está permitida en una ruta dada.

        Parámetros:
            path: ruta del archivo o directorio
            operation: 'read', 'write' o 'execute'

        Devuelve True si la operación está permitida.
        """
        path_obj = Path(path).resolve()
        path_str = str(path_obj)

        # Buscar la regla más específica que coincida
        matching_rule: Optional[MountRule] = None
        for rule in self._rules:
            rule_path = Path(rule.path).resolve()
            rule_str = str(rule_path)

            if rule.recursive:
                if path_str == rule_str or path_str.startswith(rule_str + os.sep):
                    if matching_rule is None or len(rule_str) > len(
                        str(Path(matching_rule.path).resolve())
                    ):
                        matching_rule = rule
            else:
                if path_str == rule_str:
                    matching_rule = rule

        policy = matching_rule.policy if matching_rule else self._default_policy

        if policy == MountPolicy.ALLOW_ALL:
            return True

        if policy == MountPolicy.ISOLATED:
            # Solo permitir dentro del directorio temporal del sandbox
            if self._sandbox_temp_dir:
                tmp = Path(self._sandbox_temp_dir).resolve()
                return path_str == str(tmp) or path_str.startswith(str(tmp) + os.sep)
            return False

        if policy == MountPolicy.READ_ONLY:
            return operation == "read"

        if policy == MountPolicy.NO_WRITE:
            return operation != "write"

        return True

    def is_path_sensitive(self, path: str) -> bool:
        """Devuelve True si la ruta es un archivo del sistema sensible."""
        sensitive_names = (
            ".env", "api_keys.json", "id_rsa", "id_ed25519", "secret",
            "config/api_keys.json",
        )
        path_lower = path.lower()
        path_obj = Path(path)
        if path_obj.name.lower() in sensitive_names:
            return True
        return any(s in path_lower for s in sensitive_names)

    def block_sensitive_paths(self) -> None:
        """Agrega reglas para bloquear rutas sensibles del sistema."""
        sensitive_dirs = [
            (os.path.expanduser("~"), MountPolicy.READ_ONLY),
            ("/etc", MountPolicy.READ_ONLY),
            ("/proc", MountPolicy.READ_ONLY),
            ("/sys", MountPolicy.READ_ONLY),
        ]
        for dir_path, policy in sensitive_dirs:
            self.add_rule(dir_path, policy, recursive=True)

        # Bloquear escritura en archivos sensibles
        for pattern in ("*.env", "api_keys.json", "*.pem", "*.key"):
            self.add_rule(pattern, MountPolicy.READ_ONLY, recursive=False)


import os  # noqa: E402


__all__ = ["MountSecurity", "MountPolicy", "MountRule"]
