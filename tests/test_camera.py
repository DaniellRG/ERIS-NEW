"""The camera of the PC (core/camera.py, tool camera_bus). The real one is never turned on here."""
import io
import threading
import time

import pytest
from PIL import Image

from actions import camera_bus as tool, screen_clip as clip_tool
from core import camera, screen_clip, turn_guard
from core.gemini_text_chat import _TURN_PICTURE, GeminiTextChat

LISTED = r'''[in#0 @ 000001] "OBS Virtual Camera" (none)
[in#0 @ 000001]   Alternative name "@device_sw_{860BB310-5D01-11D0-BD3B-00A0C911CE86}\{A3FCE0F5}"
[in#0 @ 000001] "Web Camera" (video)
[in#0 @ 000001]   Alternative name "@device_pnp_\\?\usb#vid_1#{65e8773d}\global"
[in#0 @ 000001] "Some Audio Thing" (none)
[in#0 @ 000001]   Alternative name "@device_sw_{33D9A762-90C8-11D0-BD43-00A0C911CE86}\x"
[in#0 @ 000001] "Micrófono (YU8)" (audio)
[in#0 @ 000001]   Alternative name "@device_cm_{33D9A762-90C8-11D0-BD43-00A0C911CE86}\wave_{1}"
'''
WEB = r"@device_pnp_\\?\usb#vid_1#{65e8773d}\global"


