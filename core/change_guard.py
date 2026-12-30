"""ERIS never changes her own code, nor installs packages, without her owner's yes.

She may look, diagnose and prepare a change. The change waits here as a numbered
proposal (``memory/change_proposals.json``) until he says «aprobá el cambio 4»; with no
answer nothing happens. Three layers, from the clear one to the net:

1. Code that wants a change says so: ``propose_edit`` (the new text of a file),
   ``propose_packages`` or, for a whole tool call, the ``needs_yes`` decorator.
2. ``answered`` (every tool of the registry): a tool that was stopped by the net
   becomes a proposal too, instead of an error or a false "listo".
3. ``install``: an audit hook of the process. A write, rename or delete of her code and
   a package manager started from Python raise ``NotApproved`` unless the owner said yes,
   whoever asked for it. It does not see what another program does on its own: a command
   given to a shell is read (``command_needs``), but a shell has endless spellings, so
   that part is best effort and the permission gate still judges the command.

His yes is read from his own words of the turn that is running, never from a parameter
the model fills in, or is the answer he gave to the question of the permission gate. An
approved proposal runs exactly what was kept, and a yes of the gate (``Yes``) serves one
time, for the same tool with the same parameters, in the thread that runs it: what that
tool starts (another tool, a thread, a later call) needs a yes of its own.
"""
from __future__ import annotations

import contextlib
import contextvars
import copy
import functools
import hashlib
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from core import own_code

BASE = Path(__file__).resolve().parent.parent
STORE = BASE / "memory" / "change_proposals.json"
MAX_PENDING = 40
MARK = "[NECESITA TU SÍ]"

_LOCK = threading.RLock()
_ALLOWED: contextvars.ContextVar[_Grant | None] = contextvars.ContextVar("eris_own_code_allowed", default=None)
_stopped = threading.local()
_handed = threading.local()  # the yes that waits for the next tool call of this thread
YES_LASTS_S = 60
_notifier = None


class NotApproved(PermissionError):
    """Something tried to change her code or install a package without his yes."""


# ── what is her code ──

def _relative(path) -> str | None:
    """The path inside the ERIS folder with "/", or None."""
    if isinstance(path, int):
        return None
    try:
        full = os.path.realpath(os.fsdecode(path))
    except (TypeError, ValueError, OSError):
        return None
    base, same = os.path.normcase(str(BASE)), os.path.normcase(full)
    if same != base and not same.startswith(base + os.sep):
        return None
    return full[len(base):].strip(os.sep).replace(os.sep, "/")


def is_own_code(path) -> bool:
    """Is this file part of ERIS herself (her code, her prompt, her own limits)? The rule is the
    one of the permission gate (``own_code.is_hers``), so the two never disagree."""
    rel = _relative(path)
    return rel is not None and own_code.is_hers(Path(rel), BASE)


# ── his yes ──

class _Grant:
    """He said yes to what runs now, in this thread, until it ends (a copied context keeps nothing)."""

    def __init__(self, why: str):
        self.why, self.alive, self.thread = why, True, threading.get_ident()


def allowed() -> bool:
    grant = _ALLOWED.get()
    return grant is not None and grant.alive and grant.thread == threading.get_ident()


@contextlib.contextmanager
def approved(why: str):
    """What runs inside was approved by the owner: a proposal he accepted, or a button he pressed."""
    grant = _Grant(why or "owner")
    token = _ALLOWED.set(grant)
    try:
        yield
    finally:
        grant.alive = False
        _ALLOWED.reset(token)


@contextlib.contextmanager
def _without_yes():
    token = _ALLOWED.set(None)
    try:
        yield
    finally:
        _ALLOWED.reset(token)


class Yes:
    """The owner answered yes to the question of the gate about this exact call."""

    def __init__(self, tool: str, params: dict):
        self.tool, self.params = tool, copy.deepcopy(params)
        self._until, self._used = time.monotonic() + YES_LASTS_S, threading.Lock()

    def serves(self, tool: str, signature, args, kwargs) -> bool:
        """True once, when the call is the approved one."""
        if tool != self.tool or time.monotonic() > self._until or not _same_call(self.params, signature, args, kwargs):
            return False
        return self._used.acquire(blocking=False)


