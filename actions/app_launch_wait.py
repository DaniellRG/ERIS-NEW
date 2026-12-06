# -*- coding: utf-8 -*-
"""
Espera inteligente de carga de programas.
Cuando ERIS abre un app, esta utilidad:
1. Espera hasta 30 segundos a que aparezca una ventana interactuable.
2. Detecta si hay una loading screen / splash (ventana existe pero no es interactuable aún).
3. Cuando el programa está listo, retorna True con info del estado.
"""
from __future__ import annotations

import time

_IS_WINDOWS = __import__("sys").platform == "win32"


def _process_exists(process_name: str) -> bool:
    """True si hay al menos un proceso cuyo nombre contiene process_name."""
    try:
        import psutil
    except ImportError:
        return False
    name_lower = process_name.lower()
    for proc in psutil.process_iter(["name"]):
        try:
            if name_lower in (proc.info["name"] or "").lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def _find_ready_window(process_name: str, window_title_contains: str = ""):
    """Busca la primera ventana visible e interactuable del proceso.

    Retorna (found: bool, enabled: bool, title: str).
    """
    if not _IS_WINDOWS:
        return False, False, ""
    try:
        from pywinauto import Desktop
    except ImportError:
        return False, False, ""

    title_filter = (window_title_contains or "").lower()
    pname_lower = process_name.lower()

    try:
        desktop = Desktop(backend="uia")
        for w in desktop.windows():
            try:
                wtitle = (w.window_text() or "").strip()
            except Exception:
                continue
            if not wtitle:
                continue
            if title_filter and title_filter not in wtitle.lower():
                continue
            # Verificar que pertenece al proceso correcto
            try:
                pid = w.process_id()
                import psutil
                proc = psutil.Process(pid)
                if pname_lower not in (proc.name() or "").lower():
                    continue
            except Exception:
                # Si no podemos verificar el PID, aceptamos la ventana por título
                if title_filter and title_filter not in wtitle.lower():
                    continue
                elif not title_filter:
                    continue

            # Verificar si está enabled (interactuable)
            try:
                info = getattr(w, "element_info", None)
                enabled = bool(getattr(info, "enabled", True))
            except Exception:
                enabled = True

            return True, enabled, wtitle
    except Exception:
        pass

    return False, False, ""


def wait_for_app(parameters: dict, player=None) -> dict:
    """Espera a que un programa esté listo tras abrirlo.

    Parámetros:
        process_name            : nombre del proceso (e.g. "chrome.exe")
        window_title_contains   : fragmento del título esperado (opcional)
        timeout_seconds         : segundos máximos de espera (default: 30)
        check_interval          : segundos entre revisiones (default: 1)

    Retorna:
        {"ready": True,  "title": str, "waited_seconds": float}
        {"ready": False, "reason": "timeout", "waited_seconds": float}
    """
    if isinstance(parameters, str):
        import json
        try:
            parameters = json.loads(parameters)
        except Exception:
            parameters = {}
    params = parameters or {}

    process_name: str = str(params.get("process_name") or "")
    window_title_contains: str = str(params.get("window_title_contains") or "")
    timeout_seconds: float = float(params.get("timeout_seconds") or 30)
    check_interval: float = float(params.get("check_interval") or 1)

    start = time.monotonic()

    while True:
        elapsed = time.monotonic() - start
        if elapsed >= timeout_seconds:
            return {"ready": False, "reason": "timeout", "waited_seconds": round(elapsed, 2)}

        # 1. ¿El proceso existe?
        if not _process_exists(process_name):
            time.sleep(check_interval)
            continue

        # 2. ¿Hay ventana visible?
        found, enabled, title = _find_ready_window(process_name, window_title_contains)

        if not found:
            # Proceso existe pero aún sin ventana
            time.sleep(check_interval)
            continue

        if enabled:
            # Ventana lista e interactuable
            return {
                "ready": True,
                "title": title,
                "waited_seconds": round(time.monotonic() - start, 2),
            }
        else:
            # Loading screen: existe pero disabled, seguir esperando
            time.sleep(check_interval)
            continue


def is_app_ready(parameters: dict, player=None) -> dict:
    """Chequeo rápido (sin espera): ¿el proceso existe y tiene ventana interactuable?

    Parámetros:
        process_name : nombre del proceso

    Retorna:
        {"ready": True,  "reason": "window_found"}
        {"ready": False, "reason": "no_process" | "no_window" | "loading"}
    """
    if isinstance(parameters, str):
        import json
        try:
            parameters = json.loads(parameters)
        except Exception:
            parameters = {}
    params = parameters or {}

    process_name: str = str(params.get("process_name") or "")

    if not _process_exists(process_name):
        return {"ready": False, "reason": "no_process"}

    found, enabled, _title = _find_ready_window(process_name)
    if not found:
        return {"ready": False, "reason": "no_window"}
    if not enabled:
        return {"ready": False, "reason": "loading"}
    return {"ready": True, "reason": "window_found"}
