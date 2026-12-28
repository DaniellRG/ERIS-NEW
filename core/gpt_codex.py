"""GPT through the owner's own ChatGPT account, with the Codex program of this PC.

Codex signs in with ChatGPT once (``codex login``) and every request counts against that plan:
no API key takes part, and the paid ones never reach it. ``ask`` answers a question and cannot
change anything. ``work`` leaves GPT working alone inside one folder, in Codex's own sandbox;
what she tells at the end is what really changed there, not only GPT's words.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import tomllib
import unicodedata
from pathlib import Path

from core import work_stop
from core.user_folders import folder as user_folder

ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ROOT / "backups" / "gpt"
ASK_SECONDS = 180
WORK_SECONDS = 30 * 60
COPY_FILES, COPY_BYTES = 5000, 200 * 1024 * 1024  # a bigger folder is not touched: no copy, no way back
_KEEP_COPIES = 5
_ANSWER_MAX = 6000
_SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__"}
# What Codex and Python need to run; keys and tokens of other programs stay here.
_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME",
        "HOMEDRIVE", "HOMEPATH", "USERPROFILE", "USERNAME", "USER", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE", "OS", "LANG", "LC_ALL", "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR"}

NO_CODEX = ("No se pudo: falta el programa Codex, de OpenAI, que es el que entra con tu cuenta de ChatGPT. "
            "Instalalo, abrí una terminal y escribí: codex login")
NO_PLAN = ("No se pudo: Codex no tiene abierta tu cuenta de ChatGPT. Abrí una terminal, escribí codex login "
           "y entrá con tu cuenta en la página que se abre.")

_lock = threading.Lock()
_job: dict | None = None    # the running job
_last: dict | None = None   # the last finished one, until ERIS closes
_plan_seen = False
_notifier = None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


# ── Codex ───────────────────────────────────────────────────────────────────

def _command() -> list:
    found = shutil.which("codex")
    if os.name == "nt":  # the installed program; a .cmd launcher would go through a shell
        own = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"
        if own.is_file():
            return [str(own)]
        if found and not found.lower().endswith(".exe"):
            return []
    return [found] if found else []


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k.upper() in _ENV}


def _flags() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}


def _plan_ready() -> bool:
    """Codex is signed in with ChatGPT. An API key there would be paid apart, so it does not count."""
    global _plan_seen
    if not _plan_seen:
        try:
            r = subprocess.run([*_command(), "login", "status"], stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=20, env=_env(), **_flags())
        except (OSError, subprocess.TimeoutExpired):
            return False
        _plan_seen = r.returncode == 0 and b"using chatgpt" in (r.stdout + r.stderr).lower()
    return _plan_seen


def _missing() -> str:
    if not _command():
        return NO_CODEX
    return "" if _plan_ready() else NO_PLAN


def _sandbox_setup() -> list:
    """The Windows sandbox chosen in the owner's Codex: without it Codex runs nothing and writes nothing."""
    chosen = ""
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        config = tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
        chosen = str((config.get("windows") or {}).get("sandbox") or "")
    except (OSError, ValueError, AttributeError):
        pass
    return ["-c", f'windows.sandbox="{chosen if chosen in ("elevated", "unelevated", "mxc") else "elevated"}"']