def _call_params(signature, args, kwargs) -> tuple[dict, bool]:
    """(what the call asks for, whether the tool takes it as one dict)."""
    try:
        bound = dict(signature.bind(*args, **kwargs).arguments)
    except TypeError:
        bound = {}
    whole = next((bound[k] for k in ("parameters", "params") if isinstance(bound.get(k), dict)), None)
    if whole is not None:
        return whole, True
    return {k: v for k, v in bound.items() if isinstance(v, (str, int, float, bool, list, dict))}, False


def _same_call(approved_params: dict, signature, args, kwargs) -> bool:
    given, whole = _call_params(signature, args, kwargs)
    if whole:
        return given == approved_params
    # A tool with named arguments gets only the ones it knows (core/tool_args.py).
    return given == {k: v for k, v in approved_params.items() if k in signature.parameters and v is not None}


def hand_yes(yes: Yes | None) -> None:
    """Leave his yes for the next tool call of this thread."""
    _handed.yes = yes


def take_yes() -> Yes | None:
    """The yes that waited in this thread, which is left without it."""
    yes, _handed.yes = getattr(_handed, "yes", None), None
    return yes


def with_yes(yes: Yes | None, fn):
    """``fn`` for another thread, with the yes the owner gave to that call."""
    def run(*args, **kwargs):
        hand_yes(yes)
        try:
            return fn(*args, **kwargs)
        finally:
            take_yes()
    return run


def _fold(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _his_words() -> list[str]:
    """What the owner asked in the turns that are being answered now (nothing while unattended)."""
    from core import turn_guard
    from core.permission_gate import is_unattended
    if is_unattended():
        return []
    work = turn_guard.current()
    return [_fold(w.request) for w in ([work] if work is not None else turn_guard.running())]


_NUMBERS = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis "
            "diecisiete dieciocho diecinueve veinte").split()
_YES = re.compile(r"\b(aprob|aprueb|autoriz|acept)\w*")
_NO = re.compile(r"\b(no|nunca|jamas|ni|sin)\b[^,.;]{0,25}\b(aprob|aprueb|autoriz|acept)")


def he_approved(number: int) -> bool:
    """Did he say, in this turn, that he approves this change? "Aprobalo" alone is enough
    only while one single proposal waits."""
    for words in _his_words():
        if not _YES.search(words) or _NO.search(words) or "?" in words and not re.search(r"\d", words):
            continue
        said = {int(n) for n in re.findall(r"\b\d{1,5}\b", words)}
        said |= {i for i, w in enumerate(_NUMBERS) if i > 1 and re.search(rf"\b{w}\b", words)}
        if re.search(r"\b(cambio|propuesta|numero) uno\b", words):
            said.add(1)
        if number in said or not said and [p["id"] for p in pending()] == [number]:
            return True
    return False


_ASKS_INSTALL = re.compile(r"\b(instal(a|ar|ame|alo|ala|alos|alas|arme|arlo|es|emos)|reinstal\w+|desinstal(a|ar|ame|alo|ala|es))\b")


def he_asked_to_install(packages) -> bool:
    """«Instalá pillow» is his yes for pillow, and for nothing else."""
    names = [re.split(r"[\[=<>!~]", _fold(p))[0] for p in packages if p]
    if not names:
        return False
    for words in _his_words():
        if _ASKS_INSTALL.search(words) and not re.search(r"\bno (me |lo |la )?(re|des)?instal", words):
            said = set(re.findall(r"[a-z0-9][a-z0-9._-]*[a-z0-9]|[a-z0-9]", words))
            if all(n in said or n.replace("-", "_") in said or n.replace("_", "-") in said for n in names):
                return True
    return False


_ASKS_KEYS = re.compile(r"\b(restaur|recuper|import)(a|ar|ame|alas|arlas|es)\b[^.;]{0,40}\b(claves?|llaves?)\b")
_NOT_ASKING = re.compile(r"\b(no|nunca|ni|sin|como|cuando|que pasa)\b[^,.;]{0,25}\b(restaur|recuper|import)")


