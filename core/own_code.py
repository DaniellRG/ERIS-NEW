"""Does a tool call change ERIS's own source tree? The permission gate asks this.

The owner decided that she never changes her own code without his yes, whatever tool
she uses, so a call is judged by where it would write: the path is resolved as the
disk does it (relative, links, short names, upper case). Her data, her memory, the
logs and the documents of the owner are not code.

A shell has no declared target. For a command this looks at the files it names, the
folder it runs in and git's own orders. What it cannot see: a program or a script
kept somewhere else that writes here by itself, and a name built while it runs.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# What each PC keeps inside the repo, and documents: not code.
_NOT_CODE = {"data", "memory", "vault", "logs", "backups", "graphify-out", "__pycache__", ".pytest_cache",
             "desktop", "documents", "eris_workspace", "eris_scripts", "snapshots", "build", "dist"}
_PER_PC = re.compile(r"(config/[^/]+\.json|skills/(evolution_learning|synced)(/.*)?|core/sub_agent_registry\.json|"
                     r"actions/(custom_[^/]*\.json|data(/.*)?)|.*\.log(\.\d+)?|(.*/)?__pycache__(/.*)?)")
_CODE_SUFFIXES = {".py", ".pyw", ".pyi", ".pyd", ".pth", ".sh", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".js",
                  ".dll", ".exe", ".so", ".toml", ".cfg", ".ini", ".yml", ".yaml"}

# Tools about her own code: the actions that change it, None for all of them.
OWN_TOOLS = {
    "self_modify": {"apply", "modify", "add_function", "add_import", "rollback"},
    "self_edit": {"edit_file", "append_file", "create_file", "restore_backup"},
    "self_extend": {"implement", "register", "extend", "revert"},
    "tool_creator": None,
    "tool_creation": {"create", "delete"},
    "auto_programmer": {"create_tool", "fix_tool"},
    "fabrica": {"crear_tool", "crear_libreria"},
    "dev_agent": {"implement", "full_pipeline", "verify_all", "fix_errors", "rewrite_git_history"},
    "self_heal": {"auto_fix"},
    "self_healing": {"fix_syntax"},
    "self_healing_loop": {"fix_file", "rollback"},
    "auto_healer": {"fix_imports", "auto_fix"},
    "code_guard": {"fix", "fix_w"},
    "evolucion": {"rectify", "sync", "evolve", "care", "autocare"},
    "agi_self_improve": {"apply"},
    "eris_guardian": {"fix"},
    "guardiana": {"repair"},
    "self_protection": {"heal", "restore"},
    "training_pipeline": {"heal"},
    "eris_updater": {"update", "rollback"},
    "eris_update": {"update", "rollback"},
}
# Tools that work on her tree when the call names no place of its own.
_HERE_BY_DEFAULT = {
    "refactoring_engine": {"rename", "bulk_rename", "move", "extract"},
    "cicd_builder": {"generate", "custom"},
}
# Tools that take a file of hers without changing it: they check it or send it.
_READERS = {"run_checks", "test_runner", "coverage_reporter", "code_graph", "ci_cd", "send_message",
            "telegram_bot", "eris_bar", "whatsapp_web", "kde_connect", "gmail_control", "email_manager",
            "send_sms", "unified_communications"}
# Actions that open, run, read or send what they name.
_LOOKS = ("open", "read", "run", "test", "explain", "analy", "send", "upload", "list", "find", "search", "show",
          "view", "play", "start", "watch", "status", "get", "diff", "check", "scan", "preview", "launch")
_COPIES = ("copy", "backup", "compress", "zip", "export", "convert", "duplicate")
_WRITES = ("create", "write", "generate", "make", "export", "new_file", "word", "excel", "powerpoint", "text", "pptx")
_OUTPUTS = {"output", "output_path", "output_file", "output_dir", "out", "save_path", "dest", "destination"}

_PLACE = re.compile(r"path|file|dir|folder|carpeta|archivo|source|src|dest|target|output|^out$|location", re.I)
_NOT_PLACES = {"workspace", "cwd", "repo", "repo_path"}  # where a job runs; each of its own calls is judged
_REMOTE = {"ssh_remote", "pentest_lab"}  # their commands run on another computer
_TERMINALS = {"terminal_agent", "shell_session", "shell_executor"}

# git: the actions that change the files, and the parameter that names the repository.
_GIT_TOOLS = {
    "git_control": ("path", {"pull", "merge", "checkout", "rm", "stash", "stash_pop", "stash_apply", "reset",
                             "reset_hard", "clean", "restore", "apply", "filter_branch"}),
    "git_daily": ("path", {"sync"}),
    "git_smart": ("repo_path", {"stash"}),
    "git_autonomo": ("repo", set()),
    "devops_pipeline": ("", {"git_merge", "git_branch_switch", "git_stash", "git_stash_pop"}),
}
_GIT_CHANGES = {"pull", "merge", "checkout", "switch", "restore", "reset", "stash", "apply", "am", "rebase", "revert",
                "cherry-pick", "clean", "rm", "mv", "bisect", "read-tree", "checkout-index", "filter-branch",
                "submodule", "sparse-checkout"}
_GIT_HARMLESS = {"add", "commit", "status", "log", "diff", "show", "branch", "fetch", "push", "tag", "remote",
                 "rev-parse", "ls-files", "blame", "reflog", "describe"}
_GIT = re.compile(r"(?:^|[\s\"'(])(?:\S*[\\/])?git(?:\.exe)?\s+((?:-\S+\s+(?:(?<=-C )\S+\s+|(?<=-c )\S+\s+)?)*)([\w-]+)(.*)$",
                  re.I | re.S)

_GH_CHECKOUT = re.compile(r"\bgh(?:\.exe)?\s+(pr\s+checkout|repo\s+sync)\b", re.I)
_HERE = re.compile(r"%cd%|\$\{?pwd\}?|\$\(pwd\)", re.I)

_CHECKS = re.compile(r"\S*python\S*\s+-m\s+(pytest|py_compile)\b[^<>`$()]*", re.I)
_READS = re.compile(r"(type|dir|findstr|rg|gc|gci|sls|get-content|get-childitem|select-string|select-object|"
                    r"measure-object)\b[^<>`$(){}]*", re.I)
_QUIET = re.compile(r"\d?>\s*&\d|[\d&]?>\s*(/dev/null|\$null|nul)\b", re.I)
_CD = re.compile(r"^(?:cd|chdir|pushd|set-location|sl)\s+(?:/d\s+|-(?:literal)?path\s+)?(.+)$", re.I | re.S)
_WORDS = re.compile(r"[\s\"'`=,;|&<>(){}\[\]]+")


# ── places ──────────────────────────────────────────────────────────────────

def _full(place: str, cwd: Path) -> Path | None:
    """The real place on the disk, or None when the text cannot be one of this PC."""
    text = str(place).strip().strip("\"'")
    if not text or "\0" in text:
        return None
    if text.lower().startswith("file:"):
        text = re.sub(r"^file:/*", "" if os.name == "nt" else "/", text, flags=re.I)
    elif re.match(r"[a-z][a-z0-9+.-]+://", text, re.I):  # an address (`C://x` is a disk)
        return None
    text = os.path.expandvars(os.path.expanduser(text))
    if os.name == "nt":
        text = re.sub(r"^[\\/]{2}[?.][\\/](?!UNC)", "", text)
        share = re.match(r"^[\\/]{2}(?:\?[\\/]UNC[\\/])?([^\\/]+)", text)
        if share and share[1].lower() not in ("localhost", "127.0.0.1", os.environ.get("COMPUTERNAME", "").lower()):
            return None  # another computer; asking the disk about it could take a minute
    path = Path(text)
    if not path.is_absolute():
        path = _his_folder(text) or cwd / path
    try:
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        return Path(os.path.abspath(path))


def _his_folder(text: str) -> Path | None:
    """`descargas/x.py` is his folder, as the file tools read it."""
    from core.user_folders import _BY_NAME, folder
    first, _, rest = text.replace("\\", "/").partition("/")
    kind = _BY_NAME.get(first.lower())
    return Path(folder(kind)) / rest if kind else None


def inside(place: str | Path, cwd: Path | None = None) -> Path | None:
    """The place as seen from her tree, or None when it is somewhere else."""
    path = _full(str(place), cwd or BASE)
    if path is None:
        return None
    for parent in (path, *path.parents):
        try:
            if os.path.samefile(parent, BASE):
                return path.relative_to(parent)
        except (OSError, ValueError):
            continue  # not there yet
    return None


def is_code(place: str | Path, cwd: Path | None = None) -> bool:
    """A file or folder of her source tree, there already or not."""
    rel = inside(place, cwd)
    if rel is None:
        return False
    # Windows ignores dots and spaces at the end of a name, and `x.py::$DATA` is x.py.
    parts = [p.split(":")[0].rstrip(" .").lower() if os.name == "nt" else p for p in rel.parts]
    if not parts:
        return True
    if parts[0].lower() in _NOT_CODE or _PER_PC.fullmatch("/".join(parts)):
        return False
    if len(parts) > 1 and (parts[0] == ".git" or (BASE / parts[0]).is_dir()):
        return True
    # The root, or a folder that is not there yet: a document there is not code.
    return (BASE / rel).exists() or Path(parts[-1]).suffix.lower() in _CODE_SUFFIXES


def _values(value, key: str = ""):
    """(key, text) of every short text of a call, also inside lists and JSON."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _values(v, str(k))
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _values(v, key)
    elif isinstance(value, (str, Path)) and str(value).strip():
        text = str(value).strip()
        if text[0] in "[{":
            try:
                yield from _values(json.loads(text), key)
                return
            except ValueError:
                pass
        if len(text) < 4096:
            yield key, text


