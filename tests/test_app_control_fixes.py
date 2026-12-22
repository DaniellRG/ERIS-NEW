"""Fixes found while testing ERIS against the installed programs."""
from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# --- desktop_control open_app never goes through a shell -------------------

@pytest.mark.skipif(os.name != "nt", reason="Windows launcher")
def test_desktop_control_open_app_uses_the_windows_launcher(monkeypatch, tmp_path):
    import actions.desktop as desktop
    import actions.open_app as oa

    calls, popen = [], []
    monkeypatch.setattr(desktop, "_STATE_FILE", tmp_path / "desktop_state.json")
    monkeypatch.setattr(desktop, "_HISTORY_FILE", tmp_path / "desktop_history.json")
    monkeypatch.setattr(oa, "_open_windows_app", lambda name, player=None: calls.append(name) or "Abrí X.")
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda *a, **k: popen.append((a, k)))
    out = desktop._open_app({"app": "calc & del x"})
    assert calls == ["calc & del x"]
    assert popen == []
    assert out == "Abrí X."


def test_desktop_control_open_app_needs_an_app():
    import actions.desktop as desktop
    assert desktop._open_app({}) == "Error: se requiere 'app'"


# --- tool domains are found with or without accents ------------------------

@pytest.mark.parametrize("said, domain", [
    ("revisá el código del proyecto", "codigo"),
    ("abrí esa página", "web"),
    ("agendá una reunion mañana", "comunicacion"),
    ("guardá la sesión", "memoria"),
])
def test_domains_are_detected_with_or_without_accents(said, domain):
    from core.gemini_text_chat import _detect_domains
    assert domain in _detect_domains(said)


# --- browser_tools sync wrappers work from inside a running loop ------------

def test_browser_sync_wrappers_work_inside_a_running_loop(monkeypatch):
    import actions.browser_tools as bt

    async def fake_browse(url, task=""):
        return f"visited {url}"

    async def fake_search(query):
        return f"found {query}"

    monkeypatch.setattr(bt, "browse_url", fake_browse)
    monkeypatch.setattr(bt, "search_web", fake_search)

    async def inside():
        return bt.browse_url_sync("https://example.org"), bt.search_web_sync("agujero negro")

    assert asyncio.run(inside()) == ("visited https://example.org", "found agujero negro")
    assert bt.search_web_sync("sin loop") == "found sin loop"


# --- browser_extension sends commands on the server's own loop --------------

def test_extension_commands_are_sent_on_the_server_loop(monkeypatch):
    import actions.browser_extension as be

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    sent = []

    class FakeSocket:
        async def send(self, data):
            sent.append((data, threading.current_thread() is thread))

    monkeypatch.setattr(be, "_server_loop", loop, raising=False)
    monkeypatch.setattr(be, "_connections", {"1": FakeSocket()})
    try:
        be._send_command({"action": "navigate", "url": "https://example.org"})
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(2)
        loop.close()
    assert len(sent) == 1
    assert '"navigate"' in sent[0][0] and sent[0][1] is True
