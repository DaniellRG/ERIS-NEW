"""Keep ERIS's code the same on the owner's PCs through GitHub.

Any PC (Windows or Linux) can change the code and upload it: the ERIS
button, the owner, or an AI with plain git. Every ERIS checks the branch it
runs on (``check``), and the floating card offers the new commits; ``update``
brings them and ``restart`` starts ERIS again.

Only code travels: ``.gitignore`` decides what belongs to each PC (memory,
data, notes, config ERIS rewrites). An update never loses those files, even
when the update is the one that stops tracking them: they are copied to
``backups/sync/<time>/`` first and put back. Changes on both PCs at once are
never merged here: the card says so and nothing changes.

Config (``config/api_keys.json``, optional): ``sync_enabled`` (default
true), ``sync_check_minutes`` (default 10, at least 2).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REMOTE = "origin"
FETCH_TIMEOUT = 90
INSTALL_TIMEOUT = 1500
MAX_COMMITS = 10


def _git(repo, *args, timeout: float = 60, input_text: str | None = None) -> subprocess.CompletedProcess:
    """git as a fixed argv, no shell; never waits for a typed password."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    try:
        return subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=str(repo), env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, input=input_text)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"git {args[0]}: tardó demasiado")
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, "", f"no se pudo ejecutar git ({e})")


def _on_paths(repo, *args, paths) -> subprocess.CompletedProcess:
    """git <args> on many paths: NUL-separated on stdin (Windows caps a command
    line at ~32k characters) and literal (a name like a[1].py is no pattern)."""
    return _git(repo, "--literal-pathspecs", *args, "--pathspec-from-file=-", "--pathspec-file-nul",
                input_text="\0".join(paths) + "\0", timeout=300)


# One update or upload at a time (the watcher can offer a second card).
_BUSY = threading.Lock()
_BUSY_MESSAGE = "Ya hay una actualización o una subida en curso: esperá a que termine."


def _backup_dir(repo) -> Path:
    """A new folder under backups/sync/, never one used before."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    root = Path(repo) / "backups" / "sync"
    path, n = root / stamp, 0
    while path.exists():
        n += 1
        path = root / f"{stamp}_{n}"
    path.mkdir(parents=True)
    return path


def _lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def _last_error(proc: subprocess.CompletedProcess) -> str:
    lines = _lines(proc.stderr) or _lines(proc.stdout)
    return lines[-1].strip() if lines else f"git terminó con código {proc.returncode}"


def check(repo=BASE, fetch: bool = True) -> dict:
    """Compare this PC with GitHub. ``state``: up_to_date, update, ahead
    (only local commits), diverged (new commits on both sides) or error."""
    info = {"state": "error", "branch": "", "behind": 0, "ahead": 0, "commits": [],
            "remote_head": "", "error": ""}
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch.returncode != 0 or branch.stdout.strip() in ("", "HEAD"):
        info["error"] = "no estoy en una rama de git"
        return info
    info["branch"] = branch = branch.stdout.strip()
    if fetch:
        got = _git(repo, "fetch", "-q", REMOTE, branch, timeout=FETCH_TIMEOUT)
        if got.returncode != 0:
            info["error"] = f"no pude consultar GitHub: {_last_error(got)}"
            return info
    target = f"refs/remotes/{REMOTE}/{branch}"
    head = _git(repo, "rev-parse", target)
    if head.returncode != 0:
        info["error"] = f"la rama {branch} no está en GitHub"
        return info
    info["remote_head"] = head.stdout.strip()
    counts = _git(repo, "rev-list", "--left-right", "--count", f"HEAD...{target}")
    try:
        ahead, behind = (int(x) for x in counts.stdout.split())
    except ValueError:
        info["error"] = f"no pude comparar con GitHub: {_last_error(counts)}"
        return info
    info["ahead"], info["behind"] = ahead, behind
    if behind:
        log = _git(repo, "log", f"-n{MAX_COMMITS}", "--format=%h%x1f%s%x1f%an", f"HEAD..{target}")
        for line in _lines(log.stdout):
            parts = line.split("\x1f")
            if len(parts) == 3:
                info["commits"].append({"hash": parts[0], "subject": parts[1], "author": parts[2]})
    info["state"] = ("diverged" if ahead and behind else "update" if behind
                     else "ahead" if ahead else "up_to_date")
    return info


def _names(repo, *args) -> list[str]:
    return _lines(_git(repo, *args).stdout)


def _per_pc(repo, target: str, paths: list[str]) -> set[str]:
    """Which paths the incoming code says belong to each PC (its .gitignore)."""
    if not paths:
        return set()
    rules = _git(repo, "show", f"{target}:.gitignore").stdout
    with tempfile.NamedTemporaryFile("w", suffix=".gitignore", delete=False, encoding="utf-8") as f:
        f.write(rules)
        excludes = f.name
    try:
        # NUL-separated: on Windows a text pipe turns "\n" into "\r\n" and git
        # would read every name with a trailing "\r".
        out = _git(repo, "-c", f"core.excludesFile={excludes}", "check-ignore", "--no-index", "--stdin", "-z",
                   input_text="\0".join(paths) + "\0")
        return {p for p in out.stdout.split("\0") if p}
    finally:
        os.unlink(excludes)


def _requirements_name() -> str:
    return "requirements.txt" if os.name == "nt" else "requirements-linux.txt"


def _pip_install(requirements: str) -> str | None:
    """Install the requirements with this ERIS's Python. None, or why it failed."""
    try:
        proc = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", requirements],
                              cwd=str(BASE), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=INSTALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "pip tardó demasiado"
    except OSError as e:
        return f"no se pudo ejecutar pip ({e})"
    return None if proc.returncode == 0 else (_last_error(proc) or f"pip exit {proc.returncode}")


