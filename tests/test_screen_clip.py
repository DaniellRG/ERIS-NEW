"""'Eris, grabá': she records the screen only when asked, until told to stop."""
import threading
import time
from pathlib import Path

import pytest

from core import camera, screen_clip as sc


class FakeProc:
    """An ffmpeg process: exits at once (broken encoder) or runs until 'q'."""

    def __init__(self, argv, broken=False):
        self.argv = argv
        self.code = 1 if broken else None
        self.stdin = self
        self.got, self.closed = b"", False
        self._done = threading.Event()
        if broken:
            self._done.set()
        else:
            Path(argv[-1]).write_bytes(b"video")

    def poll(self):
        return self.code

    def write(self, data):
        self.got += data
        if data == b"q":
            self.code = 0
            self._done.set()

    def flush(self):
        pass

    def close(self):  # the camera has no more pictures
        self.closed = True
        self.code = 0
        self._done.set()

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
    procs, told, sounds, joined = [], [], [], []
    broken = set()

    def spawn(argv):
        encoder = argv[argv.index("-c:v") + 1]
        proc = FakeProc(argv, broken=encoder in broken)
        procs.append(proc)
        return proc

    class Sound:
        def __init__(self, path, kind):
            self.path, self.kind, self.began = path, kind, time.time()
            Path(path).write_bytes(b"wav" if kind == "pc" else b"voz")
            sounds.append(self)
            self.stopped = False

        def stop(self):
            self.stopped = True

    def mux(video, parts, out):
        if not parts:
            return False
        joined.append(parts)
        Path(out).write_bytes(Path(video).read_bytes() + b"".join(Path(wav).read_bytes() for wav, _, _ in parts))
        return True

    monkeypatch.setattr(sc, "_spawn", spawn)
    monkeypatch.setattr(sc, "_start_sound", lambda path, kind="pc": Sound(path, kind))
    monkeypatch.setattr(sc, "_length", lambda video: 2.0)
    monkeypatch.setattr(camera, "KEPT", tmp_path / "camera.json")
    monkeypatch.setattr(camera, "keep_last", lambda path: None)
    monkeypatch.setattr(sc, "_mux", mux)
    monkeypatch.setattr(sc, "_clips_dir", lambda: tmp_path / "ERIS Clips")
    monkeypatch.setattr(sc, "STARTUP_CHECK", 0.01)
    monkeypatch.setattr(sc, "_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(sc, "_notify", lambda text: told.append(text))
    yield {"procs": procs, "told": told, "sounds": sounds, "broken": broken, "joined": joined, "dir": tmp_path / "ERIS Clips"}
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
    def no_sound(path, kind):
        raise RuntimeError("no encontré la mezcla estéreo")
    monkeypatch.setattr(sc, "_start_sound", no_sound)
    assert sc.start()["status"] == "recording"
    saved = sc.stop()
    assert saved["status"] == "saved" and saved["sound"] is False
    assert Path(saved["path"]).read_bytes() == b"video"


def test_a_failed_mux_keeps_the_video(rec, monkeypatch):
    monkeypatch.setattr(sc, "_mux", lambda video, parts, out: False)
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


# ── the three ways of recording ──

@pytest.fixture
def eye(monkeypatch):
    """A camera that is on without any camera."""
    did = {"why": "", "takers": [], "held": []}
    monkeypatch.setattr(camera, "hold", lambda who: did["held"].append(who) or did["why"])
    monkeypatch.setattr(camera, "let_go", lambda who: did["held"].remove(who) if who in did["held"] else None)
    monkeypatch.setattr(camera, "take", lambda taker: did["takers"].append(taker) or True)
    monkeypatch.setattr(camera, "stop_taking", lambda taker: did["takers"].remove(taker))
    return did


def words(proc):
    return " ".join(proc.argv)


def until(done, seconds=3):
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.01)
    assert done()


def test_the_screen_is_recorded_as_always(rec):
    started = sc.start()
    assert "framerate=30" in words(rec["procs"][0]) and [s.kind for s in rec["sounds"]] == ["pc"]
    assert started["mode"] == "screen" and sc.told(started) == "Grabando la pantalla"


def test_a_game_has_sixty_pictures_and_his_voice_apart(rec, eye):
    started = sc.start(mode="game")
    assert "framerate=60" in words(rec["procs"][0]) and "overlay" not in words(rec["procs"][0]) and not eye["held"]
    saved = sc.stop()
    assert [title for _, _, title in rec["joined"][0]] == ["Juego", "Tu voz"] and saved["tracks"] == 2
    assert Path(saved["path"]).name.startswith("juego_") and started["missing"] == []
    assert len(list(rec["dir"].iterdir())) == 1
    sc.start(mode="game", voice=False)
    assert [s.kind for s in rec["sounds"]][-1] == "pc" and len(rec["sounds"]) == 3