def he_asked_for_the_keys() -> bool:
    """«Restaurá las claves» is his yes to put a copy of the encryption keys back."""
    return any(_ASKS_KEYS.search(w) and not _NOT_ASKING.search(w) for w in _his_words())


# ── what a call needs, for the permission gate ──

# Tools that install programs or packages without a command among their parameters.
_INSTALLERS = {"autonomy": {"install", "auto_repair"}, "dependency_manager": {"install", "auto"},
               "app_installer": {"install", "uninstall"}, "code_analyzer": {"fix"}}


def call_needs(tool: str, params: dict) -> str:
    """What this call does that only the owner decides (her code, packages), or ''."""
    from core import known_actions as known
    action = known.action_of(tool, params).replace(" ", "_")
    if tool == "self_modify" and action == "approve":
        return about_change(params.get("id"))
    if tool not in own_code._REMOTE:
        where = params.get("cwd") or params.get("workdir")
        for text in own_code.command_texts(tool, params):
            with _without_yes():
                why = command_needs(text, where)
            if why:
                return why
    if action in _INSTALLERS.get(tool, ()):
        return f"instalar o quitar programas: {params.get('package') or params.get('app_name') or params.get('name') or ''}".rstrip(": ")
    if own_code.changes(tool, action, params, known.level_of(tool, params) == known.SAFE):
        return "cambiar el código de ERIS"
    return ""


def about_change(number) -> str:
    item = next((p for p in pending() if p["id"] == _number(number)), None)
    return f"cambio {item['id']}: {item['title']}" if item else ""


def keep_call(tool: str, params: dict, title: str) -> str:
    """Nobody can say yes now: the change waits as a proposal, without running. '' when there is nothing to keep."""
    if tool == "self_modify" and str(params.get("action") or "").strip().lower() == "approve":
        return ""
    from core.permission_gate import _SECRET_KEY
    if not call_needs(tool, params) or any(_SECRET_KEY.search(k) for k, _ in own_code._values(params)):
        return ""
    return propose_call(tool, copy.deepcopy(params), title)


# ── proposals ──

def set_notifier(fn) -> None:
    """fn(text): tells the owner about a new proposal (the log and the tray)."""
    global _notifier
    _notifier = fn


@contextlib.contextmanager
def _transaction():
    """Serialize all writers across threads and processes, even as STORE is replaced."""
    with _LOCK:
        with approved("proposal lock"):
            STORE.parent.mkdir(parents=True, exist_ok=True)
            handle = STORE.with_suffix(".lock").open("a+b")
        with handle:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield  # Closing the handle releases the lock, including on process exit.


def _load() -> dict:
    # A read error must never reset the sequence or resurrect an old approval.
    try:
        data = json.loads(STORE.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get("items"), list) and isinstance(data.get("next"), int):
            return data
    except FileNotFoundError:
        return {"next": 1, "items": []}
    except ValueError:
        pass
    raise OSError("Invalid proposal store")


def _save(data: dict) -> None:
    from core import safe_json
    active = {"pending", "running"}
    closed = [p for p in data["items"] if p["state"] not in active][-60:]
    data["items"] = sorted(closed + [p for p in data["items"] if p["state"] in active], key=lambda p: p["id"])
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with approved("proposal store"):
        safe_json.save(STORE, data)


def pending() -> list[dict]:
    with _LOCK:
        return [p for p in _load()["items"] if p["state"] == "pending"]


def _digest(value) -> str:
    return hashlib.sha256(repr(value).encode("utf-8", "replace")).hexdigest()


