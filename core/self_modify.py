"""
core/self_modify.py — Auto-mejora de codigo para Eris

Eris analiza su propio codigo, detecta mejoras, y las aplica
con backup automatico y rollback si falla.

A change of her own code is only prepared: it waits for the owner's yes (``proposals``,
``approve``, ``reject``; core/change_guard.py) and is applied and checked after it.

Every change (apply/modify, add_function, add_import) needs a reason, stays
inside the ERIS folder, and is checked before it is kept: the file must compile,
its module must import, and the tests that cover it (named after it or importing
it) must not fail more than before the change. Otherwise it is undone at once.
``dry_run`` runs the same checks and leaves the file as it was.
"""
import json
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from core import change_guard

_BASE = Path(__file__).resolve().parent.parent
_MEMORY = _BASE / "memory"
_BACKUPS = _MEMORY / "self_modify_backups"
_STATE_FILE = _MEMORY / "self_modify_state.json"
_LOG_FILE = _MEMORY / "self_modify_log.json"
_CORE = _BASE / "core"

PROTECTED_FILES = ["main.py", "__init__.py"]
MAX_CHANGES_PER_DAY = 15


def _load_state() -> dict:
    if _STATE_FILE.exists():
        try:
            return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "changes_today": 0,
        "total_changes": 0,
        "last_reset": datetime.now().isoformat(),
        "files_modified": [],
    }


def _save_state(state: dict):
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _log(action: str, details: str, success: bool = True):
    entry = {
        "timestamp": datetime.now().isoformat(),
        "action": action,
        "details": details[:300],
        "success": success,
    }
    logs = []
    if _LOG_FILE.exists():
        try:
            logs = json.loads(_LOG_FILE.read_text(encoding="utf-8"))
        except Exception:
            logs = []
    logs.append(entry)
    if len(logs) > 100:
        logs = logs[-100:]
    _LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _LOG_FILE.write_text(json.dumps(logs, indent=2, ensure_ascii=False), encoding="utf-8")


def _reset_daily(state: dict) -> dict:
    last = state.get("last_reset", "")
    if last:
        try:
            last_dt = datetime.fromisoformat(last)
            if datetime.now().date() > last_dt.date():
                state["changes_today"] = 0
                state["last_reset"] = datetime.now().isoformat()
        except Exception:
            state["last_reset"] = datetime.now().isoformat()
    return state


def analyze_code(file_path: str) -> dict:
    path = Path(file_path)
    if not path.exists():
        return {"error": "Archivo no encontrado: {}".format(file_path)}
    try:
        content = path.read_text(encoding="utf-8")
        lines = content.split("\n")
    except Exception as e:
        return {"error": "No se pudo leer: {}".format(str(e))}

    issues = []
    suggestions = []

    func_name = None
    func_start = 0
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("def ") and "(" in stripped:
            if func_name and (i - func_start) > 50:
                issues.append({
                    "type": "long_function",
                    "line": func_start,
                    "detail": "Funcion '{}' tiene {} lineas".format(func_name, i - func_start),
                })
                suggestions.append("Refactorizar '{}' en funciones mas pequenas".format(func_name))
            func_name = stripped.split("def ")[1].split("(")[0]
            func_start = i

    for i in range(2, len(lines)):
        if (lines[i].strip() == lines[i - 1].strip() == lines[i - 2].strip()
                and lines[i].strip() and not lines[i].strip().startswith("#")):
            issues.append({
                "type": "duplicate_lines",
                "line": i + 1,
                "detail": "Linea repetida 3+ veces: '{}'".format(lines[i].strip()[:50]),
            })

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("def ") and "(" in stripped:
            fn = stripped.split("def ")[1].split("(")[0]
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                if not next_line.startswith('"""') and not next_line.startswith("'''"):
                    issues.append({
                        "type": "no_docstring",
                        "line": i + 1,
                        "detail": "Funcion '{}' sin docstring".format(fn),
                    })

    return {
        "file": str(path),
        "total_lines": len(lines),
        "issues": issues,
        "suggestions": suggestions,
        "issue_count": len(issues),
    }


def _backup_file(file_path: Path) -> Path:
    _BACKUPS.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = _BACKUPS / "{}_{}{}".format(file_path.stem, timestamp, file_path.suffix)
    backup_path.write_text(file_path.read_text(encoding="utf-8"), encoding="utf-8")
    # Which file it belongs to (the old name-based guess restored the wrong path).
    index = _BACKUPS / "index.json"
    try:
        entries = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
    except Exception:
        entries = []
    entries.append({"backup": backup_path.name, "file": str(file_path),
                    "timestamp": datetime.now().isoformat()})
    index.write_text(json.dumps(entries[-200:], indent=2, ensure_ascii=False), encoding="utf-8")
    return backup_path