def test_his_camera_goes_in_the_corner_of_a_game_only_when_asked(rec, eye):
    sc.start(mode="game", corner=True)
    assert "overlay=W-w-24:H-h-24" in words(rec["procs"][0]) and "hflip" in words(rec["procs"][0]) and eye["held"] == ["clip"]
    eye["takers"][0](b"foto")
    until(lambda: rec["procs"][0].got == b"foto")
    sc.stop()
    assert rec["procs"][0].got == b"foto" and rec["procs"][0].closed and not eye["held"] and not eye["takers"]


def test_a_game_is_recorded_without_a_camera_that_does_not_open(rec, eye):
    eye["why"] = "Otro programa está usando la cámara"
    started = sc.start(mode="game", corner=True)
    assert started["status"] == "recording" and "overlay" not in words(rec["procs"][0])
    assert sc.told(started) == "Grabando el juego, sin tu cámara (otro programa está usando la cámara)"


def test_only_him_with_his_voice(rec, eye):
    camera.choose(mirror=False)
    sc.start(mode="camera")
    argv = words(rec["procs"][0])
    assert "ddagrab" not in argv and "pipe:0" in argv and "hflip" not in argv and [s.kind for s in rec["sounds"]] == ["voice"]
    saved = sc.stop()
    assert Path(saved["path"]).name.startswith("camara_") and not eye["held"]


def test_without_a_camera_there_is_no_video_of_him(rec, eye):
    eye["why"] = camera.NONE
    assert sc.start(mode="camera") == {"status": "error", "why": camera.NONE}
    assert not rec["procs"] and not rec["sounds"] and not sc.status()["recording"]


def test_an_unplugged_camera_ends_the_video_and_it_is_kept(rec, eye):
    sc.start(mode="camera")
    eye["takers"][0](b"")
    until(lambda: rec["told"])
    assert "se cortó la imagen" in rec["told"][0] and not sc.status()["recording"] and not eye["held"]
    assert len(list(rec["dir"].glob("camara_*.mp4"))) == 1


def test_when_nothing_records_the_camera_is_let_go(rec, eye):
    rec["broken"].update({"h264_nvenc", "h264_mf", "libx264"})
    assert sc.start(mode="game", corner=True)["status"] == "error"
    assert not eye["held"] and all(s.stopped for s in rec["sounds"]) and not list(rec["dir"].iterdir())


def test_the_sound_that_began_before_the_picture_is_cut(rec):
    sc.start()
    rec["sounds"][0].began = time.time() - 3.5
    sc.stop()
    (_, early, _), = rec["joined"][0]
    assert 1.4 < early < 1.8  # the video lasts 2 s


def test_an_input_that_never_sounded_is_not_joined(rec):
    sc.start(mode="game")
    rec["sounds"][1].began = 0.0
    saved = sc.stop()
    assert saved["tracks"] == 1 and len(list(rec["dir"].iterdir())) == 1


def test_the_shortcut_records_a_game_when_that_is_chosen_but_never_turns_the_camera_on_for_a_video(rec, eye):
    for mode, corner, wanted in (("photo", True, "screen"), ("video", True, "screen"), ("game", False, "game")):
        camera.choose(mode=mode, corner=corner)
        assert sc.toggle().startswith("Grabando") and sc.status()["mode"] == wanted and not eye["held"]
        sc.stop()


def test_the_real_join_has_every_track_on_time(tmp_path):
    """With the bundled ffmpeg and sounds made here: a beep that begins 0.5 s before the picture is cut there."""
    import re
    import wave

    import numpy as np
    video, out = tmp_path / "v.mp4", tmp_path / "all.mp4"
    assert sc._run([sc._ffmpeg(), "-y", "-f", "lavfi", "-i", "color=size=64x64:rate=30:duration=2", "-c:v", "libx264", str(video)], 30).returncode == 0
    assert 1.9 < sc._length(video) < 2.1 and sc._length(tmp_path / "none.mp4") == 0.0
    tone = np.zeros(48000 * 3, np.int16)
    tone[48000:52800] = 9000  # at 1 s of the sound: 0.5 s of the video
    for name in ("a.wav", "b.wav"):
        with wave.open(str(tmp_path / name), "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(48000)
            f.writeframes(tone.tobytes())
    assert sc._mux(str(video), [(str(tmp_path / "a.wav"), 0.5, "Juego"), (str(tmp_path / "b.wav"), 0.5, "Tu voz")], str(out))
    said = sc._run([sc._ffmpeg(), "-hide_banner", "-i", str(out)], 30).stderr.decode()
    assert len(re.findall(r"Audio: aac", said)) == 3 and "Tu voz" in said and "Todo" in said
    heard = tmp_path / "h.wav"
    sc._run([sc._ffmpeg(), "-y", "-i", str(out), "-map", "0:a:2", "-ac", "1", str(heard)], 30)
    with wave.open(str(heard)) as f:
        got = np.abs(np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(int))
        assert abs(np.argmax(got > 3000) / f.getframerate() - 0.5) < 0.05
