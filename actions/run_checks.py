"""run_checks: run a bounded test, lint or compile check in a workspace.

The command is a fixed argv run with the project's interpreter (no shell),
the paths must stay inside the workspace, and the process is killed when the
timeout expires. The result starts with a one-line header that callers parse
(`parse_check_result`), followed by the tail of the output:

    [CHECK] kind=test passed=false returncode=1 timed_out=false
    command: <python> -m pytest -q ...
    --- output ---
    ...
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

KINDS = ("test", "lint", "compile")
TIMEOUT_DEFAULT = 300
TIMEOUT_MIN = 5
TIMEOUT_MAX = 900
OUTPUT_TAIL = 3000

_HEADER = re.compile(
    r"^\[CHECK\] kind=(?P<kind>\w+) passed=(?P<passed>true|false) "
    r"returncode=(?P<returncode>-?\d+|none) timed_out=(?P<timed_out>true|false)\r?\n"
    r"command: (?P<command>[^\r\n]*)")


def _python_for(workspace: Path) -> str:
    """The workspace's own virtualenv interpreter when it has one, else ERIS's."""
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python",
                "venv/Scripts/python.exe", "venv/bin/python"):
        candidate = workspace / rel
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _timeout(value) -> int:
    try:
        seconds = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return TIMEOUT_DEFAULT
    return max(TIMEOUT_MIN, min(TIMEOUT_MAX, seconds))


def _split_paths(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        text = str(value).strip()
        if text.startswith("["):
            import json
            try:
                items = [str(v) for v in json.loads(text)]
            except ValueError:
                items = text.split(",")
        else:
            items = re.split(r"[,\n]", text)
    return [i.strip() for i in items if i.strip()]


def _inside(workspace: Path, raw: str) -> str | None:
    """Workspace-relative path for `raw`, or None when it leaves the workspace."""
    if raw.startswith("-"):
        return None
    target = Path(raw)
    if not target.is_absolute():
        target = workspace / target
    try:
        resolved = target.resolve()
        rel = resolved.relative_to(workspace)
    except (OSError, ValueError):
        return None
    if any(part.startswith("-") for part in rel.parts):
        return None  # would reach pytest/ruff as an option
    return str(rel) or "."


def _argv(kind: str, python: str, paths: list[str]) -> list[str]:
    targets = paths or ["."]
    if kind == "test":
        return [python, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", *paths]
    if kind == "lint":
        return [python, "-m", "ruff", "check", *targets]
    return [python, "-m", "compileall", "-q", *targets]


def format_check_result(kind: str, argv: list[str], returncode, timed_out: bool,
                        output: str) -> str:
    passed = returncode == 0 and not timed_out
    rc = "none" if returncode is None else str(returncode)
    tail = output[-OUTPUT_TAIL:] if output else ""
    return (f"[CHECK] kind={kind} passed={str(passed).lower()} returncode={rc} "
            f"timed_out={str(timed_out).lower()}\n"
            f"command: {' '.join(argv)}\n--- output ---\n{tail}")


def parse_check_result(text) -> dict | None:
    """Header fields of a `run_checks` result, or None for any other text."""
    match = _HEADER.match(str(text or ""))
    if not match:
        return None
    rc = match["returncode"]
    return {"kind": match["kind"], "command": match["command"],
            "returncode": None if rc == "none" else int(rc),
            "passed": match["passed"] == "true",
            "timed_out": match["timed_out"] == "true"}


def _decode(data) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return str(data)


def run_checks(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    kind = str(params.get("kind") or "test").strip().lower()
    if kind not in KINDS:
        return f"[ERROR] run_checks: kind debe ser uno de {', '.join(KINDS)} (recibido '{kind}')"
    raw_ws = params.get("workspace") or os.environ.get("ERIS_WORKSPACE") or os.getcwd()
    try:
        workspace = Path(str(raw_ws)).expanduser().resolve()
    except OSError:
        workspace = None
    if workspace is None or not workspace.is_dir():
        return f"[ERROR] run_checks: el workspace no existe: {raw_ws}"
    paths = []
    for raw in _split_paths(params.get("paths")):
        rel = _inside(workspace, raw)
        if rel is None:
            return f"[ERROR] run_checks: la ruta '{raw}' está fuera del workspace {workspace}"
        paths.append(rel)
    argv = _argv(kind, _python_for(workspace), paths)
    timeout = _timeout(params.get("timeout", TIMEOUT_DEFAULT))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        proc = subprocess.run(argv, cwd=str(workspace), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        output = _decode(exc.output) + _decode(exc.stderr)
        return format_check_result(kind, argv, None, True,
                                   output + f"\n[timeout tras {timeout} s: proceso terminado]")
    except OSError as exc:
        return f"[ERROR] run_checks: no se pudo ejecutar {argv[0]}: {exc}"
    output = (proc.stdout or "") + (("\n--- stderr ---\n" + proc.stderr) if proc.stderr else "")
    return format_check_result(kind, argv, proc.returncode, False, output)
