"""ERIS learns by watching other AIs work (odd/tasks/eris-learn-from-ais.md).

The coding AIs on this PC keep a transcript of every session: Claude Code under
``~/.claude/projects/**/*.jsonl`` and Codex under ``~/.codex/sessions/**/*.jsonl``.
At night (maintenance task ``learn_from_ais``) ERIS reads a few finished
sessions, keeps the owner's requests, the commands and file edits the AI ran and
whether each one worked, scrubs secrets (``redact``), and turns what worked into
skill proposals (``skill_proposals.add_lesson``) that the owner approves. A
command that failed and then worked in a changed form is a lesson on its own; the
rest is asked of the cloud (``model_router.quick_chat``) for at most ``MAX_CLOUD``
sessions a night, which writes far better lessons than the small local model,
and of the local model (``local_vision.ask``) for the rest or when the cloud
fails. Only those redacted digests leave this PC; nothing is installed without
the owner.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from core import skill_proposals

BASE = Path(__file__).resolve().parent.parent
STATE = BASE / "memory" / "ai_watch.json"

SOURCES = {  # name -> glob under the home folder
    "Claude Code": ".claude/projects/**/*.jsonl",
    "Codex": ".codex/sessions/**/*.jsonl",
}
QUIET_S = 30 * 60           # a session changed in the last 30 min may still be running
MAX_AGE_DAYS = 14           # older sessions are not worth a night
MAX_SESSIONS = 4            # sessions read per night
MAX_CLOUD = 2               # sessions per night the cloud may read (free quota is ~20 a day)
MAX_PROPOSALS = 3           # new proposals per night
MIN_STEPS = 3               # fewer steps teach nothing
DIGEST_MAX = 6000
STEP_MAX = 160
RAW_MAX = 2000              # kept whole until redacted; shortened only afterwards
FIX_WINDOW = 6              # steps after a failure where its fix may appear

_LOCK = threading.Lock()

# --- secrets ---------------------------------------------------------------

_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:.*?-----END [A-Z ]*PRIVATE KEY-----|[^\n]*)", re.S)
_VAL = r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s'",;}&]+)"""  # a quoted value keeps its spaces
_NAME = (r"[\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key"
         r"|cred|credential|cookie|session)[\w.-]*")
_SECRET_PATTERNS = [
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=\-]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(Authorization[\"']?\s*[:=]\s*[\"']?(?:Basic\s+|Bearer\s+|token\s+)?)"
                r"[^\s'\",;}]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:^|[\s;])(?:Set-)?Cookie\s*:\s*)[^\n]+"), r"\1[REDACTED]"),
    # PASSWORD=x, CLIENT_SECRET_VALUE=x, "api_key": "x", key: x
    (re.compile(rf"(?i)((?:{_NAME}|\bkey)[\"']?\s*[=:]\s*)" + _VAL), r"\1[REDACTED]"),
    # --password x, -Password "x y", --key x
    (re.compile(r"(?i)((?:^|\s)--?(?:password|passwd|pwd|secret|token|api[_-]?key|apikey|key|pass)\s+)" + _VAL),
     r"\1[REDACTED]"),
    # $env:NAME = 'x' (PowerShell): environment values here are keys more often than not
    (re.compile(r"(?i)(\$env:[A-Za-z0-9_]+\s*=\s*)" + _VAL), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:^|\s)(?:-u|--user)\s+[\"']?[^\s:'\"]+:)[^\s'\"]+"), r"\1[REDACTED]"),   # curl -u a:b
    (re.compile(r"(?i)(\bmysql(?:dump)?\b[^\n]*?\s-p)(?!\s)\S+"), r"\1[REDACTED]"),               # mysql -pX
    (re.compile(r"(?i)(\bsshpass\s+-p\s*)" + _VAL), r"\1[REDACTED]"),
    (re.compile(r"(?i)(ConvertTo-SecureString\s+(?:-String\s+)?)" + _VAL), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),                          # OpenAI, Anthropic, OpenRouter
    (re.compile(r"\b(?:sk|gsk|pk|rk)_[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}"), "[REDACTED]"),
    (re.compile(r"\bAQ\.[A-Za-z0-9_\-]{20,}"), "[REDACTED]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}"), "[REDACTED]"),
    (re.compile(r"\b(?:xox[abposr]|xapp)-[A-Za-z0-9\-]{10,}"), "[REDACTED]"),         # Slack
    (re.compile(r"\b(?:hf|npm)_[A-Za-z0-9]{20,}"), "[REDACTED]"),
    (re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}"), "[REDACTED]"),     # SendGrid
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED]"),                     # AWS key id
    (re.compile(r"\b\d{6,}:[A-Za-z0-9_\-]{30,}"), "[REDACTED]"),                     # Telegram
    (re.compile(r"\b[MNO][A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"), "[REDACTED]"),  # Discord
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),    # JWT
    (re.compile(r"(?i)(\w+://)[^\s/:@]+:[^\s/]+@"), r"\1[REDACTED]@"),               # user:pass@host (pass may hold @)
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
]
# Any user's home folder, in the spellings the owner's own forms below may miss.
_ANY_HOME = re.compile(r"(?i)(?:\b[A-Za-z]:|/mnt/[a-z]|/[a-z](?=/Users/))?(?:[\\/]{1,2})Users(?:[\\/]{1,2})"
                       r"[^\\/\s\"'<>|:]+|/home/[^/\s\"'<>|:]+")