def update(repo=BASE, install=_pip_install) -> dict:
    """Bring the new commits of this branch. Never merges, never loses data."""
    if not _BUSY.acquire(blocking=False):
        return {"ok": False, "message": _BUSY_MESSAGE, "restored": [], "replaced": [], "deps": "sin cambios",
                "backup": ""}
    try:
        return _update(Path(repo), install)
    finally:
        _BUSY.release()


def _update(repo: Path, install) -> dict:
    result = {"ok": False, "message": "", "restored": [], "replaced": [], "deps": "sin cambios", "backup": ""}
    info = check(repo)
    if info["state"] != "update":
        result["message"] = {
            "up_to_date": "Ya está todo al día.",
            "ahead": "Esta PC tiene cambios que GitHub todavía no tiene: no hay nada para bajar.",
            "diverged": ("Hay cambios nuevos en las dos PCs. No los mezclo solo: hay que juntarlos a mano "
                         "(subí o descartá los de esta PC y volvé a actualizar)."),
        }.get(info["state"], f"No pude actualizar: {info['error']}")
        return result
    target = f"refs/remotes/{REMOTE}/{info['branch']}"
    old = _git(repo, "rev-parse", "HEAD").stdout.strip()
    incoming = set(_names(repo, "diff", "--name-only", old, target))
    deleted = _names(repo, "diff", "--name-only", "--diff-filter=D", old, target)
    added = _names(repo, "diff", "--name-only", "--diff-filter=A", old, target)
    dirty = set(_names(repo, "diff", "--name-only", "HEAD"))
    per_pc = _per_pc(repo, target, deleted)
    # Data that becomes per-PC with this update is saved and put back; any
    # other unsaved edit to a file the update changes stops it.
    blocking = sorted((dirty & incoming) - per_pc)
    if blocking:
        shown = ", ".join(blocking[:5]) + (" …" if len(blocking) > 5 else "")
        result["message"] = (f"Hay cambios sin guardar en archivos que la actualización también cambia: {shown}. "
                             "Guardalos (subilos) o descartalos y probá de nuevo.")
        return result

    # Copies of every file the update deletes, and of local (ignored) files
    # at paths the update adds: git replaces those without asking.
    to_copy = [rel for rel in deleted + added if (repo / rel).is_file()]
    backup = _backup_dir(repo) if to_copy else None
    saved = []
    for rel in to_copy:
        dst = backup / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / rel, dst)
        saved.append(rel)
    if backup:
        result["backup"] = str(backup)

    def put_back(paths):
        for rel in paths:
            if backup and (backup / rel).is_file():
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup / rel, repo / rel)

    reset = sorted(dirty & per_pc)
    if reset:  # the edited copies are in the backup
        undone = _on_paths(repo, "checkout", paths=reset)
        if undone.returncode != 0:
            put_back(reset)
            result["message"] = f"No pude preparar la actualización: {_last_error(undone)}"
            return result

    merged = _git(repo, "merge", "--ff-only", "-q", target, timeout=300)
    if merged.returncode != 0:
        put_back(reset)  # back to how it was before
        result["message"] = f"No pude actualizar: {_last_error(merged)}"
        return result

    for rel in saved:
        if rel in per_pc and not (repo / rel).exists():
            put_back([rel])
            result["restored"].append(rel)
        elif rel in added:
            result["replaced"].append(rel)  # GitHub's version now; ours stays in the backup

    req = _requirements_name()
    if req in incoming and (repo / req).is_file():
        why = install(str(repo / req))
        result["deps"] = "instaladas" if not why else f"falló la instalación: {why}"
    n = info["behind"]
    result["ok"] = True
    result["message"] = f"Listo: {n} cambio{'s' if n != 1 else ''} aplicado{'s' if n != 1 else ''}."
    return result


