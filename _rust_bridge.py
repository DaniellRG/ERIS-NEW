"""
_rust_bridge.py — Puente a Rust para ERIS.

Proporciona una interfaz para llamar a código Rust desde Python mediante
FFI o comunicación por subprocess, permitiendo aprovechar módulos de
alto rendimiento escritos en Rust para tareas críticas de rendimiento.

Modelo: OpenJarvis src/openjarvis/_rust_bridge.py.

Uso típico:
    from _rust_bridge import RustBridge, RustModule
    bridge = RustBridge()
    modulo = bridge.cargar_modulo("modulo_critico")
    resultado = modulo.ejecutar_funcion("procesar_datos", datos)
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class ModuloRust:
    """Un módulo Rust cargado en el puente."""

    nombre: str
    ruta_archivo: str
    manejador: Any = None  # CDLL o similar
    funciones_exportadas: list[str] = field(default_factory=list)
    cargado: bool = False


class RustBridge:
    """Puente a módulos Rust para ERIS.

    Permite cargar y ejecutar módulos compilados en Rust mediante ctypes
    o comunicación por subprocess si no está disponible la biblioteca
    compartida.
    """

    def __init__(self, directorio_modulos: str | None = None) -> None:
        self.directorio_modulos = Path(directorio_modulos) if directorio_modulos else Path("rust_modules")
        self._modulos_cargados: dict[str, ModuloRust] = {}
        self._disponible = self._detectar_rust()

    def _detectar_rust(self) -> bool:
        """Detecta si Rust está disponible en el sistema."""
        try:
            import subprocess
            resultado = subprocess.run(
                ["rustc", "--version"], capture_output=True, text=True, timeout=10,
            )
            return resultado.returncode == 0
        except Exception:
            return False

    def cargar_modulo(self, nombre_modulo: str, ruta_archivo: str | None = None) -> ModuloRust | None:
        """Carga un módulo Rust compilado."""
        if ruta_archivo is None:
            ruta_archivo = str(self.directorio_modulos / f"lib{nombre_modulo}.so")
            if not Path(ruta_archivo).exists():
                # Intentar extensión de Windows
                ruta_archivo = str(self.directorio_modulos / f"{nombre_modulo}.dll")
            if not Path(ruta_archivo).exists():
                # Intentar extensión de macOS
                ruta_archivo = str(self.directorio_modulos / f"lib{nombre_modulo}.dylib")

        if not Path(ruta_archivo).exists():
            return None

        try:
            manejador = ctypes.CDLL(ruta_archivo)
            modulo = ModuloRust(
                nombre=nombre_modulo,
                ruta_archivo=ruta_archivo,
                manejador=manejador,
                cargado=True,
            )
            self._modulos_cargados[nombre_modulo] = modulo
            return modulo
        except Exception:
            return None

    def obtener_modulo(self, nombre_modulo: str) -> ModuloRust | None:
        """Devuelve un módulo Rust cargado por su nombre."""
        return self._modulos_cargados.get(nombre_modulo)

    def listar_modulos_cargados(self) -> list[str]:
        """Devuelve los nombres de todos los módulos cargados."""
        return list(self._modulos_cargados.keys())

    def esta_disponible(self) -> bool:
        """Devuelve True si Rust está disponible en el sistema."""
        return self._disponible

    def compilar_modulo(self, ruta_codigo: str, nombre_modulo: str, salida: str | None = None) -> bool:
        """Compila un módulo Rust desde código fuente."""
        if not self._disponible:
            return False
        try:
            import subprocess
            cmd = ["rustc", "--crate-type", "cdylib", ruta_codigo, "-o", salida or f"lib{nombre_modulo}.so"]
            resultado = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            return resultado.returncode == 0
        except Exception:
            return False


__all__ = ["RustBridge", "ModuloRust"]
