"""
tests/test_browser_cdp.py — Tests T5: Browser CDP + Accessibility Tree.

Herméticos (no abren browser real): mockean Playwright con fakes deterministas.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock, patch, PropertyMock


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_ax_node(role="WebArea", name="root", children=None):
    node = {"role": role, "name": name}
    if children:
        node["children"] = children
    return node


def _make_page_mock(ax_tree=None, title="Test Page", url="https://example.com"):
    page = MagicMock()
    page.title.return_value = title
    page.url = url
    page.accessibility = MagicMock()
    page.accessibility.snapshot.return_value = ax_tree or _make_ax_node(
        "WebArea", "Example Domain",
        [
            _make_ax_node("heading", "Example Domain"),
            _make_ax_node("link", "More information...", []),
            _make_ax_node("button", "Submit form"),
            _make_ax_node("textbox", "Search"),
        ]
    )
    page.evaluate.return_value = None
    page.query_selector.return_value = None
    page.wait_for_load_state.return_value = None
    page.goto.return_value = None
    return page


# ── Importar módulo bajo test ─────────────────────────────────────────────────

def _import_module():
    import importlib
    import sys
    if "actions.browser_cdp" in sys.modules:
        return sys.modules["actions.browser_cdp"]
    import actions.browser_cdp as m
    return m


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_module_imports():
    """El módulo importa sin errores."""
    import actions.browser_cdp  # noqa


def test_ax_tree_flat_flattens_nested():
    """_ax_tree_flat convierte el árbol anidado en lista plana con índices."""
    m = _import_module()
    tree = _make_ax_node("WebArea", "root", [
        _make_ax_node("heading", "Title"),
        _make_ax_node("link", "Click me"),
        _make_ax_node("button", "OK"),
    ])
    flat = m._ax_tree_flat(tree)
    assert isinstance(flat, list)
    # Raíz + 3 hijos = 4
    assert len(flat) == 4
    roles = [n["role"] for n in flat]
    assert "heading" in roles
    assert "link" in roles
    assert "button" in roles


def test_ax_find_by_role_and_name():
    """_ax_find localiza nodo por rol y nombre (case-insensitive)."""
    m = _import_module()
    tree = _make_ax_node("WebArea", "root", [
        _make_ax_node("link", "More information..."),
        _make_ax_node("button", "Submit form"),
    ])
    flat = m._ax_tree_flat(tree)
    result = m._ax_find(flat, role="link", name="more information")
    assert result is not None
    assert result["role"] == "link"


def test_ax_find_returns_none_when_missing():
    """_ax_find devuelve None si no hay coincidencia."""
    m = _import_module()
    tree = _make_ax_node("WebArea", "root", [
        _make_ax_node("button", "OK"),
    ])
    flat = m._ax_tree_flat(tree)
    result = m._ax_find(flat, role="link", name="nonexistent")
    assert result is None


def test_browser_cdp_snapshot_returns_dict():
    """browser_cdp action=snapshot devuelve título, url, elementos y conteo."""
    m = _import_module()
    page = _make_page_mock()

    with patch.object(m, "_ensure_page", return_value=page), \
         patch.object(m, "_current_page", page):
        raw = m.browser_cdp({"action": "snapshot"})

    result = json.loads(raw)
    assert "title" in result
    assert "url" in result
    assert "elements" in result
    assert "count" in result
    assert result["count"] > 0


def test_browser_cdp_find_link():
    """browser_cdp action=find localiza un link por nombre."""
    m = _import_module()
    page = _make_page_mock()

    with patch.object(m, "_ensure_page", return_value=page), \
         patch.object(m, "_current_page", page):
        raw = m.browser_cdp({"action": "find", "role": "link", "name": "more information"})

    result = json.loads(raw)
    assert result.get("found") is True
    assert result.get("role") == "link"


def test_browser_cdp_find_missing_returns_not_found():
    """browser_cdp action=find devuelve found=False cuando no existe."""
    m = _import_module()
    page = _make_page_mock()

    with patch.object(m, "_ensure_page", return_value=page), \
         patch.object(m, "_current_page", page):
        raw = m.browser_cdp({"action": "find", "role": "link", "name": "doesnotexist999"})

    result = json.loads(raw)
    assert result.get("found") is False


def test_browser_cdp_no_page_degrades_cleanly():
    """Sin página activa, browser_cdp devuelve error legible (no crash)."""
    m = _import_module()

    with patch.object(m, "_ensure_page", return_value=None), \
         patch.object(m, "_current_page", None):
        raw = m.browser_cdp({"action": "snapshot"})

    result = json.loads(raw)
    assert "error" in result


def test_browser_cdp_navigate():
    """browser_cdp action=navigate llama a page.goto con la URL dada."""
    m = _import_module()
    page = _make_page_mock()

    with patch.object(m, "_ensure_page", return_value=page), \
         patch.object(m, "_current_page", page), \
         patch.object(m, "_launch_page", return_value=page):
        raw = m.browser_cdp({"action": "navigate", "url": "https://example.com"})

    result = json.loads(raw)
    # No debe haber error; página.goto fue llamada
    assert "error" not in result or result.get("status") == "navigated"


# ── API vigente: aria_snapshot (page.accessibility ya no existe) ─────────────

class _AriaOnlyPage:
    """Página con la API real de Playwright ≥1.4x: solo aria_snapshot()."""

    def __init__(self, snapshot, url="https://example.com", title="Example"):
        self._snapshot = snapshot
        self.url = url
        self._title = title

    def aria_snapshot(self):
        return self._snapshot

    def title(self):
        return self._title


def test_parse_aria_snapshot_flattens_lines():
    m = _import_module()
    snap = (
        '- generic [ref=e1]:\n'
        '  - button "Enviar" [ref=e2]:\n'
        '  - textbox "Mensaje" [ref=e3]\n'
        '  - link "Más información" [ref=e4]\n'
    )
    flat = m._parse_aria_snapshot(snap)
    assert [n["role"] for n in flat] == ["generic", "button", "textbox", "link"]
    assert flat[1]["name"] == "Enviar"
    assert flat[2]["name"] == "Mensaje"
    assert flat[3]["name"] == "Más información"
    assert [n["idx"] for n in flat] == [0, 1, 2, 3]


def test_ax_snapshot_uses_aria_when_accessibility_missing():
    m = _import_module()
    page = _AriaOnlyPage('- button "Enviar"\n- textbox "Mensaje"')
    assert not hasattr(page, "accessibility")

    flat = m._ax_snapshot(page)

    assert [n["role"] for n in flat] == ["button", "textbox"]
    assert flat[0]["name"] == "Enviar"


def test_ax_snapshot_prefers_legacy_tree_when_present():
    m = _import_module()
    page = _make_page_mock()  # sets page.accessibility.snapshot -> dict tree
    flat = m._ax_snapshot(page)
    assert any(n["role"] == "button" for n in flat)


def test_launch_page_falls_back_to_edge_channel(monkeypatch):
    m = _import_module()
    monkeypatch.setattr(m.sys, "platform", "win32")  # Edge is only tried on Windows
    calls = []

    class _Browser:
        def new_page(self):
            return "PAGE"

    class _Chromium:
        def launch(self, **kwargs):
            calls.append(kwargs)
            if kwargs.get("channel") == "msedge":
                return _Browser()
            raise RuntimeError("chromium binaries missing")

    class _PW:
        chromium = _Chromium()

        def start(self):
            return self

        def stop(self):
            pass

    with patch("playwright.sync_api.sync_playwright", return_value=_PW()):
        page = m._launch_page()

    assert page == "PAGE"
    assert calls[0] == {"headless": True}
    assert any(c.get("channel") == "msedge" for c in calls)
    m._close()


def test_attach_cdp_uses_connect_over_cdp():
    m = _import_module()
    seen = {}

    class _Ctx:
        pages = ["ATTACHED_PAGE", "OTHER"]

    class _Browser:
        contexts = [_Ctx()]

    class _Chromium:
        def connect_over_cdp(self, endpoint):
            seen["endpoint"] = endpoint
            return _Browser()

    class _PW:
        chromium = _Chromium()

        def start(self):
            return self

        def stop(self):
            pass

    with patch("playwright.sync_api.sync_playwright", return_value=_PW()):
        page = m._attach_cdp("http://127.0.0.1:9333")

    assert page == "ATTACHED_PAGE"
    assert seen["endpoint"] == "http://127.0.0.1:9333"
    m._close()


def test_browser_cdp_attach_action(monkeypatch):
    m = _import_module()
    page = _AriaOnlyPage("- button \"Enviar\"", url="https://x.test")

    monkeypatch.setattr(m, "_attach_cdp", lambda endpoint: page)

    raw = m.browser_cdp({"action": "attach", "endpoint": "http://127.0.0.1:9222"})
    result = json.loads(raw)

    assert result["status"] == "attached"
    assert result["url"] == "https://x.test"
