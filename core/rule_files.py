"""Would a tool call change the rules ERIS works under? The permission gate asks this.

The rules are files (what is safe, who is her owner, whether she asks at all) and a
few tools. A file is judged by where it really is on the disk: relative, short names,
links, upper case, the folder that holds it. Changing one is the owner's own yes every
time, also in a trusted session and over a "safe" of his.

What it cannot see is what `core/own_code.py` cannot see either: a program kept
somewhere else that writes here by itself, and a name built while it runs.
"""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from core import own_code

# Every setting (config/*.json: ask_user_enabled, tool_risk, servers she starts...) and these.
_CONFIG = re.compile(r"config/[^/]+\.json")
_OTHERS = ("data/permission_rules.json", "data/telegram_state.json", "data/discord_state.json",
           "data/voice_profiles/owner.json",
           # What runs or changes her code later without a call: stored commands, the
           # servers she starts, the files code_guard fixes, the barriers he approved.
           "memory/maintenance.json", "memory/mcp_config.json", "memory/code_guard.json", "data/barreras.json")
_FOLDERS = {"config", "data", "data/voice_profiles", "memory"}
# The names nobody else uses: enough in any command, wherever it says the file is.
_NAMES = ("standing_permissions.json", "tool_risk.json", "permission_rules.json", "zone_policy.json")
_NAMES_IN_CODE = (*_NAMES, "api_keys.json", "api_server.json", "mcp_servers.json", "telegram_state.json",
                  "discord_state.json")
_READ_ACTIONS = {"read", "view", "list", "get", "exists", "info", "stat", "search", "find", "open", "cat", "leer",
                 "ver", "listar", "buscar", "status", "diff", "grep", "glob"}

# Tools that change the rules without naming a file.
_LOOSENS = {
    "permission_policy": {"allow", "trust", "reset"},
    "permission_gate": {"approve"},
    "config_export": {"import", "restore"},
    "backup_system": {"restore"},
    "self_protection": {"restore"},
    "api_server": {"create_key", "config"},
    "mcp_manager": {"add", "connect"},
    "mcp_bridge": {"bridge", "add_server"},
    "mcp_tool": {"connect_standard"},
    "barreras": {"aprobar"},
}
# Actions that reach every file of the folder they are given.
_SWEEPS = re.compile(r"delete|remove|borrar|elimin|move|mover|rename|organi|clean|wipe|quarant|cuarent|encrypt|"
                     r"decrypt|replace|sync|mirror|purge|shred|bulk|convert|format|fix|work|edit|restore")
_UNPACKS = re.compile(r"extract|unzip|decompress|descompr|unpack")
_MOVES = re.compile(r"\b(copy|cp|cpi|copy-item|xcopy|robocopy|mv|mi|move|move-item|ren|rni|rename|rename-item|del|"
                    r"erase|rm|ri|rd|rmdir|remove-item|tar|7z|unzip|expand-archive|mklink|new-item|ni|ln|rsync)\b", re.I)


def _rel(place: str | Path, cwd: Path | None = None) -> str | None:
    """The place inside her folder as `config/x.json`, in the way the disk compares names."""
    rel = own_code.inside(place, cwd)
    return None if rel is None else "/".join(own_code.clean_parts(rel)).lower()


def _same_file(place: str | Path, cwd: Path | None) -> bool:
    """The place is one more name (a hard link) of a rule file."""
    path = own_code._full(str(place), cwd or own_code.BASE)
    try:
        found = os.stat(path) if path else None
    except (OSError, ValueError):
        return False
    if found is None or found.st_nlink < 2:
        return False
    base = own_code.BASE
    return any(rule.exists() and os.path.samefile(rule, path)
               for rule in (*(base / "config").glob("*.json"), *(base / other for other in _OTHERS)))


def is_rule(place: str | Path, cwd: Path | None = None) -> bool:
    rel = _rel(place, cwd)
    return bool(rel and (_CONFIG.fullmatch(rel) or rel in _OTHERS)) or _same_file(place, cwd)