def _propose(kind: str, title: str, detail: str, what: dict) -> str:
    print_key = _digest((kind, sorted((k, repr(v)) for k, v in what.items())))
    with _transaction():
        data = _load()
        known = next((p for p in data["items"] if p["print"] == print_key and p["state"] in ("pending", "running", "rejected")), None)
        if known is not None and known["state"] == "running":
            return f"{MARK} El cambio {known['id']} ya se inició. No lo repetí."
        created = known is None
        if known is not None and known["state"] == "rejected":
            return f"{MARK} No hice nada: ya me dijiste que no a este cambio ({title})."
        if known is None:
            if len([p for p in data["items"] if p["state"] == "pending"]) >= MAX_PENDING:
                return f"{MARK} No hice nada: ya hay {MAX_PENDING} cambios esperando tu respuesta. ({title})"
            known = {"id": data["next"], "kind": kind, "title": title[:200], "detail": detail[:4000], "what": what,
                     "print": print_key, "state": "pending", "when": datetime.now().isoformat(timespec="seconds")}
            data["next"] += 1
            data["items"].append(known)
            try:
                _save(data)
            except OSError as e:
                return f"{MARK} No hice nada, y tampoco pude guardar la propuesta ({type(e).__name__}): {title}"
    if created:
        _tell(f"Cambio {known['id']}: {known['title']}. No hice nada todavía: decime «aprobá el cambio "
              f"{known['id']}» o «rechazá el cambio {known['id']}».")
    return (f"{MARK} No hice nada todavía. Quedó como cambio {known['id']}: {known['title']}. Contale al dueño qué cambia "
            f"y por qué, y esperá a que diga «aprobá el cambio {known['id']}» (self_modify action=approve id={known['id']}).")


def _tell(text: str) -> None:
    try:
        if _notifier is not None:
            _notifier(text)
        else:
            print(f"[PROPUESTA] {text}")
    except Exception as e:
        print(f"[ERIS] change_guard notifier: {type(e).__name__}")


def _diff(old: str, new: str, name: str) -> str:
    import difflib
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(), f"{name} (ahora)", f"{name} (propuesto)",
                                          lineterm="", n=2))


def propose_edit(path, new_text: str, why: str) -> str:
    """Keep the new text of one of her files as a proposal. Nothing is written."""
    path = Path(path)
    try:
        old = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        old = None
    except (OSError, UnicodeDecodeError) as e:
        return f"No pude leer {path.name}: {type(e).__name__}"
    rel = _relative(path) or str(path)
    return _propose("edit", f"cambiar {rel}: {why}", _diff(old or "", new_text, rel),
                    {"path": rel, "before": None if old is None else _digest(old), "text": new_text, "why": why})


_PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}(\[[A-Za-z0-9_,-]+\])?((==|>=|<=|~=|!=|<|>)[A-Za-z0-9.*+!_-]+)?")


def propose_packages(packages, why: str = "") -> str:
    """Keep the installation of Python packages as a proposal."""
    names = [str(p).strip() for p in packages if str(p).strip()]
    wrong = [n for n in names if not _PACKAGE.fullmatch(n)]
    if wrong or not names:
        return f"Nombre de paquete no válido: {', '.join(wrong)[:200] or '(ninguno)'}"
    return _propose("packages", f"instalar {', '.join(names)}" + (f" ({why})" if why else ""),
                    "pip install " + " ".join(names), {"packages": names})


def packages_need_yes(packages, why: str = "") -> str:
    """'' when the owner already said yes to these packages, else the proposal to answer with."""
    names = [str(p).strip() for p in packages if str(p).strip()]
    if any(not _PACKAGE.fullmatch(n) for n in names):
        return propose_packages(names)
    if allowed() or he_asked_to_install(names):
        return ""
    return propose_packages(names, why)


def propose_rule(rule: dict) -> str:
    """Keep a rule that would stay in her prompt as a proposal."""
    text = str(rule.get("rule") or "").strip()[:500]
    if not text:
        return "La regla está vacía."
    return _propose("rule", f"sumar una regla a sus instrucciones: {text[:120]}", text,
                    {"rule": text, "severity": str(rule.get("severity") or "low")})


def propose_call(tool: str, params: dict, title: str) -> str:
    """Keep a whole tool call as a proposal."""
    lines = []
    for key, value in (params or {}).items():
        lines.append(f"{key}: {value}" if len(str(value)) < 200 else f"{key}:\n{value}")
    return _propose("call", title, "\n".join(lines), {"tool": tool, "params": dict(params or {})})


