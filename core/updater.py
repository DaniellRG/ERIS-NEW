"""
core/updater.py - Sistema de actualizaciones de ERIS.
Verifica nuevas versiones via GitHub Releases API.
Descarga, hace backup y aplica actualizaciones automaticamente.

Acciones (via eris_updater):
  check     — Verificar si hay nueva versión en GitHub
  changelog — Mostrar changelog entre versión actual y última
  update    — Descargar y aplicar update (backup primero)
  version   — Mostrar versión actual
  history   — Mostrar historial de actualizaciones
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import threading
import urllib.request
import urllib.error
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

_BASE_DIR = Path(__file__).resolve().parent.parent
_VERSION_FILE = _BASE_DIR / "core" / "version.py"
_API_CONFIG = _BASE_DIR / "config" / "api_keys.json"
_HISTORY_FILE = _BASE_DIR / "data" / "update_history.json"

# Directorios y archivos que NUNCA se sobrescriben durante un update
_PROTECTED_DIRS = {".venv", ".venv-linux", ".git", "backups", "data", "config", "memory", "vault", "__pycache__"}
_MAX_ZIP = 500 * 1024 * 1024
_MAX_OPEN = 2 * 1024 * 1024 * 1024
_PROTECTED_FILES = {"eris.log", "eris_state.json", "api_keys.json"}


def current_version() -> str:
    """Lee la version actual desde core/version.py."""
    try:
        text = _VERSION_FILE.read_text(encoding="utf-8")
        match = re.search(r'ERIS_VERSION\s*=\s*["\']([^"\']+)["\']', text)
        if match:
            return match.group(1)
    except Exception:
        pass
    return "0.0.0"


def _get_repo() -> str | None:
    """Obtiene el repo de GitHub configurado para updates."""
    try:
        cfg = json.loads(_API_CONFIG.read_text(encoding="utf-8"))
        repo = cfg.get("update_github_repo", "")
        enabled = cfg.get("update_enabled", True)
        if repo and enabled:
            return repo
    except Exception:
        pass
    return None


def _parse_version(v: str) -> tuple:
    """Convierte '1.2.3' en (1, 2, 3) para comparacion."""
    parts = re.findall(r"\d+", v)
    return tuple(int(p) for p in parts[:3]) if parts else (0, 0, 0)


def check_for_update(parameters: dict = None, player=None) -> dict | None:
    """
    Verifica si hay una nueva version en GitHub Releases.
    Retorna dict con version, current, notes, url, size_mb o None si no hay update / no hay repo.
    """
    repo = _get_repo()
    if not repo:
        return None  # No hay repo configurado - no es error, solo no verifica

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ERIS-Updater/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return None

    latest_tag = data.get("tag_name", "") or data.get("name", "")
    if not latest_tag:
        return None

    latest_ver = latest_tag.lstrip("v")
    current_ver = current_version()

    if _parse_version(latest_ver) <= _parse_version(current_ver):
        return None  # Ya esta actualizado

    # Extraer info del release
    notes = data.get("body", "Sin notas de version.")
    assets = data.get("assets", [])
    download_url = ""
    size_bytes = 0
    digest = ""
    for asset in assets:
        name = asset.get("name", "").lower()
        if name.endswith(".zip"):
            download_url = asset.get("browser_download_url", "")
            size_bytes = asset.get("size", 0)
            digest = str(asset.get("digest") or "")
            break

    if not download_url:
        download_url = data.get("zipball_url", "")

    size_mb = round(size_bytes / (1024 * 1024), 1) if size_bytes else 0

    return {
        "version": latest_ver,
        "current": current_ver,
        "notes": notes[:500],
        "url": download_url,
        "size_mb": size_mb,
        "sha256": digest.removeprefix("sha256:") if digest.startswith("sha256:") else "",
    }


def _official(url: str, repo: str | None) -> bool:
    """Only a file of a release of the configured repo, on GitHub and with https."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return bool(repo and re.fullmatch(r"[\w.-]+/[\w.-]+", repo) and parts.scheme == "https" and parts.netloc == "github.com"
                and "/.." not in parts.path and "%" not in parts.path and not parts.query
                and parts.path.lower().startswith(f"/{repo}/releases/download/".lower()))


def _open(url: str, timeout: int):
    """Open an address of GitHub; a redirect may only end in GitHub too, with https."""
    resp = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ERIS-Updater/1.0"}), timeout=timeout)
    end = urlsplit(resp.geturl())
    if end.scheme != "https" or not (end.hostname == "github.com" or str(end.hostname).endswith(".githubusercontent.com")):
        resp.close()
        raise ValueError(f"la descarga terminó en otro sitio: {end.hostname}")
    return resp


