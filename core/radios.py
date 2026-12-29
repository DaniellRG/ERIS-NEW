"""The Wi-Fi and the Bluetooth of this PC: what there is, and turning one on or off.

Windows has a real switch for each radio, the one of its own quick settings, and it needs no
administrator. Linux: nmcli and rfkill. After an order the radio is looked at again: "done" is only
said when it is so.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

NAMES = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth"}
SETTLE = 4.0  # seconds a radio may take to change
SYS = Path("/sys/class")
_KEEP = 4.0   # Linux: seconds between two looks, each one starts a program
_kept: tuple = (0.0, {})


def look() -> dict:
    """{"wifi": is it on, "bluetooth": is it on}, only with the ones this PC has."""
    try:
        return _read()
    except Exception as exc:  # no package, no service, no answer: nothing is shown
        print(f"[ERIS] [RADIOS] {type(exc).__name__}: {exc}")
        return {}


def turn(what: str, on: bool) -> str:
    """Turn one on or off: "" when it is so, else why not."""
    global _kept
    name, verb = NAMES[what], "prender" if on else "apagar"
    now = look()
    if what not in now:
        return f"Esta PC no tiene {name}."
    if now[what] is on:
        return ""
    try:
        allowed = _set(what, on)
    except Exception as exc:
        print(f"[ERIS] [RADIOS] {type(exc).__name__}: {exc}")
        return f"No pude {verb} el {name}: el sistema no contestó."
    if not allowed:
        return f"No pude {verb} el {name}: el sistema no lo permite. En Windows se cambia en Configuración, Privacidad, Radios."
    end = time.monotonic() + SETTLE
    while True:
        _kept = (0.0, {})
        if look().get(what) is on:
            return ""
        if time.monotonic() >= end:
            return f"No pude {verb} el {name}: se lo pedí al sistema y sigue igual."
        time.sleep(min(0.2, SETTLE))


# ── Windows ──────────────────────────────────────────────────────────────────

async def _windows_radios() -> dict:
    from winrt.windows.devices.radios import Radio, RadioKind
    kinds = {RadioKind.WI_FI: "wifi", RadioKind.BLUETOOTH: "bluetooth"}
    return {kinds[radio.kind]: radio for radio in await Radio.get_radios_async() if radio.kind in kinds}


async def _windows_read() -> dict:
    from winrt.windows.devices.radios import RadioState
    return {what: radio.state == RadioState.ON for what, radio in (await _windows_radios()).items()}


async def _windows_set(what: str, on: bool) -> bool:
    from winrt.windows.devices.radios import RadioAccessStatus, RadioState
    radio = (await _windows_radios())[what]
    return await radio.set_state_async(RadioState.ON if on else RadioState.OFF) == RadioAccessStatus.ALLOWED


# ── Linux ────────────────────────────────────────────────────────────────────

def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, timeout=10)


def _linux_read() -> dict:
    found = {}
    if shutil.which("nmcli") and any(SYS.glob("net/*/wireless")):
        found["wifi"] = _run("nmcli", "-t", "-f", "WIFI", "radio").stdout.strip() == "enabled"
    if shutil.which("rfkill") and any(SYS.glob("bluetooth/hci*")):
        said = _run("rfkill", "list", "bluetooth").stdout
        found["bluetooth"] = "blocked: yes" not in said
    return found


def _linux_set(what: str, on: bool) -> bool:
    if what == "wifi":
        return _run("nmcli", "radio", "wifi", "on" if on else "off").returncode == 0
    return _run("rfkill", "unblock" if on else "block", "bluetooth").returncode == 0


def _read() -> dict:
    global _kept
    if os.name == "nt":
        from core.now_playing import _wait
        return _wait(_windows_read())
    if time.monotonic() >= _kept[0]:
        _kept = (time.monotonic() + _KEEP, _linux_read())
    return dict(_kept[1])


def _set(what: str, on: bool) -> bool:
    if os.name == "nt":
        from core.now_playing import _wait
        return _wait(_windows_set(what, on), 12)
    return _linux_set(what, on)