def needs_yes(tool: str, actions, what: str, default: str = ""):
    """Decorator of a tool: these actions of hers become a proposal until he says yes.
    ``actions`` is a set of names, or a function (params) -> bool."""
    def wrap(fn):
        @functools.wraps(fn)
        def guarded(parameters=None, *args, **kwargs):
            params = parameters if isinstance(parameters, dict) else {}
            action = str(params.get("action") or default).strip().lower()
            asks = actions(params) if callable(actions) else action in actions
            if asks and not allowed():
                about = next((str(params[k]) for k in ("file", "path", "tool_name", "name", "target", "package", "packages",
                                                       "repo", "error_id") if params.get(k)), "")
                return propose_call(tool, params, " ".join(x for x in (what, f"({action})" if action else "", about[:80]) if x))
            return fn(parameters, *args, **kwargs)
        return guarded
    return wrap


# ── approving ──

def approve(number) -> str:
    """Run a kept proposal, only when he approved it in his own words."""
    number = _number(number)
    item = next((p for p in pending() if p["id"] == number), None)
    if item is None:
        return f"No hay ningún cambio {number} esperando." + _waiting()
    if not (he_approved(number) or allowed()):
        return (f"No hice nada: el sí tiene que decirlo el dueño, con sus palabras y el número («aprobá el cambio {number}»). "
                f"Contale qué hace: {item['title']}.")
    try:
        if not _transition(item, "running"):
            return f"No hay ningún cambio {number} esperando." + _waiting()
    except OSError:
        return f"No hice nada: no pude guardar la aprobación del cambio {number}."
    try:
        with approved(f"change {number}"):
            ok, said = _RUN[item["kind"]](copy.deepcopy(item["what"]))
    except Exception as e:
        ok, said = False, f"{type(e).__name__}: {e}"
    try:
        _transition(item, "done" if ok else "failed", said)
    except OSError:
        return f"Cambio {number}: {said}. No pude guardar el resultado. No lo repetiré."
    return f"Cambio {number} {'hecho' if ok else 'no se pudo hacer'}: {item['title']}.\n{said}"


def reject(number) -> str:
    number = _number(number)
    item = next((p for p in pending() if p["id"] == number), None)
    if item is None or not _transition(item, "rejected"):
        return f"No hay ningún cambio {number} esperando." + _waiting()
    return f"Cambio {number} descartado: no lo vuelvo a proponer igual."


def listing(number=None) -> str:
    """The proposals that wait, or one of them whole."""
    items = pending()
    if number not in (None, ""):
        item = next((p for p in _load()["items"] if p["id"] == _number(number)), None)
        return (f"Cambio {item['id']} ({item['state']}, {item['when']}): {item['title']}\n{item['detail']}" if item
                else f"No hay ningún cambio {number}.")
    if not items:
        return "No hay cambios esperando tu respuesta."
    return "Cambios que esperan tu sí:\n" + "\n".join(f"  {p['id']}. {p['title']} ({p['when'][:10]})" for p in items)


def note() -> str:
    """The line of her prompt while something waits."""
    items = pending()
    if not items:
        return ""
    return ("[CAMBIOS QUE ESPERAN EL SÍ DEL DUEÑO] " + "; ".join(f"{p['id']}: {p['title'][:90]}" for p in items[:5])
            + (f" y {len(items) - 5} más" if len(items) > 5 else "") + ". Contáselos cuando venga al caso; nunca los des por hechos.")


def _waiting() -> str:
    return (" Esperan: " + ", ".join(str(p["id"]) for p in pending()) + ".") if pending() else ""


def _number(value) -> int:
    found = re.search(r"\d+", str(value))
    return int(found.group()) if found else -1


def _transition(item: dict, state: str, result: str = "") -> bool:
    """Compare the confirmed snapshot and persist its replacement before returning."""
    with _transaction():
        data = _load()
        current = next((p for p in data["items"] if p["id"] == item["id"]), None)
        if current != item:
            return False
        current.update(state=state, closed=datetime.now().isoformat(timespec="seconds"), result=str(result)[:1000])
        _save(data)
        item.update(current)
        return True


