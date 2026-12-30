"""Does a tool call change ERIS's own source tree? The permission gate asks this.

The owner decided that she never changes her own code without his yes, whatever tool
she uses, so a call is judged by where it would write: the path is resolved as the
disk does it (relative, links, short names, upper case). Her data, her memory, the
logs and the documents of the owner are not code.

A shell has no declared target. For a command this looks at the files it names, the
folder it runs in and git's own orders. What it cannot see: a program or a script
kept somewhere else that writes here by itself, aliases, unknown writers, archive contents, and names built while running.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# What each PC keeps inside the repo, and what she makes for him: not code.
_NOT_CODE = {"data", "memory", "vault", "logs", "backups", "desktop", "documents", "eris_workspace", "eris_scripts",
             "snapshots", "build", "dist", "reports", "research_notes", "voices", "models", "obsidian_vault"}
_CACHES = {"__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", "graphify-out"}
_PER_PC = re.compile(r"skills/(evolution_learning|synced)(/.*)?|skills/skills_index\.\w+|core/sub_agent_registry\.(json|tmp)|"
                     r"actions/(custom_(?!registry|tools)[^/]*\.json|data(/.*)?)|mobile/eris_mobile\.config\.json|"
                     r"\.atl/[^/]*\.cache\.json|.*\.log(\.\d+)?")
# Not programs, but they decide what she may do or what is always in her prompt.
_DECIDES = {"config/tool_risk.json", "config/standing_permissions.json", "config/zone_policy.json",
            "memory/change_proposals.json", "memory/evolved_prompt_rules.json"}
_MEMORY_CODE = {"memory/__init__.py", "memory/memory_manager.py", "memory/config_manager.py"}
_ORDERS = ("requirements", "agents.md", "claude.md", "dockerfile")  # root files that somebody obeys
# A new one of these in docs/ is a document, whatever wrote it.
_PLAIN = {".txt", ".md", ".rst", ".doc", ".docx", ".odt", ".pdf", ".csv", ".xls", ".xlsx", ".ods", ".ppt", ".pptx"}
_CODE_SUFFIXES = {".py", ".pyw", ".pyi", ".pyd", ".pth", ".sh", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".js",
                  ".dll", ".exe", ".so", ".toml", ".cfg", ".ini", ".yml", ".yaml", ".bash", ".cjs", ".mjs", ".ts",
                  ".html", ".htm", ".css", ".qss", ".service"}

# Tools about her own code: the actions that change it, None for all of them.
OWN_TOOLS = {
    "self_modify": {"apply", "modify", "add_function", "add_import", "rollback"},
    "self_edit": {"edit_file", "append_file", "create_file", "restore_backup"},
    "self_extend": {"implement", "register", "extend", "revert"},
    "tool_creator": None,
    "tool_creation": {"create", "delete"},
    "auto_programmer": {"create_tool", "fix_tool"},
    "fabrica": {"crear_tool", "crear_libreria", "borrar", "restaurar", "reconciliar"},
    "auto_fabrica": {"scan", "crear", "run"},
    "barreras": {"crear", "bucle"},
    "skill_marketplace": {"install", "publish", "update", "remove"},
    "skill_system": {"install", "publish", "update", "remove", "load_plugin", "reload_plugin"},
    "plugin_marketplace": {"install", "uninstall"},
    # A coding agent working in her repository.
    "opencode_bridge": {"send", "ab", "setup"},
    "ask_opencode": None,
    "dev_agent": {"implement", "full_pipeline", "verify_all", "fix_errors", "rewrite_git_history"},
    "self_heal": {"auto_fix"},
    "self_healing": {"fix_syntax"},
    "self_healing_loop": {"fix_file", "rollback"},
    "auto_healer": {"fix_imports", "auto_fix"},
    "code_guard": {"fix", "fix_w", "config"},  # config names the files that it fixes later
    "evolucion": {"tick", "rectify", "sync", "evolve", "care", "autocare"},
    "agi_self_improve": {"apply"},
    "eris_guardian": {"fix", "monitor", "start", "scan"},  # scan with a target repairs it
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
_UNDOES = {"undo": None, "file_api": {"deshacer", "undo", "restore_undo"}}  # None: every action
# Actions that open, run, read or send what they name.
_LOOKS = ("open", "read", "run", "test", "explain", "analy", "send", "upload", "list", "find", "search", "show",
          "view", "play", "start", "watch", "status", "get", "diff", "check", "scan", "preview", "launch")
_COPIES = ("copy", "backup", "compress", "zip", "export", "convert", "duplicate")
_WRITES = ("create", "write", "generate", "make", "export", "new_file", "word", "excel", "powerpoint", "text", "pptx",
           "screenshot", "pdf", "record", "save", "audio_record")
_OUTPUT = re.compile(r"^out($|_|put|file|dir)|output|^dest|destin|^dst|^save($|_)|salida|guardar|^to_(folder|dir|file)|"
                     r"^(export|target)_(path|file|dir)", re.I)
_INPUT = re.compile(r"source|^src|input|origen|template|^image|_input$", re.I)

_PLACE = re.compile(r"path|file|dir|folder|carpeta|archivo|source|src|dest|dst|target|output|^out$|location|"
                    r"^rutas?$|^ruta_|salida|save_as", re.I)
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

# A check of her code, as long as every option is one that writes nothing.
_PYTEST_ARG = (r"(?:-[qvxsl]+|-r\w+|-(?:k|m|n)\s+(?:\"[^\"]*\"|'[^']*'|[^\s\"'-]\S*)|-p\s+no:\w+|"
               r"--(?:lf|ff|sw|nf|co|quiet|verbose|exitfirst|last-failed|failed-first|collect-only|no-header|no-summary)|"
               r"--(?:tb|maxfail|durations|timeout|color|ignore|deselect)=\S+|[^\s-]\S*)")
_CHECKS = re.compile(rf"(?![^\0]*[<>`$()])\S*python\S*\s+-m\s+(?:pytest|py_compile)(?:\s+{_PYTEST_ARG})*\s*", re.I)
_REPORT = re.compile(r"\s--(?:junit-?xml|log-file|report-log|html)=([^\s\"'<>`$()]+)(?=\s|$)", re.I)
# Another AI that writes code, started in her repository.
_AGENTS = re.compile(r"^(?!\s*(?:where|which|gcm|get-command|winget|scoop|choco|npm|pip|uv|echo|mkdir)\b).*?(?:^|[\s\"'\\/])(opencode|claude|codex|aider|gemini|cursor-agent|copilot|goose)(?:\.(?:exe|cmd|ps1))?"
                     r"[\"']?(?!\s+(?:--?(?:version|help)|-[vh]|login|logout|auth|status|models)\b)(?=\s|$)", re.I | re.S)
_GIT_PLANTS = re.compile(r"\b(core\.(hookspath|fsmonitor|editor|pager|sshcommand)|alias\.|filter\.|include|"
                         r"diff\.\S*(command|textconv|external))", re.I)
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


def clean_parts(rel: Path) -> list[str]:
    """Windows ignores dots and spaces at the end of a name, and `x.py::$DATA` is x.py."""
    return [p.split(":")[0].rstrip(" .").lower() if os.name == "nt" else p for p in rel.parts]


def is_output(key: str) -> bool:
    return bool(_OUTPUT.search(key))


def is_code(place: str | Path, cwd: Path | None = None) -> bool:
    """A file or folder of her source tree, there already or not."""
    rel = inside(place, cwd)
    return rel is not None and is_hers(rel, BASE)


def is_hers(rel: Path, base: Path) -> bool:
    """The one answer to "is this her own code", for a place inside her folder ``base``.
    ``core/change_guard.py`` asks it in every write of the process: no imports, no slow work."""
    parts = [p.lower() for p in clean_parts(rel)]
    if not parts:
        return True
    name, top, suffix = "/".join(parts), parts[0], os.path.splitext(parts[-1])[1]
    if name in _DECIDES:
        return True
    if _CACHES & set(parts) or _PER_PC.fullmatch(name):
        return False
    if top == "memory":  # two of her modules live between her memories
        return name in _MEMORY_CODE
    if top in _NOT_CODE:
        return False
    if top == "config" and len(parts) > 1:  # settings; core/rule_files.py looks after them
        return suffix in _CODE_SUFFIXES
    # A new document, and the text of a new skill, are not code; the ones that are there already are.
    if (top == "docs" and suffix in _PLAIN or name.startswith("skills/user_created/") and suffix not in _CODE_SUFFIXES) \
            and not (base / rel).exists():
        return False
    if len(parts) > 1 and (top == ".git" or (base / parts[0]).is_dir()):
        return True
    # The root, or a folder that is not there yet: a document there is not code.
    return (base / rel).exists() or suffix in _CODE_SUFFIXES or parts[-1].startswith(_ORDERS)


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


def tokens(text: str) -> list[str]:
    """The words of a command that may be a place, also glued to their option
    (`-Path:core\\x`, `/out:core\\x`, `-ocore/x`)."""
    words = set()
    for word in _WORDS.split(text):
        word = re.sub(r"^[\w.\\]*filesystem::", "", word, flags=re.I)
        option = re.match(r"(?:--?|/)[A-Za-z][\w-]*:(.+)", word) or re.match(r"-[A-Za-z](.*[\\/.].*)", word)
        if option:
            words.add(option[1])
        value = re.match(r"[A-Za-z][\w-]+:(.+)", word)  # `html:core`; one letter is a disk
        if value:
            words.add(value[1])
        if not word.startswith("-"):
            words.add(word)
    return sorted(words - {""})


def _names_code(text: str, cwd: Path) -> bool:
    """A command or a piece of code names a file or folder of her tree."""
    flat = re.sub(r"[\\/]+", "/", text)
    needle = re.escape(BASE.as_posix()) + r"(?![\w.-])(/[^\s\"'<>|;&]*)?"
    flags = re.I if os.name == "nt" else 0
    for m in re.finditer(needle, flat, flags):
        if is_code(m[0]):
            return True
    words = [w for w in tokens(text) if re.search(r"[\\/.]", w) or (cwd / w).is_dir()]
    return any(is_code(w, cwd) for w in words[:300])


def pieces(command: str, cwd: Path, chosen: bool):
    """(order, folder it runs in, chosen) of each order of a command that does more than
    read. ``chosen``: somebody took it to that folder, it is not just where she starts."""
    from core.permission_gate import _is_safe_command
    def report(found):
        from core.rule_files import is_rule
        return found[0] if is_code(found[1], cwd) or is_rule(found[1], cwd) else " "
    command = _HERE.sub(".", _QUIET.sub(" ", command))
    for piece in re.split(r"&&|\|\||[;|&\r\n]", command):
        piece = piece.strip().strip("\"'").strip()
        if not piece or _is_safe_command(piece) or _READS.fullmatch(piece) or _CHECKS.fullmatch(_REPORT.sub(report, piece)):
            continue
        moved = _CD.match(piece)
        if moved:
            cwd, chosen = _full(moved[1], cwd) or cwd, True
            continue
        yield piece, cwd, chosen


# Some writers never name their destination. Conservatively include even
# listing/dry-run modes and explicit output elsewhere when launched here.
_IMPLICIT_WRITE = re.compile(
    r"(?:^|[\\/\s])(?:tar|bsdtar|unzip|7z(?:a|r)?|unrar|patch|wget|expand-archive|"
    r"ruff\s+format|black|isort|prettier|cargo\s+fmt|go\s+fmt)(?:\.exe)?(?:\s|$)", re.I
)


_CURL_WRITE = re.compile(
    r"(?i:(?:^|[\\/\s])curl(?:\.exe)?(?=\s)).*?(?:^|\s)(?:-[a-zA-Z]*[Oo]|--(?:remote-name|output)\b)"
)


def _command_changes(command: str, cwd: Path, chosen: bool) -> bool:
    for piece, cwd, chosen in pieces(command, cwd, chosen):
        if (_IMPLICIT_WRITE.search(piece) or _CURL_WRITE.search(piece)) and is_code(cwd):
            return True
        if (_GH_CHECKOUT.search(piece) or _AGENTS.search(piece)) and _her_repo(cwd):
            return True
        git = _GIT.search(piece)
        if git:
            order = git[2].lower()
            place = re.search(r"-C\s+(\S+)|--work-tree[=\s](\S+)", git[1])
            if _GIT_PLANTS.search(git[1]) or (order == "config" and _GIT_PLANTS.search(git[3])):
                return True  # a command that git will run later
            if order in _GIT_CHANGES and not (order == "stash" and re.match(r"\s+(list|show)\b[^<>`$(]*$", git[3])):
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


def command_texts(tool: str, params: dict) -> list[str]:
    keys = ("command", "cmd", "script") + (("target",) if tool in _TERMINALS else ())
    return [" ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
            for v in (params.get(k) for k in keys) if v]


def _shell_changes(tool: str, params: dict) -> bool:
    from core.shell_unmask import variants
    if tool in _REMOTE:
        return False
    texts = command_texts(tool, params)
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
    if tool in _UNDOES and (tool == "undo" or action in _UNDOES[tool]):
        place = undone_place(tool, action, params)
        return not harmless and bool(place) and is_code(place)
    if tool == "eris_guardian" and action == "scan":
        return bool(params.get("target")) and bool(params.get("repair", True))  # as the tool reads it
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
        places = [(k, v) for k, v in places if is_output(k) or (action.startswith(_WRITES) and not _INPUT.search(k))]
    elif action.startswith(_LOOKS):
        places = [(k, v) for k, v in places if is_output(k)]
    elif action.startswith(_COPIES) and any(is_output(k) for k, _ in places):
        places = [(k, v) for k, v in places if is_output(k)]
    if tool == "obsidian_note":  # a name there is a note of her vault
        places = [(k, v) for k, v in places if Path(v).is_absolute() or ".." in v]
    return any(is_code(text) for _, text in places)


def undone_place(tool: str, action: str, params: dict) -> str:
    """The file whose last change this call would take back; "" when it is not an undo."""
    if tool not in _UNDOES or (tool != "undo" and action not in _UNDOES[tool]):
        return ""
    from core import file_undo
    log = file_undo._load_log()
    n = max(1, int(params.get("n") or 1))
    return str(log[-n].get("path") or "") if n <= len(log) else ""
