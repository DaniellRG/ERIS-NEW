"""
core/security/file_utils.py — Utilidades de archivos para seguridad.

Proporciona funciones para crear archivos de forma segura con permisos
restringidos.
"""

from __future__ import annotations

import os
from pathlib import Path


def secure_create(path: Union[str, Path], mode: int = 0o600) -> Path:
    """Crea un archivo con permisos restringidos (0o600 por defecto).

    Si el archivo ya existe, no modifica sus permisos. Si no existe,
    lo crea con los permisos especificados.

    Parámetros:
        path: Ruta del archivo a crear
        mode: Permisos de archivo (default: 0o600)

    Devuelve:
        La ruta del archivo creado o existente.
    """
    path_obj = Path(path)
    path_obj.parent.mkdir(parents=True, exist_ok=True)

    if not path_obj.exists():
        # Crear archivo vacío con permisos restringidos
        fd = os.open(str(path_obj), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, mode)
        os.close(fd)

    return path_obj


import pathlib  # noqa: E402
from typing import Union


__all__ = ["secure_create"]
