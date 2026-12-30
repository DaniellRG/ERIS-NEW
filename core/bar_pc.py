"""The PC from Eris's bar: volume, screen brightness, how loaded it is, who listens, and its programs.

Every function answers None or an empty list when this PC has no such thing (no battery, a screen
that cannot be told its brightness, Linux without ``pactl``), and the bar leaves that part out.
"""
from __future__ import annotations

import functools
import os
import subprocess
import threading
import time
from pathlib import Path

WINDOWS = os.name == "nt"
APPS = Path(__file__).resolve().parents[1] / "data" / "bar_apps.json"


def _com(work):
    """Windows' sound objects need COM opened on the thread that uses them, and let go before it closes."""
    @functools.wraps(work)
    def with_com(*args):
        if not WINDOWS:
            return work(*args)
        import comtypes
        comtypes.CoInitialize()
        try:
            return work(*args)
        finally:
            comtypes.CoUninitialize()
    return with_com


# ── sound ────────────────────────────────────────────────────────────────────

@_com
def volume() -> dict | None:
    """{level 0-100, muted, name} of what the PC sounds through."""
    if not WINDOWS:
        from actions.system_volume import _linux_sink_status
        level, muted, name = _linux_sink_status()
        return None if level is None else {"level": int(level), "muted": bool(muted), "name": name or ""}
    from pycaw.pycaw import AudioUtilities
    speakers = AudioUtilities.GetSpeakers()
    end = speakers.EndpointVolume
    return {"level": round(end.GetMasterVolumeLevelScalar() * 100), "muted": bool(end.GetMute()),
            "name": speakers.FriendlyName or ""}


@_com
def set_volume(level: int) -> None:
    level = max(0, min(100, int(level)))
    if not WINDOWS:
        from actions.system_volume import _linux_set_volume
        _linux_set_volume(level)
        return
    from pycaw.pycaw import AudioUtilities
    end = AudioUtilities.GetSpeakers().EndpointVolume
    end.SetMasterVolumeLevelScalar(level / 100, None)
    if level and end.GetMute():
        end.SetMute(0, None)


def turn_volume(by: int) -> int | None:
    """A little louder or softer; the level it is at now."""
    now = volume()
    if now is None:
        return None
    level = max(0, min(100, now["level"] + by))
    set_volume(level)
    return level


@_com
def set_mute(muted: bool) -> None:
    if not WINDOWS:
        from actions.system_volume import _linux_set_mute
        _linux_set_mute(muted)
        return
    from pycaw.pycaw import AudioUtilities
    AudioUtilities.GetSpeakers().EndpointVolume.SetMute(int(muted), None)


@_com
def outputs() -> list:
    """[(id, name)] of the speakers and headphones that are connected."""
    if not WINDOWS:
        from actions.system_volume import _linux_sinks
        return [(s["name"], s["description"]) for s in _linux_sinks()]
    from pycaw.pycaw import AudioUtilities
    found = [d for d in AudioUtilities.GetAllDevices() if d.id.startswith("{0.0.0") and str(d.state).endswith(".Active")]
    return sorted(((d.id, d.FriendlyName or "") for d in found), key=lambda d: d[1].lower())


@_com
def set_output(device: str) -> None:
    if not WINDOWS:
        from actions.system_volume import _linux_set_default_sink
        _linux_set_default_sink(device)
        return
    from pycaw.pycaw import AudioUtilities
    from pycaw.constants import ERole
    AudioUtilities.SetDefaultDevice(device, [ERole.eConsole, ERole.eMultimedia])


_NAMES = {"chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "spotify": "Spotify", "discord": "Discord",
          "steam": "Steam", "steamwebhelper": "Steam", "vlc": "VLC", "obs64": "OBS", "python": "Eris", "pythonw": "Eris"}


def program_name(exe: str) -> str:
    stem = Path(exe.replace("#", "/").replace("\\", "/")).stem
    return _NAMES.get(stem.lower(), stem[:1].upper() + stem[1:])


@_com
def programs() -> list:
    """[{name, level, muted}] of what has sound of its own, one row for each program."""
    if not WINDOWS:
        return []
    from pycaw.pycaw import AudioUtilities
    found: dict = {}
    for session in AudioUtilities.GetAllSessions():
        if session.Process is None or str(session.State).endswith("Expired"):
            continue
        name = program_name(session.Process.name())
        sound = session.SimpleAudioVolume
        found.setdefault(name, {"name": name, "level": round(sound.GetMasterVolume() * 100), "muted": bool(sound.GetMute())})
    return sorted(found.values(), key=lambda p: p["name"].lower())