def _rollback_file(file_path: Path, backup_path: Path):
    if backup_path.exists():
        file_path.write_text(backup_path.read_text(encoding="utf-8"), encoding="utf-8")


# ── Checks: a self-change must compile, import and keep its tests passing ──

TEST_TIMEOUT = 300
MAX_TEST_FILES = 15


def _python() -> str:
    """The console interpreter (pythonw has no output to read)."""
    exe = Path(sys.executable)
    console = exe.with_name("python.exe")
    return str(console) if exe.name.lower() == "pythonw.exe" and console.exists() else str(exe)


def _run(cmd: list, timeout: int) -> tuple:
    """(exit code, output). Fixed argv, no shell, run from the ERIS folder."""
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    try:
        res = subprocess.run(cmd, cwd=str(_BASE), capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout,
                             creationflags=flags)
        return res.returncode, (res.stdout or "") + (res.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, "timeout after {} s".format(timeout)
    except Exception as e:
        return -1, "{}: {}".format(type(e).__name__, e)


def _resolve_path(file_path: str) -> Optional[Path]:
    """The file inside the ERIS folder, or None (outside, .git, .venv)."""
    raw = Path(file_path)
    path = (raw if raw.is_absolute() else _BASE / raw).resolve()
    base = _BASE.resolve()
    try:
        rel = path.relative_to(base)
    except ValueError:
        return None
    if rel.parts and rel.parts[0] in (".git", ".venv", ".venv-linux"):
        return None
    return path


def _module_name(path: Path) -> Optional[str]:
    if path.suffix != ".py":
        return None
    rel = path.resolve().relative_to(_BASE.resolve()).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else None


def _related_tests(path: Path) -> list:
    """Tests named after the file or importing its module."""
    tests_dir = _BASE / "tests"
    module = _module_name(path)
    if not tests_dir.is_dir() or module is None:
        return []
    stem = path.stem
    pkg, _, leaf = module.rpartition(".")
    needles = [module]
    if pkg:
        needles.append("from {} import {}".format(pkg, leaf))
    found = []
    for test in sorted(tests_dir.glob("test_*.py")):
        if stem in test.stem:
            found.append(test)
            continue
        try:
            text = test.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if any(n in text for n in needles):
            found.append(test)
    return found[:MAX_TEST_FILES]


def _check(path: Path, tests: list) -> dict:
    """Compile, import and run the related tests of the file as it is now."""
    result = {"compiles": True, "imports": True, "failed": [], "detail": ""}
    code, out = _run([_python(), "-m", "py_compile", str(path)], 30)
    if code != 0:
        result.update(compiles=False, imports=False, detail=out[-600:])
        return result
    module = _module_name(path)
    if module:
        code, out = _run([_python(), "-c", "import importlib; importlib.import_module({!r})".format(module)], 60)
        if code != 0:
            result.update(imports=False, detail=out[-600:])
    if tests:
        rels = [str(t.relative_to(_BASE)).replace("\\", "/") for t in tests]
        code, out = _run([_python(), "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", *rels],
                         TEST_TIMEOUT)
        failed = [line.split(" ", 2)[1] for line in out.splitlines()
                  if line.startswith(("FAILED ", "ERROR ")) and len(line.split(" ")) > 1]
        if code not in (0, 1) and not failed:
            failed = ["pytest exit {}".format(code)]
        result["failed"] = sorted(set(failed))
        if failed:
            result["detail"] = out[-1200:]
    return result


def _worse(before: dict, after: dict) -> str:
    """Why the change made things worse, or '' when it did not."""
    if not after["compiles"]:
        return "no compila: " + after["detail"]
    if before["imports"] and not after["imports"]:
        return "no se puede importar: " + after["detail"]
    new = [f for f in after["failed"] if f not in before["failed"]]
    if new:
        return "pruebas que ahora fallan: " + ", ".join(new) + "\n" + after["detail"]
    return ""


def _truthy(value) -> bool:
    return value is True or str(value).strip().lower() in ("1", "true", "si", "sí", "yes")


def _write_checked(path: Path, content: str, new_content: str, reason: str,
                   action: str, dry_run: bool = False) -> dict:
    """Write new_content, check it, keep it only when nothing got worse. Her own code waits
    for the owner's yes first (core/change_guard.py): until then nothing is written, not even to try it."""
    if change_guard.is_own_code(path) and not change_guard.allowed():
        if path.suffix == ".py":
            try:
                compile(new_content, str(path), "exec")
            except (SyntaxError, ValueError) as e:
                return {"status": "fallaria", "file": path.name, "why": "no compila: {}".format(e)}
        if dry_run:
            return {"status": "compila", "file": path.name,
                    "hint": "Las pruebas se corren cuando el dueño aprueba el cambio; si algo empeora, se deshace solo."}
        return {"status": "necesita_aprobacion", "file": path.name, "detail": change_guard.propose_edit(path, new_content, reason)}
    tests = _related_tests(path)
    rel_tests = [str(t.relative_to(_BASE)).replace("\\", "/") for t in tests]
    before = _check(path, tests)
    backup = None if dry_run else _backup_file(path)
    path.write_text(new_content, encoding="utf-8")
    try:
        after = _check(path, tests)
    except Exception as e:
        after = {"compiles": False, "imports": False, "failed": [], "detail": str(e)}
    why = _worse(before, after)
    checks = {"ok": not why, "tests": rel_tests, "compiles": after["compiles"],
              "imports": after["imports"], "failed_before": before["failed"],
              "failed_after": after["failed"]}
    if dry_run:
        path.write_text(content, encoding="utf-8")
        return {"status": "fallaria" if why else "pasaria", "file": path.name,
                "why": why[:1500], "checks": checks}
    if why:
        path.write_text(content, encoding="utf-8")
        _log(action, "REVERTIDO {}: {}".format(path.name, why[:200]), False)
        return {"status": "revertido", "file": path.name, "why": why[:1500], "checks": checks,
                "hint": "El archivo quedó como estaba. Leé el error, corregí el cambio y probá "
                        "primero con dry_run=true."}
    state = _reset_daily(_load_state())
    state["changes_today"] += 1
    state["total_changes"] += 1
    state.setdefault("files_modified", []).append({
        "file": str(path.name), "timestamp": datetime.now().isoformat(), "reason": reason[:100]})
    _save_state(state)
    _log(action, "Cambio: {} ({}) tests={}".format(path.name, reason[:80], len(rel_tests)))
    out = {"status": "aplicado", "file": path.name, "backup": str(backup), "reason": reason,
           "checks": checks}
    if not tests:
        out["warning"] = "Ninguna prueba cubre este archivo: solo se comprobó que compila e importa."
    return out


def _prepare(file_path: str, reason: str):
    """(path, content) or an error dict."""
    state = _reset_daily(_load_state())
    if state["changes_today"] >= MAX_CHANGES_PER_DAY:
        return {"error": "Limite diario de cambios alcanzado"}
    if not str(reason or "").strip():
        return {"error": "Falta 'reason': explicá qué cambiás y por qué antes de tocar tu código."}
    path = _resolve_path(file_path)
    if path is None:
        return {"error": "Solo puedo cambiar archivos dentro de la carpeta de ERIS: {}".format(file_path)}
    if not path.exists():
        return {"error": "Archivo no encontrado: {}".format(file_path)}
    if path.name in PROTECTED_FILES:
        return {"error": "Archivo protegido: {}".format(path.name)}
    return path, path.read_text(encoding="utf-8")


def apply_change(file_path: str, old_code: str, new_code: str, reason: str = "",
                 dry_run: bool = False) -> dict:
    prepared = _prepare(file_path, reason)
    if isinstance(prepared, dict):
        return prepared
    path, content = prepared
    if old_code not in content:
        return {"error": "Codigo original no encontrado en el archivo (leelo primero con read_first)"}
    return _write_checked(path, content, content.replace(old_code, new_code, 1), reason,
                          "apply_change", dry_run)


def add_code(file_path: str, code: str, after: str = "", reason: str = "",
             dry_run: bool = False, action: str = "add_function") -> dict:
    """Insert code after a reference line (or at the end), checked like apply."""
    prepared = _prepare(file_path, reason)
    if isinstance(prepared, dict):
        return prepared
    path, content = prepared
    block = code if code.endswith("\n") else code + "\n"
    if after:
        i = content.find(after)
        if i < 0:
            return {"error": "No encontré el texto de referencia 'after_line' en el archivo"}
        line_end = content.find("\n", i + len(after))
        cut = len(content) if line_end < 0 else line_end + 1
        sep = "" if action == "add_import" else "\n"
        new_content = content[:cut] + sep + block + content[cut:]
    elif action == "add_import":
        new_content = block + content
    else:
        new_content = content.rstrip("\n") + "\n\n\n" + block
    return _write_checked(path, content, new_content, reason, action, dry_run)


def self_improve() -> dict:
    results = {"files_analyzed": 0, "total_issues": 0, "improvements": []}
    py_files = list(_CORE.glob("*.py"))
    for py_file in py_files:
        if py_file.name in PROTECTED_FILES:
            continue
        analysis = analyze_code(str(py_file))
        results["files_analyzed"] += 1
        results["total_issues"] += analysis.get("issue_count", 0)
        if analysis.get("suggestions"):
            results["improvements"].append({
                "file": py_file.name,
                "suggestions": analysis["suggestions"][:3],
                "issue_count": analysis["issue_count"],
            })
    _log("self_improve", "Analisis: {} archivos, {} issues".format(
        results["files_analyzed"], results["total_issues"]
    ))
    return results


def self_modify_tool(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = params.get("action", "status")

    if action == "status":
        state = _load_state()
        state = _reset_daily(state)
        _save_state(state)
        return json.dumps({
            "changes_today": state["changes_today"],
            "max_daily": MAX_CHANGES_PER_DAY,
            "total_changes": state["total_changes"],
            "files_modified": len(state.get("files_modified", [])),
        }, indent=2)

    elif action == "proposals":
        return change_guard.listing(params.get("id"))

    elif action == "approve":
        return change_guard.approve(params.get("id"))

    elif action == "reject":
        return change_guard.reject(params.get("id"))

    elif action == "analyze":
        file_path = params.get("file", "")
        if not file_path:
            return json.dumps({"error": "Archivo requerido"})
        return json.dumps(analyze_code(file_path), indent=2, default=str)

    elif action == "self_improve":
        return json.dumps(self_improve(), indent=2, default=str)

    elif action in ("apply", "modify"):
        file_path = params.get("file", "")
        old_code = params.get("old_code") or params.get("target") or ""
        new_code = params.get("new_code")
        if new_code is None:
            new_code = params.get("replacement", "")
        reason = params.get("reason", "")
        if not file_path or not old_code:
            return json.dumps({"error": "file y old_code (o target) requeridos"})
        return json.dumps(apply_change(file_path, old_code, new_code, reason,
                                       _truthy(params.get("dry_run"))), indent=2, default=str)

    elif action in ("add_function", "add_import"):
        code = params.get("function_code") if action == "add_function" else params.get("import_line")
        if not params.get("file") or not code:
            return json.dumps({"error": "file y function_code/import_line requeridos"})
        return json.dumps(add_code(params["file"], code, params.get("after_line", ""),
                                   params.get("reason", ""), _truthy(params.get("dry_run")),
                                   action), indent=2, default=str)

    elif action == "read_first":
        path = _resolve_path(params.get("file", ""))
        if path is None or not path.exists():
            return json.dumps({"error": "Archivo no encontrado dentro de ERIS"})
        text = path.read_text(encoding="utf-8", errors="replace")
        tests = [str(t.relative_to(_BASE)).replace("\\", "/") for t in _related_tests(path)]
        return json.dumps({"file": params.get("file"), "lines": text.count("\n") + 1,
                           "content": text[:12000], "truncated": len(text) > 12000,
                           "tests": tests}, indent=2, ensure_ascii=False)

    elif action == "rollback":
        index = _BACKUPS / "index.json"
        try:
            entries = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
        except Exception:
            entries = []
        if not entries:
            return json.dumps({"error": "No hay backups"})
        last = entries[-1]
        backup, original = _BACKUPS / last["backup"], Path(last["file"])
        if not backup.exists():
            return json.dumps({"error": "Backup perdido: {}".format(last["backup"])})
        if change_guard.is_own_code(original) and not change_guard.allowed():
            return change_guard.propose_edit(original, backup.read_text(encoding="utf-8"), "volver a la copia anterior")
        _rollback_file(original, backup)
        index.write_text(json.dumps(entries[:-1], indent=2, ensure_ascii=False), encoding="utf-8")
        _log("rollback", "Restaurado: {}".format(original.name))
        return json.dumps({"status": "restaurado", "file": original.name})

    return json.dumps({"error": "Accion desconocida: {}".format(action)})


if __name__ == "__main__":
    print("=== Test Self-Modify ===")
    print(self_modify_tool({"action": "status"}))
    r = json.loads(self_modify_tool({"action": "self_improve"}))
    print("Archivos:", r["files_analyzed"], "Issues:", r["total_issues"])
