"""
core/security/file_policy.py — Política de archivos sensibles para ERIS.

Modelo: OpenJarvis security/file_policy.py. Define patrones de archivos
sensibles que no deben exponerse: archivos de entorno, claves privadas,
secretos, configuraciones, etc.

Uso típico:
    from core.security.file_policy import is_sensitive_file
    if is_sensitive_file("config/api_keys.json"):
        print("Archivo sensible detectado")
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Union


# Patrones de archivos sensibles que no deben exponerse
DEFAULT_SENSITIVE_PATTERNS: frozenset[str] = frozenset(
    {
        ".env",
        ".env.*",
        "*.env",
        ".secret",
        "*.secrets",
        "credentials.*",
        "*.pem",
        "*.key",
        "*.p12",
        "*.pfx",
        "*.jks",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
        "*.kdbx",
        ".npmrc",
        ".pypirc",
        ".htpasswd",
        ".pgpass",
        ".netrc",
        ".git-credentials",
        "shadow",
        "gshadow",
        "pass.txt",
        "password.txt",
        "passwords.txt",
    }
)


def is_sensitive_file(path: Union[str, Path]) -> bool:
    """Devuelve True si el archivo coincide con un patrón sensible.

    Verifica el nombre del archivo y la ruta completa contra los patrones
    de archivos sensibles.
    """
    import fnmatch

    path_obj = Path(path)
    name = path_obj.name.lower()
    full_path = str(path_obj).lower()

    # Comparar contra patrones de nombre de archivo
    for pattern in DEFAULT_SENSITIVE_PATTERNS:
        if any(
            fnmatch.fnmatchcase(value, pattern)
            for value in (name, full_path)
        ):
            return True

    return False


def filter_sensitive_files(paths: Iterable[Union[str, Path]]) -> List[Path]:
    """Devuelve solo los archivos que no son sensibles."""
    return [Path(p) for p in paths if not is_sensitive_file(p)]


import fnmatch  # noqa: E402


__all__ = ["DEFAULT_SENSITIVE_PATTERNS", "is_sensitive_file", "filter_sensitive_files"]
