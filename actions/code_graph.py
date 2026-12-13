"""code_graph: build and query a graphify knowledge graph of a workspace.

graphify (https://github.com/Graphify-Labs/graphify, `uv tool install graphifyy`)
parses the code locally with tree-sitter into `<workspace>/graphify-out/graph.json`.
`build` refreshes that graph; every other action reads it: where a symbol is
defined, who calls it, what a change affects, the path between two things.

Each call is a fixed argv (no shell) run in the workspace with a timeout.
graphify gets only an allowlisted environment (paths, temp dirs, locale), so
no API key, token or endpoint reaches it: nothing is sent to a model and no
quota is spent. Lookups
read the graph; graphify's `query` also stamps graphify-out/cache/. The answer
starts with a parseable header:

    [GRAPH] action=def returncode=0
    core/agent_architecture.py:1399  def agent_loop(...)

graphify's "not found" (4) and "ambiguous" (3) exits are answers, not errors.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

GRAPH_FILE = Path("graphify-out") / "graph.json"
TIMEOUT_DEFAULT = 600          # build
LOOKUP_TIMEOUT_DEFAULT = 60    # every action that only reads the graph
TIMEOUT_MIN = 5
TIMEOUT_MAX = 1800
OUTPUT_MAX = 6000
QUERY_BUDGET = "2000"
_ANSWER_CODES = (0, 3, 4)
# The only variables graphify receives: what a process needs to start and
# find its files on Windows and POSIX. Everything else (keys, tokens) stays out.
_ENV_ALLOW = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",
              "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
              "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "USERNAME", "USER", "LOGNAME",
              "LANG", "LC_ALL", "LC_CTYPE", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")

# action -> (graphify subcommand, required params)
_ACTIONS = {
    "build": ("update", ()),
    "query": ("query", ("query",)),
    "def": ("def", ("name",)),
    "callers": ("callers", ("name",)),
    "callees": ("callees", ("name",)),
    "importers": ("importers", ("name",)),
    "tests": ("tests", ("name",)),
    "outline": ("outline", ("name",)),
    "affected": ("affected", ("name",)),
    "explain": ("explain", ("name",)),
    "path": ("path", ("name", "to")),
    "chain": ("chain", ("name", "to")),
    "god_nodes": ("god-nodes", ()),
}


def _graphify_exe() -> str | None:
    """graphify on PATH, or where `uv tool install` puts it."""
    found = shutil.which("graphify")
    if found:
        return found
    for name in ("graphify.exe", "graphify"):
        candidate = Path.home() / ".local" / "bin" / name
        if candidate.is_file():
            return str(candidate)
    return None


def _timeout(value, default: int) -> int:
    if value is None:
        return default
    try:
        seconds = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(TIMEOUT_MIN, min(TIMEOUT_MAX, seconds))


def _err(msg: str) -> str:
    return f"[ERROR] code_graph: {msg}"


def code_graph(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "").strip().lower()
    if action not in _ACTIONS:
        return _err(f"action debe ser uno de {', '.join(_ACTIONS)} (recibido '{action}')")
    sub, required = _ACTIONS[action]

    values = []
    for key in required:
        value = str(params.get(key) or "").strip()
        if not value:
            return _err(f"falta '{key}' para action={action}")
        if "\x00" in value:
            return _err(f"'{key}' tiene un carácter nulo")
        if value.startswith("-"):
            return _err(f"'{key}' no puede empezar con '-' (sería una opción de graphify)")
        values.append(value)

    raw_ws = params.get("workspace") or os.environ.get("ERIS_WORKSPACE") or os.getcwd()
    try:
        workspace = Path(str(raw_ws)).expanduser().resolve()
    except OSError:
        workspace = None
    if workspace is None or not workspace.is_dir():
        return _err(f"el workspace no existe: {raw_ws}")
    if action != "build" and not (workspace / GRAPH_FILE).is_file():
        return _err(f"no hay grafo en {workspace}; construilo primero con action=build")

    exe = _graphify_exe()
    if not exe:
        return _err("graphify no está instalado (instalalo con: uv tool install graphifyy)")

    argv = [exe, sub, *values]
    if action == "build":
        argv.append(".")
    elif action == "query":
        argv += ["--budget", QUERY_BUDGET]
    timeout = _timeout(params.get("timeout"),
                       TIMEOUT_DEFAULT if action == "build" else LOOKUP_TIMEOUT_DEFAULT)
    allow = {name.upper() for name in _ENV_ALLOW}
    env = {k: v for k, v in os.environ.items() if k.upper() in allow}
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(argv, cwd=str(workspace), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout,
                              env=env, shell=False)
    except subprocess.TimeoutExpired:
        return _err(f"graphify no terminó en {timeout} s (proceso terminado)")
    except OSError as exc:
        return _err(f"no se pudo ejecutar graphify: {exc}")

    output = (proc.stdout or "").strip()
    if not output and proc.returncode in (3, 4):
        output = (proc.stderr or "").strip()  # graphify explains no match / ambiguity there
    if proc.returncode not in _ANSWER_CODES:
        detail = ((proc.stderr or "") + "\n" + output).strip()
        return _err(f"graphify falló (returncode={proc.returncode}): {detail[-1500:]}")
    if len(output) > OUTPUT_MAX:
        output = output[:OUTPUT_MAX] + f"\n[recortado: {len(output) - OUTPUT_MAX} caracteres más]"
    return f"[GRAPH] action={action} returncode={proc.returncode}\n{output}"
