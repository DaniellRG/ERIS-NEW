"""
core/permission_gate.py — Permission gate for dangerous operations in ERIS.

Automatically detects risky actions and requests user confirmation
before executing them. Supports:
  - File deletion/overwrite
  - Shell commands (rm, del, format, etc.)
  - Git push/force push
  - Network operations
  - System modifications
  - Custom rules

Integration: tool_dispatcher calls gate before executing dangerous tools.

What the gate does not recognise asks (`core/known_actions.py` says what is known),
and a check that cannot be made counts as a risk: it never means "safe".

F5b (2026-10-13): este gate es el ÁRBITRO ÚNICO de riesgo. Resuelve, en orden de
precedencia: config/tool_risk.json (override declarativo del dueño) >
data/permission_rules.json (reglas del usuario) > heurística por tool/comando >
core/known_actions.py > lo desconocido pregunta.
El Custodio (`guard_check`) sigue adelante con sus bloqueos duros de patrón.
"""
from __future__ import annotations

import re
import threading
import time
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Optional, Callable
from enum import Enum
from dataclasses import dataclass, field

from core import known_actions as known

_BASE = Path(__file__).resolve().parent.parent
_DATA_DIR = _BASE / "data"
_DATA_DIR.mkdir(parents=True, exist_ok=True)
_PERMISSION_LOG = _DATA_DIR / "permission_log.json"
_PERMISSION_RULES = _DATA_DIR / "permission_rules.json"
# Override declarativo del dueño, por tool y por tool.action (máxima prioridad).
_TOOL_RISK = _BASE / "config" / "tool_risk.json"

_rules_cache: dict = {}
_rules_mtime: float = 0.0
_tool_risk_cache: dict = {}
_tool_risk_mtime: float = 0.0

# F4 (2026-10-14): política de ZONAS (diseño §6). `protegida` (SO, datos
# personales, red de casa) SIEMPRE pide OK. Without the module no zone can be
# judged, so every call counts as protected (`_zona_desc`).
try:
    from core.zone_policy import evaluar_zona as _evaluar_zona, texto_de as _zona_texto
except Exception:  # pragma: no cover
    _evaluar_zona = None
    _zona_texto = None