def _run_edit(what: dict):
    from core import self_modify
    path = BASE / what["path"]
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if (None if old is None else _digest(old)) != what["before"]:
        return False, "El archivo cambió desde la propuesta; no lo toqué. Hay que prepararla de nuevo."
    if old is not None and path.suffix == ".py":
        out = self_modify._write_checked(path, old, what["text"], what["why"], "approved_edit")
        return out.get("status") == "aplicado", out.get("why") or f"Vale desde el próximo arranque. Copia anterior: {out.get('backup')}"
    backup = self_modify._backup_file(path) if old is not None else None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(what["text"], encoding="utf-8")
    return True, f"Copia anterior: {backup}" if backup else "Archivo nuevo."


def _run_packages(what: dict):
    names = what["packages"]
    if any(not _PACKAGE.fullmatch(n) for n in names):
        return False, "Nombre de paquete no válido."
    done = subprocess.run([sys.executable, "-m", "pip", "install", *names], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=900,
                          creationflags=0x08000000 if sys.platform == "win32" else 0)
    return done.returncode == 0, ((done.stdout or "") + (done.stderr or ""))[-800:]


def _run_call(what: dict):
    from core.tool_args import build_kwargs
    from core.tool_dispatcher import _result_status
    from core.tool_registry import get_tool
    fn = get_tool(what["tool"])
    if fn is None:
        return False, f"La herramienta {what['tool']} no está disponible."
    hand_yes(Yes(what["tool"], what["params"]))
    try:
        said = str(fn(**build_kwargs(fn, what["params"])))
    finally:
        take_yes()
    return _result_status(said) == "ok", said[:3000]


def _run_rule(what: dict):
    import time
    from core.self_evolving_prompts import add_rule
    return True, add_rule({"rule": what["rule"], "severity": what["severity"], "created_at": time.time(), "uses": 0})


_RUN = {"rule": _run_rule, "edit": _run_edit, "packages": _run_packages, "call": _run_call}


# ── tools stopped by the net ──

def answered(name: str, fn):
    """The tool, run with his yes when he gave it to this very call, and with an honest
    answer when the net stopped it: many tools swallow the error."""
    if fn is None or inspect.iscoroutinefunction(fn) or not callable(fn):
        return fn
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn

    @functools.wraps(fn)
    def tool(*args, **kwargs):
        yes = take_yes()
        mine = yes is not None and yes.serves(name, signature, args, kwargs)
        outer, _stopped.what = getattr(_stopped, "what", None), []
        try:
            try:
                with approved(f"yes to {name}") if mine else _without_yes():
                    result = fn(*args, **kwargs)
            except NotApproved:
                result = ""
            stopped = list(dict.fromkeys(_stopped.what))
        finally:
            _stopped.what = outer
        if not stopped or MARK in str(result):
            return result
        params, _ = _call_params(signature, args, kwargs)
        said = propose_call(name, params, f"{name} {params.get('action') or ''}: {'; '.join(stopped)}"[:200])
        return f"{said}\n(Lo que la herramienta contestó no vale como hecho: {str(result)[:300]})" if result else said
    return tool


def _stop(what: str):
    seen = getattr(_stopped, "what", None)
    if seen is not None:
        seen.append(what)
    raise NotApproved(f"{MARK} {what}: hace falta que el dueño lo apruebe")


# ── commands ──

_PY_PACKAGES = {"pip", "pip3", "pipx", "uv", "conda", "mamba", "poetry", "pdm", "easy_install"}
_NODE_PACKAGES = {"npm", "pnpm", "yarn", "bun"}
_SYSTEM_PACKAGES = {"winget", "choco", "scoop", "apt", "apt-get", "dnf", "yum", "pacman", "yay", "paru", "brew", "snap",
                    "flatpak", "zypper"}
_CHANGES = {"install", "uninstall", "remove", "add", "sync", "upgrade", "update", "i", "reinstall", "import"}
_SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "wsl", "sudo", "env", "nohup", "start", "call", "exec", "time"}
_CODERS = {"opencode", "claude", "codex", "aider", "gemini"}
_GIT_CHANGES = {"pull", "merge", "checkout", "switch", "reset", "restore", "apply", "am", "rebase", "stash", "clean",
                "cherry-pick", "revert", "rm", "mv", "submodule", "filter-branch"}