# ── "Subir mis cambios": this PC's code to GitHub ───────────────────────────

# New files are uploaded only inside these folders (or code at the top level);
# anything else is listed as skipped, so a stray download or a tool's
# settings folder never reaches the public repo by accident.
CODE_DIRS = ("core", "actions", "agents", "gui", "tests", "scripts", "tools", "skills", "assets",
             "docs", "odd", "memory", "config", "data", "android_eris", "mobile")
CODE_SUFFIXES = (".py", ".md", ".txt", ".toml", ".cfg", ".ini", ".sh", ".ps1", ".bat", ".json", ".yml", ".yaml")
PROTECTED_BRANCHES = ("main", "master")
_SECRET = re.compile(
    r"AQ\.Ab8R|sk-or-v1|AIza[0-9A-Za-z_-]{20,}|sk-proj|sk-(?:svcacct|admin)-|sk-[A-Za-z0-9]{20,}"
    r"|[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}"  # Discord
    r"|\d{5,}:[A-Za-z0-9_-]{20,}"  # Telegram
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|\bsk_[A-Za-z0-9]{30,}"  # ElevenLabs
    r"|gsk_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}|ya29\.[0-9A-Za-z_-]{20,}")
_FAKE_SECRETS = {"123456789:AAH-abcdefghijklmnopqrstuvwxyz_0123"}  # test fixture token


def _uploadable(rel: str) -> bool:
    if "/" not in rel:
        return rel.endswith(CODE_SUFFIXES)
    return rel.split("/", 1)[0] in CODE_DIRS