def _read_rules(path: Path) -> dict:
    """The owner's rules in this file. An unreadable one raises: it may hold a denial."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data and not isinstance(data, dict):
        raise ValueError(f"{path.name}: se esperaba un objeto")
    return data or {}


def _reload_tool_risk() -> dict:
    """Lee config/tool_risk.json (cacheado por mtime).

    Formato: {"tool": "safe|ask|deny", "tool.action": "..."}. Arranca vacío:
    sin archivo, el gate hereda el comportamiento actual (permission_rules.json
    + heurística). Es la vía para marcar riesgo por tool SIN tocar las 510
    declaraciones. Raises when the file is there and cannot be read."""
    global _tool_risk_cache, _tool_risk_mtime
    if _TOOL_RISK.exists():
        m = _TOOL_RISK.stat().st_mtime
        if m != _tool_risk_mtime:
            _tool_risk_cache = _read_rules(_TOOL_RISK)
            _tool_risk_mtime = m
    elif _tool_risk_mtime:
        # El archivo se borró: invalidar la caché.
        _tool_risk_cache, _tool_risk_mtime = {}, 0.0
    return _tool_risk_cache


def _reload_rules() -> dict:
    """Lee data/permission_rules.json (cacheado por mtime).
    Formato: {"tool": "allow|ask|deny", "tool.action": "...", "*": "..."}.
    Raises when the file is there and cannot be read."""
    global _rules_cache, _rules_mtime
    if not _PERMISSION_RULES.exists():
        return {}
    m = _PERMISSION_RULES.stat().st_mtime
    if m != _rules_mtime:
        _rules_cache = _read_rules(_PERMISSION_RULES)
        _rules_mtime = m
    return _rules_cache

# Risky command patterns
DANGEROUS_COMMANDS = [
    (re.compile(r"\brm\s+(-[rf]+\s+)?/", re.I), "Eliminar archivos/directorios críticos"),
    (re.compile(r"\bdel\s+(/[sfq]\s+)?[A-Z]:\\", re.I), "Eliminar archivos en Windows"),
    (re.compile(r"\bformat\s+[A-Z]:", re.I), "Formatear disco"),
    (re.compile(r"\brmdir\s+(/s\s+)?[A-Z]:\\", re.I), "Eliminar directorio en Windows"),
    (re.compile(r"\bRemove-Item\s+(-Recurse)?\s+\"", re.I), "Eliminar con PowerShell"),
    (re.compile(r"\bgit\s+push\s+--force", re.I), "Git force push"),
    (re.compile(r"\bgit\s+push", re.I), "Git push"),
    (re.compile(r"\bgit\s+reset\s+--hard", re.I), "Git reset hard"),
    (re.compile(r"\bshutdown\b", re.I), "Apagar/reiniciar sistema"),
    (re.compile(r"\bsudo\s+reboot\b", re.I), "Reiniciar con sudo"),
    (re.compile(r"\breboot\b", re.I), "Reiniciar sistema"),
    (re.compile(r"\bhalt\b", re.I), "Detener sistema"),
    (re.compile(r"\bpoweroff\b", re.I), "Apagar sistema"),
    (re.compile(r"\bsystemctl\s+(stop|disable|restart)", re.I), "Detener servicio"),
    (re.compile(r"\bnet\s+user", re.I), "Modificar usuarios"),
    (re.compile(r"\bmkfs\b", re.I), "Formatear sistema de archivos"),
    (re.compile(r"\bdd\s+if=", re.I), "Sobreescibir disco con dd"),
    (re.compile(r"\bdd\b[^\n]*\bof=/dev/(sd|nvme|hd|mmcblk)", re.I), "Escribir directo a disco con dd"),
    (re.compile(r">\s*/dev/(sd|nvme|hd|mmcblk)", re.I), "Redirigir a dispositivo de bloque"),
    (re.compile(r"(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da|k)?sh\b", re.I), "Pipe de descarga a shell"),
    (re.compile(r"\brm\s+(-[rf]+\s+)+(~|/home|\$HOME)(/|\s|$)", re.I), "Borrar home del usuario"),
    # Borrado genérico (2026-10-20): CUALQUIER rm/rmdir/del pide OK, para que
    # "no se borra sin OK explícito" se sostenga aunque el riesgo medio se
    # auto-permita. Los de arriba (rm -rf /, rm -rf ~) siguen ganando por orden.
    (re.compile(r"\brm\b", re.I), "Borrar archivos (rm)"),
    (re.compile(r"\brmdir\b", re.I), "Borrar directorio (rmdir)"),
    (re.compile(r"\bdel\b", re.I), "Borrar archivo (del)"),
    (re.compile(r"\bRemove-Item\b", re.I), "Borrar con PowerShell"),
]

# Risky tools (tool_name -> risk description)
DANGEROUS_TOOLS = {
    "delete": "Eliminar archivo",
    "write": "Sobreescribir archivo",
    "elevated": "Ejecutar como admin",
    "shell_execute": "ShellExecute COM",
    "force_push": "Git force push",
    "clean": "Git clean (elimina archivos sin trackear)",
    "terminal_agent": "Ejecutar comando shell",
    "shell_session": "Ejecutar comando shell",
    "pc_control": "Control de energia/hardware",
    "process_manager": "Gestionar procesos del sistema",
    "git_control": "Operaciones de git (push, force, etc.)",
    "shutdown_eris": "Apagar ERIS",
    "run_checks": "Ejecutar tests, lint o compilación del workspace (corre código del proyecto)",
}

# Tools (other than terminal_agent/shell_session) that run a raw shell command
# from `command`/`cmd`/`script`: tool -> (actions that run it or None = any,
# persistent = the command is stored and runs later unattended).
_SHELL_COMMAND_TOOLS = {
    "terminal_commands": (None, False),
    "ssh_remote": (None, False),
    "pentest_lab": (None, False),
    "auto_agent": (None, False),
    "docker_deploy": (None, False),
    "devops_pipeline": ({"run_command", "run_tests", "test_loop"}, False),
    "maintenance": (None, True),
    "task_scheduler": (None, True),
    "cron_scheduler": (None, True),
}

# The calls of those tools that do run the command they are given and nothing else:
# only there a read-only command makes the call safe (`auto_agent execute` with a
# harmless `command` next to it runs its plan, not the command).
_RUNS_THE_COMMAND = {("terminal_commands", "exec"), ("ssh_remote", "exec"), ("devops_pipeline", "run_command")}

# Tools that are a terminal, and their actions that start something by its name.
_SHELL_TOOLS = ("terminal_agent", "shell_session", "shell_executor")
_SHELL_LAUNCH = {"open", "win_r", "preview"}

# Tools that always need confirmation (riesgo alto intrínseco, sin importar args)
ALWAYS_CONFIRM = {"elevated", "shell_execute", "shutdown_eris"}

# Comandos de solo lectura que NO piden confirmación (evaluación por comando).
_SAFE_PREFIXES = (
    "ls", "cat", "pwd", "echo", "whoami", "date", "uptime", "uname", "df", "du",
    "free", "grep", "head", "tail", "wc", "which", "whereis", "file", "stat",
    "tree", "ps", "top", "env", "printenv", "hostname", "id", "groups",
    "locale", "cal", "less", "more", "man", "clear",
    "git status", "git log", "git diff", "git show", "git branch",
    "git remote -v", "git rev-parse",
)


def _dangerous_command(cmd: str) -> str | None:
    """Description of the first dangerous pattern the command matches, as
    written or with its shell disguises removed (s\\udo, 's'+'udo', r^m)."""
    from core.shell_unmask import variants
    for text in variants(cmd):
        for pattern, desc in DANGEROUS_COMMANDS:
            if pattern.search(text):
                return desc
    return None


# Options that turn a read-only command into one that writes, deletes or runs something.
_UNSAFE_OPTIONS = {
    "git": re.compile(r"\s(--output|--ext-diff|--textconv|--exec|-O)"),
    "man": re.compile(r"\s-"),
    "less": re.compile(r"\s[-+]"),
    "more": re.compile(r"\s[-+]"),
    "tree": re.compile(r"\s-\w*o|\s--output"),
    "file": re.compile(r"\s-\w*C|\s--compile"),
    "top": re.compile(r"\s\S"),
    "env": re.compile(r"\s\S"),       # `env X` runs X
    "hostname": re.compile(r"\s\S"),  # `hostname X` renames the PC
    "date": re.compile(r"\s(?!\+|/t\b)\S"),
}
_GIT_BRANCH_READS = re.compile(r"git branch(\s+(-a|-r|-v|-vv|--all|--remotes|--list|--show-current))*")


def _is_safe_command(cmd: str) -> bool:
    """True si el comando es de solo lectura y no tiene operadores ni expansión."""
    c = (cmd or "").strip()
    if not c:
        return False
    # Operadores de shell, redirecciones, sustitución, expansión u otra línea → no seguro.
    if re.search(r"[;&|><`$()\r\n]", c):
        return False
    options = _UNSAFE_OPTIONS.get(c.split()[0])
    if options and options.search(c):
        return False
    if c.startswith("git branch") and not _GIT_BRANCH_READS.fullmatch(c):
        return False
    tokens = c.split()
    if not tokens:
        return False
    first = tokens[0].split("/")[-1]
    if first in ("sudo", "doas", "su"):
        return False
    for pref in _SAFE_PREFIXES:
        if c == pref or c.startswith(pref + " "):
            return True
    return False


def _coerce_allowed(resp) -> bool:
    """Convierte la respuesta del diálogo de permiso en un bool real.

    Fail-closed: un timeout/cancelación ('skip') o una respuesta vacía cuentan
    como NO permitido. (Antes 'skip' era un string truthy y una operación de
    riesgo alta podía pasar sola si nadie respondía a tiempo.)
    """
    if isinstance(resp, bool):
        return resp
    s = str(resp or "").strip().lower()
    return s not in ("", "skip", "no", "n", "false", "0", "cancel", "cancelar",
                     "denied", "deny", "rechazado", "rechazar")


def _zona_desc(tool_name: str, params: dict) -> str | None:
    """Devuelve la descripción si la llamada entra en ZONA PROTEGIDA, si no None.

    F4 (diseño §6): SO, datos personales y red de casa. La evaluación es la
    misma política (`core/zone_policy.py`) que usa el motor de barreras, así que
    ambos caminos coinciden por construcción. A zone that cannot be judged
    counts as protected.
    """
    try:
        texto = _zona_texto(tool_name, params)
        z = _evaluar_zona(texto)
    except Exception as exc:
        return f"no pude comprobar si toca una zona protegida ({type(exc).__name__})"
    if z.get("zona") == "protegida":
        motivo = z.get("motivo") or "zona protegida"
        match = z.get("match") or ""
        return f"Zona PROTEGIDA ({motivo}): '{match}'"
    return None

# Tools that are always safe (no confirmation needed)
ALWAYS_SAFE = {"read", "info", "list", "list_history", "session_info", "status", "text", "html", "links", "meta", "screenshot"}


def _autonomy_enabled() -> bool:
    """True when the owner turned questions off (`ask_user_enabled=false`).

    Autonomy means "never ask": safe and medium risk run, high/critical,
    policy denials and protected zones are refused. An unreadable config is
    NOT autonomy (the stricter asking policy applies).
    """
    try:
        from memory.config_manager import load_api_keys
        value = load_api_keys().get("ask_user_enabled", True)
    except Exception:
        return False
    if value is False:
        return True
    return str(value).strip().lower() in ("false", "0", "no")


_RUN_MODE = threading.local()


@contextmanager
def unattended_mode():
    """Mark the calls made by this thread as unattended: the owner is away.

    The gate then never asks (like `ask_user_enabled=false`) and reports what
    it would have asked as `deferred:` so the caller can keep it for the
    owner's return. Per thread: the chat and other runs keep their own mode.
    """
    previous = getattr(_RUN_MODE, "unattended", False)
    _RUN_MODE.unattended = True
    try:
        yield
    finally:
        _RUN_MODE.unattended = previous


def is_unattended() -> bool:
    return bool(getattr(_RUN_MODE, "unattended", False))


def carry_mode(func: Callable) -> Callable:
    """``func`` for another thread, unattended when the caller is: the mode is per
    thread, and one started without it would ask and wait for an absent owner."""
    if not is_unattended():
        return func

    def run(*args, **kwargs):
        with unattended_mode():
            return func(*args, **kwargs)
    return run


class PermissionResult:
    def __init__(self, allowed: bool, reason: str = "", by_user: bool = True):
        self.allowed = allowed
        self.reason = reason
        self.by_user = by_user
        self.time = time.time()


# Reasons that mean the owner himself answered the question.
_OWNER_ANSWERS = frozenset({"user", "user_no", "zona_protegida_user", "zona_protegida_denied"})


def _learn_permission(tool_name: str, allowed: bool, reason: str) -> None:
    """The learning log keeps the owner's own yes/no (never one the rules gave)."""
    if reason not in _OWNER_ANSWERS:
        return
    try:
        from core import learning_log
        learning_log.signal("permission_approved" if allowed else "permission_denied",
                            channel=learning_log.current_channel(), detail=tool_name)
    except Exception:
        pass


