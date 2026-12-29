"""'Eris, grabá': record the screen and the PC's sound only when the owner asks.

Nothing records in the background: ``start`` launches ffmpeg (fixed argv, no
shell) on the primary monitor, ``stop`` ends it, and ffmpeg's own ``-t`` ends it
after ``max_minutes`` (then she says so). The picture is captured and encoded
on the GPU when possible (ddagrab + h264_nvenc), falling back to Media
Foundation and then to the CPU (gdigrab + libx264). The PC's sound is recorded
from the loopback input (``pc_senses.find_loopback``) into a WAV next to it and
both are joined into one MP4 under ``Videos/ERIS Clips`` at stop. There are three
ways (``MODES``): the screen; a game, at 60 pictures a second, with his voice on
its own track and his camera in a corner if he wants; and only his camera
(``core.camera``), whose pictures arrive through ffmpeg's stdin. A global
Ctrl+Alt+R toggles it. Idea: Capri desktop's clips, on demand only.
"""
from __future__ import annotations

import queue
import re
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Optional

from core.user_folders import folder as user_folder

DEFAULT_MINUTES = 10
MAX_MINUTES = 60
STARTUP_CHECK = 1.0        # an encoder that dies this soon is broken: try the next
STOP_WAIT = 15.0
FPS = 30
MODES = {"screen": "clip", "game": "juego", "camera": "camara"}  # and how its files begin
HOTKEY_ID = 0xE215
HOTKEY_MODS = 0x0001 | 0x0002 | 0x4000   # MOD_ALT | MOD_CONTROL | MOD_NOREPEAT
HOTKEY_VK = ord("R")

# (capture, encoder) in order of preference
_ATTEMPTS = (("ddagrab", "h264_nvenc"), ("ddagrab", "h264_mf"), ("gdigrab", "libx264"))

_LOCK = threading.Lock()
_current: Optional[dict] = None
_notifier = None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


def _notify(text: str) -> None:
    try:
        if _notifier is not None:
            _notifier(text)
        else:
            print(f"[ERIS] {text}")
    except Exception as exc:
        print(f"[ERIS] Clip notice failed: {exc}")


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def _ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _clips_dir() -> Path:
    return user_folder("videos") / "ERIS Clips"


def _spawn(argv: list):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags)