@_com
def set_program(name: str, level: int) -> None:
    from pycaw.pycaw import AudioUtilities
    level = max(0, min(100, int(level)))
    for session in AudioUtilities.GetAllSessions():
        if session.Process is not None and program_name(session.Process.name()) == name:
            session.SimpleAudioVolume.SetMasterVolume(level / 100, None)
            session.SimpleAudioVolume.SetMute(int(not level), None)


class Meter:
    """How loud the PC sounds right now, 0 to 1. Made and asked on the window's thread, where COM is open."""

    def __init__(self):
        self._meter, self._until = None, 0.0

    def level(self) -> float:
        if not WINDOWS:
            return 0.0
        now = time.monotonic()
        try:
            if self._meter is None or now > self._until:  # he may have changed to his headphones
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
                device = AudioUtilities.GetSpeakers()._dev
                self._meter = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(IAudioMeterInformation)
                self._until = now + 5
            return float(self._meter.GetPeakValue())
        except Exception:
            self._meter, self._until = None, now + 5
            return 0.0


# ── the light of the screen ──────────────────────────────────────────────────

_light: dict = {"way": None, "until": 0.0}  # how this PC's screen is told: "wmi", "ddc" or "" for not at all


def _each_screen(work):
    """``work(handle)`` with the first screen that answers over its cable (DDC/CI)."""
    import ctypes
    from ctypes import wintypes

    class Physical(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("words", wintypes.WCHAR * 128)]

    dxva, user32 = ctypes.windll.dxva2, ctypes.windll.user32
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    monitor = wintypes.HMONITOR(user32.MonitorFromPoint(wintypes.POINT(0, 0), 1))
    count = wintypes.DWORD()
    if not dxva.GetNumberOfPhysicalMonitorsFromHMONITOR(monitor, ctypes.byref(count)) or not count.value:
        return None
    screens = (Physical * count.value)()
    if not dxva.GetPhysicalMonitorsFromHMONITOR(monitor, count, screens):
        return None
    try:
        for screen in screens:
            answer = work(dxva, wintypes.HANDLE(screen.handle))
            if answer is not None:
                return answer
    finally:
        dxva.DestroyPhysicalMonitors(count, screens)
    return None


def _ddc(level: int | None = None) -> int | None:
    import ctypes
    from ctypes import wintypes

    def work(dxva, handle):
        low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        if not dxva.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) or high.value <= low.value:
            return None
        span = high.value - low.value
        if level is not None:
            dxva.SetMonitorBrightness(handle, wintypes.DWORD(low.value + round(span * level / 100)))
            return level
        return round((now.value - low.value) * 100 / span)
    return _each_screen(work)


def brightness() -> int | None:
    """0-100, or None when this screen does not take orders."""
    if _light["way"] == "" and time.monotonic() < _light["until"]:
        return None
    from actions import screen_control
    if not WINDOWS:
        ways = (("linux", screen_control._get_brightness_linux),)
    else:  # the cable first: Windows' own way starts a PowerShell and only knows laptops
        ways = (("ddc", _ddc), ("wmi", screen_control._get_brightness))
    for way, look in ways:
        if _light["way"] not in (None, "", way):
            continue
        try:
            level = look()
        except Exception:
            level = None
        if level is not None and level >= 0:
            _light["way"] = way
            return int(level)
    _light.update(way="", until=time.monotonic() + 600)
    return None


def set_brightness(level: int) -> None:
    from actions import screen_control
    level = max(0, min(100, int(level)))
    {"ddc": _ddc, "wmi": screen_control._set_brightness, "linux": screen_control._set_brightness_linux}.get(
        _light["way"], lambda _level: None)(level)


# ── how it is ────────────────────────────────────────────────────────────────

def load() -> dict:
    """{cpu, memory, disk} in percent and battery {level, charging} or None."""
    import psutil
    battery = getattr(psutil, "sensors_battery", lambda: None)()
    return {"cpu": round(psutil.cpu_percent()), "memory": round(psutil.virtual_memory().percent),
            "disk": round(psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if WINDOWS else "/").percent),
            "battery": battery and {"level": round(battery.percent), "charging": bool(battery.power_plugged)}}


_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"


def in_use(what: str) -> list:
    """Programs that have the ``microphone`` or the ``webcam`` open now. Eris herself is left out."""
    if not WINDOWS:
        return []
    import winreg
    found = []
    for part in ("", r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{_CONSENT}\\{what}{part}") as key:
                for at in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, at)
                    with winreg.OpenKey(key, name) as entry:
                        try:
                            if winreg.QueryValueEx(entry, "LastUsedTimeStop")[0] == 0:
                                if "imageio_ffmpeg" in name:  # hers: core.camera
                                    continue
                                found.append(program_name(name) if part else name.split("_")[0].split(".")[-1])
                        except OSError:
                            continue
        except OSError:
            continue
    return sorted({name for name in found if name != "Eris"})