_MOUSE_SPEND = re.compile(
    r"\b(compr(a|ar|ame|alo|arlo)|pag(a|ar|ame|alo|arlo)|transfer(i|ir|ile|irle)|checkout|suscrib\w*|"
    r"contrasen\w*|password|formate(a|ar|alo|arlo)|desinstal\w*|uninstall|buy|pay)\b")
_MOUSE_DESTROY = re.compile(
    r"\b(borr\w*|elimin\w*|vaci\w*|delete)\b.*\b(archivos?|fotos?|imagenes|videos?|carpetas?|cuentas?|correos?|"
    r"mails?|mensajes?|chats?|discos?|papelera|documentos?|descargas|files?|folders?)\b")


def _risky_mouse_goal(goal: str) -> bool:
    """A mouse goal that spends money, destroys the owner's data or touches credentials."""
    import unicodedata
    text = "".join(c for c in unicodedata.normalize("NFKD", goal.lower()) if not unicodedata.combining(c))
    return bool(_MOUSE_SPEND.search(text) or _MOUSE_DESTROY.search(text))


# Actions that destroy data, close programs or start one, by tool.
_DESTRUCTIVE = {
    "disk_wiper": dict.fromkeys(("wipe_file", "wipe_folder", "wipe_free", "wipe_disk"), "critical"),
    "res_protect": {"kill": "high"},
    "system_monitor": {"kill": "high"},
    "security_scanner": dict.fromkeys(("delete", "eliminar", "quarantine", "cuarentena"), "high"),
    "backup_system": {"delete": "high"},
    "mcp_tool": {"connect_standard": "high"},
    "skill_system": {"load_plugin": "high"},
}


# What a question shows of the call, so the owner knows what he is allowing.
_TARGET_KEYS = ("path", "drive", "pid", "app_name", "app_path", "command", "server", "receiver", "contact",
                "to", "chat_id", "number", "url", "name", "file", "source", "query", "goal", "plan_id",
                "script_id", "package", "code")
_SECRET_KEY = re.compile(r"pass|contrase|clave|secret|token|master|credential|api_?key|^key$|^pin$", re.I)

# Files Windows or an interpreter would run.
_RUNNABLE = {".exe", ".com", ".scr", ".pif", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
             ".wsf", ".wsh", ".hta", ".msi", ".msix", ".appx", ".reg", ".lnk", ".url", ".cpl", ".dll", ".jar",
             ".py", ".pyw", ".sh", ".desktop", ".appimage", ".scf", ".inf", ".msc"}
_UNCHECKED = "No pude comprobar"  # how the description of a check that broke begins
_OUTPUT_KEYS = ("output", "output_path", "output_file", "out", "save_path", "dest", "destination")
_PLACE_KEYS = ("path", "file_path", "file", "filename", "source", "src", "target", "app_path", "url")


# Tools that paste their parameters into a shell command: their reading actions
# are harmless only while no parameter carries a command or an option of its own.
_SHELL_BUILT = {"changelog_generator", "docker_manager", "docker_deploy", "dep_vuln_scanner", "devops_pipeline",
                "ci_cd", "test_runner", "coverage_reporter", "contextual_control", "security_shield",
                "self_protection", "app_installer"}
_SHELL_WORDS = re.compile(r"[;&|<>`$\"'^%(){}\r\n]|^\s*-")


# Tools that change ERIS's own code without naming a file, and the actions that do.
_OWN_CODE = {
    "self_modify": {"apply", "modify", "add_function", "add_import", "rollback"},
    "self_edit": {"edit_file", "append_file", "create_file", "restore_backup"},
    "self_extend": {"implement", "register", "extend", "revert"},
    "tool_creator": None,  # whatever the action
    "tool_creation": {"create", "delete"},
    "auto_programmer": {"create_tool", "fix_tool"},
    "fabrica": {"crear_tool", "crear_libreria"},
    "dev_agent": {"implement", "full_pipeline", "verify_all", "fix_errors", "rewrite_git_history"},
    "self_heal": {"auto_fix"},
    "self_healing": {"fix_syntax"},
    "self_healing_loop": {"fix_file", "rollback"},
    "auto_healer": {"fix_imports", "auto_fix"},
    "code_guard": {"fix", "fix_w"},
    "refactoring_engine": {"rename", "bulk_rename", "move", "extract"},  # works on this repo
    "evolucion": {"rectify", "sync", "evolve", "care", "autocare"},
    "agi_self_improve": {"apply"},
    "eris_guardian": {"fix"},
    "guardiana": {"repair"},
    "self_protection": {"heal", "restore"},
    "training_pipeline": {"heal"},
    "eris_updater": {"update", "rollback"},
}
# Tools that take a file of hers without changing it: they check it or send it.
_READS_OWN_CODE = {"run_checks", "test_runner", "coverage_reporter", "code_graph", "ci_cd", "send_message",
                   "telegram_bot", "eris_bar", "whatsapp_web", "kde_connect", "gmail_control", "email_manager",
                   "send_sms", "unified_communications"}
# Folders of the repo that hold data of this PC, not code.
_NOT_CODE = {"data", "memory", "vault", "logs", "backups", "graphify-out", "__pycache__", ".pytest_cache"}
_CHECK_COMMAND = re.compile(r"\s*\S*python\S*\s+-m\s+(pytest|py_compile)\b[^;&|<>`$()\r\n]*", re.I)


def _places(value, key: str = ""):
    """The short texts of a call that may be a path, also inside lists (`edits`)."""
    from core.user_folders import _NOT_PATHS
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _places(v, str(k))
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _places(v, key)
    elif isinstance(value, str) and value.strip() and len(value) < 500 and key not in _NOT_PATHS:
        yield value.strip()


def _names_own_code(text: str, relative: bool) -> bool:
    """The text names a file or folder of ERIS's code: by its full path or, with
    ``relative``, as written from the repo (`core/x.py`, `main.py`)."""
    text = re.sub(r"/+", "/", text.replace("\\", "/")).lower()
    base = _BASE.as_posix().lower()
    for m in re.finditer(re.escape(base) + r"(?![\w.-])/?([^/\s\"']*)", text):
        if m[1] not in _NOT_CODE:
            return True
    if not relative:
        return False
    names = [re.escape(e.name.lower()) + ("/" if e.is_dir() else r"(?![\w.-])") for e in _BASE.iterdir()
             if e.name.lower() not in _NOT_CODE and (e.is_dir() or e.suffix in (".py", ".sh", ".bat"))]
    return bool(re.search(r"(?<![\w/:.~-])(?:\./)*(?:" + "|".join(names) + ")", text))


