# -*- coding: utf-8 -*-
"""
actions/browser_cdp.py — Browser CDP + Accessibility Tree para ERIS.

Extiende browser_auto.py con navegación semántica (por rol+nombre vía AX tree)
usando Playwright + page.accessibility.snapshot() (AX/ARIA).
No reemplaza browser_auto — lo envuelve como fallback para selectores CSS.

Acciones:
  navigate   — ir a una URL y esperar carga
  snapshot   — devolver el árbol de accesibilidad aplanado (con índices)
  find       — buscar nodo por role + name (parcial, case-insensitive)
  click_ax   — click en nodo AX por role + name (cae a CSS selector si no hay ref)
  fill_ax    — escribir texto en un input AX por role + name
  read       — devolver texto visible de la página (page.inner_text("body"))
  evaluate   — ejecutar JavaScript arbitrario (ctx: "await" listo)
  status     — estado del browser (URL, título, nodo raíz)
  close      — cerrar y liberar recursos
"""
from __future__ import annotations

import json
import threading
from typing import Optional, Any

# Estado global — un browser por proceso (igual que browser_auto.py)
_lock = threading.Lock()
_playwright_ctx = None   # sync playwright context
_browser_obj = None
_current_page: Optional[Any] = None


# ── Lifecycle ─────────────────────────────────────────────────────────────────

def _launch_page():
    """Arranca Playwright + Chromium headless y devuelve la página."""
    global _playwright_ctx, _browser_obj, _current_page
    try:
        from playwright.sync_api import sync_playwright
        _playwright_ctx = sync_playwright().start()
        _browser_obj = _playwright_ctx.chromium.launch(headless=True)
        _current_page = _browser_obj.new_page()
        return _current_page
    except Exception as e:
        print(f"[browser_cdp] No pude lanzar Playwright: {e}")
        return None


def _ensure_page():
    """Devuelve la página activa; la crea si no existe."""
    global _current_page
    with _lock:
        if _current_page is None:
            return _launch_page()
        return _current_page


def _close():
    global _playwright_ctx, _browser_obj, _current_page
    with _lock:
        try:
            if _current_page:
                _current_page.close()
        except Exception:
            pass
        try:
            if _browser_obj:
                _browser_obj.close()
        except Exception:
            pass
        try:
            if _playwright_ctx:
                _playwright_ctx.stop()
        except Exception:
            pass
        _playwright_ctx = _browser_obj = _current_page = None


# ── AX tree helpers ───────────────────────────────────────────────────────────

def _ax_tree_flat(node: dict, _result: list | None = None) -> list[dict]:
    """Aplana el árbol AX en una lista, asignando un índice a cada nodo."""
    if _result is None:
        _result = []
    idx = len(_result)
    flat_node = {
        "idx": idx,
        "role": node.get("role", ""),
        "name": node.get("name", ""),
    }
    # Atributos opcionales
    for key in ("value", "description", "checked", "disabled", "focused",
                "expanded", "haspopup", "level", "required", "selected"):
        if key in node:
            flat_node[key] = node[key]
    _result.append(flat_node)
    for child in node.get("children", []):
        _ax_tree_flat(child, _result)
    return _result


def _ax_find(
    flat: list[dict],
    role: str = "",
    name: str = "",
) -> dict | None:
    """Busca el primer nodo que coincide con role y/o name (case-insensitive, parcial)."""
    role_lc = role.lower().strip()
    name_lc = name.lower().strip()
    for node in flat:
        role_match = (not role_lc) or (role_lc in node.get("role", "").lower())
        name_match = (not name_lc) or (name_lc in node.get("name", "").lower())
        if role_match and name_match:
            return node
    return None


def _ax_snapshot(page) -> list[dict]:
    """Devuelve el árbol AX aplanado de la página actual."""
    try:
        tree = page.accessibility.snapshot()
        if tree is None:
            return []
        return _ax_tree_flat(tree)
    except Exception as e:
        print(f"[browser_cdp] AX snapshot error: {e}")
        return []


# ── Acción: navigate ──────────────────────────────────────────────────────────

def _action_navigate(page, params: dict) -> dict:
    url = str(params.get("url", "")).strip()
    if not url:
        return {"error": "Falta 'url'"}
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_load_state("load", timeout=15000)
        return {"status": "navigated", "url": page.url, "title": page.title()}
    except Exception as e:
        return {"error": f"navigate: {e}"}


# ── Acción: snapshot ──────────────────────────────────────────────────────────

def _action_snapshot(page, params: dict) -> dict:
    flat = _ax_snapshot(page)
    limit = int(params.get("limit", 100))
    return {
        "title": page.title(),
        "url": page.url,
        "elements": flat[:limit],
        "count": len(flat),
        "truncated": len(flat) > limit,
    }


# ── Acción: find ──────────────────────────────────────────────────────────────