def press(what: str) -> None:
    """One of the quick buttons."""
    if what == "capture":  # the PC's own tool: he picks the part, and it stays among what was copied
        if WINDOWS:
            os.startfile("ms-screenclip:")
        else:
            subprocess.Popen(["sh", "-c", 'grim -g "$(slurp)" - | wl-copy'])
    elif what == "lock":
        if WINDOWS:
            import ctypes
            ctypes.windll.user32.LockWorkStation()
        else:
            subprocess.Popen(["loginctl", "lock-session"])
    elif what == "desktop":  # the same as Win+D: again, and the windows come back
        if WINDOWS:
            import ctypes
            for key, up in ((0x5B, 0), (0x44, 0), (0x44, 2), (0x5B, 2)):
                ctypes.windll.user32.keybd_event(key, 0, up, 0)
    elif what == "files":
        open_path(Path.home())
    elif what == "settings":
        if WINDOWS:
            os.startfile("ms-settings:")
        else:
            subprocess.Popen(["xdg-open", "settings://"])


def open_path(path) -> None:
    if WINDOWS:
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ── its programs ─────────────────────────────────────────────────────────────

_apps_lock = threading.Lock()
_SKIP = ("uninstall", "desinstalar", "readme", "documentation", "website", "help", "ayuda", "license", "manual", "release notes")


def _linux_apps() -> list:
    found = {}
    for folder in ("/usr/share/applications", str(Path.home() / ".local/share/applications")):
        for file in sorted(Path(folder).glob("*.desktop")):
            try:
                words = dict(line.split("=", 1) for line in file.read_text(encoding="utf-8").splitlines() if "=" in line and line[0] != "#")
            except (OSError, ValueError):
                continue
            if words.get("NoDisplay") != "true" and words.get("Name"):
                found[words["Name"]] = str(file)
    return list(found.items())


def _kept() -> dict:
    from core import safe_json
    kept = safe_json.load(APPS)
    return {"favourites": [a for a in kept.get("favourites", []) if isinstance(a, str)],
            "used": {k: v for k, v in (kept.get("used") or {}).items() if isinstance(v, int)}}


def apps() -> list:
    """[{id, name, favourite}], his favourites first, then what he opens most from here, then by name."""
    if WINDOWS:
        from actions import open_app
        every = open_app._start_apps()
    else:
        every = _linux_apps()
    with _apps_lock:
        kept = _kept()
    seen, found = set(), []
    for name, app in every:
        if name and name.lower() not in seen and not any(word in name.lower() for word in _SKIP):
            seen.add(name.lower())
            found.append({"id": app, "name": name, "favourite": app in kept["favourites"]})
    return sorted(found, key=lambda a: (not a["favourite"], -kept["used"].get(a["id"], 0), a["name"].lower()))


def favourite(app: str) -> None:
    """Put it among the first ones, or take it away from there."""
    from core import safe_json
    with _apps_lock:
        kept = _kept()
        kept["favourites"] = [a for a in kept["favourites"] if a != app] + ([] if app in kept["favourites"] else [app])
        safe_json.save(APPS, kept)


def launch(app: str) -> None:
    from core import safe_json
    if WINDOWS:
        from actions import open_app
        open_app._launch_appid(app)
    else:
        subprocess.Popen(["gtk-launch", Path(app).stem])
    with _apps_lock:
        kept = _kept()
        kept["used"][app] = kept["used"].get(app, 0) + 1
        safe_json.save(APPS, kept)


@_com
def app_picture(app: str):
    """Its icon as a QImage, or None."""
    from PyQt6.QtGui import QIcon, QImage
    if not WINDOWS:
        for line in Path(app).read_text(encoding="utf-8").splitlines():
            if line.startswith("Icon="):
                return QIcon.fromTheme(line[5:]).pixmap(48, 48).toImage()
        return None
    import win32gui
    from win32com.shell import shell, shellcon
    place, _ = shell.SHParseDisplayName("shell:AppsFolder\\" + app, 0)
    _, info = shell.SHGetFileInfo(place, 0, shellcon.SHGFI_PIDL | shellcon.SHGFI_ICON | shellcon.SHGFI_LARGEICON)
    try:
        picture = QImage.fromHICON(info[0])
        return None if picture.isNull() else picture.copy()
    finally:
        win32gui.DestroyIcon(info[0])
