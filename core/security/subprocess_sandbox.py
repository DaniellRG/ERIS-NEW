"""
core/security/subprocess_sandbox.py — Ejecución aislada de subprocesos para ERIS.

Modelo: OpenJarvis security/subprocess_sandbox. Ejecuta comandos de shell
en un entorno aislado con variables de entorno restringidas, timeout y
límite de salida.

Uso típico:
    from core.security.subprocess_sandbox import run_sandboxed
    resultado = run_sandboxed("ls -la", timeout=10)
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Variables de entorno seguras para pasar al subproceso
_SAFE_ENV_VARS: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LANG",
        "TERM",
        "SHELL",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TZ",
    }
)


@dataclass(slots=True)
class SandboxResult:
    """Resultado de una ejecución en sandbox."""

    stdout: str = ""
    stderr: str = ""
    returncode: int = -1
    timed_out: bool = False
    killed: bool = False


def build_safe_env(
    passthrough: Optional[List[str]] = None,
    extra: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Construye un entorno sanitizado.

    Solo copia variables de entorno seguras del entorno actual, más las
    indicadas en passthrough. Las variables extra se añaden directamente.
    """
    env: Dict[str, str] = {}
    allowed = _SAFE_ENV_VARS | frozenset(passthrough or [])
    for key in allowed:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    if extra:
        env.update(extra)
    return env


def kill_process_tree(pid: int) -> None:
    """Mata un proceso y todos sus hijos (mejor esfuerzo)."""
    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (OSError, ProcessLookupError) as exc:
        logger.debug("No se pudo terminar el proceso %d: %s", pid, exc)
    try:
        os.kill(pid, signal.SIGKILL)
    except (OSError, ProcessLookupError) as exc:
        logger.debug("No se pudo matar el proceso %d: %s", pid, exc)


def run_sandboxed(
    command: str,
    *,
    timeout: float = 30.0,
    working_dir: Optional[str] = None,
    env_passthrough: Optional[List[str]] = None,
    env_extra: Optional[Dict[str, str]] = None,
    max_output_bytes: int = 102_400,
) -> SandboxResult:
    """Ejecuta un comando en un subproceso aislado.

    Características:
        - Entorno limpio (solo variables seguras pasadas a través)
        - Tiempo de espera con muerte del árbol de procesos
        - Salida truncada
        - Nuevo grupo de procesos para limpieza limpia
    """
    env = build_safe_env(passthrough=env_passthrough, extra=env_extra)
    cwd = working_dir if working_dir and os.path.isdir(working_dir) else None

    result = SandboxResult()
    try:
        proc = subprocess.Popen(
            command,
            # Esta API ejecuta comandos de shell proporcionados por el caller.
            shell=True,  # nosec B602
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            cwd=cwd,
            preexec_fn=os.setsid,  # Nuevo grupo de procesos
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            result.stdout = stdout[:max_output_bytes] if stdout else ""
            result.stderr = stderr[:max_output_bytes] if stderr else ""
            result.returncode = proc.returncode
        except subprocess.TimeoutExpired:
            kill_process_tree(proc.pid)
            proc.wait(timeout=5)
            result.timed_out = True
            result.killed = True
            result.returncode = -1
            result.stdout = "(tiempo agotado)"
            result.stderr = ""
    except OSError as exc:
        result.stderr = f"Error de ejecución: {exc}"
        result.returncode = -1

    return result


__all__ = ["SandboxResult", "build_safe_env", "kill_process_tree", "run_sandboxed"]
