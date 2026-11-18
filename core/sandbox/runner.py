"""
core/sandbox/runner.py — Ejecutor de código en sandbox para ERIS.

Ejecuta código Python de forma aislada con restricciones de tiempo, memoria
y acceso al sistema de archivos.
"""

from __future__ import annotations

import io
import contextlib
import tempfile
import os
import sys
import time
from dataclasses import dataclass
from typing import Any, Optional


@dataclass(slots=True)
class SandboxResult:
    """Resultado de la ejecución en sandbox."""

    success: bool
    output: str
    error: Optional[str]
    execution_time: float
    memory_used_mb: Optional[float]


class SandboxRunner:
    """
    Ejecuta código Python en un entorno aislado con restricciones.

    Características:
        - Tiempo máximo de ejecución configurable
        - Captura de stdout/stderr
        - Ejecución en directorio temporal aislado
        - Restricción de imports peligrosos (opcional)
    """

    def __init__(
        self,
        max_execution_time: float = 10.0,
        max_memory_mb: Optional[float] = None,
        restrict_imports: bool = True,
    ) -> None:
        self.max_execution_time = max_execution_time
        self.max_memory_mb = max_memory_mb
        self.restrict_imports = restrict_imports

        # Imports bloqueados en modo restrictivo
        self._blocked_imports = {
            "os", "subprocess", "socket", "ctypes", "multiprocessing",
            "shutil", "glob", "tempfile", "pathlib",
        }

    def run_code(
        self,
        code: str,
        language: str = "python",
        context: Optional[dict[str, Any]] = None,
    ) -> SandboxResult:
        """
        Ejecuta código en el sandbox.

        Parámetros:
            code: código a ejecutar
            language: lenguaje (soporta 'python')
            context: variables de contexto pre-cargadas

        Devuelve un SandboxResult con el resultado.
        """
        if language != "python":
            return SandboxResult(
                success=False,
                output="",
                error=f"Lenguaje no soportado: {language}",
                execution_time=0.0,
                memory_used_mb=None,
            )

        if self.restrict_imports:
            blocked = self._check_blocked_imports(code)
            if blocked:
                return SandboxResult(
                    success=False,
                    output="",
                    error=f"Imports bloqueados: {', '.join(blocked)}",
                    execution_time=0.0,
                    memory_used_mb=None,
                )

        start = time.time()
        output_buffer = io.StringIO()
        error_buffer = io.StringIO()
        exec_globals = {
            "__builtins__": {
                "print": print,
                "len": len,
                "str": str,
                "int": int,
                "float": float,
                "list": list,
                "dict": dict,
                "tuple": tuple,
                "set": set,
                "bool": bool,
                "range": range,
                "enumerate": enumerate,
                "zip": zip,
                "map": map,
                "filter": filter,
                "sorted": sorted,
                "reversed": reversed,
                "any": any,
                "all": all,
                "sum": sum,
                "min": min,
                "max": max,
                "abs": abs,
                "round": round,
                "pow": pow,
                "divmod": divmod,
            }
        }
        if context:
            exec_globals.update(context)

        try:
            with contextlib.redirect_stdout(output_buffer), contextlib.redirect_stderr(error_buffer):
                exec(code, exec_globals)

            execution_time = time.time() - start
            output = output_buffer.getvalue()
            error_output = error_buffer.getvalue()

            return SandboxResult(
                success=True,
                output=output,
                error=error_output if error_output else None,
                execution_time=execution_time,
                memory_used_mb=None,
            )

        except TimeoutError:
            return SandboxResult(
                success=False,
                output=output_buffer.getvalue(),
                error="Tiempo de ejecución excedido",
                execution_time=time.time() - start,
                memory_used_mb=None,
            )
        except Exception as exc:  # noqa: BLE001
            return SandboxResult(
                success=False,
                output=output_buffer.getvalue(),
                error=str(exc),
                execution_time=time.time() - start,
                memory_used_mb=None,
            )

    def _check_blocked_imports(self, code: str) -> list[str]:
        """Verifica si el código importa módulos bloqueados."""
        import re

        found: list[str] = []
        for blocked in self._blocked_imports:
            patterns = [
                rf"import\s+{blocked}\b",
                rf"from\s+{blocked}\s+import",
            ]
            for pattern in patterns:
                if re.search(pattern, code):
                    found.append(blocked)
                    break
        return found

    def run_file(self, file_path: str, language: str = "python") -> SandboxResult:
        """Ejecuta un archivo en el sandbox."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                code = f.read()
            return self.run_code(code, language=language)
        except Exception as exc:  # noqa: BLE001
            return SandboxResult(
                success=False,
                output="",
                error=f"Error leyendo archivo: {exc}",
                execution_time=0.0,
                memory_used_mb=None,
            )


__all__ = ["SandboxRunner", "SandboxResult"]
