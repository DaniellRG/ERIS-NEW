"""Game mode: while a full-screen game runs, give the graphics card back to the game.

The cloned voice keeps its model loaded on the GPU (a few GB of video memory).
When a full-screen program that is not the desktop, a browser or ERIS stays in
front for ``enter_after`` checks, game mode turns on: the voice server is
stopped and ``core.voice_clone_client`` speaks with Gemini's voice instead
(``core.gemini_voice``, Edge when Gemini cannot). After ``leave_after`` checks
without a game, game mode turns off and the cloned voice is started again.

``game_mode_enabled: false`` in config/api_keys.json turns the watcher off.
"""
from __future__ import annotations

import os
import threading
from typing import Callable, Optional

CHECK_SECONDS = 5.0
_ACTIVE = threading.Event()

# Full-screen windows that are not games: the desktop and shell, and browsers
# (a full-screen video does not need the graphics memory back).
NOT_GAMES = frozenset({
    "explorer.exe", "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "lockapp.exe", "applicationframehost.exe", "textinputhost.exe", "logonui.exe",
    "msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
    "qtwebengineprocess.exe", "snippingtool.exe", "screenclippinghost.exe",
})


def active() -> bool:
    """True while a full-screen game runs and the cloned voice is unloaded."""
    return _ACTIVE.is_set()


def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def is_game_program(name: str, pid: int, own_pid: int) -> bool:
    return pid != own_pid and bool(name) and name.lower() not in NOT_GAMES


def covers_monitor(rect: tuple[int, int, int, int], monitor: tuple[int, int, int, int]) -> bool:
    """The window (left, top, right, bottom) covers the whole monitor, taskbar included."""
    return (rect[0] <= monitor[0] and rect[1] <= monitor[1]
            and rect[2] >= monitor[2] and rect[3] >= monitor[3])


def something_full_screen() -> bool:
    """Does a program other than ERIS have the whole screen (a game, a film, a presentation)?"""
    program = _front_full_screen()
    return bool(program) and program[1] != os.getpid()


def foreground_fullscreen_program() -> Optional[str]:
    """Name of the full-screen program in front, when it looks like a game (Windows only)."""
    program = _front_full_screen()
    return program[0] if program and is_game_program(*program, os.getpid()) else None


def _front_full_screen() -> Optional[tuple]:
    """(name, pid) of the program in front when its window covers the screen; the desktop never counts."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return None
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        m = info.rcMonitor
        if not covers_monitor((rect.left, rect.top, rect.right, rect.bottom),
                              (m.left, m.top, m.right, m.bottom)):
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import psutil
        return psutil.Process(pid.value).name(), pid.value
    except Exception:
        return None


def _in_background(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True, name="eris-game-mode").start()


class GameModeWatcher:
    """Looks at the window in front every ``CHECK_SECONDS`` and switches game mode."""

    def __init__(self, detect: Callable[[], Optional[str]] = foreground_fullscreen_program,
                 enter_after: int = 2, leave_after: int = 3,
                 restart: Callable[[Callable[[], None]], None] = _in_background) -> None:
        self._detect = detect
        self._enter_after = enter_after
        self._leave_after = leave_after
        self._restart = restart
        self._seen = 0
        self._missed = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def tick(self) -> None:
        cfg = _config()
        if cfg.get("game_mode_enabled", True) is False:
            if active():
                self._leave(cfg)
            return
        game = self._detect()
        if game:
            self._seen, self._missed = self._seen + 1, 0
            if not active() and self._seen >= self._enter_after:
                self._enter(game)
        else:
            self._seen, self._missed = 0, self._missed + 1
            if active() and self._missed >= self._leave_after:
                self._leave(cfg)

    def _enter(self, game: str) -> None:
        from core import voice_clone_client
        _ACTIVE.set()
        print(f"[ERIS] Game mode on ({game}): "
              f"{voice_clone_client.stop_server()} A voice of the cloud speaks meanwhile.")

    def _leave(self, cfg: dict) -> None:
        from core import voice_clone_client
        _ACTIVE.clear()
        voice_clone_client.touch()  # the idle clock starts again with the reload
        print("[ERIS] Game mode off.")
        if cfg.get("tts_backend") in voice_clone_client.HER_VOICES:
            self._restart(lambda: print("[ERIS] " + voice_clone_client.prepare(cfg["tts_backend"])))

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.wait(CHECK_SECONDS):
                try:
                    self.tick()
                except Exception as exc:
                    print(f"[ERIS] Game mode check failed: {type(exc).__name__}: {exc}")
        self._thread = threading.Thread(target=loop, daemon=True, name="eris-game-watch")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            from core.voice_clone_client import STOP_WAIT
            thread.join(timeout=STOP_WAIT + 2.0)


def shutdown(watcher=None, startup_thread=None) -> str:
    """Stop ERIS's game watcher and cloned voice process during application exit."""
    from core import voice_clone_client
    voice_clone_client.begin_shutdown()
    if watcher is not None:
        watcher.stop()
    if startup_thread is not None and startup_thread.is_alive():
        from core.voice_clone_client import STOP_WAIT
        startup_thread.join(timeout=STOP_WAIT + 2.0)
    return voice_clone_client.shutdown_server()