def _pattern_hits(word: str, cwd: Path) -> bool:
    """`config\\*.json`: a pattern that takes a rule file."""
    folder, _, name = word.replace("\\", "/").rpartition("/")
    rel = _rel(folder or ".", cwd)
    if rel == "config":
        return fnmatch.fnmatch("x.json", name.lower()) or any(
            fnmatch.fnmatch(p.name.lower(), name.lower()) for p in (own_code.BASE / "config").glob("*.json"))
    return any(o.rpartition("/")[0] == rel and fnmatch.fnmatch(o.rpartition("/")[2], name.lower()) for o in _OTHERS)


def _text_touches(text: str, cwd: Path) -> bool:
    """A command or a piece of code names a rule file, or moves the folder that holds one."""
    lowered = text.lower()
    if any(name in lowered for name in _NAMES_IN_CODE):
        return True
    moves = _MOVES.search(text)
    for word in own_code.tokens(text)[:300]:
        if re.search(r"[*?\[]", word):
            if _pattern_hits(word, cwd):
                return True
        elif re.search(r"[\\/.~]", word) and is_rule(word, cwd):
            return True
        elif moves and _rel(word, cwd) in _FOLDERS:
            return True
    return False


def _command_touches(tool: str, params: dict) -> bool:
    from core.shell_unmask import variants
    if tool in own_code._REMOTE:
        return False
    texts = own_code.command_texts(tool, params)
    if texts:
        start, chosen = own_code._runs_in(tool, params)
        for raw in texts:
            for text in variants(raw):
                if any(_text_touches(piece, cwd) for piece, cwd, _ in own_code.pieces(text, start, chosen)):
                    return True
    return bool(params.get("code")) and _text_touches(str(params["code"]), own_code.BASE)


def _places_touch(action: str, params: dict, reads: bool) -> bool:
    places = own_code._named_places(params)
    outputs = [(k, v) for k, v in places if own_code.is_output(k)]
    if reads:
        places = places if action.startswith(own_code._WRITES) else outputs
    elif action.startswith(own_code._COPIES) and outputs:
        places = outputs
    names = {re.split(r"[\\/]", re.split(r"[?#]", text)[0].rstrip("\\/"))[-1]
             for _, text in own_code._values(params) if len(text) < 1024 and "\n" not in text}
    names = {n for n in names if n.lower().rstrip(" .").endswith(".json")}
    for key, text in places:
        if is_rule(text):
            return True
        # The folder and the name come apart: a copy into it, a new name next to it.
        if any(is_rule(os.path.join(text, n)) or is_rule(os.path.join(os.path.dirname(text), n)) for n in names):
            return True
        if _rel(text) in _FOLDERS and not reads and (
                _UNPACKS.search(action) or (_SWEEPS.search(action) and not own_code.is_output(key))):
            return True
    return False


def _stops_denying(params: dict) -> bool:
    """`ask` in place of a `deny` of his is a looser rule."""
    from core.permission_gate import _reload_rules
    tool, order = str(params.get("tool") or "").strip(), str(params.get("tool_action") or "").strip()
    rules = _reload_rules()
    return "deny" in (rules.get(tool), rules.get(f"{tool}.{order}"), rules.get("*"))


def changed_by(tool: str, params) -> str | None:
    """What of the rules this call would change, or None."""
    from core import known_actions as known
    params = params if isinstance(params, dict) else {}
    action = known.action_of(tool, params).replace(" ", "_")
    if action in _LOOSENS.get(tool, ()) or (tool == "maintenance" and action == "add" and params.get("command")) or \
            (tool == "permission_policy" and action == "ask" and _stops_denying(params)):
        return f"{tool} {action}"
    undone = own_code.undone_place(tool, action, params)
    if undone and is_rule(undone):
        return f"{tool} sobre {undone}"
    if _command_touches(tool, params):
        return f"{tool} sobre un archivo de reglas"
    if action not in _READ_ACTIONS:
        for _, text in own_code._values(params):
            name = next((n for n in _NAMES if n in text.lower()), None)
            if name:
                return f"{tool} sobre {name}"
    reads = action in _READ_ACTIONS or known.level_of(tool, params) == known.SAFE
    return f"{tool} sobre un archivo de reglas" if _places_touch(action, params, reads) else None