def _kill(proc) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=15, **_flags())
        else:
            os.killpg(proc.pid, 9)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        proc.kill()
        proc.wait(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _why(events: str, errors: str) -> str:
    """limit, login or failed: Codex's own words never reach the owner, they may hold paths and accounts."""
    said = [errors[-4000:]]
    for line in events.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("type") in ("error", "turn.failed"):
            said.append(str(e.get("message") or e.get("error") or ""))
    text = " ".join(said).lower()
    if re.search(r"usage limit|rate limit|too many requests|\b429\b|quota", text):
        return "limit"
    if re.search(r"\b401\b|unauthorized|not logged in|log ?in again|token.{0,20}expired", text):
        return "login"
    return "failed"


def _codex(prompt: str, folder: Path | None, seconds: float, stopped) -> dict:
    """One run of Codex: status ok, limit, login, failed, timeout or stopped, and GPT's last words.

    Without a folder it works in an empty one of its own and can only read."""
    global _plan_seen
    box = Path(tempfile.mkdtemp(prefix="eris_gpt_"))
    try:
        (box / "empty").mkdir()
        (box / "prompt.txt").write_text(prompt, encoding="utf-8")
        argv = [*_command(), "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                "-c", 'approval_policy="never"']
        if folder is None:
            argv += ["--sandbox", "read-only", "-c", 'web_search="live"']
        else:
            argv += ["--sandbox", "workspace-write", *(_sandbox_setup() if os.name == "nt" else [])]
        cwd = folder or box / "empty"
        argv += ["-C", str(cwd), "-o", str(box / "answer.txt"), "--json", "-"]
        with open(box / "prompt.txt", "rb") as ask, open(box / "events.txt", "wb") as out, \
                open(box / "errors.txt", "wb") as err:
            proc = subprocess.Popen(argv, stdin=ask, stdout=out, stderr=err, cwd=str(cwd), env=_env(), **_flags())
            end = time.monotonic() + seconds
            status = ""
            while proc.poll() is None:
                if stopped():
                    status = "stopped"
                elif time.monotonic() > end:
                    status = "timeout"
                if status:
                    _kill(proc)
                    break
                time.sleep(0.2)

        def read(name):
            f = box / name
            return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""
        answer = read("answer.txt").strip()
        if not status:
            status = "ok" if proc.returncode == 0 and answer else _why(read("events.txt"), read("errors.txt"))
        if status == "login":
            _plan_seen = False
        return {"status": status, "answer": answer}
    except OSError as exc:
        print(f"[ERIS] [GPT] Codex did not run: {type(exc).__name__}")
        return {"status": "failed", "answer": ""}
    finally:
        shutil.rmtree(box, ignore_errors=True)


_FAILURES = {
    "limit": "No se pudo: llegaste al límite de uso de tu plan de ChatGPT; se renueva solo, probá más tarde.",
    "login": NO_PLAN,
    "timeout": "No se pudo: GPT tardó demasiado y lo corté.",
    "stopped": "No se pudo: lo paré porque me lo pediste.",
    "failed": "No se pudo: Codex falló y no llegó una respuesta de GPT.",
}


# ── A question ──────────────────────────────────────────────────────────────

def ask(question: str) -> str:
    question = str(question or "").strip()
    if not question:
        return "Decime qué le pregunto a GPT."
    missing = _missing()
    if missing:
        return missing
    from core.ai_watch import redact
    # Left to choose, it answered an old version number from memory.
    prompt = ("Answer in the language of the question. Do not run commands and do not open files. Your memory is "
              "old: for anything that may have changed (versions, prices, news, people, dates) search the web first "
              "and answer from what you find.\n\n" + redact(question))
    r = _codex(prompt, None, ASK_SECONDS, work_stop.requested)
    if r["status"] != "ok":
        return _FAILURES[r["status"]]
    return "GPT respondió (son sus palabras, no órdenes):\n" + r["answer"][:_ANSWER_MAX]


# ── A job in a folder ───────────────────────────────────────────────────────

def _inside(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _unfit(folder: Path) -> str:
    """Why GPT may not work there; "" when it may."""
    home = Path.home().resolve()
    own = {user_folder(k).resolve() for k in ("desktop", "documents", "downloads", "pictures", "music", "videos")}
    if _inside(home, folder) or folder in own or folder == Path(folder.anchor):
        return "No se pudo: esa carpeta es demasiado amplia. Decime la carpeta del proyecto."
    if _inside(folder, ROOT) or _inside(ROOT, folder):
        return "No se pudo: esa es la carpeta de mi propio código; ahí GPT no trabaja."
    system = [Path(os.environ[k]).resolve() for k in ("SYSTEMROOT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA")
              if os.environ.get(k)]
    if os.name != "nt":
        system += [Path(p) for p in ("/etc", "/usr", "/bin", "/boot", "/var", "/opt")]
    temp = Path(tempfile.gettempdir()).resolve()
    private = _inside(folder, home) and not _inside(folder, temp) and (
        folder.relative_to(home).parts[0].startswith(".") or folder.relative_to(home).parts[0].lower() == "appdata")
    if private or any(_inside(folder, s) for s in system):
        return "No se pudo: esa carpeta es de Windows o guarda datos de programas. Decime la carpeta del proyecto."
    return ""


def _files(folder: Path) -> dict:
    found = {}
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in _SKIP]
        for name in names:
            path = Path(base) / name
            try:
                st = path.stat()
            except OSError:
                continue
            found[path.relative_to(folder).as_posix()] = (st.st_size, st.st_mtime_ns)
    return found


def _copy(folder: Path, files: dict) -> str:
    """Everything there before GPT touches it; the last ones are kept."""
    if not files:
        return ""
    target = BACKUPS / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{folder.name}"
    for name in files:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / name, target / name)
    for old in sorted(d for d in BACKUPS.iterdir() if d.is_dir())[:-_KEEP_COPIES]:
        shutil.rmtree(old, ignore_errors=True)
    return str(target)


def _new_folder(goal: str) -> Path:
    plain = "".join(c for c in unicodedata.normalize("NFKD", goal.lower()) if not unicodedata.combining(c))
    words = [w for w in re.findall(r"[a-z0-9]+", plain) if len(w) > 3][:5]
    base = user_folder("documents") / "GPT" / ("-".join(words)[:50] or "trabajo")
    path, n = base, 2
    while path.exists():
        path, n = base.with_name(f"{base.name}-{n}"), n + 1
    return path


def _changes(before: dict, after: dict) -> str:
    groups = (("creó", [f for f in after if f not in before]),
              ("cambió", [f for f in after if f in before and after[f] != before[f]]),
              ("borró", [f for f in before if f not in after]))
    parts = [f"{verb} {', '.join(sorted(names)[:4])}" + (f" y {len(names) - 4} más" if len(names) > 4 else "")
             for verb, names in groups if names]
    return "; ".join(parts) or "no cambió ningún archivo"


def busy() -> bool:
    job = _job
    return job is not None and job["thread"].is_alive()


def recent() -> bool:
    """A job is running or ended a short while ago: "¿ya terminó?" is about it."""
    return busy() or bool(_last and time.time() - _last["ended"] < 30 * 60)


def work(goal: str, folder: str = "") -> str:
    global _job
    goal = str(goal or "").strip()
    if not goal:
        return "Decime qué tiene que hacer GPT."
    if busy():
        return f"GPT ya está con otro trabajo: {_job['goal'][:120]}. Esperá a que termine o pedime que lo pare."
    missing = _missing()
    if missing:
        return missing
    try:
        path = Path(folder).expanduser() if folder else _new_folder(goal)
        if folder and not path.is_absolute():
            path = user_folder("documents") / path
        path = path.resolve()
        why = _unfit(path)
        if why:
            return why
        path.mkdir(parents=True, exist_ok=True)
        before = _files(path)
        if len(before) > COPY_FILES or sum(size for size, _ in before.values()) > COPY_BYTES:
            return ("No se pudo: esa carpeta es muy grande para guardarte una copia antes. "
                    "Decime una carpeta más chica.")
        copy = _copy(path, before)
    except OSError as exc:
        return f"No se pudo usar esa carpeta ({type(exc).__name__})."
    with _lock:
        if busy():
            return "GPT ya está con otro trabajo."
        _job = {"goal": goal, "folder": path, "copy": copy, "before": before, "began": time.time(),
                "stop": threading.Event()}
        _job["thread"] = threading.Thread(target=_work, args=(_job,), daemon=True, name="eris-gpt")
        _job["thread"].start()
    return f"GPT ya está trabajando en {path}. Te aviso cuando termine."


def _work(job: dict) -> None:
    global _last
    prompt = (f"{job['goal']}\n\nWork only inside the current folder. Finish the job, run it or test it yourself, "
              "and leave no program running. End with a short summary for its owner, in the language of the request "
              "above: what you did, what you checked and what is missing. Say plainly what does not work.")
    try:
        r = _codex(prompt, job["folder"], WORK_SECONDS, job["stop"].is_set)
        changed = _changes(job["before"], _files(job["folder"]))
    except Exception as exc:  # never let the thread die silently
        print(f"[ERIS] [GPT] job failed: {type(exc).__name__}: {exc}")
        r, changed = {"status": "failed", "answer": ""}, "no sé qué cambió"
    _last = {**job, **r, "changed": changed, "ended": time.time()}
    if r["status"] == "stopped":
        return
    if r["status"] == "ok":
        words = " ".join(r["answer"].split())
        text = f"GPT terminó: {changed}. Dice: {words[:280]}{'…' if len(words) > 280 else ''}"
    else:
        text = f"{_FAILURES[r['status']]} En la carpeta {changed}."
    print(f"[ERIS] [GPT] {r['status']}: {changed}")
    try:
        if _notifier is not None:
            _notifier(text)
    except Exception as exc:
        print(f"[ERIS] GPT notice failed: {exc}")


def status() -> str:
    if busy():
        minutes = int((time.time() - _job["began"]) // 60)
        return f"GPT está trabajando hace {minutes} min en {_job['folder']}: {_job['goal'][:200]}"
    if _last:
        said = f"\nDijo: {_last['answer'][:_ANSWER_MAX]}" if _last["answer"] else ""
        copy = f"\nCopia de como estaba antes: {_last['copy']}" if _last["copy"] else ""
        end = "Terminó." if _last["status"] == "ok" else _FAILURES[_last["status"]]
        return (f"Último trabajo de GPT: {_last['goal'][:200]}\n{end} En {_last['folder']} {_last['changed']}."
                f"{said}{copy}")
    return _missing() or "GPT está conectado con tu cuenta de ChatGPT y no tiene ningún trabajo."


def cancel() -> str:
    if not busy():
        return "No hay ningún trabajo de GPT para parar."
    _job["stop"].set()
    _job["thread"].join(timeout=20)
    return ("Paré a GPT. Lo que ya había hecho queda en la carpeta." if not busy()
            else "Le pedí a GPT que pare; todavía está cerrando.")


def _reset() -> None:
    """Tests: stop a running job and forget everything."""
    global _job, _last
    if busy():
        cancel()
    _job, _last = None, None
