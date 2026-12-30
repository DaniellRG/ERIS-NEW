"""Standing permissions: delicate actions the owner allows (or keeps for
themselves) once, so unattended work does not wait for an answer.

`config/standing_permissions.json` holds an ordered list of rules; the first
rule whose effect and conditions match decides (after the owner's rules, a
fixed fallback asks for every effect, so an unknown branch or route never runs
unasked):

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
means the defaults agreed with the owner; an unreadable or invalid file keeps
only the asking rules (fail closed).

Shell commands are classified by pattern: common spellings are caught, but a
determined command can always be written in a way no pattern recognizes. The
gate still judges every shell command on its own risk.

"""
from __future__ import annotations

import fnmatch
import json
import logging
import re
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
# Always appended after the owner's rules: whatever no rule decided asks.
FALLBACK_RULES = [
    {"id": "push-other", "effect": "push", "decision": "ask"},
    {"id": "install-other", "effect": "install", "decision": "ask"},
    {"id": "delete-other", "effect": "delete", "decision": "ask"},
]

_FILE_TOOLS = {"file_api", "file_controller", "file_editor", "file_manager", "file_system"}
_DELETE_ACTIONS = {"delete", "remove", "eliminar", "borrar"}
_SHELL_PUSH = re.compile(r"\bgit\b[^|;&\n]*\bpush\b", re.IGNORECASE)
_SHELL_INSTALL = re.compile(
    r"\bpip(?:3(?:\.\d+)?)?(?:\.exe)?\b[^\n|;&]*\binstall\b"
    r"|\buv\s+(?:add|pip\s+install|tool\s+install)\b"
    r"|\b(?:npm|pnpm|yarn)\s+(?:install|add|i)\b"
    r"|\b(?:winget|choco|scoop|apt(?:-get)?|pacman|brew)\b[^\n|;&]*\b(?:install|-S)\b",
    re.IGNORECASE)
_SHELL_DELETE = re.compile(
    r"(?:^|[\s;&|(])(?:rm|del|erase|rmdir|rd|remove-item)\b"
    r"|\bgit\s+clean\b|\bshutil\.rmtree\b|\bos\.(?:remove|unlink|rmdir)\b"
    r"|\.unlink\(|\.rmdir\(",
    re.IGNORECASE)
_DEV_AGENT_PUSH = {"git_flow", "flujo_git", "github_push", "subir_github"}
_READ_ACTIONS = {"read", "view", "list", "get", "exists", "info", "stat", "search",
                 "find", "open", "cat", "leer", "ver", "listar", "buscar", "status", "diff"}
PERMISSION_FILES = ("standing_permissions.json", "tool_risk.json", "permission_rules.json",
                    "zone_policy.json")

_cache: dict = {"mtime": None, "rules": None}


def _in_project_venv() -> bool:
    """True when ERIS runs from a virtualenv (pip installs land there)."""
    return sys.prefix != sys.base_prefix


def _push_target(raw) -> str | None:
    """The remote branch a push spelling writes to, or None when unsure.

    `+x` and `refs/heads/x` name branch x; `src:dst` writes dst. Anything that
    could name another ref (HEAD, other refs/, `..`, options, several words) is
    unproven, so only an asking rule can match it.
    """
    branch = str(raw or "").strip()
    if not branch or any(c.isspace() for c in branch) or branch.startswith("-"):
        return None
    branch = branch.lstrip("+")
    if ":" in branch:
        branch = branch.rsplit(":", 1)[1]
    if branch.startswith("refs/heads/"):
        branch = branch[len("refs/heads/"):]
    if (not branch or branch == "HEAD" or branch.startswith(("refs/", "-", "/"))
            or ".." in branch or branch.endswith("/")):
        return None
    return branch


def _truthy(value) -> bool:
    return value is True or str(value).strip().lower() in ("true", "1", "yes", "si", "sí")


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def permission_config_change(tool_name: str, params) -> str | None:
    """A description when a non-read call touches ERIS's permission files.

    The model must never loosen its own permissions, unattended or not.
    """
    params = params if isinstance(params, dict) else {}
    action = str(params.get("action") or "").strip().lower()
    if action in _READ_ACTIONS:
        return None
    for text in _strings(params):
        lowered = text.lower()
        for name in PERMISSION_FILES:
            if name in lowered:
                return f"Cambiar permisos de ERIS: {tool_name} sobre {name}"
    return None


def classify_effect(tool_name: str, params) -> dict | None:
    """The delicate effect a call has: {"effect", "proven", ...} or None.

    `proven` is False when the effect is read from a raw command: then an
    `allow` rule cannot apply, but an `ask` rule and the gate still do.
    """
    params = params if isinstance(params, dict) else {}
    action = str(params.get("action") or "").strip().lower()
    if tool_name == "git_control":
        if action in ("push", "subir"):
            # Without a branch, `git push` follows push.default and may push
            # more than the checked-out branch: unproven.
            branch = _push_target(params.get("branch"))
            return {"effect": "push", "branch": branch, "proven": bool(branch)}
        if action in ("force_push", "push_tags"):
            return {"effect": "push", "branch": _push_target(params.get("branch")),
                    "force": True, "proven": False}
        return None
    if (tool_name == "dev_agent" and action in _DEV_AGENT_PUSH) or \
            (tool_name == "git_smart" and _truthy(params.get("push"))) or \
            (tool_name == "git_daily" and action == "sync"):
        return {"effect": "push", "branch": None, "proven": False}
    if (tool_name == "autonomy" and action in ("install", "auto_repair")) or \
            (tool_name == "dependency_manager" and action in ("install", "auto")):
        return {"effect": "install", "venv": _in_project_venv(), "proven": True}
    if tool_name in ("app_installer", "program_manager") and action in ("install", "uninstall", "update"):
        return {"effect": "install", "venv": False, "proven": True}
    if tool_name in ("delete", "clean") or \
            (tool_name in _FILE_TOOLS and action in _DELETE_ACTIONS):
        return {"effect": "delete", "proven": True}
    for key in ("command", "cmd", "code"):
        info = _shell_effect(params.get(key))
        if info:
            return info
    return None


def _shell_effect(command) -> dict | None:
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


def _asking_only() -> list[dict]:
    return [dict(r) for r in DEFAULT_RULES if r["decision"] == "ask"]


def load_rules() -> list[dict]:
    """Rules in order, then the fallback: the owner's file, the defaults when
    it is missing, only the asking defaults when it is unreadable or invalid."""
    fallback = [dict(r) for r in FALLBACK_RULES]
    try:
        mtime = STANDING_FILE.stat().st_mtime
    except OSError:
        return [dict(r) for r in DEFAULT_RULES] + fallback
    if _cache["mtime"] == (STANDING_FILE, mtime):
        return _cache["rules"] + fallback
    try:
        data = json.loads(STANDING_FILE.read_text(encoding="utf-8"))
        rules = data.get("rules") if isinstance(data, dict) else None
        if not isinstance(rules, list) or not all(_valid(r) for r in rules):
            raise ValueError("rules must be a list of {effect, decision, match}")
    except (OSError, ValueError) as exc:
        log.warning("standing permissions unreadable (%s): only asking rules apply", exc)
        rules = _asking_only()
    _cache.update(mtime=(STANDING_FILE, mtime), rules=rules)
    return rules + fallback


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