def redact(text: str, home: Optional[Path] = None) -> str:
    """The text with keys, tokens, passwords and the home folder hidden."""
    text = _PEM.sub("[REDACTED]", str(text or ""))
    for pattern, repl in _SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    home = Path(home) if home else Path.home()
    for form in sorted(_home_forms(home), key=len, reverse=True):
        text = re.sub(re.escape(form), "~", text, flags=re.I)
    text = _ANY_HOME.sub("~", text)
    user = home.name
    if len(user) >= 4:
        text = re.sub(rf"(?i)(?<![\w.-]){re.escape(user)}(?![\w-])", "<usuario>", text)
    return text


def _home_forms(home: Path) -> set[str]:
    """The home folder as Windows, forward-slash, escaped, Git Bash and WSL paths."""
    raw = str(home)
    forms = {raw, raw.replace("\\", "/"), raw.replace("\\", "\\\\")}
    forms |= {f.replace(" ", "%20") for f in forms}  # file:/// URLs
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", raw)
    if m:
        rest = m.group(2).replace("\\", "/")
        forms |= {f"/{m.group(1).lower()}/{rest}", f"/mnt/{m.group(1).lower()}/{rest}"}
    return {f for f in forms if len(f) > 3}


# --- reading transcripts ---------------------------------------------------

def _rows(path: Path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def _short(text: str, limit: int = STEP_MAX) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _is_request(text: str) -> bool:
    text = str(text or "").strip()
    return bool(text) and text[0] not in "<[#{" and not text.startswith("Caveat:")


_ERRORISH = re.compile(r"(?i)\b(error|failed|fatal|exception|denied|not found|no such|cannot|traceback)\b")
_NOISE = re.compile(r"(?i)^(exit code \d+|script (completed|failed|running)|wall time|output:|[{\[])")


def _error_line(output: str) -> str:
    """The first line that reads like the error, else the first meaningful line."""
    lines = [ln.strip() for ln in str(output or "").splitlines() if ln.strip() and not _NOISE.match(ln.strip())]
    for ln in lines:
        if _ERRORISH.search(ln):
            return _short(ln, RAW_MAX)
    return _short(lines[0], RAW_MAX) if lines else ""


def _session(source: str, path: Path) -> dict:
    return {"source": source, "path": str(path), "date": "", "requests": [], "steps": []}


def _add_request(s: dict, text: str) -> None:
    if _is_request(text) and len(s["requests"]) < 5:
        s["requests"].append(_short(text, RAW_MAX))


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content
                         if isinstance(b, dict) and b.get("type") in ("text", "input_text", "output_text"))
    return ""