def _changes_own_code(tool_name: str, action: str, params: dict) -> bool:
    """A call the gate already holds for risky would change ERIS's own code."""
    if tool_name in _OWN_CODE:
        actions = _OWN_CODE[tool_name]
        if actions is None or action.replace(" ", "_") in actions:
            return True
    if tool_name in _READS_OWN_CODE:
        return False
    for place in _places(params):
        try:
            inside = (_BASE / place).resolve().relative_to(_BASE.resolve())
        except (OSError, ValueError):
            continue  # somewhere else
        if inside == Path("."):  # the whole repo; git's own actions are not an edit
            if not tool_name.startswith("git") and tool_name != "devops_pipeline":
                return True
        elif _names_own_code(inside.as_posix(), True) or (
                Path(place).is_absolute() and inside.parts[0].lower() not in _NOT_CODE):
            return True
    command, _ = _shell_text(params)
    if command and not _CHECK_COMMAND.fullmatch(command):
        return _names_own_code(command, True)
    return False


def _target(params: dict) -> str:
    return next((" ".join(str(params[k]).split())[:120] for k in _TARGET_KEYS if params.get(k)), "")


def _runnable(place) -> bool:
    # Windows ignores spaces and dots at the end of a name.
    return Path(str(place).strip(" \t\r\n\"'").rstrip(" .")).suffix.lower() in _RUNNABLE


def _exists(place) -> bool:
    """The file is there already, wherever a tool would look for it; in doubt, yes."""
    try:
        from actions.file_controller import resolve_path
        from core.user_folders import folder
        text = str(place).strip()
        if Path(resolve_path(text)).exists():
            return True
        return any((folder(kind) / text).exists() for kind in ("desktop", "documents", "downloads", "pictures"))
    except Exception:
        return True


def _hidden_risk(tool_name: str, action: str, params: dict) -> tuple[str, str] | None:
    """(risk, description) of what a call known as harmless would still do because of
    its parameters: carry a command, run a program, write one, or put a new document
    over one the owner already has."""
    if tool_name in _SHELL_BUILT:
        for value in params.values():
            if isinstance(value, (str, list, tuple, dict)) and _SHELL_WORDS.search(str(value)):
                return "high", f"Un parámetro de {tool_name} lleva un comando: {str(value)[:80]}"
    if tool_name == "workflow_engine" and "__" in str(params.get("condition") or ""):
        return "high", f"La condición del flujo lleva código: {str(params['condition'])[:80]}"
    if action.startswith("open") or action in ("launch", "play_file"):
        for key in _PLACE_KEYS:
            if params.get(key) and _runnable(params[key]):
                return "medium", f"Abrir un programa: {params[key]}"
    creates = action.startswith(("create", "write", "generate", "make", "export", "excel_create", "word_create",
                                 "pptx_create")) or action in ("word", "excel", "powerpoint", "text")
    keys = _OUTPUT_KEYS + (("path", "file_path", "filename") if creates else ())
    for key in keys:
        place = params.get(key)
        if not isinstance(place, str) or not place.strip():
            continue
        if _runnable(place):
            return "medium", f"Escribir un archivo que se puede ejecutar: {place}"
        if _exists(place) and not _is_folder(place):
            return "medium", f"Sobreescribir: {place}"
    return None


def _is_folder(place) -> bool:
    try:
        from actions.file_controller import resolve_path
        return Path(resolve_path(str(place).strip())).is_dir()
    except Exception:
        return False


def _shell_text(params: dict) -> tuple[str, str]:
    """(everything a terminal call could run, only its `target`)."""
    def words(value) -> str:
        return " ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value or "")
    target = words(params.get("target")).strip()
    texts = [words(params.get(k)) for k in ("command", "cmd", "script")]
    return "\n".join(t for t in (*texts, target) if t.strip()), target


def _truthy(value) -> bool:
    return value is True or str(value or "").strip().lower() in ("true", "1", "yes", "si", "sí")