# Programs that change the files they are given; of the ones that copy, only the last one.
_CHANGERS = {"rm", "del", "erase", "rd", "rmdir", "mv", "move", "ren", "rename", "truncate", "patch", "touch", "tee", "dd",
             "unlink", "shred", "set-content", "add-content", "clear-content", "out-file", "remove-item", "move-item",
             "new-item", "rename-item", "sc", "ac", "ri", "mi", "ni"}
_COPIERS = {"cp", "copy", "xcopy", "robocopy", "copy-item", "cpi", "install", "ln", "mklink", "rsync"}
_CODE_WRITES = re.compile(r"write_text|write_bytes|writealltext|writealllines|writefile|appendfile|open\([^)]*,\s*(mode\s*=\s*)?['\"][wax]|"
                          r"\b(unlink|rmtree|rename|remove|copyfile|copy2?|move)\(", re.I)


def _program(word: str) -> str:
    name = re.split(r"[\\/]", word.strip("\"' "))[-1].lower()
    return re.sub(r"\.(exe|cmd|bat|ps1|com)$", "", name)


def _words(text: str) -> list[str]:
    try:
        return [w.strip("\"'") for w in shlex.split(text, posix=False)]
    except ValueError:
        return text.split()


def _in_her_folder(cwd) -> bool:
    return _relative(cwd or os.getcwd()) is not None


def _argv_needs(argv: list[str], cwd, depth: int = 0) -> str:
    if not argv or depth > 4:
        return ""
    name, rest = _program(argv[0]), argv[1:]
    if re.fullmatch(r"python[\d.]*w?|py", name):
        if "-m" in rest[:6]:
            at = rest.index("-m")
            return _argv_needs(rest[at + 1:], cwd, depth + 1)
        if "-c" in rest[:6]:
            return _text_needs(" ".join(rest[rest.index("-c") + 1:]), cwd, depth + 1)
        return ""
    if name in _SHELLS:
        while rest and re.fullmatch(r"[-/][A-Za-z]+", rest[0]):
            rest = rest[1:]
        return _text_needs(" ".join(rest), cwd, depth + 1)
    plain = [w.lower() for w in rest if not w.startswith("-")]
    if name == "ensurepip":
        return "instalar paquetes (ensurepip)"
    if re.fullmatch(r"pip[\d.]*", name) or name in _PY_PACKAGES:
        if name == "easy_install" or _CHANGES & set(plain[:2]):
            return _unless_asked(plain, name)
    elif name in _NODE_PACKAGES:
        wide = {"-g", "--global", "global"} & {w.lower() for w in rest}
        if _CHANGES & set(plain[:2]) and (wide or _in_her_folder(cwd)):
            return _unless_asked(plain, name)
    elif name in _SYSTEM_PACKAGES:
        if _CHANGES & set(plain[:2]) or any(re.fullmatch(r"-[SRU]\w*", w) for w in rest[:2]):
            return _unless_asked(plain, name)
    elif name == "git" and _in_her_folder(_git_folder(rest, cwd)):
        order = next((w for i, w in enumerate(plain) if w in _GIT_CHANGES), "")
        reads = {"list", "show", "--list", "--get", "--stat", "--check", "--dry-run", "-n"} & {w.lower() for w in rest}
        if order and not reads and next((w for w in plain if not _looks_like_path(w)), "") == order:
            return f"cambiar su propio código con git {order}"
    elif name in _CODERS and _in_her_folder(cwd):
        flags = " ".join(rest).lower()
        if not re.search(r"read-only|--version|--help|login|--permission-mode plan|\bmodels?\b|\bagents?\b", flags):
            return f"dejar que {name} trabaje en su propio código"
    return ""


def _looks_like_path(word: str) -> bool:
    return bool(re.search(r"[\\/=]", word))


def _git_folder(rest: list[str], cwd):
    if "-C" in rest[:-1]:
        return os.path.join(str(cwd or os.getcwd()), rest[rest.index("-C") + 1])
    return cwd


def _unless_asked(plain: list[str], manager: str) -> str:
    names = [w for w in plain if w not in _CHANGES and w not in ("pip", "tool", "global", "flathub", "-y")]
    short = [re.split(r"[./]", n)[-1] if manager in ("winget", "flatpak") else n for n in names]
    if he_asked_to_install(names) or he_asked_to_install(short):
        return ""
    return f"instalar o quitar paquetes con {manager}: {' '.join(names)[:80] or 'los de una lista'}"