def _named_places(params: dict) -> list[tuple[str, str]]:
    from core.user_folders import _NOT_PATHS
    found = []
    for key, text in _values(params):
        if key in _NOT_PATHS or key in _NOT_PLACES:
            continue
        if _PLACE.search(key):
            found += [(key, text), *((key, part) for part in re.split(r"[,;\n]", text)[:200] if part.strip() != text)]
        elif re.search(r"[\\/]", text) and "\n" not in text:
            found.append((key, text))
    return found


# ── git and commands ────────────────────────────────────────────────────────

def _workspace() -> Path:
    return Path(os.environ.get("ERIS_WORKSPACE") or BASE)


def _her_repo(where: str | Path, cwd: Path | None = None) -> bool:
    """git, run in this folder, works on her repository (not on one kept inside it)."""
    rel = inside(where, cwd)
    if rel is None:
        return False
    return not any((BASE / part / ".git").exists() for part in (rel, *rel.parents) if part != Path("."))


def _names_code(text: str, cwd: Path) -> bool:
    """A command or a piece of code names a file or folder of her tree."""
    flat = re.sub(r"[\\/]+", "/", text).lower()
    for m in re.finditer(re.escape(BASE.as_posix().lower()) + r"(?![\w.-])(/[^\s\"'<>|;&]*)?", flat):
        if is_code(m[0]):
            return True
    words = {w for w in _WORDS.split(text) if re.search(r"[\\/.]", w) or (cwd / w).is_dir()}
    return any(is_code(w, cwd) for w in sorted(words)[:300] if not w.startswith("-"))


