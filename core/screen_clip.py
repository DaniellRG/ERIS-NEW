"""'Eris, grabá': record the screen and the PC's sound only when the owner asks.

Nothing records in the background: ``start`` launches ffmpeg (fixed argv, no
shell) on the primary monitor, ``stop`` ends it, and ffmpeg's own ``-t`` ends it
after ``max_minutes`` (then she says so). The picture is captured and encoded
on the GPU when possible (ddagrab + h264_nvenc), falling back to Media
Foundation and then to the CPU (gdigrab + libx264). The PC's sound is recorded
from the loopback input (``pc_senses.find_loopback``) into a WAV next to it and
both are joined into one MP4 under ``Videos/ERIS Clips`` at stop. A global
Ctrl+Alt+R toggles it. Idea: Capri desktop's clips, on demand only.
"""
from __future__ import annotations

import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Optional

DEFAULT_MINUTES = 10
MAX_MINUTES = 60
STARTUP_CHECK = 1.0        # an encoder that dies this soon is broken: try the next
STOP_WAIT = 15.0
FPS = 30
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
    return Path.home() / "Videos" / "ERIS Clips"


def _spawn(argv: list):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=flags)


def _video_argv(capture: str, encoder: str, out: Path, seconds: float) -> list:
    argv = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y"]
    if capture == "ddagrab":
        argv += ["-f", "lavfi", "-i", f"ddagrab=output_idx=0:framerate={FPS}"]
        if encoder != "h264_nvenc":  # only NVENC takes the GPU frames as they are
            argv += ["-vf", "hwdownload,format=bgra"]
    else:
        argv += ["-f", "gdigrab", "-framerate", str(FPS), "-i", "desktop"]
    if encoder == "h264_nvenc":
        argv += ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]
    elif encoder == "h264_mf":
        argv += ["-c:v", "h264_mf", "-b:v", "8M"]
    else:
        argv += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    argv += ["-pix_fmt", "yuv420p"] if encoder != "h264_nvenc" else []
    return argv + ["-t", str(seconds), str(out)]


class _Sound:
    """The PC's own sound (loopback input) written to a WAV while it records."""

    def __init__(self, path: str):
        import sounddevice as sd
        from actions.pc_senses import find_loopback
        device = find_loopback(sd)
        if device is None:
            raise RuntimeError("no encontré la entrada que graba el sonido de la PC")
        info = sd.query_devices(device)
        rate = int(info.get("default_samplerate") or 48000)
        channels = max(1, min(2, int(info.get("max_input_channels") or 2)))
        self._wav = wave.open(path, "wb")
        self._wav.setnchannels(channels)
        self._wav.setsampwidth(2)
        self._wav.setframerate(rate)
        self._stream = sd.InputStream(device=device, samplerate=rate, channels=channels,
                                      dtype="int16", callback=self._write)
        self._stream.start()

    def _write(self, indata, frames, time_info, status):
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


def _start_sound(path: str):
    return _Sound(path)


def _mux(video: str, wav: Optional[str], out: str) -> bool:
    if not wav:
        return False
    argv = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-i", wav,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", out]
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        done = subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=300, creationflags=flags)
        return done.returncode == 0 and Path(out).exists()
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
    return {"recording": True, "seconds": int(time.time() - cur["started"]),
            "max_minutes": cur["max_minutes"], "encoder": cur["encoder"]}


def start(max_minutes: Optional[float] = None) -> dict:
    """Start recording; ``status`` is recording, already or error (with ``why``)."""
    global _current
    try:
        minutes = int(max_minutes) if max_minutes else DEFAULT_MINUTES
    except (TypeError, ValueError):
        minutes = DEFAULT_MINUTES
    minutes = min(MAX_MINUTES, max(1, minutes))
    with _LOCK:
        if _current is not None:
            return {"status": "already"}
        folder = _clips_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"status": "error", "why": f"no pude crear la carpeta {folder} ({exc})"}
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        final = folder / f"clip_{stamp}.mp4"
        video = folder / f"clip_{stamp}.video.part.mp4"
        wav = folder / f"clip_{stamp}.sound.part.wav"
        proc, used = None, None
        for capture, encoder in _ATTEMPTS:
            try:
                candidate = _spawn(_video_argv(capture, encoder, video, minutes * 60))
            except Exception:
                continue
            time.sleep(STARTUP_CHECK)
            if candidate.poll() is None:
                proc, used = candidate, encoder
                break
        if proc is None:
            _remove(video)
            return {"status": "error", "why": "ffmpeg no pudo grabar la pantalla con ningún codificador"}
        try:
            sound = _start_sound(str(wav))
        except Exception as exc:
            sound, sound_why = None, str(exc)
        else:
            sound_why = ""
        _current = {"proc": proc, "sound": sound, "sound_why": sound_why, "video": video,
                    "wav": wav if sound else None, "final": final, "started": time.time(),
                    "max_minutes": minutes, "encoder": used, "stopping": False}
        cur = _current
    threading.Thread(target=_watch, args=(cur,), daemon=True, name="eris-clip-watch").start()
    return {"status": "recording", "max_minutes": minutes, "encoder": used,
            "sound": sound is not None, "sound_why": sound_why}


def _finish(cur: dict) -> dict:
    """Close the sound, join it to the video, leave one MP4."""
    seconds = int(time.time() - cur["started"])
    if cur["sound"] is not None:
        try:
            cur["sound"].stop()
        except Exception:
            pass
    video, wav, final = cur["video"], cur["wav"], cur["final"]
    has_sound = bool(wav) and _mux(str(video), str(wav), str(final))
    if not has_sound:
        try:
            Path(video).replace(final)
        except OSError as exc:
            return {"status": "error", "why": f"no pude guardar el clip ({exc})"}
    _remove(video)
    _remove(wav)
    return {"status": "saved", "path": str(final), "seconds": seconds, "sound": has_sound}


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
        _current = None
    saved = _finish(cur)
    if saved["status"] == "saved":
        _notify(f"Dejé de grabar: llegué al máximo de {cur['max_minutes']} min. "
                f"Guardé el clip en {saved['path']}.")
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
    return _finish(cur)


def toggle() -> str:
    """Start or stop (the shortcut, and 'grabá'/'listo' said twice)."""
    if status()["recording"]:
        saved = stop()
        if saved["status"] == "saved":
            return f"Guardé el clip ({saved['seconds']} s) en {saved['path']}."
        return f"No pude guardar el clip: {saved.get('why', 'error')}."
    started = start()
    if started["status"] == "recording":
        extra = "" if started["sound"] else " (sin sonido de la PC)"
        return f"Grabando la pantalla{extra}. Volvé a apretar Ctrl+Alt+R para parar."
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
    import ctypes
    from ctypes import wintypes

    def loop():
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, HOTKEY_ID, HOTKEY_MODS, HOTKEY_VK):
            print("[ERIS] Clip shortcut Ctrl+Alt+R is taken by another program.")
            return
        try:
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:  # WM_HOTKEY
                    _on_hotkey()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

    threading.Thread(target=loop, daemon=True, name="eris-clip-hotkey").start()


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