def _download_sha256(url: str) -> str | None:
    """Download SHA-256 hash from a .sha256 file next to the ZIP URL."""
    try:
        with _open(url + ".sha256", 10) as resp:
            found = resp.read(1024).decode("ascii").split()[0].lower()
            return found if re.fullmatch(r"[0-9a-f]{64}", found) else None
    except Exception:
        return None


def _extract(zip_path: str, extract_dir: str) -> None:
    """Take the ZIP apart, only when every name stays inside and it is not a bomb."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > 50_000 or sum(i.file_size for i in infos) > _MAX_OPEN:
            raise ValueError("el ZIP es demasiado grande")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ":" in name or ".." in name.split("/") or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"el ZIP tiene una ruta que sale de su carpeta: {info.filename[:80]}")
        zf.extractall(extract_dir)


def _put_back(done: list) -> None:
    """Undo what was copied, last one first: the file from the backup, or nothing where there was nothing."""
    for target, kept in reversed(done):
        if kept:
            shutil.copy2(kept, target)
        else:
            Path(target).unlink(missing_ok=True)


def _verify_sha256(file_path: str, expected: str) -> bool:
    """Verify file matches expected SHA-256 hash."""
    import hashlib
    try:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest().lower() == expected.lower()
    except Exception:
        return False


def _verify_integrity() -> list[str]:
    """Verify critical files exist and are parseable after update. Returns list of issues."""
    issues = []
    critical = [
        _BASE_DIR / "main.py",
        _BASE_DIR / "ui.py",
        _BASE_DIR / "core" / "prompt.txt",
    ]
    for f in critical:
        if not f.exists():
            issues.append(f"Archivo critico faltante: {f.name}")
            continue
        if f.suffix == ".py":
            try:
                import py_compile
                py_compile.compile(str(f), doraise=True)
            except py_compile.PyCompileError as e:
                issues.append(f"Error de sintaxis en {f.name}: {e}")
    return issues


def _is_busy() -> bool:
    """Check if ERIS is currently executing a tool (non-blocking heuristic)."""
    try:
        import psutil
        proc = psutil.Process()
        for _ in proc.children():
            if _.status() == "running":
                return True
    except Exception:
        pass
    return False


def rollback(timestamp: str = "") -> tuple[bool, str]:
    """
    Restore files from a backup. If timestamp is empty, use the most recent backup.
    Returns (success, message).
    """
    backup_base = _BASE_DIR / "backups"
    if not backup_base.exists():
        return False, "No hay directorio de backups."

    if timestamp:
        if not re.fullmatch(r"[\w-]+", timestamp):
            return False, "Ese backup no existe."
        backup_dir = backup_base / f"update_backup_{timestamp}"
    else:
        backups = sorted(backup_base.glob("update_backup_*"), reverse=True)
        if not backups:
            return False, "No hay backups disponibles."
        backup_dir = backups[0]
        timestamp = backup_dir.name.replace("update_backup_", "")

    if not backup_dir.exists():
        return False, f"Backup no encontrado: update_backup_{timestamp}"

    restored = 0
    errors = []
    for f in backup_dir.rglob("*"):
        if f.is_file():
            target = _BASE_DIR / f.relative_to(backup_dir)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(f), str(target))
                restored += 1
            except Exception as e:
                errors.append(str(e))

    if errors:
        return True, f"Rollback parcial desde update_backup_{timestamp}: {restored} archivos restaurados, {len(errors)} errores: {'; '.join(errors[:3])}"
    return True, f"Rollback completado desde update_backup_{timestamp}: {restored} archivos restaurados."


def restart_app() -> None:
    """Restart ERIS application."""
    import sys
    python = sys.executable
    script = sys.argv[0]
    os.execl(python, python, script)


def apply_update(url: str, *, auto_restart: bool = False, sha256: str = "") -> tuple[bool, str]:
    """
    Descarga el ZIP de actualizacion, verifica SHA-256, hace backup y aplica los cambios.
    Preserva config/, data/, .venv/, y archivos protegidos.
    Retorna (exito, mensaje).
    """
    if not url:
        return False, "No se proporciono URL de actualizacion."

    if _is_busy():
        return False, "ERIS está ejecutando comandos. Esperá a que termine antes de actualizar."

    if not _official(url, _get_repo()):
        return False, "Solo instalo versiones publicadas en los releases del repo configurado (update_github_repo), por https."

    tmp_dir = None
    done: list = []
    try:
        tmp_dir = tempfile.mkdtemp(prefix="eris_update_")
        zip_path = os.path.join(tmp_dir, "update.zip")
        size = 0
        with _open(url, 120) as resp, open(zip_path, "wb") as f:
            while chunk := resp.read(65536):
                size += len(chunk)
                if size > _MAX_ZIP:
                    return False, "La descarga es demasiado grande para ser una version de ERIS."
                f.write(chunk)

        # Sin huella no se instala: la del archivo .sha256 del release y la que da GitHub, todas las que haya.
        expected = [h for h in (_download_sha256(url), sha256.lower()) if h]
        if not expected:
            return False, "El release no trae la huella SHA-256 del ZIP: no lo instalo."
        if not all(_verify_sha256(zip_path, h) for h in expected):
            return False, "La verificacion SHA-256 del ZIP descargado fallo. La descarga puede estar corrupta o no es oficial."

        extract_dir = os.path.join(tmp_dir, "extracted")
        _extract(zip_path, extract_dir)

        # Encontrar el directorio raiz del proyecto dentro del ZIP
        project_root = extract_dir
        entries = os.listdir(extract_dir)
        if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0])):
            project_root = os.path.join(extract_dir, entries[0])

        if not os.path.isfile(os.path.join(project_root, "core", "version.py")):
            return False, "El ZIP no es una version de ERIS."

        # Backup de archivos que se van a sobrescribir
        backup_dir = str(_BASE_DIR / "backups" / f"update_backup_{_timestamp()}")
        os.makedirs(backup_dir, exist_ok=True)

        # Aplicar archivos (preservando protegidos)
        updated_count = 0
        skipped_count = 0

        for dirpath, dirnames, filenames in os.walk(project_root):
            rel_dir = os.path.relpath(dirpath, project_root)
            top_dir = rel_dir.split(os.sep)[0] if rel_dir != "." else ""
            if top_dir.lower() in _PROTECTED_DIRS:
                continue

            for filename in filenames:
                if filename.lower() in _PROTECTED_FILES:
                    skipped_count += 1
                    continue

                src = os.path.join(dirpath, filename)
                dst_rel = os.path.relpath(src, project_root)
                dst = str(_BASE_DIR / dst_rel)

                os.makedirs(os.path.dirname(dst), exist_ok=True)

                backup_path = ""
                if os.path.exists(dst):
                    backup_path = os.path.join(backup_dir, dst_rel)
                    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                    shutil.copy2(dst, backup_path)

                done.append((dst, backup_path))
                shutil.copy2(src, dst)
                updated_count += 1

        # Verificar integridad post-actualizacion
        integrity_issues = _verify_integrity()
        if integrity_issues:
            _put_back(done)
            return False, f"La version nueva venia mal ({'; '.join(integrity_issues)}): volvi a la anterior."

        msg = f"Actualizacion aplicada: {updated_count} archivos actualizados, {skipped_count} protegidos preservados. Backup en: {backup_dir}"

        # Auto-restart si se solicito
        if auto_restart:
            import threading
            threading.Thread(target=restart_app, daemon=False).start()
            return True, msg + " Reiniciando ERIS..."

        return True, msg

    except urllib.error.URLError as e:
        return False, f"Error de red al descargar: {e}"
    except zipfile.BadZipFile:
        return False, "El archivo descargado no es un ZIP valido."
    except Exception as e:
        _put_back(done)
        return False, f"Error aplicando actualizacion: {e}. " + ("Volvi a la version anterior." if done else "No cambie nada.")
    finally:
        if tmp_dir and os.path.exists(tmp_dir):
            try:
                shutil.rmtree(tmp_dir)
            except Exception:
                pass


def check_in_background(callback) -> None:
    """
    Verifica updates en un thread daemon (no bloquea el startup).
    Si hay update nuevo, llama callback(info_dict).
    """
    def _check():
        try:
            import time
            time.sleep(5)  # Esperar a que ERIS arranque completamente
            info = check_for_update()
            if info and callback:
                callback(info)
        except Exception:
            pass  # Silencioso - no romper el startup

    t = threading.Thread(target=_check, daemon=True, name="ERIS-UpdateChecker")
    t.start()


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _record_history(event: str, details: str = "", version_from: str = "", version_to: str = "") -> None:
    """Record an update event to history file."""
    try:
        _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        history = []
        if _HISTORY_FILE.exists():
            history = json.loads(_HISTORY_FILE.read_text(encoding="utf-8"))
        entry = {
            "event": event,
            "details": details,
            "version_from": version_from,
            "version_to": version_to,
            "timestamp": datetime.now().isoformat(),
        }
        history.append(entry)
        history = history[-100:]
        _HISTORY_FILE.write_text(
            json.dumps(history, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def _fetch_all_releases() -> list[dict]:
    """Fetch all releases from GitHub (paginated)."""
    repo = _get_repo()
    if not repo:
        return []
    url = f"https://api.github.com/repos/{repo}/releases?per_page=30"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ERIS-Updater/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return []


def _changelog_between(current: str, latest: str) -> str:
    """Build a changelog string between two versions."""
    releases = _fetch_all_releases()
    if not releases:
        return "No se pudieron obtener los releases de GitHub."

    current_parsed = _parse_version(current)
    lines = [f"Changelog: v{current} → v{latest}\n"]
    found = False
    for rel in releases:
        tag = (rel.get("tag_name") or "").lstrip("v")
        rel_ver = _parse_version(tag)
        if rel_ver <= current_parsed:
            break
        if rel_ver > current_parsed:
            found = True
            body = rel.get("body", "Sin notas.")
            lines.append(f"--- v{tag} ---")
            lines.append(body[:1000])
            lines.append("")

    if not found:
        lines.append("No hay cambios registrados entre estas versiones.")
    return "\n".join(lines)


# ─── Función principal unificada ─────────────────────────────────────────────

def eris_updater(parameters: dict = None, player=None) -> str:
    """Gestor unificado de actualizaciones de ERIS.
    Actions: check, changelog, update, version, history, rollback.
    """
    params = parameters or {}
    action = str(params.get("action", "check")).strip().lower()

    if player:
        try:
            player.write_log(f"[Updater] action={action}")
        except Exception:
            pass

    if action == "version":
        ver = current_version()
        return f"Versión actual de ERIS: v{ver}"

    elif action == "check":
        info = check_for_update()
        if info is None:
            repo = _get_repo()
            ver = current_version()
            if not repo:
                return f"ERIS v{ver} — No hay repo de actualización configurado en api_keys.json."
            return f"ERIS v{ver} — Estás en la última versión (no hay updates disponibles)."
        _record_history("check", f"Update disponible: v{info['version']}", info["current"], info["version"])
        return (
            f"¡Update disponible!\n"
            f"  Actual: v{info['current']}\n"
            f"  Nueva:  v{info['version']}\n"
            f"  Tamaño: {info['size_mb']} MB\n"
            f"  Notas:\n{info['notes']}\n\n"
            f"Para instalar, decime 'update updater'."
        )

    elif action == "changelog":
        ver = current_version()
        info = check_for_update()
        if info is None:
            return f"ERIS v{ver} — No hay update pendiente. Changelog de releases recientes:\n" + _changelog_between("0.0.0", ver)
        return _changelog_between(ver, info["version"])

    elif action == "update":
        info = check_for_update()
        if info is None:
            ver = current_version()
            return f"ERIS v{ver} ya está actualizado. No hay nada que descargar."
        if not info.get("url"):
            return "No se encontró URL de descarga en el release."
        from core import change_guard
        if not change_guard.allowed():
            return change_guard.propose_call("eris_updater", {"action": "update", "version": info["version"]},
                                         f"actualizar su código de la versión {info['current']} a la {info['version']}")
        if params.get("version") and str(params["version"]) != str(info["version"]):
            return f"Error: la versión publicada ahora es {info['version']}, no la {params['version']} que aprobaste."
        _record_history("update_start", f"Descargando v{info['version']}", info["current"], info["version"])
        success, msg = apply_update(info["url"], sha256=info.get("sha256", ""))
        if success:
            _record_history("update_complete", msg, info["current"], info["version"])
        else:
            _record_history("update_failed", msg, info["current"], info["version"])
        return msg

    elif action == "rollback":
        timestamp = str(params.get("timestamp", "")).strip()
        from core import change_guard
        if not change_guard.allowed():
            return change_guard.propose_call("eris_updater", {"action": "rollback", "timestamp": timestamp},
                                         "volver su código a la copia anterior a la última actualización")
        success, msg = rollback(timestamp)
        if success:
            _record_history("rollback", msg)
        return msg

    elif action == "history":
        if not _HISTORY_FILE.exists():
            return "No hay historial de actualizaciones."
        try:
            history = json.loads(_HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return "Error leyendo historial."
        if not history:
            return "Historial vacío."
        lines = [f"Historial de actualizaciones ({len(history)} registros):\n"]
        for entry in history[-15:]:
            ts = entry.get("timestamp", "?")[:19]
            ev = entry.get("event", "?")
            det = entry.get("details", "")
            vfrom = entry.get("version_from", "")
            vto = entry.get("version_to", "")
            ver_str = f" (v{vfrom}→v{vto})" if vfrom and vto else ""
            lines.append(f"  [{ts}] {ev}{ver_str}: {det[:80]}")
        return "\n".join(lines)

    return "Actions: check, changelog, update, version, history, rollback"