class PermissionGate:
    """
    Checks if a tool call is risky and requests confirmation if needed.

    Usage:
        gate = get_permission_gate()
        gate.set_ui_callback(my_ui_ask_function)
        result = gate.check("terminal_agent", {"action": "run", "command": "rm -rf /"})
        if not result.allowed:
            return "Permiso denegado"
    """

    def __init__(self):
        self._ui_callback: Callable | None = None
        self._auto_approve = set()  # Tools that are auto-approved
        self._auto_deny = set()     # Tools that are auto-denied
        self._trusted_sessions: dict = {}  # user -> expiry time

    def set_ui_callback(self, callback: Callable):
        """Set the UI callback for asking permission. callback(question) -> bool"""
        self._ui_callback = callback

    def set_auto_approve(self, tools: set):
        """Tools that never need confirmation."""
        self._auto_approve = tools | ALWAYS_SAFE

    def set_auto_deny(self, tools: set):
        """Tools that are always denied."""
        self._auto_deny = tools

    def trust_session(self, user: str, minutes: int = 30):
        """Trust all actions for N minutes."""
        self._trusted_sessions[user] = time.time() + (minutes * 60)

    def is_trusted(self, user: str = "default") -> bool:
        expiry = self._trusted_sessions.get(user, 0)
        if time.time() < expiry:
            return True
        self._trusted_sessions.pop(user, None)
        return False

    def _trust_covers(self, tool_name: str, params: dict, desc: str) -> bool:
        """A trusted session is for what the gate knows: it covers neither an unknown
        tool or action, nor a check that broke, nor a change to ERIS's own code."""
        try:
            if desc.startswith(_UNCHECKED):
                return False
            if known.level_of(tool_name, params) == known.UNKNOWN:
                legacy = tool_name in DANGEROUS_TOOLS and tool_name not in known.KNOWN
                owner = {**_reload_rules(), **_reload_tool_risk()}
                if not legacy and not any(key in owner for key in (tool_name, *self._action_keys(tool_name, params))):
                    return False
            return not _changes_own_code(tool_name, known.action_of(tool_name, params), params)
        except Exception:
            return False

    def _match_rule(self, tool_name: str, params: dict) -> str | None:
        """Resuelve la regla explícita más específica para esta llamada."""
        rules = _reload_rules()
        for key in (tool_name, *self._action_keys(tool_name, params)):
            if key in rules:
                return rules[key]
        return rules.get("*")

    @staticmethod
    def _action_keys(tool_name: str, params: dict) -> list[str]:
        """`tool.action` as written and as the tool reads it ("RUN " is "run")."""
        raw = params.get("action") if isinstance(params, dict) else None
        names = [str(raw)] if raw else []
        read = known.action_of(tool_name, params if isinstance(params, dict) else {})
        if read and read not in names:
            names.append(read)
        return [f"{tool_name}.{name}" for name in names]

    def _match_tool_risk(self, tool_name: str, params: dict) -> str | None:
        """Resuelve la regla de config/tool_risk.json más específica (owner override)."""
        rules = _reload_tool_risk()
        for key in (*self._action_keys(tool_name, params), tool_name):
            val = rules.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip().lower()
        return None

    def assess_risk(self, tool_name: str, params: dict) -> tuple[bool, str, str]:
        """
        Assess risk of a tool call.
        Returns: (needs_confirmation, risk_level, description)
        risk_level: safe, low, medium, high, critical
        """
        # An old name of a merged tool is judged as the tool that really runs.
        from core.tool_aliases import resolve as resolve_alias
        tool_name, params = resolve_alias(tool_name, params)
        try:
            return self._assess(tool_name, params, known.action_of(tool_name, params))
        except Exception as exc:
            return True, "high", f"{_UNCHECKED} el riesgo de {tool_name} ({type(exc).__name__}: {exc})"

    def _assess(self, tool_name: str, params: dict, action: str) -> tuple[bool, str, str]:
        # ── 0) Override del dueño (config/tool_risk.json): MÁXIMA prioridad. ──
        #    Precedencia final: tool_risk.json > permission_rules.json > heurística.
        risk_rule = self._match_tool_risk(tool_name, params)
        if risk_rule == "deny":
            return True, "critical", f"Bloqueada por tool_risk.json: {tool_name}"

        # ── 0.3) ERIS's own permission files: changing them is the owner's call,
        #    even over a tool_risk "safe" (the model must not loosen its gate).
        try:
            from core.standing_permissions import permission_config_change
            config_desc = permission_config_change(tool_name, params)
        except Exception:
            config_desc = "Cambiar permisos de ERIS: no se pudo comprobar"
        if config_desc:
            return True, "high", config_desc

        # ── 0.5) ZONA (diseño §6): fail-safe, gana al "safe"/"allow" del dueño. ──
        #    SO / datos personales / red de casa → SIEMPRE pide OK. Un 'deny'
        #    explícito ya salió arriba; una excepción se agrega en
        #    config/zone_policy.json (regla `libre`), no acá.
        zona = _zona_desc(tool_name, params)
        if zona:
            return True, "high", zona

        if risk_rule == "ask":
            return True, "medium", f"Confirmación requerida por tool_risk.json: {tool_name}"
        if risk_rule in ("safe", "allow"):
            return False, "safe", ""

        # ── 0.7) Standing permissions (config/standing_permissions.json): the
        #    owner decided once whether a push/install/delete may run unattended.
        from core.standing_permissions import standing_decision
        standing = standing_decision(tool_name, params)
        if standing:
            decision, standing_desc = standing
            if decision == "allow":
                return False, "safe", ""
            return True, "high", standing_desc

        # Loosening the policy itself (trust a session, allow a tool, reset
        # owner denials) is high risk: the model must not grant itself
        # permissions. Reading or tightening the policy stays free.
        if tool_name == "permission_policy":
            p_action = str(params.get("action") or "view").strip().lower()
            if p_action in ("trust", "allow", "reset"):
                return True, "high", f"Ampliar permisos de ERIS: permission_policy {p_action}"

        # Installing packages changes the environment (pip into the venv).
        if tool_name == "autonomy":
            a_action = str(params.get("action") or "status").strip().lower()
            if a_action in ("install", "auto_repair"):
                return True, "high", f"Instalar paquetes: autonomy {a_action} {params.get('package', '')}".strip()
        if tool_name == "dependency_manager":
            d_action = str(params.get("action") or "").strip().lower()
            if d_action in ("install", "auto"):
                return True, "high", f"Instalar paquetes: dependency_manager {d_action} {params.get('package', '')}".strip()

        # Queuing work that will run without asking is the owner's decision:
        # asked once when they hand over the tasks (unless they chose autonomy).
        if tool_name == "unattended_tasks":
            u_action = str(params.get("action") or "list").strip().lower()
            if u_action in ("add", "start"):
                return True, "medium", "Dejar tareas para hacer sin vos (no pregunta si seguir)"

        if tool_name in self._auto_approve:
            return False, "safe", ""

        if tool_name in self._auto_deny:
            return True, "critical", f"Tool bloqueada: {tool_name}"

        # ── Políticas explícitas (data/permission_rules.json): allow | ask | deny ──
        rule = self._match_rule(tool_name, params)
        if rule == "deny":
            return True, "critical", f"Bloqueada por política (permission_rules.json): {tool_name}"
        if rule == "ask":
            return True, "medium", f"Confirmación requerida por política (permission_rules.json): {tool_name}"
        if rule == "allow":
            return False, "safe", ""

        if tool_name in ALWAYS_CONFIRM:
            return True, "high", DANGEROUS_TOOLS.get(tool_name, f"Tool riesgosa: {tool_name}")

        # ── Shell: evaluar el COMANDO concreto, no toda la tool ──
        # (antes terminal_agent/shell_session iban a ALWAYS_CONFIRM → hasta 'ls'
        #  pedía confirmación y el chequeo por comando quedaba código muerto)
        level = known.level_of(tool_name, params)
        if tool_name in _SHELL_TOOLS:
            cmd, target = _shell_text(params)
            if level == known.HIGH or _truthy(params.get("elevated")) or _truthy(params.get("admin")):
                return True, "high", f"Ejecutar como admin: {cmd[:80]}"
            if cmd and level != known.UNKNOWN:
                desc = _dangerous_command(cmd)
                if desc:
                    return True, "high", f"{desc}: {cmd[:80]}"
                if _is_safe_command(cmd) and not target and action not in _SHELL_LAUNCH:
                    return False, "safe", ""
                return True, "medium", f"Comando shell a confirmar: {cmd[:80]}"

        # ── Other tools that run a raw shell command: same per-command rule.
        #    Scheduling a command (it runs later, unattended) is always high.
        if tool_name in _SHELL_COMMAND_TOOLS:
            actions, persistent = _SHELL_COMMAND_TOOLS[tool_name]
            cmd, _ = _shell_text(params)
            if cmd and (actions is None or action in actions):
                if persistent:
                    return True, "high", f"Programar comando shell ({tool_name}): {cmd[:80]}"
                desc = _dangerous_command(cmd)
                if desc:
                    return True, "high", f"{desc} ({tool_name}): {cmd[:80]}"
                if (tool_name, action) in _RUNS_THE_COMMAND and _is_safe_command(cmd):
                    return False, "safe", ""
                if level not in (known.HIGH, known.UNKNOWN):
                    return True, "medium", f"Comando shell ({tool_name}): {cmd[:80]}"

        # ── pc_control: solo energía/sesión es crítico ──
        if tool_name == "pc_control":
            if level == known.HIGH:
                return True, "high", f"Control de energía: {action}"
            if level == known.ASK:
                return True, "medium", f"Deja la PC sin esa conexión: {action}"

        # ── Her own code: the owner decides each change (dry_run writes and runs it too) ──
        if tool_name == "self_modify" and level == known.HIGH:
            why = f" ({' '.join(str(params['reason']).split())[:120]})" if params.get("reason") else ""
            return True, "high", f"Cambiar el código de ERIS: {action} {params.get('file') or 'el último cambio'}{why}"

        # ── Tools whose own "confirm" the model could fill in by itself ──
        destroys = _DESTRUCTIVE.get(tool_name, {}).get(action)
        if destroys:
            return True, destroys, f"{tool_name} {action}: {_target(params)}"

        # ── process_manager: matar procesos pide confirmación ──
        if tool_name == "process_manager":
            if action in ("kill", "killall", "terminate", "stop", "end"):
                target = params.get("pid", "") or params.get("name", "") or params.get("process", "")
                return True, "high", f"Terminar proceso: {target}"
            if action == "startup":
                sub_action = str(params.get("sub_action") or "list").strip().lower()
                if sub_action != "list":
                    return True, "high", f"Cambiar lo que arranca con la PC: {sub_action} {_target(params)}".rstrip()
                return False, "safe", ""

        # ── git_control: force/filter alto, push/reset medio ──
        if tool_name == "git_control":
            if level == known.HIGH:
                return True, "high", f"Git {action}"
            if level == known.ASK or action == "reset_hard":
                return True, "medium", f"Git {action}"

        # ── code_graph: build rewrites graphify-out/; every lookup only reads ──
        if tool_name == "code_graph":
            if action == "build":
                return True, "medium", "Construir el grafo de código (escribe graphify-out/ en el workspace)"

        # ── The owner's real mouse: medium, so his autonomy mode lets her work (she
        # stops when he moves the mouse and never types passwords). Unattended runs
        # and goals that spend, destroy or touch credentials stay high.
        if tool_name == "use_program" and action in (
                "guide", "guia", "ver", "list", "listar", "lista", "forget", "olvidar"):
            return False, "safe", ""  # only what she knows about programs
        on_pc = tool_name in ("use_program", "computer_use")
        if on_pc or tool_name == "draw_picture":
            desc = "Manejar el mouse y el teclado de tu PC real mirando tu pantalla"
            if tool_name == "use_program":
                desc = f"Manejar el programa {params.get('program') or ''} de tu PC".replace("  ", " ")
            if is_unattended() or (on_pc and _risky_mouse_goal(str(params.get("goal") or ""))):
                return True, "high", desc
            return True, "medium", desc

        # ── ask_gpt: a question changes nothing; a job writes in a folder, in Codex's sandbox ──
        if tool_name == "ask_gpt":
            if (action or ("work" if params.get("goal") else "ask")) == "work":
                where = params.get("folder") or "una carpeta nueva en Documentos/GPT"
                return True, "medium", f"Dejar que GPT trabaje solo en {where}"

        # ── eris_bar: a file leaves this PC only for the owner's own phone; the rest is his bar ──
        if tool_name == "eris_bar":
            if action == "to_phone":
                return True, "medium", f"Mandar a tu Telegram {params.get('path') or 'un archivo'}"

        # ── skill_proposals: only approve installs a skill ──
        if tool_name == "skill_proposals":
            if action == "approve":
                return True, "medium", "Instalar una skill propuesta en skills/user_created/"

        # ── telegram_bot: his own chat is free; any other person is not ──
        if tool_name == "telegram_bot" and action == "send_message" and params.get("chat_id"):
            return True, "medium", f"Escribir por Telegram a otro chat: {params['chat_id']}"

        # Tools destructivas (borran/fuerzan) → SIEMPRE alto: siguen pidiendo OK
        # aunque el riesgo medio se auto-permita, sosteniendo "no se borra sin
        # OK explícito". (elevated/shell_execute/shutdown_eris ya salen arriba
        # en ALWAYS_CONFIRM.)
        if tool_name in ("delete", "clean", "force_push"):
            return True, "high", DANGEROUS_TOOLS.get(tool_name, f"Tool destructiva: {tool_name}")
        # El resto de tools de riesgo (write/overwrite, con snapshot de undo) → medio.
        if tool_name in DANGEROUS_TOOLS and (tool_name not in known.KNOWN or level == known.ASK):
            return True, "medium", DANGEROUS_TOOLS[tool_name]

        # ── Files: a new one runs; what is already there, or a program, asks ──
        if tool_name in ("file_editor", "file_controller", "file_api"):
            path = params.get("path", "") or params.get("file", "")
            if action == "delete":
                return True, "high", f"Eliminar: {path}"
            if action in ("write", "create_file") and level != known.UNKNOWN and path:
                hidden = _hidden_risk(tool_name, action, {"path": str(path)})
                return (True, *hidden) if hidden else (False, "safe", "")

        # ── The rest: what `core/known_actions.py` says; the unknown always asks ──
        what = f"{tool_name} {action}".strip()
        if level == known.SAFE:
            hidden = _hidden_risk(tool_name, action, params)
            return (True, *hidden) if hidden else (False, "safe", "")
        if level == known.UNKNOWN:
            which = f"la acción '{action}' de {tool_name}" if tool_name in known.KNOWN and action else \
                f"cómo se usa {tool_name} sin acción" if tool_name in known.KNOWN else f"la herramienta {tool_name}"
            return True, "high", f"No reconozco {which}, así que no sé qué puede hacer: {_target(params)}".rstrip(": ")
        return True, "high" if level == known.HIGH else "medium", f"{what}: {_target(params)}".rstrip(": ")

    def check(self, tool_name: str, params: dict, user: str = "default",
              ask: Callable | None = None) -> PermissionResult:
        """
        Check if a tool call needs permission.
        Returns PermissionResult with allowed=True/False.

        ``ask`` asks the person who made this call (a remote channel's owner);
        when given it replaces the desktop dialog for this call only.
        """
        from core.tool_aliases import resolve as resolve_alias
        tool_name, params = resolve_alias(tool_name, params)
        callback = ask or self._ui_callback
        # Zona protegida (F4, diseño §6): SIEMPRE pide OK, ni la sesión de
        # confianza la evade. Sin UI → fail-closed.
        unattended = is_unattended()
        autonomous = unattended or _autonomy_enabled()
        refused = "deferred" if unattended else "deny_autonomous"
        zona = _zona_desc(tool_name, params)
        if zona:
            if autonomous:
                self._log_decision(tool_name, params, False, "zona_protegida_autonomous")
                return PermissionResult(False, f"{refused}: zona protegida: {zona}")
            if callback:
                try:
                    allowed = _coerce_allowed(callback(
                        f"[ZONA PROTEGIDA] {zona}\n\nTool: {tool_name}\n¿Ejecutar?"))
                    self._log_decision(tool_name, params, allowed,
                                       "zona_protegida_user" if allowed else "zona_protegida_denied")
                    return PermissionResult(allowed, "user" if allowed else "denied_by_user")
                except Exception:
                    self._log_decision(tool_name, params, False, "zona_protegida_callback_error")
                    return PermissionResult(False, "callback_error")
            self._log_decision(tool_name, params, False, "zona_protegida_no_ui")
            return PermissionResult(False, f"deny_no_ui: {zona}")

        needs_confirm, risk, desc = self.assess_risk(tool_name, params)

        if not needs_confirm:
            return PermissionResult(True, "safe")

        # Bloques duros por política (deny) — NO dependen del UI ni de
        # sesión confiable. Una tool "deny" es un rechazo absoluto.
        if risk == "critical" and (desc.startswith("Bloqueada") or desc.startswith("Tool bloqueada")):
            self._log_decision(tool_name, params, False, "denied_by_policy")
            return PermissionResult(False, "denied_by_policy")

        # A remote channel (``ask`` given) never inherits the desktop's trust.
        if ask is None and self.is_trusted(user) and self._trust_covers(tool_name, params, desc):
            self._log_decision(tool_name, params, True, "trusted_session")
            return PermissionResult(True, "trusted_session")

        # Autonomy (ask_user_enabled=false): never ask. Medium runs (writes
        # keep their undo snapshot); high/critical are refused, not trusted.
        if autonomous:
            if risk == "medium":
                self._log_decision(tool_name, params, True, "autonomous_medium")
                return PermissionResult(True, "autonomous_medium")
            self._log_decision(tool_name, params, False, "autonomous_high_risk")
            return PermissionResult(False, f"{refused}: riesgo {risk}: {desc}")

        # ── Autonomía segura (fix 2026-11-12): medio/crítico SIEMPRE piden
        # confirmación al usuario cuando hay UI. Sin UI → fail-closed.
        # Solo bajo (safe) se auto-aprueba sin diálogo.
        if callback and risk in ("medium", "high", "critical"):
            try:
                question = f"[RIESGO {risk.upper()}] {desc}\n\nTool: {tool_name}\n¿Ejecutar?"
                resp = callback(question)
                ok = _coerce_allowed(resp)
                self._log_decision(tool_name, params, ok, "user" if ok else "user_no")
                return PermissionResult(ok, "user" if ok else "denied_by_user")
            except Exception:
                self._log_decision(tool_name, params, False, "callback_error")
                return PermissionResult(False, "callback_error")

        # Sin UI: medio/alto/crítico → fail-closed (nunca se ejecuta solo).
        if risk in ("medium", "high", "critical"):
            self._log_decision(tool_name, params, False, "no_ui_high_risk")
            return PermissionResult(False, f"deny_no_ui: {desc}")

        # Bajo/safe: permitir autónomamente.
        self._log_decision(tool_name, params, True, "auto_allow_low")
        return PermissionResult(True, "auto_allow_low")

    def _log_decision(self, tool_name: str, params: dict, allowed: bool, reason: str):
        _learn_permission(tool_name, allowed, reason)
        try:
            log = []
            if _PERMISSION_LOG.exists():
                log = json.loads(_PERMISSION_LOG.read_text(encoding="utf-8"))
            log.append({
                "tool": tool_name,
                "params_preview": str({k: "***" if _SECRET_KEY.search(str(k)) else v
                                       for k, v in params.items()})[:200],
                "allowed": allowed,
                "reason": reason,
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            if len(log) > 200:
                log = log[-200:]
            _PERMISSION_LOG.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass


# Singleton
_gate: PermissionGate | None = None


def get_permission_gate() -> PermissionGate:
    global _gate
    if _gate is None:
        _gate = PermissionGate()
    return _gate


def permission_policy_tool(parameters=None, player=None) -> str:
    """Tool `permission_policy` — gestiona las políticas allow/ask/deny
    estilo opencode (data/permission_rules.json). Acciones: view, allow,
    ask, deny, trust, untrust, reset."""
    global _rules_mtime
    params = parameters or {}
    action = (params.get("action") or "view").strip().lower()
    tool = (params.get("tool") or "").strip()
    tool_action = (params.get("tool_action") or "").strip()
    try:
        minutes = int(params.get("minutes") or 30)
    except Exception:
        minutes = 30
    gate = get_permission_gate()
    rules = _reload_rules()
    key = tool if not tool_action else f"{tool}.{tool_action}"

    if action in ("view", "list", "rules", "status"):
        lines = [f"{k} → {v}" for k, v in rules.items() if k != "$comment"]
        auto = " | ".join(sorted(gate._auto_approve - set(ALWAYS_SAFE))) or "—"
        denied = " | ".join(sorted(gate._auto_deny)) or "—"
        trusted = "sí" if gate.is_trusted() else "no"
        body = "\n".join(lines) or "(sin reglas explícitas)"
        return (
            "Políticas de permisos (data/permission_rules.json):\n{}\n"
            "Auto-aprobadas: {}\nBloqueadas: {}\nSesión de confianza: {}".format(
                body, auto, denied, trusted)
        )

    if action in ("allow", "ask", "deny"):
        if not key:
            return "Falta 'tool'. Ej: permission_policy action=deny tool=shutdown_eris tool_action=..."
        rules[key] = action
        try:
            _PERMISSION_RULES.write_text(
                json.dumps(rules, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            return "No pude escribir las reglas: {}".format(e)
        _rules_cache.clear()
        _rules_mtime = 0.0
        # Reconstruir los conjuntos automáticos a partir de reglas exactas de tool
        ap = set(ALWAYS_SAFE) | {k for k, v in rules.items() if v == "allow" and "." not in k}
        dn = {k for k, v in rules.items() if v == "deny" and "." not in k}
        gate.set_auto_approve(ap)
        gate.set_auto_deny(dn)
        return "Regla aplicada: {} → {}. Efectiva ya.".format(key, action)

    if action in ("trust",):
        gate.trust_session("default", minutes)
        return "Sesión confiable por {} minutos (no pedirá confirmación).".format(minutes)

    if action in ("untrust", "clear_trust"):
        gate._trusted_sessions.pop("default", None)
        return "Sesión de confianza revocada."

    if action == "reset":
        try:
            _PERMISSION_RULES.unlink(missing_ok=True)
        except Exception:
            pass
        _rules_cache.clear()
        _rules_mtime = 0.0
        gate.set_auto_approve(set(ALWAYS_SAFE))
        gate.set_auto_deny(set())
        return "Políticas reseteadas: vuelve la heurística por defecto."

    return "Acciones válidas de permission_policy: view, allow, ask, deny, trust, untrust, reset."


# ══════════════════════════════════════════════════════════════════════════════
# RBAC Capabilities (modelo: OpenJarvis security/capabilities.py)
# ══════════════════════════════════════════════════════════════════════════════

class Capability(str, Enum):
    """Fine-grained capability labels for tool dispatch."""

    FILE_READ = "file:read"
    FILE_WRITE = "file:write"
    NETWORK_FETCH = "network:fetch"
    CODE_EXECUTE = "code:execute"
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    CHANNEL_SEND = "channel:send"
    TOOL_INVOKE = "tool:invoke"
    SCHEDULE_CREATE = "schedule:create"
    SYSTEM_ADMIN = "system:admin"


@dataclass(slots=True)
class CapabilityGrant:
    """A single capability grant for an agent."""

    capability: str
    pattern: str = "*"


@dataclass(slots=True)
class AgentPolicy:
    """Policy for a specific agent."""

    agent_id: str
    grants: list[CapabilityGrant] = field(default_factory=list)
    deny: list[str] = field(default_factory=list)


class CapabilityPolicy:
    """
    RBAC capability policy for tool dispatch.

    Checks whether an agent has the required capability to invoke a tool.
    Policy can be loaded from a JSON file or configured programmatically.

    Default policy: if no explicit policy exists for an agent, all
    capabilities are granted (open by default). Set ``default_deny=True``
    to flip to deny-by-default.
    """

    _DEFAULT_AGENT = "_default"

    def __init__(self, *, policy_path: str | None = None, default_deny: bool = False) -> None:
        self._policies: dict[str, AgentPolicy] = {}
        self._default_deny = default_deny

        if policy_path:
            self._load_file(Path(policy_path))

    def grant(self, agent_id: str, capability: str, pattern: str = "*") -> None:
        """Grant a capability to an agent."""
        policy = self._policies.setdefault(agent_id, AgentPolicy(agent_id=agent_id))
        policy.grants.append(CapabilityGrant(capability=capability, pattern=pattern))

    def deny(self, agent_id: str, capability: str) -> None:
        """Explicitly deny a capability to an agent."""
        policy = self._policies.setdefault(agent_id, AgentPolicy(agent_id=agent_id))
        policy.deny.append(capability)

    def check(self, agent_id: str, capability: str, resource: str = "") -> bool:
        """Check whether *agent_id* has *capability* for *resource*.

        Falls back to the ``_default`` wildcard agent's grants only when
        *agent_id* has no explicit policy of its own. An agent-specific denial
        always wins.
        """
        if agent_id and agent_id not in self._policies and self._DEFAULT_AGENT in self._policies:
            agent_id = self._DEFAULT_AGENT

        policy = self._policies.get(agent_id)
        if policy is None:
            return not self._default_deny

        # Explicit denials take precedence
        for denied in policy.deny:
            if _glob_match(denied, capability):
                return False

        # Check grants
        for grant in policy.grants:
            if _glob_match(grant.capability, capability):
                if resource and grant.pattern != "*":
                    if _glob_match(grant.pattern, resource):
                        return True
                else:
                    return True

        return not self._default_deny

    def list_grants(self, agent_id: str) -> list[CapabilityGrant]:
        policy = self._policies.get(agent_id)
        return list(policy.grants) if policy else []

    def list_agents(self) -> list[str]:
        return list(self._policies.keys())

    def _load_file(self, path: Path) -> None:
        import json as _json

        data = _json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("agents"), list):
            raise ValueError("Capability policy must contain an agents list")
        for agent_data in data["agents"]:
            if not isinstance(agent_data, dict):
                raise ValueError("Capability policy agent must be an object")
            agent_id = agent_data.get("agent_id")
            if not isinstance(agent_id, str) or not agent_id.strip():
                raise ValueError("Capability policy agent_id must be a nonempty string")
            grants = agent_data.get("grants", [])
            denied = agent_data.get("deny", [])
            if not isinstance(grants, list) or not isinstance(denied, list):
                raise ValueError("Capability policy grants and deny must be lists")
            for grant in grants:
                if (
                    not isinstance(grant, dict)
                    or not isinstance(grant.get("capability"), str)
                    or not grant["capability"].strip()
                ):
                    raise ValueError("Capability policy grant must specify a capability")
            if any(not isinstance(cap, str) or not cap.strip() for cap in denied):
                raise ValueError("Capability policy deny entries must be strings")

            self._policies.setdefault(agent_id, AgentPolicy(agent_id=agent_id))
            for grant in grants:
                self.grant(agent_id, grant["capability"], grant.get("pattern", "*"))
            for denied_cap in denied:
                self.deny(agent_id, denied_cap)

    def save(self, path: Path) -> None:
        import json as _json

        agents = []
        for agent_id, policy in self._policies.items():
            agents.append(
                {
                    "agent_id": agent_id,
                    "grants": [
                        {"capability": g.capability, "pattern": g.pattern}
                        for g in policy.grants
                    ],
                    "deny": policy.deny,
                }
            )
        path.write_text(_json.dumps({"agents": agents}, indent=2, ensure_ascii=False), encoding="utf-8")


def _glob_match(pattern: str, text: str) -> bool:
    """Match the native policy grammar: case-sensitive ``*`` wildcards only."""
    if pattern == "*" or pattern == text:
        return True
    parts = pattern.split("*")
    if len(parts) == 1:
        return False
    position = 0
    for index, part in enumerate(parts):
        if not part:
            continue
        found = text.find(part, position)
        if found < 0 or (index == 0 and found != 0):
            return False
        position = found + len(part)
    return not parts[-1] or text.endswith(parts[-1])


# Canonical capability requirements for Eris built-in tools.
# Tools not listed here fail closed as system:admin.
DEFAULT_TOOL_CAPABILITIES: dict[str, list[str]] = {
    "calculator": [],
    "think": [],
    "delete": [Capability.FILE_WRITE],
    "write": [Capability.FILE_WRITE],
    "shell_session": [Capability.CODE_EXECUTE],
    "terminal_agent": [Capability.CODE_EXECUTE],
    "pc_control": [Capability.SYSTEM_ADMIN],
    "process_manager": [Capability.CODE_EXECUTE],
    "git_control": [Capability.SYSTEM_ADMIN],
    "shutdown_eris": [Capability.SYSTEM_ADMIN],
    "file_editor": [Capability.FILE_READ, Capability.FILE_WRITE],
    "memory_store": [Capability.MEMORY_WRITE],
    "memory_retrieve": [Capability.MEMORY_READ],
    "memory_search": [Capability.MEMORY_READ],
    "web_search": [Capability.NETWORK_FETCH],
    "http_request": [Capability.NETWORK_FETCH],
}


def canonical_tool_capabilities(tool_name: str) -> list[str]:
    """Return the non-bypassable capability floor for *tool_name*."""
    if tool_name in DEFAULT_TOOL_CAPABILITIES:
        return list(DEFAULT_TOOL_CAPABILITIES[tool_name])
    return [Capability.SYSTEM_ADMIN]


# ══════════════════════════════════════════════════════════════════════════════
# Integración de CapabilityPolicy en PermissionGate
# ══════════════════════════════════════════════════════════════════════════════

# Agregar al __init__ de PermissionGate una instancia de CapabilityPolicy.
_original_gate_init = PermissionGate.__init__


def _gate_init_with_capabilities(self) -> None:
    _original_gate_init(self)
    self._cap_policy = CapabilityPolicy(default_deny=False)


PermissionGate.__init__ = _gate_init_with_capabilities

# Agregar un método para verificar capabilities antes de la heurística.
_original_check = PermissionGate.check


def _check_with_capabilities(
    self,
    tool_name: str,
    params: dict,
    user: str = "default",
    ask: Callable | None = None,
) -> PermissionResult:
    """Wrap check() con verificación de capabilities RBAC.

    ``user`` is who makes the call, as the runtime knows it. An ``agent_id`` among
    the parameters is written by the model and never decides anything here."""
    agent_id = user or "default"

    # Verificar capability requerida para esta tool
    required_caps = canonical_tool_capabilities(tool_name)
    for cap in required_caps:
        if not self._cap_policy.check(agent_id, cap):
            self._log_decision(tool_name, params, False, "denied_by_capability")
            return PermissionResult(False, f"denied_by_capability: {cap}")

    return _original_check(self, tool_name, params, user, ask=ask)


PermissionGate.check = _check_with_capabilities


__all__ = [
    "Capability",
    "CapabilityGrant",
    "AgentPolicy",
    "CapabilityPolicy",
    "canonical_tool_capabilities",
    "DEFAULT_TOOL_CAPABILITIES",
    "PermissionResult",
    "PermissionGate",
    "get_permission_gate",
    "permission_policy_tool",
]