def read_claude(path: Path) -> dict:
    """A Claude Code session: requests, shell commands and edits with their outcome."""
    s = _session("Claude Code", path)
    pending: dict[str, dict] = {}
    for row in _rows(path):
        if not s["date"] and row.get("timestamp"):
            s["date"] = str(row["timestamp"])[:10]
        content = (row.get("message") or {}).get("content")
        if row.get("type") == "user":
            if isinstance(content, str):
                _add_request(s, content)
                continue
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    _add_request(s, block.get("text", ""))
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in pending:
                    step = pending.pop(block["tool_use_id"])
                    out = _text_of(block.get("content"))
                    failed = bool(block.get("is_error")) or bool(
                        re.search(r"(?m)^Exit code [1-9]\d*", out))
                    step["ok"] = not failed
                    step["error"] = _error_line(out) if failed else ""
        elif row.get("type") == "assistant":
            for block in content or []:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                step = _claude_step(block.get("name", ""), block.get("input") or {})
                if step:
                    s["steps"].append(step)
                    pending[str(block.get("id"))] = step
    return s


def _claude_step(name: str, args: dict) -> Optional[dict]:
    if name in ("Bash", "PowerShell") and args.get("command"):
        return {"tool": "shell", "text": _short(_drop_cd(args["command"]), RAW_MAX), "ok": None, "error": ""}
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        target = args.get("file_path") or args.get("notebook_path") or ""
        if target:
            return {"tool": "edit", "text": f"editó {Path(str(target)).name}", "ok": True, "error": ""}
    return None


_CODEX_CMD = re.compile(r"exec_command\(\s*\{\s*[\"']?cmd[\"']?\s*:\s*(\"(?:[^\"\\]|\\.)*\")")
_CODEX_PATCH = re.compile(r"\*\*\* (?:Update|Add|Delete) File: ([^\n\\\"]+)")


def _codex_outcome(out: str) -> Optional[bool]:
    if re.search(r"Script failed|Process exited with code [1-9]|exit_code\W+[1-9]|Exit code:? [1-9]", out):
        return False
    if re.search(r"Script completed|Process exited with code 0|exit_code\W+0\b|Exit code:? 0\b", out):
        return True
    return None


def read_codex(path: Path) -> dict:
    """A Codex session: requests, ``exec_command`` commands and patches with their outcome."""
    s = _session("Codex", path)
    pending: dict[str, list[dict]] = {}
    for row in _rows(path):
        if not s["date"] and row.get("timestamp"):
            s["date"] = str(row["timestamp"])[:10]
        p = row.get("payload") or {}
        if row.get("type") != "response_item" or not isinstance(p, dict):
            continue
        kind = p.get("type")
        if kind == "message" and p.get("role") == "user":
            for block in p.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "input_text":
                    _add_request(s, block.get("text", ""))
        elif kind in ("custom_tool_call", "function_call"):
            steps = _codex_steps(p)
            s["steps"].extend(steps)
            if steps:
                pending[str(p.get("call_id"))] = steps
        elif kind in ("custom_tool_call_output", "function_call_output") and p.get("call_id") in pending:
            out = p.get("output")
            out = out if isinstance(out, str) else _text_of(out)
            ok = _codex_outcome(out)
            for step in pending.pop(p["call_id"]):
                step["ok"] = ok
                step["error"] = _error_line(out) if ok is False else ""
    return s


def _codex_steps(p: dict) -> list[dict]:
    steps: list[dict] = []
    if p.get("type") == "custom_tool_call":
        code = str(p.get("input") or "")
        for m in _CODEX_CMD.finditer(code):
            try:
                cmd = json.loads(m.group(1))
            except ValueError:
                continue
            steps.append({"tool": "shell", "text": _short(_drop_cd(cmd), RAW_MAX), "ok": None, "error": ""})
        for m in _CODEX_PATCH.finditer(code.replace("\\n", "\n")):
            steps.append({"tool": "edit", "text": f"editó {Path(m.group(1).strip()).name}", "ok": None, "error": ""})
    elif p.get("name") in ("shell", "exec_command", "shell_command"):
        try:
            args = json.loads(p.get("arguments") or "{}")
        except ValueError:
            args = {}
        cmd = args.get("cmd") or args.get("command") or ""
        if isinstance(cmd, list):
            cmd = " ".join(map(str, cmd))
        if cmd:
            steps.append({"tool": "shell", "text": _short(_drop_cd(cmd), RAW_MAX), "ok": None, "error": ""})
    return steps


