"""'Eris, grabá': she records the screen only when asked, until told to stop."""
import threading
import time
from pathlib import Path

import pytest

from core import screen_clip as sc


class FakeProc:
    """An ffmpeg process: exits at once (broken encoder) or runs until 'q'."""

    def __init__(self, argv, broken=False):
        self.argv = argv
        self.code = 1 if broken else None
        self.stdin = self
        self.got = b""
        self._done = threading.Event()
        if broken:
            self._done.set()
        else:
            Path(argv[-1]).write_bytes(b"video")

    def poll(self):
        return self.code

    def write(self, data):
        self.got += data
        self.code = 0
        self._done.set()

    def flush(self):
        pass

    def close(self):
        pass

    def wait(self, timeout=None):
        if not self._done.wait(timeout):
            raise TimeoutError
        return self.code

    def terminate(self):
        self.code = -1
        self._done.set()

    def finish(self):  # ffmpeg reached -t by itself
        self.code = 0
        self._done.set()


@pytest.fixture
def rec(tmp_path, monkeypatch):
    procs, told, sounds = [], [], []
    broken = set()

    def spawn(argv):
        encoder = argv[argv.index("-c:v") + 1]
        proc = FakeProc(argv, broken=encoder in broken)
        procs.append(proc)
        return proc

    class Sound:
        def __init__(self, path):
            self.path = path
            Path(path).write_bytes(b"wav")
            sounds.append(self)
            self.stopped = False

        def stop(self):
            self.stopped = True

    def mux(video, wav, out):
        Path(out).write_bytes(Path(video).read_bytes() + (Path(wav).read_bytes() if wav else b""))
        return True

    monkeypatch.setattr(sc, "_spawn", spawn)
    monkeypatch.setattr(sc, "_start_sound", lambda path: Sound(path))
    monkeypatch.setattr(sc, "_mux", mux)
    monkeypatch.setattr(sc, "_clips_dir", lambda: tmp_path / "ERIS Clips")
    monkeypatch.setattr(sc, "STARTUP_CHECK", 0.01)
    monkeypatch.setattr(sc, "_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(sc, "_notify", lambda text: told.append(text))
    yield {"procs": procs, "told": told, "sounds": sounds, "broken": broken, "dir": tmp_path / "ERIS Clips"}
    sc._reset()


def test_start_then_stop_saves_one_clip_with_the_pc_sound(rec):
    started = sc.start()
    assert started["status"] == "recording"
    assert sc.status()["recording"] is True
    saved = sc.stop()
    assert saved["status"] == "saved"
    clip = Path(saved["path"])
    assert clip.parent == rec["dir"] and clip.suffix == ".mp4"
    assert clip.read_bytes() == b"videowav"
    assert rec["procs"][0].got == b"q"  # ffmpeg asked to finish its file
    assert rec["sounds"][0].stopped
    assert [p.name for p in rec["dir"].iterdir()] == [clip.name]  # no leftovers
    assert sc.status()["recording"] is False


def test_it_uses_the_gpu_capture_and_encoder_first(rec):
    sc.start()
    argv = rec["procs"][0].argv
    assert "ddagrab" in " ".join(argv) and argv[argv.index("-c:v") + 1] == "h264_nvenc"
    assert "-t" in argv  # ffmpeg itself stops at the maximum time


def test_a_broken_encoder_falls_back_to_the_next(rec):
    rec["broken"].add("h264_nvenc")
    assert sc.start()["status"] == "recording"
    encoders = [p.argv[p.argv.index("-c:v") + 1] for p in rec["procs"]]
    assert encoders[:2] == ["h264_nvenc", "h264_mf"]


def test_when_nothing_can_record_she_says_so(rec):
    rec["broken"].update({"h264_nvenc", "h264_mf", "libx264"})
    out = sc.start()
    assert out["status"] == "error"
    assert sc.status()["recording"] is False
    assert not rec["sounds"] or rec["sounds"][0].stopped


def test_only_one_recording_at_a_time(rec):
    sc.start()
    assert sc.start()["status"] == "already"
    assert len(rec["procs"]) == 1


def test_stop_without_a_recording(rec):
    assert sc.stop()["status"] == "not_recording"


def test_the_maximum_time_ends_it_and_she_tells_him(rec, monkeypatch):
    sc.start(max_minutes=1)
    rec["procs"][0].finish()  # ffmpeg hit -t
    deadline = time.time() + 3
    while not rec["told"] and time.time() < deadline:
        time.sleep(0.02)
    assert rec["told"] and "máximo" in rec["told"][0]
    assert sc.status()["recording"] is False
    assert len(list(rec["dir"].glob("*.mp4"))) == 1


def test_without_the_pc_sound_the_clip_is_saved_silent(rec, monkeypatch):
    def no_sound(path):
        raise RuntimeError("no encontré la mezcla estéreo")
    monkeypatch.setattr(sc, "_start_sound", no_sound)
    assert sc.start()["status"] == "recording"
    saved = sc.stop()
    assert saved["status"] == "saved" and saved["sound"] is False
    assert Path(saved["path"]).read_bytes() == b"video"


def test_a_failed_mux_keeps_the_video(rec, monkeypatch):
    monkeypatch.setattr(sc, "_mux", lambda video, wav, out: False)
    sc.start()
    saved = sc.stop()
    assert saved["status"] == "saved" and Path(saved["path"]).read_bytes() == b"video"


def test_toggle_starts_then_stops(rec):
    assert "Grabando" in sc.toggle()
    assert "Guardé" in sc.toggle()


def test_the_tool_answers_in_her_words(rec):
    from actions.screen_clip import screen_clip
    assert "Grabando" in screen_clip({"action": "start"})
    assert "grabando" in screen_clip({"action": "status"}).lower()
    out = screen_clip({"action": "stop"})
    assert "Guardé" in out and "ERIS Clips" in out
    assert "No estoy grabando" in screen_clip({"action": "stop"})


def test_the_maximum_is_clamped(rec):
    sc.start(max_minutes=10_000)
    argv = rec["procs"][0].argv
    assert float(argv[argv.index("-t") + 1]) == sc.MAX_MINUTES * 60


def test_the_tool_is_registered_and_declared():
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    assert "screen_clip" in get_all_tool_names()
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "screen_clip")
    assert "grab" in decl["description"].lower() and "clip" in decl["description"].lower()


# ── the shortcut ──

def test_the_shortcut_toggles_on_a_worker_thread(monkeypatch):
    calls = []
    monkeypatch.setattr(sc, "toggle", lambda: calls.append(threading.current_thread().name) or "ok")
    sc._on_hotkey()
    deadline = time.time() + 2
    while not calls and time.time() < deadline:
        time.sleep(0.01)
    assert calls and calls[0] != threading.current_thread().name


def test_the_shortcut_can_be_turned_off(monkeypatch):
    registered = []
    monkeypatch.setattr(sc, "_config", lambda: {"clip_hotkey_enabled": False})
    monkeypatch.setattr(sc, "_register_hotkey_thread", lambda: registered.append(True))
    assert sc.start_hotkey() is False
    assert registered == []


def test_the_shortcut_is_ctrl_alt_r():
    assert sc.HOTKEY_MODS & 0x0002 and sc.HOTKEY_MODS & 0x0001  # MOD_CONTROL | MOD_ALT
    assert sc.HOTKEY_VK == ord("R")
