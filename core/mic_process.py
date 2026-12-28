"""The microphone in its own process: ``core/mic_source.py`` starts it and reads 16 kHz
mono int16 PCM from its stdout.

PortAudio freezes its device list when it starts and cannot refresh it while ERIS's
voice is playing, so a microphone plugged in later or an equalizer opened or closed
(SteelSeries Sonar, FxSound, Voicemeeter) was never noticed. This process is cheap to
start again: it ends when the list of microphones changes or the sound stops arriving,
and its parent opens a new one with a fresh list.

It opens the real microphone, never the one an equalizer publishes: Windows lets both
listen at once, and the real one sounds the same whatever program is running. While that
one stays dead it also listens to the other real microphones and moves to the one he
is speaking into. The first of the list is the one that recognised his voice last
(``data/owner_mic.json``): it stays open and gets the turn back as soon as someone
speaks into it, because a noise is enough to move away and another one kept her there.

Standard library, numpy and sounddevice only: it must start fast.
"""
from __future__ import annotations

import collections
import json
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

RATE = 16000
BLOCK_MS = 20
BLOCK = RATE * BLOCK_MS // 1000
HOME_FILE = Path(__file__).resolve().parent.parent / "data" / "owner_mic.json"
KEEP_BLOCKS = 50  # the last second of the others: his first words, when it moves
CHANGED, STALLED, NO_MIC = 3, 4, 5  # exit codes
CHECK_S = 2.0
STALL_S = 4.0
QUIET_S = 15.0   # the microphone in use gave nothing for this long: listen to the others too
DEAD_RMS = 40.0
VOICE_RMS = 250.0
VOICE_BLOCKS = 25  # of the last 50 (0.5 s of voice in one second)

VIRTUAL = ("virtual", "sonar", "fxsound", "voicemeeter", "vb-audio", "cable output", "nahimic",
           "nvidia broadcast", "krisp", "voicemod", "steam streaming", "obs-", "wave link", "stream wave",
           "chat capture", "monitor", "stereo mix", "mezcla est", "what u hear", "loopback", "mapper",
           "asignador", "primario", "primary", "equalizer", "easyeffects")
WIRELESS = ("hands-free", "handsfree", "bluetooth", "buds", "airpods")  # opening one ruins its sound


def is_virtual(name: str) -> bool:
    low = (name or "").lower()
    return not low.strip() or any(v in low for v in VIRTUAL)


def is_chosen(name: str, saved: str) -> bool:
    """He picked this one in Settings. An equalizer's is no choice."""
    low, saved = (name or "").strip().lower(), (saved or "").strip().lower()
    return bool(low and saved) and not is_virtual(saved) and (saved in low or low in saved)


def home(saved: str = "") -> str:
    """The microphone that recognised the owner last, while the choice in Settings is the same."""
    try:
        note = json.loads(HOME_FILE.read_text(encoding="utf-8"))
        name = note["name"] if note.get("saved", "") == (saved or "") else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    return name if isinstance(name, str) else ""


def set_home(name: str, saved: str = "") -> None:
    part = HOME_FILE.with_suffix(".tmp")
    part.write_text(json.dumps({"name": name, "saved": saved or ""}, ensure_ascii=False), encoding="utf-8")
    os.replace(part, HOME_FILE)


def ordered(devices: list[tuple[int, str]], saved: str = "", default: int | None = None,
            home: str = "") -> list[tuple[int, str]]:
    """Which microphone to try first: the one that recognised him, the one he chose, the other real ones (Windows'
    own choice first), and an equalizer's only when no real one opens."""
    def rank(item: tuple[int, str]) -> tuple:
        index, name = item
        low = name.lower()
        mapper = "asignador" in low or "mapper" in low or "primario" in low
        return (is_virtual(name), mapper, not home or name != home, not is_chosen(name, saved), index != default,
                any(w in low for w in WIRELESS), index)
    return sorted(((i, n) for i, n in devices if n.strip()), key=rank)