READERS = {"Claude Code": read_claude, "Codex": read_codex}


# --- what to read tonight --------------------------------------------------

def _load_state() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def pending_sessions(home: Optional[Path] = None, now: Optional[float] = None,
                     seen: Optional[dict] = None) -> list[Path]:
    """Finished sessions not read yet, newest first."""
    home = Path(home) if home else Path.home()
    now = time.time() if now is None else now
    seen = seen or {}
    found = []
    for pattern in SOURCES.values():
        for path in home.glob(pattern):
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if now - mtime < QUIET_S or now - mtime > MAX_AGE_DAYS * 86400:
                continue
            if seen.get(str(path), 0) >= mtime:
                continue
            found.append((mtime, path))
    return [p for _, p in sorted(found, key=lambda t: t[0], reverse=True)]


def _source_of(path: Path, home: Path) -> str:
    rel = str(path.relative_to(home)).replace("\\", "/") if path.is_relative_to(home) else str(path)
    return "Codex" if rel.startswith(".codex/") else "Claude Code"


# --- lessons ---------------------------------------------------------------

def digest(session: dict, home: Optional[Path] = None) -> str:
    """A short, redacted account of the session for the model."""
    # Redact every piece before it is shortened: a cut secret may no longer look like one.
    def clean(text, limit):
        return _short(redact(text, home), limit)

    lines = [f"Fuente: {session['source']}, sesión del {session.get('date') or '?'}", "Pedidos del dueño:"]
    lines += [f"- {clean(r, 300)}" for r in session["requests"]] or ["- (ninguno)"]
    lines.append("Pasos:")
    for i, st in enumerate(session["steps"][:80], 1):
        mark = "ok" if st["ok"] else ("falló" if st["ok"] is False else "?")
        err = f" -> {clean(st['error'], 200)}" if st.get("error") else ""
        lines.append(f"{i}. [{mark}] {clean(st['text'], STEP_MAX)}{err}")
    return redact("\n".join(lines), home)[:DIGEST_MAX]


# The session first and the rules after it: the small local model follows them better.
_PROMPT = """Esta es una sesión de trabajo de otra IA (comandos que corrió y si funcionaron):

{digest}

Sos ERIS, una asistente que vive en esta PC. Escribí 1 o 2 lecciones que te sirvan para hacer sola una tarea parecida en el futuro: el procedimiento que funcionó (comandos o pasos concretos, en orden) o un error y cómo se arregló.
Reglas: pasos concretos y reutilizables; nada personal ni claves; no inventes pasos que no están en la sesión.
Respondé SOLO este JSON:
{{"lecciones": [{{"cuando": "Cuando hay que <tipo de tarea>", "pasos": ["<paso 1>", "<paso 2>", "<paso 3>"], "por_que": "<por qué funciona>"}}]}}
Usá "lecciones": [] solo si la sesión no tiene ningún paso que haya funcionado."""


def _parse(answer: Optional[str]) -> Optional[list[dict]]:
    if not answer:
        return None
    m = re.search(r"\{.*\}", answer, re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("lecciones"), list):
        return None
    out = []
    for item in data["lecciones"][:2]:
        if not isinstance(item, dict):
            continue
        when = str(item.get("cuando") or "").strip()
        steps = [str(x).strip() for x in item.get("pasos") or [] if str(x).strip()]
        if len(when) >= 8 and len(steps) >= 2:
            out.append({"cuando": when, "pasos": steps[:8], "por_que": str(item.get("por_que") or "")})
    return out


def _drop_cd(cmd: str) -> str:
    """``cd <repo> && git status`` -> ``git status``: the folder is noise."""
    return re.sub(r"^\s*cd\s+(?:\"[^\"]*\"|'[^']*'|[^;&\s]+)\s*(?:&&|;)\s*", "", str(cmd))


def _single(cmd: str) -> bool:
    return not re.search(r"&&|\|\||;|\|", cmd)


