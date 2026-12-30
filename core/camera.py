"""The camera of the PC: one picture that the bar shows, a clip records and Eris looks at.

A camera is one device, so whoever needs it holds it (``hold``/``let_go``): the first one turns it
on, the last one turns it off, and nothing turns it on by itself. ffmpeg opens it by its name in
its own process and gives JPEG pictures, only kept in memory; the last one is ``frame``. Finding the
cameras (``cameras``) does not turn them on. While they talk, Eris sees one picture per turn only
if ``see`` was turned on, which is never remembered: it always starts off.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from core.user_folders import folder as user_folder

WINDOWS = os.name == "nt"
KEPT = Path(__file__).resolve().parents[1] / "data" / "camera.json"
FIRST_WAIT = 6.0        # a camera takes a second or two to give its first picture
FROZEN = 6.0            # no picture for this long: it was unplugged or taken away
EXPOSURE = 0.8          # the first pictures of a camera are dark
FRESH = 2.0             # a picture older than this is not "now"
SEE_FOR = 15 * 60.0     # nobody talked for this long: she stops seeing
_VIDEO_KIND = "{860BB310"
_SIZES = (("-vcodec", "mjpeg", "-video_size", "1920x1080", "-framerate", "30"),
          ("-vcodec", "mjpeg", "-video_size", "1280x720", "-framerate", "30"), ())
_USUAL = {"camera": "", "mirror": True, "timer": True, "mode": "photo", "voice": True, "corner": False}

NONE = "No encuentro ninguna cámara conectada"
NOT_ASKED = "No prendí la cámara: en este mensaje no te lo pidieron. Si hace falta, preguntá antes."
_ASKED_FOR = 300.0      # "¿y ahora?" soon after a look is still about the camera
_ABOUT_IT = re.compile(r"\bmir[aáeé]|\bme ve|\bverme|\bv[eé]s\b|c[aá]mara|webcam|\bcam\b|\bfoto|selfi|\bf[ií]lm|\bgr[aá]b|"
                       r"c[oó]mo (me )?(qued|estoy|luzco|veo)|qu[eé] (tengo|llevo)|\blook\b|see me|picture", re.I)

_LOCK, _KEEPING = threading.RLock(), threading.Lock()
_who: set = set()
_open: "_Camera | None" = None
_why = ""
_listed = ("", [])      # (what is plugged in, the cameras of that moment)
_seen_at = 0.0          # when a turn last had a picture
_looked_at = -_ASKED_FOR
_last = ""              # the last photo or clip
_notifier = None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


def _notify(text: str) -> None:
    if _notifier is not None:
        try:
            _notifier(text)
        except Exception as exc:
            print(f"[ERIS] Camera notice failed: {exc}")


# ── what he chose ────────────────────────────────────────────────────────────

def choices() -> dict:
    from core import safe_json
    try:
        kept = safe_json.load(KEPT, dict)
    except OSError:
        kept = {}
    return {name: kept[name] if isinstance(kept.get(name), type(usual)) else usual for name, usual in _USUAL.items()}


def prefer(name: str, value) -> None:
    choose(**{name: value})


def choose(**changes) -> dict:
    from core import safe_json
    with _KEEPING:  # two options pressed in a row are saved one after the other
        kept = {**choices(), **{name: value for name, value in changes.items() if name in _USUAL}}
        safe_json.save(KEPT, kept)
    return kept


# ── which cameras there are ──────────────────────────────────────────────────

def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _hidden() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _plugged() -> str:
    """Something that changes when a camera is plugged in or out, without touching any."""
    if not WINDOWS:
        return ";".join(sorted(str(p) for p in Path("/sys/class/video4linux").glob("video*")))
    import ctypes
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
    # KSCATEGORY_VIDEO_CAMERA
    kind = Guid(0xE5323777, 0xF976, 0x4F5B, (ctypes.c_ubyte * 8)(0x9B, 0x55, 0xB9, 0x46, 0x99, 0xC4, 0x6E, 0x44))
    manager, size = ctypes.windll.cfgmgr32, wintypes.ULONG()
    if manager.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), ctypes.byref(kind), None, 0):
        return "?"
    names = ctypes.create_unicode_buffer(size.value or 1)
    if manager.CM_Get_Device_Interface_ListW(ctypes.byref(kind), None, names, size, 0):
        return "?"
    return ";".join(sorted(part for part in names[:].split("\0") if part)) or "-"


def _list_windows() -> str:
    done = subprocess.run([_ffmpeg(), "-hide_banner", "-f", "dshow", "-list_devices", "true", "-i", "dummy"], capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=10, creationflags=_hidden())
    return done.stderr.decode("utf-8", "replace")


def _read_list(said: str) -> list:
    """The cameras in what ffmpeg says; the ones another program makes up (OBS...) go last."""
    found, name = [], ""
    for line in said.splitlines():
        device, other = re.search(r'\] "(.+)" \((\w+)\)', line), re.search(r'Alternative name "(.+)"', line)
        if device:
            name = device[1] if device[2] in ("video", "none") else ""
        elif other and name:
            made_up = "@device_sw_" in other[1]
            if not made_up or _VIDEO_KIND in other[1].upper():
                found.append({"id": other[1], "name": name, "real": not made_up})
            name = ""
    return sorted(found, key=lambda camera: not camera["real"])


def _list_linux() -> list:
    found = []
    for where in sorted(Path("/sys/class/video4linux").glob("video*"), key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        try:
            if (where / "index").read_text().strip() != "0":  # a second node of the same camera
                continue
            name = (where / "name").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        found.append({"id": f"/dev/{where.name}", "name": name or where.name, "real": True})
    return found


def cameras(fresh: bool = False) -> list:
    """[{id, name, real}] of the cameras that are connected. None is turned on."""
    global _listed
    plugged = _plugged()
    if fresh or not plugged or plugged != _listed[0]:
        try:
            _listed = (plugged, _read_list(_list_windows()) if WINDOWS else _list_linux())
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"[ERIS] Cameras: {type(exc).__name__}")
            return []
    return [dict(camera) for camera in _listed[1]]


def chosen(found: list | None = None) -> dict | None:
    """The one he picked while it is connected, else the first real one."""
    found = cameras() if found is None else found
    wanted = choices()["camera"]
    return next((c for c in found if c["id"] == wanted), None) or next((c for c in found if c["real"]), None)


# ── the open camera ──────────────────────────────────────────────────────────

def _spawn(argv: list) -> subprocess.Popen:
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_hidden())


def _argv(camera: dict, size: tuple) -> list:
    if WINDOWS:
        source = ["-f", "dshow", "-rtbufsize", "64M", *size, "-i", f"video={camera['id']}"]
    else:
        size = tuple("-input_format" if part == "-vcodec" else part for part in size)
        source = ["-f", "v4l2", *size, "-i", camera["id"]]
    return [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", *source,
            "-an", "-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj420p", "-f", "mjpeg", "-flush_packets", "1", "pipe:1"]


def _reason(said: str) -> str:
    """In words why it did not open."""
    if WINDOWS and _forbidden():
        return "Windows no deja usar la cámara: se activa en Configuración, Privacidad y seguridad, Cámara"
    low = said.lower()
    if "already in use" in low or "busy" in low:
        return "Otro programa está usando la cámara"
    if "permission denied" in low:
        return "El sistema no me deja usar la cámara"
    return "La cámara no da imagen"


def _forbidden() -> bool:
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    for root, where in ((winreg.HKEY_LOCAL_MACHINE, path), (winreg.HKEY_CURRENT_USER, path), (winreg.HKEY_CURRENT_USER, path + r"\NonPackaged")):
        try:
            with winreg.OpenKey(root, where) as key:
                if str(winreg.QueryValueEx(key, "Value")[0]).lower() == "deny":
                    return True
        except OSError:
            continue
    return False


class _Camera:
    """One camera that is on: its last picture, and who wants every one of them."""

    def __init__(self, camera: dict):
        self.camera, self.picture, self.at, self.many = camera, b"", 0.0, 0
        self.takers: list = []
        self.first, self.over = threading.Event(), threading.Event()
        self.why, self._proc, self._said = "", None, b""
        self._began = time.monotonic()
        threading.Thread(target=self._run, daemon=True, name="eris-camera").start()
        threading.Thread(target=self._guard, daemon=True, name="eris-camera-guard").start()

    def _run(self) -> None:
        try:
            for size in _SIZES:
                if self.over.is_set() or self.many:
                    break
                self._said, self._began = b"", time.monotonic()
                self._proc = _spawn(_argv(self.camera, size))
                if self.over.is_set():
                    break
                threading.Thread(target=self._errors, args=(self._proc,), daemon=True).start()
                self._read(self._proc.stdout)
                self._proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError) as exc:
            self._said += str(exc).encode()
        self._kill()
        if not self.over.is_set():  # nobody turned it off
            self.why = "La cámara se desconectó" if self.many else _reason(self._said.decode("utf-8", "replace"))
            self.over.set()
            self.first.set()
            _fell(self)

    def _errors(self, proc) -> None:
        try:
            for line in iter(proc.stderr.readline, b""):
                self._said = (self._said + line)[-2000:]
        except (OSError, ValueError):
            pass

    def _read(self, pipe) -> None:
        held = b""
        while not self.over.is_set():
            piece = pipe.read1(1 << 18)
            if not piece:
                return
            held += piece
            while True:
                end = held.find(b"\xff\xd9")  # inside of a JPEG an FF is always followed by 00
                if end < 0:
                    break
                picture, held = held[held.find(b"\xff\xd8"):end + 2], held[end + 2:]
                if picture.startswith(b"\xff\xd8"):
                    self._take(picture)

    def _take(self, picture: bytes) -> None:
        self.picture, self.at = picture, time.monotonic()
        self.many += 1
        self.first.set()
        for taker in list(self.takers):
            taker(picture)

    def _guard(self) -> None:
        """A camera that stops giving pictures is closed, and so is her sight when nobody talks."""
        while not self.over.wait(1.0):
            now = time.monotonic()
            if now - max(self.at, self._began) > (FROZEN if self.many else FIRST_WAIT):
                self._kill()
            if "see" in _who and now - _seen_at > SEE_FOR:
                see(False)
                _notify("Dejé de verte por la cámara: hace un rato que no hablamos.")

    def _kill(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def close(self) -> None:
        self.over.set()
        self.first.set()
        self._kill()


def _fell(camera: _Camera) -> None:
    """It ended by itself: whoever held it has nothing any more."""
    global _open, _why
    with _LOCK:
        if _open is not camera:
            return
        _open, _why = None, camera.why
        used = set(_who)
        _who.clear()
    for taker in list(camera.takers):
        taker(b"")
    if camera.many and used - {"look"}:  # one that never worked is told by who tried
        _notify(f"{camera.why}.")


def hold(who: str, wait: bool = True) -> str:
    """Turn it on for ``who`` ("page", "clip", "see", "look"); "" or, in words, why it could not be."""
    global _open, _why
    with _LOCK:
        if _open is None:
            camera = chosen()
            if camera is None:
                _why = NONE
                return NONE
            _why, _open = "", _Camera(camera)
        now = _open
        _who.add(who)
    if not wait:
        return ""
    now.first.wait(FIRST_WAIT * len(_SIZES))
    if now.many and not now.over.is_set():
        return ""
    let_go(who)
    return now.why or "La cámara se apagó"


def let_go(who: str) -> None:
    """``who`` does not need it any more; without anyone it goes off."""
    global _open
    with _LOCK:
        _who.discard(who)
        if _who or _open is None:
            return
        gone, _open = _open, None
    gone.close()


def turn_off() -> None:
    """Off for everyone, whatever was using it."""
    global _open
    with _LOCK:
        _who.clear()
        gone, _open = _open, None
    if gone is not None:
        gone.close()
        for taker in list(gone.takers):
            taker(b"")


def switch_to(camera_id: str) -> str:
    """He picked another one: it goes on in the place of the one that is on, if any."""
    global _open
    choose(camera=camera_id)
    with _LOCK:
        if _open is None or _open.camera["id"] == camera_id or "clip" in _who:
            return ""
        gone, camera = _open, chosen()
        gone.close()
        if camera is None:
            _open = None
            _who.clear()
            return NONE
        _open = _Camera(camera)
        now = _open
    now.first.wait(FIRST_WAIT * len(_SIZES))
    return now.why


def state(whole: bool = True) -> dict:
    """For the bar and for her: is it on, for whom, and what there is. Not ``whole``, only the first."""
    with _LOCK:
        now, who = _open, sorted(_who)
    seen = {"on": now is not None, "who": who, "sees": "see" in who}
    if not whole:
        return seen
    found = cameras()
    return {**seen, "ready": bool(now and now.many), "why": "" if now else _why, "cameras": found, "last": _last, "local": only_here(),
            "name": now.camera["name"] if now else (chosen(found) or {}).get("name", "")}


def is_on() -> bool:
    return _open is not None


def frame() -> tuple[int, bytes]:
    """(its number, the JPEG) of the last picture; (0, b"") when there is none of this moment."""
    now = _open
    if now is None or time.monotonic() - now.at > FRESH:
        return 0, b""
    return now.many, now.picture


def take(taker) -> bool:
    """``taker(jpeg)`` gets every picture from now on, and b"" when the camera ends."""
    now = _open
    if now is None:
        return False
    now.takers.append(taker)
    return True


def stop_taking(taker) -> None:
    now = _open
    if now is not None and taker in now.takers:
        now.takers.remove(taker)


# ── photos and what she sees ─────────────────────────────────────────────────

def _changed(jpeg: bytes, wide: int = 0, mirror: bool = False, quality: int = 85) -> bytes:
    import io

    from PIL import Image, ImageOps
    picture = Image.open(io.BytesIO(jpeg)).convert("RGB")
    if wide and picture.width > wide:
        picture = picture.resize((wide, round(picture.height * wide / picture.width)))
    if mirror:
        picture = ImageOps.mirror(picture)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=quality)
    return out.getvalue()


def keep_last(path: str) -> None:
    global _last
    _last = path


def photo() -> dict:
    """Save what the camera shows, turned over like the preview when he has it so."""
    _, jpeg = frame()
    if not jpeg:
        return {"status": "error", "why": _why or "la cámara está apagada"}
    where = user_folder("pictures") / "ERIS"
    path = where / f"foto_{time.strftime('%Y-%m-%d_%H-%M-%S')}.jpg"
    try:
        where.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_changed(jpeg, mirror=True, quality=95) if choices()["mirror"] else jpeg)
    except OSError as exc:
        return {"status": "error", "why": f"no pude guardarla ({exc.strerror or 'error del disco'})"}
    keep_last(str(path))
    return {"status": "saved", "path": str(path)}


def only_here() -> bool:
    """His pictures never leave this PC (Settings)."""
    try:
        from memory.config_manager import load_api_keys
        return (load_api_keys() or {}).get("camera_local_only", False) is True
    except Exception:
        return False


def _ask(jpeg: bytes, question: str) -> tuple:
    parts = [{"text": question}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}}]
    if only_here():
        from core import local_vision
        return local_vision.ask(parts)
    from actions import video_analyzer
    return video_analyzer._gemini_vision(parts)


_LOOK = ("Esta foto la acaba de sacar la cámara de la PC de tu dueño, que te pidió que mires. Contá en español lo que se ve de verdad: "
         "la persona y lo que hace, la ropa, los objetos, el lugar y la luz, y cualquier texto a la vista. No inventes, no digas quién es "
         "ni supongas su edad, su salud o su origen. Seis frases como mucho.")


def spoken_of(text: str) -> bool:
    """Is it about being seen or recorded? Soon after a look, "¿y ahora?" is too."""
    return bool(_ABOUT_IT.search(text) or time.monotonic() - _looked_at < _ASKED_FOR)


def asked_for() -> bool:
    """Did the owner speak of being seen or recorded in the turn that is running? Her own idea, or a
    program that calls her tools, is not enough to turn a camera on."""
    from core import turn_guard
    work = turn_guard.current()
    return work is not None and spoken_of(work.request)


def look(question: str = "") -> dict:
    """One picture of now, in words. Nothing is saved; the camera goes off again if it was off."""
    global _looked_at
    was_on = is_on() and frame()[1]
    why = hold("look")
    if why:
        return {"status": "error", "why": why}
    try:
        if not was_on:
            time.sleep(EXPOSURE)
        _, jpeg = frame()
    finally:
        let_go("look")
    if not jpeg:
        return {"status": "error", "why": "La cámara no da imagen"}
    said, why = _ask(_changed(jpeg, wide=1280), _LOOK + (f"\nTe preguntó: {question}" if question else ""))
    _looked_at = time.monotonic()
    return {"status": "seen", "words": said} if said else {"status": "error", "why": f"Saqué la imagen pero no pude mirarla ({why})"}


def see(on: bool) -> str:
    """She sees one picture each time they talk, until told otherwise; "" or why not."""
    global _seen_at
    if not on:
        let_go("see")
        return ""
    _seen_at = time.monotonic()
    return hold("see")


def for_turn() -> bytes:
    """The picture that goes with what he just said; b"" when she is not seeing him."""
    global _seen_at
    if "see" not in _who:
        return b""
    _seen_at = time.monotonic()
    _, jpeg = frame()
    try:
        return _changed(jpeg, wide=768, quality=80) if jpeg else b""
    except (OSError, ValueError):
        return b""


def note() -> str:
    """For her turn, while the picture only stays on this PC: what the local model saw in it."""
    jpeg = for_turn()
    if not jpeg:
        return ""
    said, _ = _ask(jpeg, _LOOK.replace("Seis frases", "Dos frases"))
    return ("[LO QUE VES POR LA CÁMARA] (tu persona la prendió para que la veas mientras hablan; nombralo solo si viene al caso)\n" + said) if said else ""