def _command_changes(command: str, cwd: Path, chosen: bool) -> bool:
    """``chosen``: somebody took the command to that folder, it is not just where she starts."""
    from core.permission_gate import _is_safe_command
    command = _HERE.sub(".", _QUIET.sub(" ", command))
    for piece in re.split(r"&&|\|\||[;|&\r\n]", command):
        piece = piece.strip().strip("\"'").strip()
        if not piece or _is_safe_command(piece) or _READS.fullmatch(piece) or _CHECKS.fullmatch(piece):
            continue
        moved = _CD.match(piece)
        if moved:
            cwd, chosen = _full(moved[1], cwd) or cwd, True
            continue
        if _GH_CHECKOUT.search(piece) and _her_repo(cwd):
            return True
        git = _GIT.search(piece)
        if git:
            order = git[2].lower()
            place = re.search(r"-C\s+(\S+)|--work-tree[=\s](\S+)", git[1])
            if order in _GIT_CHANGES and not re.match(r"\s+(list|show)\b", git[3]):
                if _her_repo((place[1] or place[2]) if place else cwd, cwd):
                    return True
                continue
            if order in _GIT_HARMLESS and not re.search(r"[<>`$(]|--output|--exec|--ext-diff", git[3]):
                continue
        if (chosen and is_code(cwd)) or _names_code(piece, cwd):
            return True
    return False