def preview_upload(repo=BASE, info: dict | None = None) -> dict:
    """What "Subir mis cambios" would send: tracked changes plus new files in
    code folders (``.gitignore`` already keeps per-PC files out)."""
    info = info or check(repo)
    out = {"branch": info.get("branch", ""), "files": [], "skipped": [], "ahead": info.get("ahead", 0),
           "blocker": ""}
    status = _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout.split("\0")
    files, skipped, i = set(), set(), 0
    while i < len(status):
        entry = status[i]
        i += 1
        if len(entry) < 4:
            continue
        code, rel = entry[:2], entry[3:]
        if code[0] in "RC":  # its old path comes next; the index already has the rename
            i += 1
        if code == "??":
            (files if _uploadable(rel) else skipped).add(rel)
        else:
            files.add(rel)
    out["files"], out["skipped"] = sorted(files), sorted(skipped)
    if out["branch"] in PROTECTED_BRANCHES:
        out["blocker"] = (f"Estás en {out['branch']}: no subo cambios ahí solo. Cambiá a tu rama de trabajo "
                          "o subilo vos a mano.")
    elif info.get("state") == "error":
        out["blocker"] = f"No pude consultar GitHub: {info.get('error')}"
    elif info.get("behind"):
        out["blocker"] = ("GitHub tiene cambios nuevos de la otra PC: actualizá primero (botón Actualizar) "
                          "y después subí los tuyos.")
    elif not out["files"] and not out["ahead"]:
        out["blocker"] = "No hay cambios para subir."
    return out


def _secrets_in(repo, *diff_args) -> list[str]:
    """Files whose added lines (in ``git diff <diff_args>``) look like a key or token."""
    diff = _git(repo, "diff", "-U0", "--no-color", *diff_args, timeout=120).stdout
    hits, current = set(), ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            if any(m.group(0) not in _FAKE_SECRETS for m in _SECRET.finditer(line)):
                hits.add(current)
    return sorted(hits)


def upload(repo=BASE, message: str | None = None) -> dict:
    """Commit this PC's code changes and push them to its branch on GitHub."""
    if not _BUSY.acquire(blocking=False):
        return {"ok": False, "message": _BUSY_MESSAGE, "files": [], "skipped": []}
    try:
        return _upload(repo, message)
    finally:
        _BUSY.release()


def _upload(repo, message: str | None) -> dict:
    result = {"ok": False, "message": "", "files": [], "skipped": []}
    preview = preview_upload(repo)
    result["skipped"] = preview["skipped"]
    if preview["blocker"]:
        result["message"] = preview["blocker"]
        return result
    files = preview["files"]
    staged_before = set(_names(repo, "diff", "--cached", "--name-only"))

    def unstage():  # only what this upload staged; the owner's own staging stays
        mine = [f for f in files if f not in staged_before]
        if mine:
            _on_paths(repo, "reset", "-q", paths=mine)

    if files:
        added = _on_paths(repo, "add", "-A", paths=files)
        if added.returncode != 0:
            unstage()
            result["message"] = f"No pude preparar los cambios: {_last_error(added)}"
            return result
        leaked = _secrets_in(repo, "--cached")
        if leaked:
            unstage()
            result["message"] = ("No subí nada: parece que hay una clave o token en "
                                 f"{', '.join(leaked[:5])}. Sacala del código (va en config/api_keys.json) "
                                 "y probá de nuevo.")
            return result
        pc = "Windows" if os.name == "nt" else "Linux"
        committed = _git(repo, "commit", "-q", "-m", message or f"chore(sync): changes from the {pc} PC")
        if committed.returncode != 0:
            unstage()
            result["message"] = f"No pude guardar los cambios: {_last_error(committed)}"
            return result
        result["files"] = files
    # Commits made by hand or by another AI are checked too before they leave.
    leaked = _secrets_in(repo, f"refs/remotes/{REMOTE}/{preview['branch']}..HEAD")
    if leaked:
        result["message"] = ("No subí nada: hay una clave o token en commits que todavía no están en GitHub "
                             f"({', '.join(leaked[:5])}). Hay que sacarla de esos commits antes de subir.")
        return result
    pushed = _git(repo, "push", "-q", REMOTE, preview["branch"], timeout=180)
    if pushed.returncode != 0:
        result["message"] = ("Los cambios quedaron guardados en esta PC, pero no pude subirlos a GitHub: "
                             f"{_last_error(pushed)}. Tocá Subir de nuevo cuando se pueda.")
        return result
    n = len(files)
    result["ok"] = True
    result["message"] = (f"Listo: subí {n} archivo{'s' if n != 1 else ''} a GitHub (rama {preview['branch']}). "
                         "La otra PC lo va a ver como actualización." if n else
                         f"Listo: subí a GitHub los cambios que estaban guardados (rama {preview['branch']}).")
    return result


