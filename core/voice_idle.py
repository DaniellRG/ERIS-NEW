"""Free the cloned voice's memory while ERIS is quiet.

The voice server keeps about 7 GB of memory while its model is loaded. After
``voice_clone_idle_minutes`` (default 20; 0 turns it off) without anything said,
``VoiceIdleWatcher`` stops it; the next reply or spoken turn starts it again in
the background (about 35 s) and the backup voice speaks meanwhile.
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

CHECK_SECONDS = 60
DEFAULT_MINUTES = 20


def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


class VoiceIdleWatcher:
    def __init__(self, config: Callable[[], dict] = _config) -> None:
        self._config = config
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def tick(self) -> None:
        from core import voice_clone_client
        cfg = self._config()
        if cfg.get("tts_backend") not in voice_clone_client.HER_VOICES:
            return
        minutes = cfg.get("voice_clone_idle_minutes", DEFAULT_MINUTES)
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            minutes = DEFAULT_MINUTES
        if minutes <= 0:
            return
        result = voice_clone_client.stop_if_idle(minutes * 60)
        if result:
            print(f"[ERIS] {int(minutes)} min without speaking: {result}")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.wait(CHECK_SECONDS):
                try:
                    self.tick()
                except Exception as exc:
                    print(f"[ERIS] Voice idle check failed: {type(exc).__name__}: {exc}")
        self._thread = threading.Thread(target=loop, daemon=True, name="eris-voice-idle")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