def _runs_in(tool: str, params: dict) -> tuple[Path, bool]:
    """(folder, chosen) where a command of this tool would run."""
    place = params.get("cwd") or params.get("workdir")
    start = _workspace() if tool == "devops_pipeline" else BASE
    if tool in _TERMINALS:
        from core import shell_session
        session = shell_session._session
        if session is not None and getattr(session, "cwd", None):
            start = _full(str(session.cwd), BASE) or BASE
    if place:
        return _full(str(place), start) or start, True
    return start, inside(start) not in (None, Path("."))


def _shell_changes(tool: str, params: dict) -> bool:
    from core.shell_unmask import variants
    if tool in _REMOTE:
        return False
    keys = ("command", "cmd", "script") + (("target",) if tool in _TERMINALS else ())
    texts = [" ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
             for v in (params.get(k) for k in keys) if v]
    if texts:
        cwd, chosen = _runs_in(tool, params)
        if any(_command_changes(text, cwd, chosen) for raw in texts for text in variants(raw)):
            return True
    if "sandbox" in tool and params.get("code"):  # it runs in a folder of its own
        return _names_code(str(params["code"]), BASE / "data" if tool == "code_sandbox" else Path(BASE.anchor))
    return False


# ── the question ────────────────────────────────────────────────────────────

def changes(tool: str, action: str, params: dict, harmless: bool = False) -> bool:
    """The call would change her source tree. ``harmless``: the gate knows the action
    as one that only reads or makes something new, so only what it writes counts."""
    action = action.replace(" ", "_")
    if tool == "undo":
        return not harmless and _undoes_code(params)
    if tool in _GIT_TOOLS:
        key, orders = _GIT_TOOLS[tool]
        where = params.get(key) or params.get("path") or (_workspace() if tool == "devops_pipeline" else BASE)
        return (action in orders and _her_repo(str(where))) or _shell_changes(tool, params)
    if tool in _READERS:
        return False
    places = _named_places(params)
    if tool in OWN_TOOLS:
        orders = OWN_TOOLS[tool]
        if orders is None or action in orders:
            files = [text for key, text in places if key in ("file", "path", "file_path")]
            return tool != "self_edit" or not files or any(map(is_code, files))
    if action in _HERE_BY_DEFAULT.get(tool, ()) and not any(key in ("path", "output_dir") for key, _ in places):
        if is_code(_workspace()):
            return True
    if _shell_changes(tool, params):
        return True
    if harmless:
        places = [(k, v) for k, v in places if k in _OUTPUTS or action.startswith(_WRITES)]
    elif action.startswith(_LOOKS):
        places = [(k, v) for k, v in places if k in _OUTPUTS]
    elif action.startswith(_COPIES) and any(k in _OUTPUTS for k, _ in places):
        places = [(k, v) for k, v in places if k in _OUTPUTS]
    if tool == "obsidian_note":  # a name there is a note of her vault
        places = [(k, v) for k, v in places if Path(v).is_absolute() or ".." in v]
    return any(is_code(text) for _, text in places)


def _undoes_code(params: dict) -> bool:
    """The change that `undo` would take back is one of her code."""
    from core import file_undo
    log = file_undo._load_log()
    n = max(1, int(params.get("n") or 1))
    return n <= len(log) and is_code(log[-n].get("path") or "")
