"""Standing permissions: delicate actions the owner allows (or keeps for
themselves) once, so unattended work does not wait for an answer.

`config/standing_permissions.json` holds an ordered list of rules; the first
rule whose effect and conditions match decides:

    {"rules": [
      {"id": "push-feature", "effect": "push", "match": {"branch": ["feature/*"]},
       "decision": "allow"},
      {"id": "delete", "effect": "delete", "decision": "ask"}
    ]}

- effect: push | install | delete (see `classify_effect`).
- match.branch: glob list for the pushed branch; match.venv: true/false for an
  install into the virtualenv ERIS runs from.
- decision: allow (runs without asking) | ask (needs the owner's OK: asked when
  present, deferred to their return when unattended).

An `allow` only applies when the call proves its effect (a structured tool
with a known branch or interpreter). A raw shell command never gets an allow
from here: its branch or target interpreter cannot be proven. A missing file
means the defaults agreed with the owner; an unreadable file means no rules
(the gate's own risk rules apply).
"""
from __future__ import annotations

import fnmatch
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

BASE = Path(__file__).resolve().parent.parent
STANDING_FILE = BASE / "config" / "standing_permissions.json"
EFFECTS = ("push", "install", "delete")
DECISIONS = ("allow", "ask")

DEFAULT_RULES = [
    {"id": "push-main", "effect": "push", "match": {"branch": ["main", "master"]},
     "decision": "ask"},
    {"id": "push-feature", "effect": "push", "match": {"branch": ["feature/*"]},
     "decision": "allow"},
    # Installing from PyPI unattended is a supply-chain risk: by default it waits
    # for the owner. To allow it into ERIS's virtualenv, the owner adds
    # {"id": "install-venv", "effect": "install", "match": {"venv": true}, "decision": "allow"}
    {"id": "install", "effect": "install", "decision": "ask"},
    {"id": "delete", "effect": "delete", "decision": "ask"},
]

_FILE_TOOLS = {"file_api", "file_controller", "file_editor", "file_manager"}
_DELETE_ACTIONS = {"delete", "remove", "eliminar", "borrar"}
_SHELL_PUSH = re.compile(r"\bgit\b[^|;&\n]*\bpush\b", re.IGNORECASE)
_SHELL_INSTALL = re.compile(
    r"\b(?:pip3?|uv\s+pip|py(?:thon)?3?(?:\.exe)?\s+-m\s+pip)\s+install\b", re.IGNORECASE)
_SHELL_DELETE = re.compile(r"(?:^|[\s;&|(])(?:rm|del|erase|rmdir|rd|remove-item)\b",
                           re.IGNORECASE)

_cache: dict = {"mtime": None, "rules": None}


def _in_project_venv() -> bool:
    """True when ERIS runs from a virtualenv (pip installs land there)."""
    return sys.prefix != sys.base_prefix


def _current_branch(path: str) -> str | None:
    try:
        proc = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path,
                              capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    branch = proc.stdout.strip()
    return branch if proc.returncode == 0 and branch and branch != "HEAD" else None


def classify_effect(tool_name: str, params) -> dict | None:
    """The delicate effect a call has: {"effect", "proven", ...} or None.

    `proven` is False when the effect is read from a raw command: then an
    `allow` rule cannot apply, but an `ask` rule and the gate still do.
    """
    params = params if isinstance(params, dict) else {}
    action = str(params.get("action") or "").strip().lower()
    if tool_name == "git_control":
        if action in ("push", "subir"):
            branch = str(params.get("branch") or "").strip() or \
                _current_branch(str(params.get("path") or BASE))
            return {"effect": "push", "branch": branch, "proven": bool(branch)}
        if action in ("force_push", "push_tags"):
            return {"effect": "push", "branch": str(params.get("branch") or ""),
                    "force": True, "proven": False}
        return None
    if (tool_name == "autonomy" and action in ("install", "auto_repair")) or \
            (tool_name == "dependency_manager" and action in ("install", "auto")):
        return {"effect": "install", "venv": _in_project_venv(), "proven": True}
    if tool_name in ("delete", "clean") or \
            (tool_name in _FILE_TOOLS and action in _DELETE_ACTIONS):
        return {"effect": "delete", "proven": True}
    command = params.get("command") or params.get("cmd")
    if isinstance(command, str) and command.strip():
        if _SHELL_PUSH.search(command):
            return {"effect": "push", "branch": None, "proven": False}
        if _SHELL_INSTALL.search(command):
            return {"effect": "install", "venv": None, "proven": False}
        if _SHELL_DELETE.search(command):
            return {"effect": "delete", "proven": False}
    return None


def _valid(rule) -> bool:
    return (isinstance(rule, dict) and rule.get("effect") in EFFECTS
            and rule.get("decision") in DECISIONS
            and isinstance(rule.get("match", {}), dict))


def load_rules() -> list[dict]:
    """Rules in order: the owner's file, the defaults when it is missing,
    none when it cannot be read."""
    try:
        mtime = STANDING_FILE.stat().st_mtime
    except OSError:
        return [dict(r) for r in DEFAULT_RULES]
    if _cache["mtime"] == (STANDING_FILE, mtime):
        return _cache["rules"]
    try:
        data = json.loads(STANDING_FILE.read_text(encoding="utf-8"))
        rules = data.get("rules") if isinstance(data, dict) else None
        if not isinstance(rules, list) or not all(_valid(r) for r in rules):
            raise ValueError("rules must be a list of {effect, decision, match}")
    except (OSError, ValueError) as exc:
        log.warning("standing permissions unreadable (%s): no standing rule applies", exc)
        rules = []
    _cache.update(mtime=(STANDING_FILE, mtime), rules=rules)
    return rules


def _matches(rule: dict, info: dict) -> bool:
    if rule["effect"] != info["effect"]:
        return False
    match = rule.get("match") or {}
    if "branch" in match:
        patterns = match["branch"] if isinstance(match["branch"], list) else [match["branch"]]
        branch = info.get("branch")
        if not branch or not any(fnmatch.fnmatchcase(branch, str(p)) for p in patterns):
            return False
    if "venv" in match and info.get("venv") is not bool(match["venv"]):
        return False
    if rule["decision"] == "allow" and (not info.get("proven") or info.get("force")):
        return False
    return True


def standing_decision(tool_name: str, params) -> tuple[str, str] | None:
    """("allow" | "ask", description) from the first matching rule, or None."""
    info = classify_effect(tool_name, params)
    if not info:
        return None
    for rule in load_rules():
        if _matches(rule, info):
            what = info["effect"]
            if info.get("branch"):
                what += f" a {info['branch']}"
            return rule["decision"], (f"Necesita tu OK (permiso permanente "
                                      f"'{rule.get('id', rule['effect'])}'): {what} con {tool_name}")
    return None