def _corner_wide() -> int:
    """How wide the camera is over a game: a bit more than a fifth of the screen."""
    try:
        import ctypes
        wide = ctypes.windll.user32.GetSystemMetrics(0)
    except (AttributeError, OSError):
        wide = 1920
    return max(240, wide * 22 // 100 // 2 * 2)


def _video_argv(capture: str, encoder: str, out: Path, seconds: float, *, fps: int = FPS, camera: bool = False,
                mirror: bool = False) -> list:
    """ffmpeg for one try. The pictures of the camera, when it is in, arrive through its stdin."""
    argv = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
    flip = "hflip," if mirror else ""
    if capture == "ddagrab":
        argv += ["-f", "lavfi", "-i", f"ddagrab=output_idx=0:framerate={fps}"]
    elif capture == "gdigrab":
        argv += ["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]
    if camera:
        argv += ["-f", "mjpeg", "-use_wallclock_as_timestamps", "1", "-thread_queue_size", "64", "-i", "pipe:0"]
    down = "hwdownload,format=bgra"
    if capture == "camera":
        argv += ["-vf", f"{flip}fps={fps},scale=out_range=tv,format=yuv420p"]
    elif camera:
        screen = (down + "," if capture == "ddagrab" else "") + "format=yuv420p"
        argv += ["-filter_complex", f"[0:v]{screen}[s];[1:v]{flip}scale={_corner_wide()}:-2:out_range=tv,format=yuv420p[c];"
                                    f"[s][c]overlay=W-w-24:H-h-24:eof_action=endall,fps={fps}[v]", "-map", "[v]"]
    elif capture == "ddagrab" and encoder != "h264_nvenc":  # only NVENC takes the GPU frames as they are
        argv += ["-vf", down]
    if encoder == "h264_nvenc":
        argv += ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]
    elif encoder == "h264_mf":
        argv += ["-c:v", "h264_mf", "-b:v", "8M" if fps <= 30 else "14M"]
    else:
        argv += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    argv += ["-pix_fmt", "yuv420p"] if encoder != "h264_nvenc" else []
    return argv + ["-t", str(seconds), str(out)]


class _Feed:
    """Hands the pictures of the camera to ffmpeg; one that is late is dropped, nobody waits for it."""

    def __init__(self, proc):
        from core import camera
        self._proc, self._waiting = proc, queue.Queue(maxsize=8)
        self._writer = threading.Thread(target=self._write, daemon=True, name="eris-clip-camera")
        self._writer.start()
        if not camera.take(self._put):
            self._put(b"")

    def _put(self, picture: bytes) -> None:
        try:
            self._waiting.put_nowait(picture)
        except queue.Full:
            if not picture:  # the end cannot be lost
                self._waiting.get_nowait()
                self._waiting.put_nowait(picture)

    def _write(self) -> None:
        try:
            while picture := self._waiting.get():
                self._proc.stdin.write(picture)
                self._proc.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            self._proc.stdin.close()  # without more pictures ffmpeg closes the file properly
        except (OSError, ValueError):
            pass

    def stop(self) -> None:
        from core import camera
        camera.stop_taking(self._put)
        self._put(b"")


class _Sound:
    """One input (the PC's own sound, or his microphone) written to a WAV while it records."""

    def __init__(self, path: str, device: int):
        import sounddevice as sd
        info = sd.query_devices(device)
        rate = int(info.get("default_samplerate") or 48000)
        channels = max(1, min(2, int(info.get("max_input_channels") or 2)))
        self.path, self.began, self._rate = path, 0.0, rate
        self._wav = wave.open(path, "wb")
        self._wav.setnchannels(channels)
        self._wav.setsampwidth(2)
        self._wav.setframerate(rate)
        try:
            self._stream = sd.InputStream(device=device, samplerate=rate, channels=channels,
                                          dtype="int16", callback=self._write)
            self._stream.start()
        except Exception:
            self._wav.close()
            _remove(path)
            raise

    def _write(self, indata, frames, time_info, status):
        if not self.began:
            self.began = time.time() - frames / self._rate
        try:
            self._wav.writeframes(bytes(indata))
        except Exception:
            pass

    def stop(self) -> None:
        try:
            self._stream.stop()
            self._stream.close()
        finally:
            self._wav.close()


def _voice_device(sd) -> Optional[int]:
    """His microphone: the one Eris hears him through, else the one Windows uses."""
    from core import mic_source
    source = mic_source.active()
    name = (source.name if source else "") or str(_config().get("mic_device_name") or "")
    apis = [a.get("name", "") for a in sd.query_hostapis()]
    order = ("Windows WASAPI", "Windows DirectSound", "MME")  # WDM-KS would take it away from her
    found = [(order.index(apis[d["hostapi"]]), i) for i, d in enumerate(sd.query_devices())
             if name and d.get("max_input_channels", 0) > 0 and apis[d["hostapi"]] in order
             and (d["name"].startswith(name[:30]) or name.startswith(d["name"][:30]))]
    if found:
        return min(found)[1]
    usual = sd.default.device[0]
    return usual if isinstance(usual, int) and usual >= 0 else None


def _start_sound(path: str, kind: str = "pc"):
    import sounddevice as sd
    if kind == "voice":
        device, missing = _voice_device(sd), "no encontré tu micrófono"
    else:
        from actions.pc_senses import find_loopback
        device, missing = find_loopback(sd), "no encontré la entrada que graba el sonido de la PC"
    if device is None:
        raise RuntimeError(missing)
    return _Sound(path, device)


def _run(argv: list, limit: float):
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=limit,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _length(video) -> float:
    """How many seconds the video lasts; 0.0 when it cannot be told."""
    try:
        said = _run([_ffmpeg(), "-hide_banner", "-i", str(video)], 30).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 0.0
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", said)
    return int(found[1]) * 3600 + int(found[2]) * 60 + float(found[3]) if found else 0.0


def _mux(video: str, sounds: list, out: str) -> bool:
    """Join them in one MP4. ``sounds`` is [(wav, seconds it began before the video, its name)]; with two,
    the first track has both and each one also goes on its own, to be edited apart."""
    if not sounds:
        return False
    argv = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", video]
    for wav, early, _ in sounds:
        argv += ["-ss", f"{early:.3f}"] if early > 0 else ["-itsoffset", f"{-early:.3f}"]
        argv += ["-i", wav]
    if len(sounds) > 1:
        inputs = "".join(f"[{at}:a]" for at in range(1, len(sounds) + 1))
        argv += ["-filter_complex", f"{inputs}amix=inputs={len(sounds)}:normalize=0,alimiter=limit=0.95[all]", "-map", "0:v", "-map", "[all]"]
        for at, (_, _, name) in enumerate(sounds, 1):
            argv += ["-map", f"{at}:a", f"-metadata:s:a:{at}", f"title={name}", f"-metadata:s:a:{at}", f"handler_name={name}"]
        argv += ["-metadata:s:a:0", "title=Todo", "-metadata:s:a:0", "handler_name=Todo", "-disposition:a", "0", "-disposition:a:0", "default"]
    else:
        argv += ["-map", "0:v", "-map", "1:a"]
    argv += ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", out]
    try:
        return _run(argv, 300).returncode == 0 and Path(out).exists()
    except Exception:
        return False


def _remove(path) -> None:
    try:
        Path(path).unlink()
    except (FileNotFoundError, TypeError):
        pass
    except OSError:
        pass


def status() -> dict:
    with _LOCK:
        cur = _current
    if cur is None:
        return {"recording": False}
    return {"recording": True, "seconds": int(time.time() - cur["started"]), "mode": cur["mode"], "camera": cur["camera"],
            "max_minutes": cur["max_minutes"], "encoder": cur["encoder"]}


def _begin_video(video: Path, seconds: float, fps: int, with_camera: bool, only_camera: bool, mirror: bool):
    """(process, its feed, encoder) of the first way of recording that works on this PC, or None."""
    if only_camera:
        attempts = tuple(("camera", encoder) for encoder in ("h264_nvenc", "h264_mf", "libx264"))
    else:
        attempts = _ATTEMPTS
    for capture, encoder in attempts:
        feed = None
        try:
            proc = _spawn(_video_argv(capture, encoder, video, seconds, fps=fps, camera=with_camera, mirror=mirror))
            feed = _Feed(proc) if with_camera else None
        except Exception:
            continue
        time.sleep(STARTUP_CHECK)
        if proc.poll() is None:
            return proc, feed, encoder
        if feed:
            feed.stop()
    return None


def _let_camera_go(used: bool) -> None:
    if used:
        from core import camera
        camera.let_go("clip")


def start(max_minutes: Optional[float] = None, mode: str = "screen", voice: Optional[bool] = None,
          corner: bool = False) -> dict:
    """Start recording; ``status`` is recording, already or error (with ``why``). ``mode``: screen (with the
    sound of the PC), game (60 pictures a second, his voice apart, his camera in a ``corner`` if asked) or
    camera (only him, with his voice). ``missing`` says what could not go in."""
    global _current
    try:
        minutes = int(max_minutes) if max_minutes else DEFAULT_MINUTES
    except (TypeError, ValueError):
        minutes = DEFAULT_MINUTES
    minutes = min(MAX_MINUTES, max(1, minutes))
    mode = mode if mode in MODES else "screen"
    voice = mode != "screen" if voice is None else voice
    only_camera, missing = mode == "camera", []
    if status()["recording"]:
        return {"status": "already"}
    with_camera = only_camera or (corner and mode == "game")
    if with_camera:  # it may take some seconds to open
        from core import camera
        why = camera.hold("clip")
        if why and only_camera:
            return {"status": "error", "why": why}
        if why:
            missing.append(f"sin tu cámara ({why[0].lower() + why[1:]})")
            with_camera = False
    with _LOCK:
        if _current is not None:
            return {"status": "already"}
        folder = _clips_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            _let_camera_go(with_camera)
            return {"status": "error", "why": f"no pude crear la carpeta {folder} ({exc})"}
        name = f"{MODES[mode]}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
        video = folder / f"{name}.video.part.mp4"
        sounds, sound_why = [], ""
        kinds = ([] if only_camera else [("pc", "Juego" if mode == "game" else "PC")]) + ([("voice", "Tu voz")] if voice else [])
        for kind, title in kinds:  # before the picture: what they have too early is cut at the end
            wav = folder / f"{name}.{kind}.part.wav"
            try:
                sounds.append((_start_sound(str(wav), kind), wav, title, kind))
            except Exception as exc:
                missing.append(f"sin {'el sonido de la PC' if kind == 'pc' else 'tu voz'} ({exc})")
                sound_why = sound_why or str(exc)
        mirror = False
        if with_camera:
            from core import camera
            mirror = camera.choices()["mirror"]
        begun = _begin_video(video, minutes * 60, 60 if mode == "game" else FPS, with_camera, only_camera, mirror)
        if begun is None:
            for sound, wav, _, _ in sounds:
                _quietly(sound.stop)
                _remove(wav)
            _remove(video)
            _let_camera_go(with_camera)
            return {"status": "error", "why": "ffmpeg no pudo grabar con ningún codificador"}
        proc, feed, used = begun
        _current = {"proc": proc, "feed": feed, "sounds": sounds, "video": video, "final": folder / f"{name}.mp4",
                    "started": time.time(), "max_minutes": minutes, "encoder": used, "mode": mode, "camera": with_camera, "stopping": False}
        cur = _current
    threading.Thread(target=_watch, args=(cur,), daemon=True, name="eris-clip-watch").start()
    return {"status": "recording", "max_minutes": minutes, "encoder": used, "mode": mode, "camera": with_camera,
            "sound": bool(sounds), "sound_why": sound_why, "missing": missing}


def _quietly(do) -> None:
    try:
        do()
    except Exception:
        pass


def _finish(cur: dict) -> dict:
    """Close the sounds, join them to the video on time, leave one MP4."""
    seconds = int(cur["ended"] - cur["started"])
    for sound, _, _, _ in cur["sounds"]:
        _quietly(sound.stop)
    _let_camera_go(cur["camera"])
    video, final, joined = cur["video"], cur["final"], []
    if cur["sounds"]:
        lasted = _length(video)
        began = cur["ended"] - lasted if lasted else cur["started"]  # of its first picture
        for sound, wav, title, _ in cur["sounds"]:
            if sound.began:  # an input that never gave a sound has nothing to join
                joined.append((str(wav), began - sound.began, title))
    has_sound = bool(joined) and _mux(str(video), joined, str(final))
    if not has_sound:
        try:
            Path(video).replace(final)
        except OSError as exc:
            return {"status": "error", "why": f"no pude guardar el clip ({exc})"}
    _remove(video)
    for _, wav, _, _ in cur["sounds"]:
        _remove(wav)
    from core import camera
    camera.keep_last(str(final))
    return {"status": "saved", "path": str(final), "seconds": seconds, "sound": has_sound, "tracks": len(joined) if has_sound else 0}


def _watch(cur: dict) -> None:
    """ffmpeg reached its maximum time by itself: save and tell him."""
    try:
        cur["proc"].wait()
    except Exception:
        return
    global _current
    with _LOCK:
        if cur["stopping"] or _current is not cur:
            return
        cur["stopping"] = True
        cur["ended"] = time.time()
        _current = None
    if cur["feed"]:
        cur["feed"].stop()
    saved = _finish(cur)
    if saved["status"] == "saved":
        whole = cur["proc"].poll() == 0 and (not cur["camera"] or cur["ended"] - cur["started"] > cur["max_minutes"] * 60 - 5)
        why = f"llegué al máximo de {cur['max_minutes']} min" if whole else "se cortó la imagen"
        _notify(f"Dejé de grabar: {why}. Guardé el clip en {saved['path']}.")
    else:
        _notify(f"Dejé de grabar, pero {saved['why']}.")


def stop() -> dict:
    """Stop the recording and save it; ``status`` is saved, not_recording or error."""
    global _current
    with _LOCK:
        cur = _current
        if cur is None:
            return {"status": "not_recording"}
        cur["stopping"] = True
        _current = None
    proc = cur["proc"]
    if cur["feed"]:
        cur["feed"].stop()
    else:
        try:
            proc.stdin.write(b"q")  # ffmpeg closes the file properly
            proc.stdin.flush()
        except Exception:
            pass
    try:
        proc.wait(timeout=STOP_WAIT)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    cur["ended"] = time.time()  # it takes pictures until it goes: measured, 0 to 20 ms from the last one
    return _finish(cur)


def as_chosen() -> dict:
    """How the shortcut records: the screen, or a game when that is what he left chosen in the bar."""
    from core import camera
    kept = camera.choices()
    return {"mode": "game", "voice": kept["voice"], "corner": kept["corner"]} if kept["mode"] == "game" else {"mode": "screen"}


def told(started: dict) -> str:
    """What is being recorded, and what could not go in."""
    what = {"screen": "Grabando la pantalla", "game": "Grabando el juego", "camera": "Grabándote con la cámara"}[started["mode"]]
    return ", ".join([what, *started["missing"]])


def toggle() -> str:
    """Start or stop (the shortcut, and 'grabá'/'listo' said twice)."""
    if status()["recording"]:
        saved = stop()
        if saved["status"] == "saved":
            return f"Guardé el clip ({saved['seconds']} s) en {saved['path']}."
        return f"No pude guardar el clip: {saved.get('why', 'error')}."
    started = start(**as_chosen())
    if started["status"] == "recording":
        return f"{told(started)}. Volvé a apretar Ctrl+Alt+R para parar."
    return f"No pude grabar: {started.get('why', 'error')}."


# ── the global shortcut (Ctrl+Alt+R) ──

def _on_hotkey() -> None:
    def run():
        message = toggle()
        if message.startswith("Grabando"):
            print(f"[ERIS] {message}")  # spoken, it would be in the clip
        else:
            _notify(message)
    threading.Thread(target=run, daemon=True, name="eris-clip-toggle").start()


def _register_hotkey_thread() -> None:
    from core import hotkeys
    hotkeys.register(HOTKEY_ID, HOTKEY_MODS, HOTKEY_VK, _on_hotkey, name="Ctrl+Alt+R")


def start_hotkey() -> bool:
    """Register Ctrl+Alt+R unless ``clip_hotkey_enabled`` is false (Windows only)."""
    import os
    if os.name != "nt" or _config().get("clip_hotkey_enabled", True) is False:
        return False
    _register_hotkey_thread()
    return True


def _reset() -> None:
    """Tests: drop any recording without saving."""
    global _current
    with _LOCK:
        cur, _current = _current, None
    if cur is not None:
        cur["stopping"] = True
        try:
            cur["proc"].terminate()
        except Exception:
            pass