def jpeg(color=(200, 40, 40), size=(320, 180), right=None):
    picture = Image.new("RGB", size, color)
    if right:
        picture.paste(right, (size[0] // 2, 0, size[0], size[1]))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=95)
    return out.getvalue()


class Proc:
    """An ffmpeg that gives the pictures it is told, or fails with some words."""

    def __init__(self, pictures=(), said=b""):
        self.pictures, self.dead = list(pictures), threading.Event()
        self.stdout, self.stderr = self, io.BytesIO(said)
        if said:
            self.dead.set()

    def read1(self, _):
        if self.pictures:
            return self.pictures.pop(0)
        self.dead.wait(5)
        return b""

    def poll(self): return 0 if self.dead.is_set() else None
    def kill(self): self.dead.set()
    def wait(self, timeout=None): return 0


@pytest.fixture
def eye(monkeypatch, tmp_path):
    did = {"procs": [], "next": lambda: Proc([jpeg()]), "plugged": "one", "listed": LISTED, "asked": [], "told": []}

    def spawn(argv):
        did["argv"] = argv
        did["procs"].append(did["next"]())
        return did["procs"][-1]
    monkeypatch.setattr(camera, "WINDOWS", True)
    monkeypatch.setattr(camera, "_spawn", spawn)
    monkeypatch.setattr(camera, "_forbidden", lambda: False)
    monkeypatch.setattr(camera, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(camera, "_plugged", lambda: did["plugged"])
    monkeypatch.setattr(camera, "_list_windows", lambda: did["listed"])
    monkeypatch.setattr(camera, "_listed", ("", []))
    monkeypatch.setattr(camera, "KEPT", tmp_path / "camera.json")
    monkeypatch.setattr(camera, "user_folder", lambda kind: tmp_path / kind)
    monkeypatch.setattr(camera, "EXPOSURE", 0)
    monkeypatch.setattr(camera, "_last", "")
    monkeypatch.setattr(camera, "_looked_at", -camera._ASKED_FOR)
    monkeypatch.setattr(camera, "_notifier", did["told"].append)
    monkeypatch.setattr(camera, "only_here", lambda: False)
    monkeypatch.setattr(camera, "_ask", lambda picture, question: did["asked"].append((picture, question)) or ("Una persona con gorra.", None))
    yield did
    camera.turn_off()


def until(done, seconds=3):
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.01)
    assert done()


@pytest.fixture
def turn():
    """The owner's turn that asks something."""
    tokens = []

    def say(words):
        tokens.append(turn_guard.begin(words)[1])
    yield say
    for token in reversed(tokens):
        turn_guard.end(token)


# ── which there are ──

def test_the_cameras_are_found_without_turning_any_on(eye):
    assert [(c["name"], c["real"]) for c in camera.cameras()] == [("Web Camera", True), ("OBS Virtual Camera", False)]
    assert not eye["procs"] and not camera.is_on() and camera.state()["name"] == "Web Camera"


def test_a_camera_that_is_plugged_in_or_out_is_noticed(eye):
    eye["listed"] = ""
    assert camera.cameras() == [] and camera.hold("page") == camera.NONE
    eye["listed"] = LISTED
    assert camera.cameras() == []  # nothing changed: it is not asked again
    eye["plugged"] = "two"
    assert len(camera.cameras()) == 2


def test_a_made_up_camera_is_never_chosen_by_itself(eye):
    eye["listed"] = "\n".join(LISTED.splitlines()[:2])
    assert len(camera.cameras()) == 1 and camera.chosen() is None and camera.hold("page") == camera.NONE
    camera.choose(camera=camera.cameras()[0]["id"])
    assert camera.chosen()["name"] == "OBS Virtual Camera"


def test_the_real_way_of_asking_what_is_plugged_changes_nothing():
    assert isinstance(camera._plugged(), str) and not camera.is_on()


# ── on and off ──

def test_it_is_on_while_somebody_needs_it(eye):
    assert camera.hold("page") == "" and camera.hold("clip") == "" and len(eye["procs"]) == 1
    assert f"video={WEB}" in eye["argv"] and camera.state()["who"] == ["clip", "page"]
    camera.let_go("page")
    assert camera.is_on() and not eye["procs"][0].dead.is_set()
    camera.let_go("clip")
    assert not camera.is_on() and eye["procs"][0].dead.is_set() and camera.frame() == (0, b"") and not eye["told"]


def test_pictures_cut_anywhere_arrive_whole(eye):
    one, two = jpeg(), jpeg((20, 200, 40))
    got = []
    eye["next"] = lambda: Proc([one[:100], one[100:] + two[:300]])
    camera.hold("page")
    camera.take(got.append)
    assert camera.frame() == (1, one)
    more = Proc([two[:10], two[10:] + one])
    more.kill()  # it ends after those
    camera._open._read(more)
    assert got == [two, one]


def test_when_it_does_not_open_it_says_why_and_nobody_holds_it(eye):
    eye["next"] = lambda: Proc(said=b"Could not run graph (sometimes caused by a device already in use by other application)")
    assert camera.hold("page") == "Otro programa está usando la cámara"
    assert len(eye["procs"]) == 3 and not camera.is_on() and camera.state()["who"] == []
    assert camera.state()["why"] == "Otro programa está usando la cámara"


def test_a_camera_that_does_not_know_the_first_size_opens_with_another(eye):
    tries = iter([Proc(said=b"Could not set video options"), Proc([jpeg()])])
    eye["next"] = lambda: next(tries)
    assert camera.hold("page") == "" and "1280x720" in eye["argv"]


def test_windows_forbids_it_and_it_says_where_it_is_allowed(eye, monkeypatch):
    monkeypatch.setattr(camera, "_forbidden", lambda: True)
    eye["next"] = lambda: Proc(said=b"I/O error")
    assert "Privacidad" in camera.hold("page")


def test_an_unplugged_camera_goes_off_and_tells(eye):
    got = []
    camera.hold("clip")
    camera.take(got.append)
    eye["procs"][0].dead.set()
    until(lambda: not camera.is_on())
    until(lambda: eye["told"])
    assert got == [b""] and eye["told"] == ["La cámara se desconectó."] and camera.state()["who"] == []


def test_a_frozen_camera_is_closed(eye, monkeypatch):
    monkeypatch.setattr(camera, "FROZEN", 0.1)
    camera.hold("page")
    until(lambda: not camera.is_on())


def test_another_camera_takes_the_place_of_the_one_that_is_on(eye):
    camera.hold("page")
    other = next(c["id"] for c in camera.cameras() if not c["real"])
    assert camera.switch_to(other) == "" and eye["procs"][0].dead.is_set()
    assert camera.state()["name"] == "OBS Virtual Camera" and camera.state()["who"] == ["page"] and not eye["told"]


def test_what_he_chose_is_kept_and_nonsense_is_not(eye):
    camera.choose(mirror=False, mode="game", other=3)
    assert camera.choices() == {"camera": "", "mirror": False, "timer": True, "mode": "game", "voice": True, "corner": False}
    camera.KEPT.write_text('{"mirror": "x", "mode": "video"}', encoding="utf-8")
    assert camera.choices()["mirror"] is True and camera.choices()["mode"] == "video"


# ── photos ──

@pytest.mark.parametrize("mirror", [True, False])
def test_a_photo_is_saved_as_the_preview_shows_it(eye, mirror):
    eye["next"] = lambda: Proc([jpeg((250, 0, 0), right=(0, 0, 250))])
    camera.choose(mirror=mirror)
    camera.hold("page")
    shot = camera.photo()
    left = Image.open(shot["path"]).getpixel((20, 90))
    assert shot["status"] == "saved" and "ERIS" in shot["path"] and camera.state()["last"] == shot["path"]
    assert (left[2] > 200) == mirror


def test_there_is_no_photo_with_the_camera_off(eye):
    assert camera.photo()["status"] == "error"


# ── what she sees ──

def test_she_looks_once_and_leaves_the_camera_as_it_was(eye):
    seen = camera.look("¿me queda bien la gorra?")
    assert seen == {"status": "seen", "words": "Una persona con gorra."} and not camera.is_on() and camera.state()["last"] == ""
    assert "gorra?" in eye["asked"][0][1] and not list(camera.KEPT.parent.rglob("*.jpg"))
    camera.hold("page")
    camera.look()
    assert camera.is_on()


def test_only_the_model_of_this_pc_sees_it_when_he_wants_that(monkeypatch):
    from actions import video_analyzer
    from core import local_vision
    asked = []
    monkeypatch.setattr(local_vision, "ask", lambda parts: asked.append("local") or ("x", None))
    monkeypatch.setattr(video_analyzer, "_gemini_vision", lambda parts: asked.append("cloud") or ("x", None))
    for only, wanted in ((True, "local"), (False, "cloud")):
        monkeypatch.setattr(camera, "only_here", lambda only=only: only)
        camera._ask(b"x", "?")
        assert asked[-1] == wanted


def test_she_sees_one_picture_per_turn_only_while_it_is_on(eye):
    assert camera.for_turn() == b""
    camera.hold("page")
    assert camera.for_turn() == b""  # he looks at himself: that does not let her see
    assert camera.see(True) == "" and camera.for_turn().startswith(b"\xff\xd8") and camera.state()["sees"]
    camera.let_go("page")
    assert camera.is_on()
    camera.see(False)
    assert not camera.is_on() and camera.for_turn() == b""


def test_she_stops_seeing_when_nobody_talks(eye, monkeypatch):
    camera.see(True)
    monkeypatch.setattr(camera, "SEE_FOR", -1.0)
    until(lambda: not camera.is_on())
    until(lambda: eye["told"])
    assert "Dejé de verte" in eye["told"][0]


# ── the picture goes with what he said, and is not kept ──

def chat(texts):
    from google.genai import types
    talk = GeminiTextChat.__new__(GeminiTextChat)
    talk._history = [types.Content(role=role, parts=[types.Part.from_text(text=text)]) for role, text in texts]
    return talk


def test_gemini_gets_the_picture_with_his_words_and_the_talk_does_not_keep_it():
    talk = chat([("user", "hola"), ("model", "¡Hola!"), ("user", "¿me ves?")])
    assert talk._what_gemini_gets("¿me ves?") is talk._history
    token = _TURN_PICTURE.set(jpeg())
    try:
        sent = talk._what_gemini_gets("¿me ves?")
    finally:
        _TURN_PICTURE.reset(token)
    assert len(sent) == 3 and sent[:2] == talk._history[:2]
    assert sent[2].parts[0].inline_data.mime_type == "image/jpeg" and sent[2].parts[-1].text == "¿me ves?"
    assert len(talk._history[2].parts) == 1


@pytest.mark.parametrize("channel, sees", [("cascade", True), ("pc_text", True), ("telegram", False), ("discord_owner", False), (None, False)])
def test_she_only_sees_him_when_he_talks_at_the_pc(channel, sees):
    talk = chat([])
    talk._learning_channel = channel
    assert talk._on_the_pc() is sees


# ── the tool ──

def test_she_does_not_turn_it_on_by_her_own_idea(eye, turn):
    for action in ("look", "photo", "see_on"):
        assert tool.camera_bus({"action": action}) == camera.NOT_ASKED  # no owner turn: a routine, another program
    assert clip_tool.screen_clip({"action": "start", "mode": "camera"}) == camera.NOT_ASKED
    turn("¿qué hora es?")
    assert tool.camera_bus({"action": "look"}) == camera.NOT_ASKED and not eye["procs"]
    assert clip_tool.screen_clip({"action": "start", "mode": "game", "camera": True}) == camera.NOT_ASKED


@pytest.mark.parametrize("words", ["Eris, mirame", "¿me ves?", "¿qué ves por la cámara?", "¿cómo me queda esta remera?", "mirá esto",
                                   "¿qué tengo en la mano?", "sacame una foto", "filmame", "quiero que me veas mientras hablamos"])
def test_he_asks_in_many_ways(eye, turn, words):
    turn(words)
    assert "gorra" in tool.camera_bus({"action": "look"})


def test_y_ahora_after_a_look_is_still_about_the_camera(eye, turn):
    turn("mirame")
    tool.camera_bus({"action": "look"})
    turn("¿y ahora?")
    assert "gorra" in tool.camera_bus({"action": "look"})


def test_photo_and_off(eye, turn):
    turn("sacame una foto")
    assert "la guardé en" in tool.camera_bus({"action": "photo"}) and not camera.is_on()
    camera.hold("page")
    assert "prendida: se ve en la barra" in tool.camera_bus({"action": "info"})
    assert tool.camera_bus({"action": "off"}) == "Apagué la cámara." and not camera.is_on()
    assert "Acciones" in tool.camera_bus({"action": "volar"})


def test_to_see_him_while_they_talk_the_bar_must_show_it(eye, turn, monkeypatch):
    from gui.widgets import eris_bar
    turn("quiero que me veas mientras hablamos")
    monkeypatch.setattr(eris_bar, "current", lambda: None)
    assert "necesito la barra" in tool.camera_bus({"action": "see_on"}) and not camera.is_on()
    monkeypatch.setattr(eris_bar, "current", lambda: object())
    assert "mientras hablamos" in tool.camera_bus({"action": "see_on"}) and camera.state()["sees"]
    assert "quedó apagada" in tool.camera_bus({"action": "see_off"}) and not camera.is_on()


def test_the_clip_tool_knows_the_three_ways(monkeypatch, turn):
    asked = []
    monkeypatch.setattr(screen_clip, "start", lambda *a: asked.append(a) or {"status": "recording", "mode": a[1], "missing": [], "max_minutes": 10})
    turn("grabá la partida con mi cámara")
    assert "Grabando el juego desde ahora" in clip_tool.screen_clip({"action": "start", "mode": "game", "camera": True})
    clip_tool.screen_clip({"action": "start"})
    clip_tool.screen_clip({"action": "start", "mode": "camera", "voice": False})
    assert asked == [(None, "game", None, True), (None, "screen", None, False), (None, "camera", False, False)]
    assert "tres formas" in clip_tool.screen_clip({"action": "start", "mode": "cine"})


def test_options_pressed_at_once_are_all_kept(eye):
    pressed = [threading.Thread(target=camera.prefer, args=one) for one in (("timer", False), ("voice", False), ("mirror", False), ("corner", True))]
    for one in pressed:
        one.start()
    for one in pressed:
        one.join()
    kept = camera.choices()
    assert (kept["timer"], kept["voice"], kept["mirror"], kept["corner"]) == (False, False, False, True)


def test_the_tool_is_offered_when_he_speaks_of_it(eye):
    from core.gemini_text_chat import _select_tools_for_intent
    offered = lambda words: "camera_bus" in {tool["name"] for tool in _select_tools_for_intent(words, max_tools=40)}
    assert offered("Eris, mirame, ¿cómo me queda la gorra?") and not offered("busca el clima en google")
