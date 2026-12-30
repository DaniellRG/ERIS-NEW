"""His microphone silenced for the whole PC, and given back as it was.

Windows silences a microphone for every program or for none: telling one program's session to be
quiet silences the device itself (measured). So nobody hears him, Eris neither, and whoever shows
this must say so. What was silenced here is kept in ``data/mic_mute.json``: only that is given
back, also when Eris closes or after she ended badly.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from core import safe_json
from core.bar_pc import _com

WINDOWS = os.name == "nt"
KEPT = Path(__file__).resolve().parents[1] / "data" / "mic_mute.json"
HOTKEY_ID = 0xE218         # Ctrl+Alt+S
SILENCED = "Micrófono silenciado: nadie te oye, Eris tampoco"
OPEN = "Micrófono activado: ya te oyen"
NONE = "No encuentro ningún micrófono para silenciar"
_lock = threading.RLock()


def _mics() -> list:
    """[(id, end)] of the microphones that are connected; ``end`` has GetMute and SetMute."""
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    found, all_of_them = [], AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(1, 1)  # eCapture, active
    for at in range(all_of_them.GetCount()):
        device = all_of_them.Item(at)
        end = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)
        found.append((device.GetId(), end))
    return found


def _load() -> dict:
    """{on: he is silenced from here, off: what was silenced, seen: every microphone there was then}."""
    try:
        kept = safe_json.load(KEPT)
    except OSError:
        kept = {}
    return {"on": bool(kept.get("on")), "off": list(kept.get("off") or []), "seen": list(kept.get("seen") or [])}


def _save(on: bool, off, seen=()) -> None:
    safe_json.save(KEPT, {"on": on, "off": sorted(off), "seen": sorted(seen)})


@_com
def look() -> dict | None:
    """{"muted"} says whether no microphone of the PC hears; None when there is none.

    One that is plugged in while he is silenced is silenced too; one he opened from Windows stays open."""
    if not WINDOWS:
        return None
    with _lock:
        mics, kept = _mics(), _load()
        if not mics:
            return None
        muted = {ident: bool(end.GetMute()) for ident, end in mics}
        if kept["on"]:
            _keep_silent(mics, muted, kept)
        elif kept["off"]:  # it was unplugged when the others were given back
            _give_back(mics, kept)
            muted.update({ident: False for ident in kept["off"] if ident in muted})
        return {"muted": all(muted.values())}


def _keep_silent(mics: list, muted: dict, kept: dict) -> None:
    off = {ident for ident in kept["off"] if muted.get(ident, True)}
    on = any(ident in muted for ident in off) or not any(ident in muted for ident in kept["off"])
    seen = {*kept["seen"], *muted}
    if on:
        for ident, end in mics:
            if ident not in kept["seen"] and not muted[ident]:
                end.SetMute(1, None)
                muted[ident] = True
                off.add(ident)
    if (on, off, seen) != (True, set(kept["off"]), set(kept["seen"])):
        _save(on, off, seen if on else ())


@_com
def silence(on: bool) -> str:
    """Silence every microphone, or open them; in words how it ended."""
    if not WINDOWS:
        return "Silenciar el micrófono solo lo sé hacer en Windows"
    with _lock:
        mics, kept = _mics(), _load()
        if not mics:
            return NONE
        if on:
            mine = [(ident, end) for ident, end in mics if not end.GetMute()]
            _save(True, {*kept["off"], *(ident for ident, _ in mine)}, [ident for ident, _ in mics])  # kept first: if this ends badly it can be given back
            for _, end in mine:
                end.SetMute(1, None)
            return SILENCED if all(end.GetMute() for _, end in mics) else "Windows no me dejó silenciar el micrófono"
        _give_back(mics, kept)
        if all(end.GetMute() for _, end in mics):  # he had silenced them himself, and now he wants to be heard
            for _, end in mics:
                end.SetMute(0, None)
        return OPEN if not all(end.GetMute() for _, end in mics) else "Windows no me dejó activar el micrófono"


def _give_back(mics: list, kept: dict) -> None:
    here = {ident for ident, _ in mics}
    for ident, end in mics:
        if ident in kept["off"]:
            end.SetMute(0, None)
    if kept["on"] or kept["off"]:
        _save(False, set(kept["off"]) - here)  # Windows remembers the one that is unplugged: later


@_com
def release() -> None:
    """Eris closes: what she silenced goes back to how it was."""
    if WINDOWS and KEPT.exists():
        with _lock:
            _give_back(_mics(), _load())


def toggle() -> str:
    now = look()
    return NONE if now is None else silence(not now["muted"])


def start_hotkey(on_press) -> bool:
    """Ctrl+Alt+S, for when a game hides the bar; ``mic_hotkey_enabled: false`` turns it off."""
    from core.bar_desk import config
    if not WINDOWS or config().get("mic_hotkey_enabled", True) is False:
        return False
    from core import hotkeys
    return hotkeys.register(HOTKEY_ID, hotkeys.MOD_CONTROL | hotkeys.MOD_ALT | hotkeys.MOD_NOREPEAT, ord("S"), on_press, name="Ctrl+Alt+S")