def _base(cmd: str) -> str:
    return " ".join(_drop_cd(cmd).split()[:2]).lower()


def fix_lessons(session: dict) -> list[dict]:
    """A command that failed and then worked in a changed form a few steps later."""
    steps = session["steps"]
    for i, st in enumerate(steps):
        if (st["tool"] != "shell" or st["ok"] is not False or not _ERRORISH.search(st.get("error", ""))
                or not _single(st["text"])):
            continue
        base = _base(st["text"])
        for later in steps[i + 1:i + 1 + FIX_WINDOW]:
            if (later["tool"] == "shell" and later["ok"] is True and later["text"] != st["text"]
                    and _single(later["text"]) and _base(later["text"]) == base
                    and not re.search(r"(?:^|\s)(?:--help|-h|help|/\?)(?:\s|$)", later["text"])):
                return [{"cuando": f"Cuando `{base}` falla con: {_short(redact(st['error']), 200)}",
                         "pasos": [f"Falló: {_short(redact(st['text']), 240)}",
                                   f"Funcionó: {_short(redact(later['text']), 240)}"],
                         "por_que": "Lo vi fallar y funcionar con ese cambio."}]
    return []


def _ask_local(prompt: str) -> Optional[str]:
    from core import local_vision
    answer, _why = local_vision.ask([{"text": prompt}], json_mode=True)
    return answer


def _ask_cloud(prompt: str) -> Optional[str]:
    from core.model_router import quick_chat
    answer = quick_chat(prompt, task="agent")
    return answer if answer and not str(answer).startswith(("Error", "[ERROR]")) else None


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def learn(*, home: Optional[Path] = None, now: Optional[float] = None,
          local: Optional[Callable[[str], Optional[str]]] = None,
          cloud: Optional[Callable[[str], Optional[str]]] = None) -> dict:
    """Read tonight's sessions and stage what worked as skill proposals."""
    result = {"sessions": 0, "proposals": []}
    if _config().get("ai_watch_enabled", True) is False:
        return result
    home = Path(home) if home else Path.home()
    local = local or _ask_local
    cloud = cloud or _ask_cloud
    with _LOCK:
        state = _load_state()
        seen = state.setdefault("seen", {})
        cloud_left = MAX_CLOUD
        for path in pending_sessions(home, now, seen)[:MAX_SESSIONS]:
            if len(result["proposals"]) >= MAX_PROPOSALS:
                break  # the rest waits for another night
            mtime = path.stat().st_mtime
            try:
                session = READERS[_source_of(path, home)](path)
            except Exception as exc:
                print(f"[ai_watch] no pude leer {path.name}: {type(exc).__name__}")
                seen[str(path)] = mtime
                continue
            if len(session["steps"]) < MIN_STEPS:
                seen[str(path)] = mtime
                continue
            lessons = [dict(lesson, fix=True) for lesson in fix_lessons(session)]
            prompt = _PROMPT.format(digest=digest(session, home))
            found = None
            if cloud_left > 0:
                cloud_left -= 1
                found = _parse(_try(cloud, prompt))
            if found is None:
                found = _parse(_try(local, prompt))
            if found is not None:
                lessons = found + lessons
                seen[str(path)] = mtime
                result["sessions"] += 1
            for lesson in lessons:
                if len(result["proposals"]) >= MAX_PROPOSALS:
                    seen.pop(str(path), None)  # the rest of this session waits for another night
                    break
                proposal = skill_proposals.add_lesson(
                    redact(lesson["cuando"], home), [redact(x, home) for x in lesson["pasos"]],
                    redact(lesson.get("por_que", ""), home), session["source"], session.get("date", ""))
                if proposal:
                    result["proposals"].append(proposal)
        state["last_run"] = datetime.now().isoformat(timespec="seconds")
        try:
            _save_state(state)
        except Exception as exc:
            print(f"[ai_watch] no pude guardar lo leído: {exc}")
    return result


def _try(ask: Callable[[str], Optional[str]], prompt: str) -> Optional[str]:
    try:
        return ask(prompt)
    except Exception as exc:
        print(f"[ai_watch] el modelo no respondió: {type(exc).__name__}")
        return None
