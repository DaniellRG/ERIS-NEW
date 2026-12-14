"""The browser works from any thread, including one running an asyncio loop (the cascade voice turn)."""
from __future__ import annotations

import asyncio
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.browser_manager as bm  # noqa: E402


class _FakeManager:
    def __init__(self):
        self.calls = []
        self._started = False

    def start(self, headless=False):
        try:
            asyncio.get_running_loop()
            loop_running = True
        except RuntimeError:
            loop_running = False
        self.calls.append((threading.get_ident(), loop_running))
        return True


def test_playwright_calls_run_on_one_thread_without_a_running_loop():
    fake = _FakeManager()
    pinned = bm._ThreadPinned(fake)

    async def from_a_voice_turn():  # Playwright's sync API refuses a thread with a running loop
        return pinned.start()

    assert asyncio.run(from_a_voice_turn()) is True
    other = threading.Thread(target=pinned.start)
    other.start()
    other.join(5)
    pinned.start()
    threads = {ident for ident, _ in fake.calls}
    assert len(fake.calls) == 3 and len(threads) == 1  # Playwright objects stay on their thread
    assert not any(running for _, running in fake.calls)
    assert pinned._started is False  # plain attributes still read through


def test_the_shared_browser_manager_is_thread_pinned():
    assert isinstance(bm.get_browser_manager(), bm._ThreadPinned)


def test_the_system_browser_fallback_works_on_windows(monkeypatch):
    import webbrowser
    import actions.browser_unified as bu
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    monkeypatch.setattr(bu.shutil if hasattr(bu, "shutil") else __import__("shutil"), "which", lambda name: None)
    out = bu._open_with_system_browser("https://www.youtube.com/results?search_query=agujeros+negros")
    assert opened == ["https://www.youtube.com/results?search_query=agujeros+negros"]
    assert not out.startswith("Error")


class _FakePlaywright:
    def __init__(self, ok_channels):
        self.ok_channels, self.launched, self.stopped = ok_channels, [], False
        outer = self

        class _Browser:
            def new_context(self, **kw):
                class _Ctx:
                    def add_init_script(self, s): pass
                    def new_page(self): return object()
                    def cookies(self): return []
                    def add_cookies(self, c): pass
                return _Ctx()

        class _Chromium:
            def launch(self, **kw):
                channel = kw.get("channel")
                outer.launched.append(channel)
                if channel not in outer.ok_channels:
                    raise RuntimeError("Executable doesn't exist at chrome.exe")
                return _Browser()

        self.chromium = _Chromium()

    def stop(self):
        self.stopped = True


def _patch_playwright(monkeypatch, fake):
    import playwright.sync_api as sync_api
    monkeypatch.setattr(sync_api, "sync_playwright", lambda: type("S", (), {"start": lambda self: fake})())


def test_without_playwright_chromium_the_installed_edge_is_used(monkeypatch, tmp_path):
    fake = _FakePlaywright(ok_channels={"msedge"})
    _patch_playwright(monkeypatch, fake)
    mgr = bm.BrowserManager()
    mgr._cookies_file = tmp_path / "cookies.json"
    assert mgr.start() is True
    assert fake.launched[:2] == [None, "msedge"]


def test_a_failed_start_stops_playwright_so_the_next_start_can_work(monkeypatch, tmp_path):
    fake = _FakePlaywright(ok_channels=set())
    _patch_playwright(monkeypatch, fake)
    mgr = bm.BrowserManager()
    mgr._cookies_file = tmp_path / "cookies.json"
    assert mgr.start() is False
    assert fake.stopped  # a leftover Playwright loop made every later start fail