def _text_needs(text: str, cwd, depth: int = 0) -> str:
    """The same judgement for a line of a shell, both as written and without its disguises."""
    if depth > 4:
        return ""
    from core.shell_unmask import unmask
    for version in dict.fromkeys((text, unmask(text))):
        here = str(cwd or os.getcwd())
        for piece in re.split(r"&&|\|\||[;|\n]|(?<![<>])&(?!>)|\$\(|`(?=\w)", version):
            words = _words(piece.strip(" ({\"'"))
            while words and re.fullmatch(r"\w+=\S*", words[0]):
                words = words[1:]
            if not words:
                continue
            name = _program(words[0])
            if name in ("cd", "chdir", "pushd", "set-location", "sl") and len(words) > 1:
                here = os.path.join(here, words[-1])
                continue
            why = _argv_needs(words, here, depth + 1)
            if why:
                return why
            files = re.findall(r"(?<![-=<])>{1,2}\s*[\"']?([^\s\"'&|;>]+)", piece)
            rest = [w for w in words[1:] if not w.startswith("-")]
            if name in _CHANGERS or name in ("sed", "perl") and any(re.match(r"-\w*i|--in-place", w) for w in words[1:]) \
                    or name == "find" and {"-delete", "-exec", "-execdir"} & set(words):
                files += rest
            elif name in _COPIERS:
                files += rest[-1:]
            for file in files:
                if is_own_code(os.path.join(here, file)):
                    return f"cambiar su propio código con un comando ({file[-60:]})"
        if _CODE_WRITES.search(version):
            for word in re.findall(r"[\w.:~\\/-]*[\\/.][\w.:~\\/-]*", version):
                if is_own_code(os.path.join(here, word)) and _relative(os.path.join(here, word)):
                    return f"cambiar su propio código con un comando ({word[-60:]})"
    return ""


def command_needs(command, cwd=None) -> str:
    """Why this command needs his yes, or ''. A list is an argv; a text is a line of a shell."""
    if allowed():
        return ""
    try:
        if isinstance(command, (list, tuple)):
            return _argv_needs([os.fsdecode(w) if not isinstance(w, str) else w for w in command], cwd)
        return _text_needs(str(command), cwd)
    except (TypeError, ValueError, OSError):
        return ""


def check_command(command, cwd=None) -> None:
    """Raises NotApproved when the command needs a yes he did not give."""
    why = command_needs(command, cwd)
    if why:
        _stop(why)


# ── the net ──

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
# Which arguments of each event are files that change.
_EVENTS = {"os.remove": (0,), "os.rmdir": (0,), "os.rename": (0, 1), "os.truncate": (0,), "os.link": (1,), "os.symlink": (1,),
           "shutil.rmtree": (0,), "shutil.move": (0, 1), "shutil.copyfile": (1,), "_winapi.CopyFile2": (1,),
           "shutil.unpack_archive": (1,)}
_installed = False


def _hook(event: str, args) -> None:
    if event == "open":
        mode, flags = args[1], args[2] if len(args) > 2 else 0
        if isinstance(mode, str):
            if not any(c in mode for c in "wax+"):
                return
        elif not (isinstance(flags, int) and flags & _WRITE_FLAGS):
            return
        if not allowed() and is_own_code(args[0]):
            _stop(f"cambiar {_relative(args[0])}")
    elif event in _EVENTS:
        if allowed():
            return
        for i in _EVENTS[event]:
            if i < len(args) and is_own_code(args[i]):
                _stop(f"cambiar {_relative(args[i]) or 'su carpeta'}")
    elif event == "subprocess.Popen":
        check_command(args[1] if isinstance(args[1], (str, list, tuple)) else args[0], args[2])
    elif event == "os.system":
        check_command(os.fsdecode(args[0]))


def install() -> None:
    """Turn the net on for the rest of this process (it cannot be turned off again)."""
    global _installed
    if not _installed:
        _installed = True
        sys.addaudithook(_hook)
