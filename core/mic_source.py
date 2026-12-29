"""ERIS's microphone on Windows: runs ``core/mic_process.py`` and keeps it healthy.

``MicSource`` hands every block of 16 kHz mono PCM to ``feed`` and starts the process again
when it ends (a microphone was plugged in or taken out, an equalizer was opened or closed,
the sound stopped) or when he picks another microphone in Settings. The last minute stays
in memory only (``clip``): ``core/owner_mic.py`` uses it in Discord calls.
"""
from __future__ import annotations

import collections
import itertools
import json
import math
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from core import mic_process

BASE = Path(__file__).resolve().parent.parent
BLOCK_BYTES = mic_process.BLOCK * 2
KEEP_S = 60.0
SILENT_S = 10.0  # a process that sends nothing for this long is replaced
WAITS = (0.2, 1.0, 3.0, 10.0)  # between two starts in a row without sound
_ACTIVE: Optional["MicSource"] = None


def active() -> Optional["MicSource"]:
    """The microphone ERIS is listening to now, if any."""
    return _ACTIVE


def _spawn(saved: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-P", str(BASE / "core" / "mic_process.py"), saved],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(BASE),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class MicSource:
    def __init__(self, feed: Callable[[bytes], None], *, saved: Callable[[], str] = lambda: "",
                 spawn: Callable[[str], subprocess.Popen] = _spawn, log: Callable[[str], None] = print,
                 clock: Callable[[], float] = time.monotonic, waits: tuple = WAITS) -> None:
        self._feed = feed
        self._saved = saved
        self._spawn = spawn
        self._log = log
        self._clock = clock
        self._waits = waits
        self._stop = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._heard_at = 0.0
        self._lock = threading.Lock()
        self._kept: collections.deque = collections.deque(maxlen=int(KEEP_S * 1000 / mic_process.BLOCK_MS))
        self.name = ""

    def start(self) -> None:
        global _ACTIVE
        _ACTIVE = self
        threading.Thread(target=self._run, daemon=True, name="eris-mic").start()
        threading.Thread(target=self._watch, daemon=True, name="eris-mic-watch").start()

    def stop(self) -> None:
        global _ACTIVE
        self._stop.set()
        if _ACTIVE is self:
            _ACTIVE = None
        self._end()

    def clip(self, start: float, end: float) -> bytes:
        """What the microphone heard between two moments of the clock."""
        with self._lock:
            return b"".join(block for at, block in self._kept if start <= at <= end)

    def level(self) -> float:
        """How loud the last instant was (0..1): a room at night is 0, someone speaking 0.4 or more."""
        with self._lock:
            fresh = self._clock() - self._heard_at < 0.5
            last = [block for _at, block in itertools.islice(reversed(self._kept), 5)] if fresh else []
        sound = np.frombuffer(b"".join(last), dtype=np.int16).astype(np.float32)
        rms = float(np.sqrt(np.mean(sound * sound))) if sound.size else 0.0
        return max(0.0, min(1.0, (20 * math.log10(rms) - 46) / 30)) if rms > 1 else 0.0

    # ── inside ──

    def _end(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def _run(self) -> None:
        fails = 0
        while not self._stop.is_set():
            got = False
            try:
                self._heard_at = self._clock()
                self._wanted = self._saved()
                proc = self._proc = self._spawn(self._wanted)
                threading.Thread(target=self._notices, args=(proc,), daemon=True, name="eris-mic-notes").start()
                while not self._stop.is_set():
                    block = proc.stdout.read(BLOCK_BYTES)
                    if len(block) < BLOCK_BYTES:
                        break
                    got = True
                    self._heard_at = self._clock()
                    with self._lock:
                        self._kept.append((self._heard_at, block))
                    try:
                        self._feed(block)
                    except Exception:
                        pass  # one bad block never stops the microphone
                self._end()
                proc.wait(timeout=5)
            except Exception as exc:
                self._log(f"[ERIS] Mic: {type(exc).__name__}: {exc}")
            if self._stop.is_set():
                return
            fails = 0 if got else fails + 1
            if fails == len(self._waits):
                self._log("[ERIS] Mic: no puedo abrir ningún micrófono; sigo intentando")
            self._stop.wait(self._waits[min(fails, len(self._waits) - 1)])

    def _notices(self, proc: subprocess.Popen) -> None:
        for line in proc.stderr:
            try:
                note = json.loads(line)
            except ValueError:
                continue  # a library's own warning
            if note.get("error"):
                self._log(f"[ERIS] Mic: {note['error']}")
            elif note.get("mic") and (note["mic"] != self.name or note.get("instead_of")):
                self.name = note["mic"]
                extra = (f" (en {note['instead_of']} no se oía nada)" if note.get("instead_of")
                         else " (volví al micrófono de siempre)" if note.get("back") else "")
                self._log(f"[ERIS] 🎙️ Escucho por: {self.name}{extra}")

    def heard_owner(self) -> None:
        """His voice was recognised here: next time this microphone comes first."""
        saved = self._saved()
        if not self.name or mic_process.is_virtual(self.name) or self.name == mic_process.home(saved):
            return
        try:
            mic_process.set_home(self.name, saved)
        except OSError as exc:
            self._log(f"[ERIS] Mic: no pude anotar el micrófono: {exc}")

    def _watch(self) -> None:
        while not self._stop.wait(2.0):
            self.check()

    def check(self) -> None:
        """Replace a process that went silent, or when another microphone was chosen."""
        if self._clock() - self._heard_at > SILENT_S:
            self._heard_at = self._clock()
            self._log("[ERIS] Mic: dejó de mandar sonido; lo abro de nuevo")
            self._end()
        elif self._proc is not None and self._saved() != getattr(self, "_wanted", ""):
            self._end()