def to_16k(block: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE:
        return block
    out = max(1, round(len(block) * RATE / rate))
    at = np.linspace(0, len(block) - 1, out)
    return np.interp(at, np.arange(len(block)), block.astype(np.float32)).astype(np.int16)


class Levels:
    """Loudness of the last second of each microphone, to tell a dead one."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._last: dict = {}
        self._alive_at: dict = {}

    def add(self, index: int, block: np.ndarray) -> None:
        rms = float(np.sqrt(np.mean(block.astype(np.float32) ** 2))) if len(block) else 0.0
        self._last.setdefault(index, collections.deque(maxlen=1000 // BLOCK_MS)).append(rms)
        self._alive_at.setdefault(index, self._clock())
        if rms >= DEAD_RMS:
            self._alive_at[index] = self._clock()

    def quiet_for(self, index: int) -> float:
        return self._clock() - self._alive_at.get(index, self._clock())

    def voice(self, index: int) -> bool:
        last = list(self._last.get(index, ()))  # a copy: sound keeps arriving
        return sum(r >= VOICE_RMS for r in last) >= VOICE_BLOCKS

    def loud(self, index: int) -> float:
        last = list(self._last.get(index, ()))
        return float(np.percentile(last, 90)) if last else 0.0

    def better(self, current: int, others: list[int]) -> int | None:
        """The other microphone he is speaking into while the current one hears nothing."""
        if self.voice(current):
            return None
        heard = [i for i in others if self.voice(i) and self.loud(current) < self.loud(i) / 5]
        return max(heard, key=self.loud) if heard else None

    def move(self, current: int, his: int, others: list[int]) -> int | None:
        """The microphone to change to, if any: his own as soon as it hears someone."""
        if current != his and his in others and self.voice(his):
            return his
        return self.better(current, others)


def microphones_now() -> tuple | None:
    """Ids of the microphones Windows has right now (None when it cannot tell)."""
    if os.name != "nt":
        return None
    try:
        from pycaw.pycaw import AudioUtilities
        found = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(1, 1)  # capture, active
        return tuple(sorted(found.Item(i).GetId() for i in range(found.GetCount())))
    except Exception:
        return None


def _say(**info) -> None:
    try:
        sys.stderr.write(json.dumps(info) + "\n")
        sys.stderr.flush()
    except Exception:
        pass


def _inputs(sd) -> tuple[list[tuple[int, str]], int | None]:
    """Each microphone once: Windows lists it under every sound system (MME converts rates)."""
    devices = [(i, d) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]
    apis = sd.query_hostapis()
    default = None
    if os.name == "nt":
        mme = [(i, d) for i, d in devices if apis[d["hostapi"]]["name"] == "MME"]
        if mme:
            devices = mme
            default = next((a["default_input_device"] for a in apis if a["name"] == "MME"), None)
    if default is None:
        default = sd.default.device[0]
    return [(i, str(d["name"])) for i, d in devices], default


def run(saved: str) -> int:
    import sounddevice as sd

    before = microphones_now()
    devices, default = _inputs(sd)
    order = ordered(devices, saved, default, home(saved))
    kept: dict = {}
    blocks: collections.deque = collections.deque()
    ready = threading.Event()
    levels = Levels()
    state = {"mic": -1, "at": time.monotonic()}

    def opened(index: int):
        for rate in (RATE, int(sd.query_devices(index)["default_samplerate"])):
            def callback(data, frames, when, status, rate=rate):
                block = to_16k(data[:, 0].copy(), rate)
                levels.add(index, block)
                if index == state["mic"]:
                    state["at"] = time.monotonic()
                    blocks.append(block.tobytes())
                    ready.set()
                else:
                    kept.setdefault(index, collections.deque(maxlen=KEEP_BLOCKS)).append(block.tobytes())
            try:
                stream = sd.InputStream(device=index, samplerate=rate, channels=1, dtype="int16",
                                        blocksize=rate * BLOCK_MS // 1000, callback=callback)
                stream.start()
                return stream
            except Exception:
                continue
        return None

    streams: dict = {}
    names = dict(order)
    for index, _name in order:
        state["mic"] = index
        stream = opened(index)
        if stream is not None:
            streams[index] = stream
            break
    if not streams:
        return NO_MIC
    his = state["mic"]
    stay = is_chosen(names[his], saved)  # many go fully silent between phrases: that is not a dead one
    state["at"] = time.monotonic()
    _say(mic=names[state["mic"]], real=not is_virtual(names[state["mic"]]))

    out = sys.stdout.buffer
    checked = time.monotonic()
    failed: set = set()
    while True:
        ready.wait(0.5)
        ready.clear()
        while blocks:
            out.write(blocks.popleft())
        out.flush()  # fails when ERIS is gone: this process ends with it
        now = time.monotonic()
        current = state["mic"]
        if len(streams) > 1:
            others = [i for i in streams if i != current]
            found = levels.move(current, his, others)
            if found is not None:
                blocks.extend(kept.pop(found, ()))
                state["mic"], state["at"] = found, now
                ready.set()
                _say(mic=names[found], real=True, **({"back": True} if found == his else {"instead_of": names[current]}))
            if levels.voice(state["mic"]):  # it works: the others are not needed
                for i in [i for i in streams if i not in (state["mic"], his)]:
                    streams.pop(i).close()
        if now - checked < CHECK_S:
            continue
        checked = now
        if now - state["at"] > STALL_S:
            return STALLED
        if microphones_now() != before:
            return CHANGED
        if not stay and levels.quiet_for(state["mic"]) > QUIET_S:
            for i, name in order:
                if i in streams or i in failed or is_virtual(name) or any(w in name.lower() for w in WIRELESS):
                    continue
                extra = opened(i)
                if extra is None:
                    failed.add(i)
                else:
                    streams[i] = extra


if __name__ == "__main__":
    try:
        code = run(sys.argv[1] if len(sys.argv) > 1 else "")
    except (BrokenPipeError, OSError):
        code = 0
    except Exception as exc:
        _say(error=f"{type(exc).__name__}: {exc}")
        code = 1
    os._exit(code)  # a sound driver that hangs on close must not keep it alive