def _action_find(page, params: dict) -> dict:
    role = str(params.get("role", ""))
    name = str(params.get("name", ""))
    if not role and not name:
        return {"error": "Falta 'role' o 'name' para buscar"}
    flat = _ax_snapshot(page)
    node = _ax_find(flat, role=role, name=name)
    if node is None:
        return {"found": False, "role": role, "name": name}
    return {"found": True, **node}


# ── Acción: click_ax ─────────────────────────────────────────────────────────

def _action_click_ax(page, params: dict) -> dict:
    role = str(params.get("role", ""))
    name = str(params.get("name", ""))
    flat = _ax_snapshot(page)
    node = _ax_find(flat, role=role, name=name)
    if node is None:
        # Fallback a CSS selector
        selector = params.get("selector", "")
        if selector:
            try:
                page.click(selector, timeout=5000)
                return {"status": "clicked", "method": "css_fallback", "selector": selector}
            except Exception as e:
                return {"error": f"No encontré '{role}/{name}' en AX ni CSS: {e}"}
        return {"error": f"No encontré nodo role='{role}' name='{name}' en el árbol AX"}
    # Usar getByRole de Playwright si está disponible, sino locator por texto
    try:
        # Intentar localizar por rol y nombre exacto
        locator = page.get_by_role(node["role"], name=node["name"])
        locator.first.click(timeout=5000)
        return {"status": "clicked", "method": "ax_role", "role": node["role"], "name": node["name"]}
    except Exception:
        pass
    # Fallback: click por texto
    try:
        page.get_by_text(node["name"]).first.click(timeout=5000)
        return {"status": "clicked", "method": "ax_text", "name": node["name"]}
    except Exception as e:
        return {"error": f"click_ax falló: {e}"}


# ── Acción: fill_ax ──────────────────────────────────────────────────────────

def _action_fill_ax(page, params: dict) -> dict:
    role = str(params.get("role", "textbox"))
    name = str(params.get("name", ""))
    text = str(params.get("text", ""))
    flat = _ax_snapshot(page)
    node = _ax_find(flat, role=role, name=name)
    if node is None:
        return {"error": f"No encontré input role='{role}' name='{name}' en AX"}
    try:
        locator = page.get_by_role(node["role"], name=node["name"])
        locator.first.fill(text, timeout=5000)
        return {"status": "filled", "role": node["role"], "name": node["name"]}
    except Exception as e:
        return {"error": f"fill_ax falló: {e}"}


# ── Acción: read ─────────────────────────────────────────────────────────────

def _action_read(page, params: dict) -> dict:
    try:
        text = page.inner_text("body")
        limit = int(params.get("limit", 4000))
        truncated = len(text) > limit
        return {
            "text": text[:limit],
            "truncated": truncated,
            "total_chars": len(text),
        }
    except Exception as e:
        return {"error": f"read: {e}"}


# ── Acción: evaluate ─────────────────────────────────────────────────────────

def _action_evaluate(page, params: dict) -> dict:
    expression = str(params.get("expression", ""))
    if not expression:
        return {"error": "Falta 'expression'"}
    try:
        result = page.evaluate(expression)
        return {"result": result}
    except Exception as e:
        return {"error": f"evaluate: {e}"}


# ── Acción: status ───────────────────────────────────────────────────────────

def _action_status(page, params: dict) -> dict:
    try:
        flat = _ax_snapshot(page)
        root = flat[0] if flat else {}
        return {
            "url": page.url,
            "title": page.title(),
            "ax_root": root,
            "ax_count": len(flat),
        }
    except Exception as e:
        return {"error": f"status: {e}"}


# ── Entry point ───────────────────────────────────────────────────────────────

_ACTIONS = {
    "navigate": _action_navigate,
    "snapshot": _action_snapshot,
    "find": _action_find,
    "click_ax": _action_click_ax,
    "fill_ax": _action_fill_ax,
    "read": _action_read,
    "evaluate": _action_evaluate,
    "status": _action_status,
}


def browser_cdp(parameters: dict = None, player=None) -> str:
    """Tool: Browser CDP + Accessibility Tree.

    Navega y acciona por rol+nombre semántico (AX tree vía Playwright).
    Fallback a CSS selector cuando no hay nodo AX coincidente.
    """
    params = parameters or {}
    action = str(params.get("action", "snapshot")).lower().strip()

    if action == "close":
        _close()
        return json.dumps({"status": "closed"}, ensure_ascii=False)

    page = _ensure_page()
    if page is None:
        return json.dumps(
            {"error": "No se pudo iniciar el browser. Verificá: playwright install chromium"},
            ensure_ascii=False,
        )

    handler = _ACTIONS.get(action)
    if handler is None:
        return json.dumps(
            {"error": f"Acción '{action}' no reconocida. Usa: {', '.join(_ACTIONS)}"},
            ensure_ascii=False,
        )

    try:
        result = handler(page, params)
        return json.dumps(result, ensure_ascii=False, default=str)
    except Exception as e:
        return json.dumps({"error": f"browser_cdp/{action}: {e}"}, ensure_ascii=False)