def describe(info: dict) -> dict:
    """What the floating card says about a ``check`` result."""
    state = info.get("state")
    if state == "update":
        n = info.get("behind", 0)
        lines = [f"{n} cambio{'s' if n != 1 else ''} nuevo{'s' if n != 1 else ''} en GitHub "
                 f"(rama {info.get('branch', '')}):"]
        lines += [f"• {c['subject']} — {c['author']}" for c in info.get("commits", [])[:5]]
        if n > 5:
            lines.append(f"… y {n - 5} más")
        return {"title": "Hay una actualización", "text": "\n".join(lines), "can_update": True}
    if state == "diverged":
        return {"title": "Cambios en las dos PCs",
                "text": (f"GitHub tiene {info.get('behind', 0)} cambio(s) nuevo(s) y esta PC tiene "
                         f"{info.get('ahead', 0)} sin subir: hay cambios en las dos PCs. No los mezclo solo; "
                         "hay que juntarlos a mano."), "can_update": False}
    if state == "ahead":
        return {"title": "Sin actualizaciones",
                "text": "Esta PC tiene cambios que GitHub todavía no tiene: no hay nada para bajar.",
                "can_update": False}
    if state == "up_to_date":
        return {"title": "Sin actualizaciones", "text": "Ya está todo al día.", "can_update": False}
    return {"title": "No pude buscar actualizaciones", "text": info.get("error") or "error desconocido",
            "can_update": False}


def settings() -> dict:
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys() or {}
    except Exception:
        cfg = {}
    try:
        minutes = max(2, int(cfg.get("sync_check_minutes") or 10))
    except (TypeError, ValueError):
        minutes = 10
    return {"enabled": cfg.get("sync_enabled", True) is not False, "minutes": minutes}


class Watcher(threading.Thread):
    """Checks GitHub every few minutes; ``notify(info)`` once per new remote
    head that brings something (an update, or changes on both PCs)."""

    def __init__(self, notify, repo=BASE, first_delay: float = 60.0):
        super().__init__(name="eris-code-sync", daemon=True)
        self._notify, self._repo, self._first = notify, repo, first_delay
        self._last = ""
        self._stop = threading.Event()

    def tick(self) -> dict:
        info = check(self._repo)
        if info["state"] in ("update", "diverged") and info["remote_head"] != self._last:
            self._last = info["remote_head"]
            self._notify(info)
        return info

    def run(self):
        self._stop.wait(self._first)
        while not self._stop.is_set():
            cfg = settings()
            if cfg["enabled"]:
                try:
                    self.tick()
                except Exception as e:  # never kill ERIS for this
                    print(f"[ERIS] Code sync: {type(e).__name__}: {e}")
            self._stop.wait(cfg["minutes"] * 60)

    def stop(self):
        self._stop.set()


def relaunch_argv() -> list[str]:
    """Start ERIS again the way this process was started."""
    return [sys.executable, *sys.argv]


def restart() -> bool:
    """Start a helper that waits for this ERIS to exit and launches it again.
    The caller then quits the app."""
    argv = [sys.executable, "-m", "core.code_sync", "relaunch", str(os.getpid()), json.dumps(relaunch_argv())]
    kwargs = {"cwd": str(BASE), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(argv, **kwargs)
        return True
    except OSError:
        return False


def _relaunch(pid: int, argv: list[str]) -> None:
    try:
        import psutil
        proc = psutil.Process(pid)
        try:
            proc.wait(timeout=90)
        except psutil.TimeoutExpired:
            proc.terminate()  # the owner asked for the restart
            proc.wait(timeout=20)
    except Exception:
        time.sleep(5)
    kwargs = {"cwd": str(BASE), "close_fds": True}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(argv, **kwargs)


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "relaunch":
    _relaunch(int(sys.argv[2]), json.loads(sys.argv[3]))
