"""ERIS drives her pixel-art body (core.eris_body) through a fake body on a real WebSocket."""
import json
import threading
import time

import numpy as np
import pytest

from core import eris_body as eb


class FakeBody:
    """The body's side of the link: answers orders like link.gd and keeps them."""

    def __init__(self):
        from websockets.sync.server import serve
        self.got, self.listeners, self.refuse = [], [], {}
        self.state = {"animation": "idle_000", "facing": 0, "walking": False, "stopping": False,
                      "turning": False, "fidgeting": False, "speaking": False, "mood": "neutral",
                      "trust": 10.0, "fidgets": ["peace", "shy", "sit", "guard", "yawn"]}
        self.server = serve(self._client, "127.0.0.1", 0)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _client(self, ws):
        for raw in ws:
            msg = json.loads(raw)
            cmd = msg["cmd"]
            self.got.append(msg)
            ok = self.refuse.get(cmd, 0) <= 0
            if not ok:
                self.refuse[cmd] -= 1
            elif cmd == "listen":
                self.listeners.append(ws)
            elif cmd == "mood":
                self.state["mood"] = msg["value"]
            elif cmd == "face":
                self.state["facing"] = msg["degrees"]
            elif cmd in ("walk", "stop"):
                self.state["walking"] = cmd == "walk"
            reply = {"cmd": cmd, "id": msg.get("id"), "ok": ok, "state": self.state}
            if not ok:
                reply["error"] = "refused in the current state"
            ws.send(json.dumps(reply))

    def touch(self, zone, reaction):
        for ws in self.listeners:
            ws.send(json.dumps({"event": "touch", "zone": zone, "reaction": reaction, "trust": 31.0}))

    def orders(self, cmd):
        return [m for m in self.got if m["cmd"] == cmd]

    def close(self):
        self.server.shutdown()


def until(check, seconds=4.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def fake():
    body = FakeBody()
    yield body
    body.close()


@pytest.fixture
def body(fake, monkeypatch):
    monkeypatch.setattr(eb, "RETRY_S", 0.1)
    monkeypatch.setattr(eb, "_feeling", lambda: "smile")
    monkeypatch.setattr(eb, "_feel_touch", lambda reaction: None)
    link = eb.Body(port=fake.port)
    link.start()
    assert until(lambda: link.online)
    yield link
    link.stop()


def tone(seconds, volume=0.5, rate=24000):
    t = np.arange(int(rate * seconds)) / rate
    return (np.sin(t * 2 * np.pi * 220) * volume * 32767).astype(np.int16).tobytes()


# ── S1: the lips follow the voice ──

def test_lips_open_with_the_voice_and_close_at_the_end(body, fake):
    body.voice(tone(0.5))
    assert until(lambda: any(m["level"] > 0.5 for m in fake.orders("mouth")))
    assert until(lambda: fake.orders("mouth")[-1]["level"] == 0)


def test_lips_stay_closed_in_a_silence(body, fake):
    body.voice(tone(0.2) + bytes(24000) + tone(0.2))

    def openings():
        levels = [0] + [m["level"] for m in fake.orders("mouth")]
        return sum(1 for a, b in zip(levels, levels[1:]) if a == 0 < b)
    assert until(lambda: openings() == 2 and fake.orders("mouth")[-1]["level"] == 0)


def test_one_long_chunk_is_spread_over_its_real_time(body, fake):
    start = time.monotonic()
    body.voice(tone(1.0))
    assert until(lambda: len(fake.orders("mouth")) > 5 and fake.orders("mouth")[-1]["level"] == 0)
    assert 0.8 < time.monotonic() - start < 1.8


def test_cutting_her_closes_the_mouth_at_once(body, fake):
    body.voice(tone(5.0))
    assert until(lambda: any(m["level"] > 0 for m in fake.orders("mouth")))
    body.hush()
    assert until(lambda: fake.orders("mouth")[-1]["level"] == 0, 0.6)


# ── S2: moods ──

def test_she_thinks_then_speaks_with_her_feeling_then_rests(body, fake):
    body.on_state("THINKING")
    assert until(lambda: fake.state["mood"] == "thinking")
    body.on_state("SPEAKING")
    assert until(lambda: fake.state["mood"] == "smile")
    body.on_state("LISTENING")
    assert until(lambda: fake.state["mood"] == "neutral")


def test_resting_sends_no_order_that_would_stop_her_stroll(body, fake):
    fake.got.clear()
    body.on_state("LISTENING")
    body.on_state("IDLE")
    time.sleep(0.8)
    assert not [m for m in fake.got if m["cmd"] not in ("state", "listen")]


def test_a_refused_mood_is_tried_again(body, fake):
    fake.refuse["mood"] = 2
    body.on_state("THINKING")
    assert until(lambda: fake.state["mood"] == "thinking")


def test_she_faces_him_before_showing_a_mood(body, fake):
    fake.state["facing"] = 90
    body.on_state("THINKING")
    assert until(lambda: fake.state["mood"] == "thinking")
    cmds = [m["cmd"] for m in fake.got]
    assert cmds.index("face") < len(cmds) - 1 - cmds[::-1].index("mood")


def test_a_mood_never_breaks_the_walk_she_was_asked_for(body, fake):
    assert body.walk("izquierda", 1.0) == ""
    assert until(lambda: fake.orders("walk"))
    body.on_state("THINKING")
    time.sleep(0.5)
    assert fake.state["walking"] and not fake.orders("mood")
    assert fake.orders("walk")[0]["degrees"] == 270
    assert until(lambda: fake.orders("stop") and fake.state["facing"] == 0 and fake.state["mood"] == "thinking")


def test_after_a_walk_she_turns_back_to_him(body, fake):
    fake.state["facing"] = 90
    assert body.walk("derecha", 0.3) == ""
    assert until(lambda: fake.orders("face") and fake.state["facing"] == 0 and not fake.state["walking"])


def test_her_face_goes_with_what_she_says(body, fake, monkeypatch):
    monkeypatch.setattr(eb, "_feeling", lambda: "sad")
    body.saying("¡Me encanta, estoy feliz con mi cuerpo!")
    body.on_state("SPEAKING")
    assert until(lambda: fake.state["mood"] == "smile")
    body.on_state("LISTENING")
    assert until(lambda: fake.state["mood"] == "neutral")
    body.saying("El tren sale a las nueve.")
    body.on_state("SPEAKING")
    assert until(lambda: fake.state["mood"] == "sad")  # plain words: how she feels


def test_reaching_the_edge_ends_the_walk(body, fake):
    fake.state["facing"] = 270
    assert body.walk("izquierda", 20) == ""
    fake.state["walking"] = False  # the body stops by itself at the edge
    assert until(lambda: fake.state["facing"] == 0 and not body.walking)


def test_asking_for_a_gesture_is_an_action_to_verify():
    from core import turn_guard
    for asked in ("saludame con tu cuerpo", "sentate un rato", "hacé un gesto", "caminá a la derecha"):
        assert turn_guard._wants_action(asked), asked
    assert not turn_guard._wants_action("¿cómo te sentís con tu cuerpo?")


# ── S3: the body may be closed ──

def test_everything_is_harmless_without_a_body(monkeypatch):
    monkeypatch.setattr(eb, "RETRY_S", 0.05)
    link = eb.Body(port=1)
    link.start()
    link.on_state("THINKING")
    link.voice(tone(0.2))
    link.hush()
    assert "cerrado" in link.order("fidget", name="peace")
    link.stop()


def test_she_connects_again_when_the_body_comes_back(body, fake):
    port = fake.port
    fake.close()
    assert until(lambda: not body.online, 8)
    from websockets.sync.server import serve
    again = FakeBody.__new__(FakeBody)
    again.got, again.listeners, again.refuse, again.state = [], [], {}, dict(fake.state)
    again.server = serve(again._client, "127.0.0.1", port)
    threading.Thread(target=again.server.serve_forever, daemon=True).start()
    assert until(lambda: body.online and again.listeners)
    again.close()


def test_launch_never_opens_a_second_copy(fake, monkeypatch, tmp_path):
    (tmp_path / "Eris-Desktop.cmd").write_text("", encoding="utf-8")
    runs = []
    monkeypatch.setattr(eb, "_cfg", lambda: {"body_path": str(tmp_path)})
    monkeypatch.setattr(eb.subprocess, "Popen", lambda *a, **k: runs.append(a[0]))
    monkeypatch.setattr(eb, "PORT", fake.port)
    monkeypatch.setattr(eb, "_WINDOWS", True)
    assert eb.launch() and runs == []
    monkeypatch.setattr(eb, "PORT", 1)
    assert eb.launch()
    assert runs == [["cmd.exe", "/c", str(tmp_path / "Eris-Desktop.cmd")]]


def test_no_body_installed_means_the_orb(monkeypatch, tmp_path):
    monkeypatch.setattr(eb, "_cfg", lambda: {"floating_visual": "body", "body_path": str(tmp_path / "no")})
    assert not eb.chosen() and not eb.launch()


# ── S4: touches ──

def test_a_pat_gets_a_line_but_not_every_time(body, fake):
    said = []
    body.set_notifier(said.append)
    assert until(lambda: fake.listeners)
    fake.touch("head", "pat")
    assert until(lambda: said)
    fake.touch("head", "pat")
    time.sleep(0.2)
    assert len(said) == 1


def test_she_remembers_the_touch_in_her_next_turn(body, fake):
    assert until(lambda: fake.listeners)
    fake.touch("bust", "sign")
    assert until(lambda: "no" in body.note().lower() and "cartel" in body.note())


def test_every_touch_the_body_answers_has_her_voice(body, fake, monkeypatch):
    monkeypatch.setattr(eb, "_LINE_EVERY_S", 0.0)
    said = []
    body.set_notifier(said.append)
    assert until(lambda: fake.listeners)
    zones = {"head": ("shy", "pat", "shoo"), "bust": ("guard",), "skirt": ("hold", "dodge", "sign"),
             "belly": ("lifted", "carried")}
    for zone, reactions in zones.items():
        for reaction in reactions:
            before = len(said)
            fake.touch(zone, reaction)
            assert until(lambda: len(said) == before + 1), reaction


def test_a_different_touch_is_answered_sooner_than_the_same_one(body, fake, monkeypatch):
    monkeypatch.setattr(eb, "_LINE_EVERY_S", 0.0)
    said = []
    body.set_notifier(said.append)
    assert until(lambda: fake.listeners)
    for reaction in ("pat", "pat", "sign"):
        fake.touch("head", reaction)
    assert until(lambda: len(said) == 2)
    time.sleep(0.2)
    assert len(said) == 2
    assert said[1] in eb._LINES["sign"]


def test_an_arm_or_a_leg_gets_her_attention(body, fake):
    said = []
    body.set_notifier(said.append)
    assert until(lambda: fake.listeners)
    fake.touch("arms", "")
    assert until(lambda: said and said[0] in eb._LINES["poke"])


@pytest.mark.parametrize("zone, reaction, face", [("head", "pat", "smile"), ("skirt", "sign", "angry")])
def test_her_face_stays_with_the_touch_for_a_while(body, fake, monkeypatch, zone, reaction, face):
    monkeypatch.setattr(eb, "_TOUCH_FACE_S", 0.6)
    assert until(lambda: fake.listeners)
    fake.touch(zone, reaction)
    assert until(lambda: fake.state["mood"] == face)
    assert until(lambda: fake.state["mood"] == "neutral")


def test_touches_change_what_she_feels(monkeypatch):
    from core import emotional_core
    felt = []
    monkeypatch.setattr(emotional_core, "appraise_touch", felt.append)
    link = eb.Body(port=1)
    for reaction in ("pat", "sign", "poke"):
        link._touched("head", reaction)
    assert felt == ["pat", "sign", "poke"]


def test_her_note_counts_the_touches_and_says_how_much_she_trusts(body, fake):
    assert until(lambda: fake.listeners)
    for _ in range(3):
        fake.touch("head", "pat")
    assert until(lambda: "3 veces" in body.note())
    assert "confianza" in body.note()


# ── S8: she answers what he does and says ──

@pytest.mark.parametrize("text, gesture", [
    ("Hola Eris", "peace"), ("buen día!", "peace"), ("sos hermosa", "shy"), ("te quiero mucho", "shy"),
    ("buenas noches, me voy a dormir", "yawn"), ("chau, nos vemos", "peace")])
def test_his_words_get_a_gesture_at_once(body, fake, text, gesture):
    body.heard(text)
    assert until(lambda: [m["name"] for m in fake.orders("fidget")] == [gesture])


@pytest.mark.parametrize("text, face", [("gracias, genia", "smile"), ("sos una tonta", "angry"), ("te odio", "sad")])
def test_his_words_change_her_face_at_once(body, fake, text, face):
    body.heard(text)
    assert until(lambda: fake.state["mood"] == face)


@pytest.mark.parametrize("text", [
    "te quiero pedir un favor", "no te quiero", "el código está hermoso", "abrí la calculadora",
    "decile a mi hermana que es una tonta", "buscame la letra de hola de adele por favor y ponela en un documento nuevo"])
def test_a_normal_request_gets_no_gesture(body, fake, text):
    body.heard(text)
    time.sleep(0.3)
    assert not fake.orders("fidget") and not fake.orders("mood") and not fake.orders("trust")


def test_nice_words_build_trust_but_not_without_end(body, fake):
    body.heard("te quiero mucho")
    body.heard("sos hermosa")
    assert until(lambda: fake.orders("trust"))
    time.sleep(0.3)
    assert [m["add"] for m in fake.orders("trust")] == [1]


def test_a_gesture_of_her_own_never_covers_her_lips(body, fake):
    body.voice(tone(0.6))
    body.heard("hola")
    assert until(lambda: fake.orders("mouth") and fake.orders("mouth")[-1]["level"] == 0)
    time.sleep(0.2)
    assert not fake.orders("fidget")


def test_his_words_reach_the_body_typed_and_spoken():
    import inspect
    from core.runtime import cascade, text_router
    assert "eris_body.heard(text)" in inspect.getsource(cascade)
    assert "eris_body.heard(text)" in inspect.getsource(text_router)


# ── S9: clicks on the copy in the main window ──

def test_a_click_on_the_copy_reaches_the_same_point_of_the_body(monkeypatch):
    from PyQt6.QtCore import QPointF
    from gui.widgets import body_view

    class Copy:
        def size(self):
            return 400, 580

    class View:
        live, _copy = True, Copy()

        def _box(self):
            return 100, 50, 800, 1160

        def devicePixelRatioF(self):
            return 2.0

    class Click:
        def __init__(self, x, y):
            self.at = QPointF(x, y)

        def position(self):
            return self.at

    got = []
    monkeypatch.setattr(eb, "click", lambda x, y: got.append((round(x, 3), round(y, 3))))
    body_view.BodyView.mousePressEvent(View(), Click(200, 58))   # head, scaled twice by Windows
    body_view.BodyView.mousePressEvent(View(), Click(-10, 58))
    assert got == [(0.5, 0.1)]


def test_a_click_nobody_answers_on_her_belly_tickles_her(body, monkeypatch):
    said = []
    body.set_notifier(said.append)
    monkeypatch.setattr(eb, "_body", body)
    monkeypatch.setattr(eb, "_post_click", lambda x, y: True)
    monkeypatch.setattr(eb, "_ANSWER_S", 0.05)
    eb.click(0.05, 0.05)   # beside her
    time.sleep(0.2)
    assert said == []
    eb.click(0.5, 0.45)
    assert until(lambda: said and said[0] in eb._LINES["tickle"])


# ── S5: orders ──

def test_a_gesture_waits_until_she_can(body, fake):
    fake.refuse["fidget"] = 2
    assert body.order("fidget", name="peace") == ""
    assert len(fake.orders("fidget")) == 3


def test_an_order_she_cannot_do_says_so(body, fake):
    fake.refuse["fidget"] = 99
    assert "no pude" in body.order("fidget", wait=0.6, name="peace").lower()


def test_tool_reports_what_really_happened(body, fake, monkeypatch):
    from actions.eris_body import eris_body
    monkeypatch.setattr(eb, "_body", body)
    monkeypatch.setattr(eb, "chosen", lambda: True)
    assert "paz" in eris_body({"action": "gesture", "name": "paz"})
    assert fake.orders("fidget")[-1]["name"] == "peace"
    assert "No conozco" in eris_body({"action": "gesture", "name": "volar"})
    assert "enojada" in eris_body({"action": "mood", "name": "enojada"})
    assert until(lambda: fake.state["mood"] == "angry")
    assert "confianza 10" in eris_body({"action": "status"})


def test_tool_offers_every_pose_he_listed_except_the_ones_only_he_can_cause():
    names = {name for name, _ in eb.GESTURES.values()}
    assert names == {"stretch", "cross", "skirt", "hair", "chin", "sit", "kneel", "squat", "peace", "shy", "point",
                     "yawn", "pat", "shoo", "guard", "hold", "dodge", "sign"}


def test_a_pose_he_draws_later_works_without_changing_code(body, fake, monkeypatch):
    from actions.eris_body import eris_body
    monkeypatch.setattr(eb, "_body", body)
    fake.state["fidgets"] = ["peace", "sit", "dance"]
    body.order("state")
    assert "dance" in body.note() and "sit" not in body.note()
    assert "dance" in eris_body({"action": "gesture", "name": "volar"})
    assert eris_body({"action": "gesture", "name": "dance"}).startswith("Hecho")
    assert fake.orders("fidget")[-1]["name"] == "dance"


def test_tool_says_the_body_is_closed(monkeypatch):
    from actions.eris_body import eris_body
    monkeypatch.setattr(eb, "_body", None)
    assert "No pude" in eris_body({"action": "gesture", "name": "paz"})


# ── wiring in ERIS ──

def test_the_cascade_voice_moves_her_lips(monkeypatch):
    from types import SimpleNamespace
    from core import cascade_voice, voice_clone_client
    from core.runtime import cascade
    heard, ended = [], []

    class Speaker:
        latency = 0.1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def write(self, chunk):
            pass

    monkeypatch.setattr(eb, "voice", lambda pcm, rate, delay: heard.append((pcm, rate, delay)))
    monkeypatch.setattr(eb, "hush", lambda: ended.append(1))
    monkeypatch.setattr(cascade_voice, "open_speaker", lambda opener, device: Speaker())
    monkeypatch.setattr(voice_clone_client, "feed_queue", lambda block, put: put(b"\x01\x02" * 50) or True)
    monkeypatch.setattr("core.audio_config.resolve_speaker", lambda: None)
    host = type("Host", (cascade.CascadeMixin,), {})()
    host.ui = SimpleNamespace(set_audio_level=lambda level: None)
    host.set_speaking = lambda value: None
    host._cascade_speak("Hola, soy Eris.")
    assert heard == [(b"\x01\x02" * 50, 24000, 0.1)] and ended == [1]


def test_the_orb_gives_its_place_to_the_body(monkeypatch):
    from types import SimpleNamespace
    from gui.widgets.main_window import MainWindow
    shown = []
    win = SimpleNamespace(_float_orb=SimpleNamespace(show_float=lambda: shown.append("orb"),
                                                     hide_float=lambda: shown.append("no orb")),
                          _vrm_avatar=None, isVisible=lambda: False, isMinimized=lambda: False)
    monkeypatch.setattr(eb, "online", lambda: True)
    MainWindow._sync_small_orb(win)
    monkeypatch.setattr(eb, "online", lambda: False)
    MainWindow._sync_small_orb(win)
    assert shown == ["no orb", "orb"]


def test_only_the_owners_chats_hear_about_the_body(monkeypatch):
    from core import turn_notes
    monkeypatch.setattr(eb, "note", lambda: "[TU CUERPO] prueba")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    memory = turn_notes.ReplyMemory()
    assert "[TU CUERPO]" in turn_notes.build("hola", memory, recall=True)
    assert "[TU CUERPO]" not in turn_notes.build("hola", memory, recall=False)


def test_choosing_the_orb_again_closes_the_body(monkeypatch):
    from core.runtime.startup import StartupMixin
    calls = []
    monkeypatch.setattr(eb, "chosen", lambda: False)
    monkeypatch.setattr(eb, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(eb, "start", lambda *a: calls.append("start"))
    StartupMixin._connect_body(object())
    monkeypatch.setattr(eb, "chosen", lambda: True)
    monkeypatch.setattr(eb, "_body", None)
    StartupMixin._connect_body(object())
    assert calls == ["stop", "start"]


@pytest.mark.parametrize("cfg,expected", [({"floating_visual": "body"}, True), ({"central_visual": "body"}, True),
                                          ({"floating_visual": "orb", "central_visual": "face"}, False)])
def test_the_body_opens_when_either_menu_chose_it(monkeypatch, cfg, expected):
    monkeypatch.setattr(eb, "_cfg", lambda: cfg)
    monkeypatch.setattr(eb, "installed", lambda: True)
    assert eb.chosen() is expected


def test_there_is_no_window_to_copy_while_the_body_is_closed(monkeypatch):
    monkeypatch.setattr(eb, "_body", None)
    assert eb.window() == 0


def test_showing_an_emotion_puts_it_on_her_body(body, fake, monkeypatch):
    from types import SimpleNamespace
    from core.tool_dispatcher import ToolDispatcher
    monkeypatch.setattr(eb, "_body", body)
    host = SimpleNamespace(ui=SimpleNamespace(visual_mode=lambda: "body", show_expression=lambda *a: None))
    said = ToolDispatcher._handle_show_expression(host, {"expression": "happy"})
    assert "cuerpo" in said and "orbe" not in said
    assert until(lambda: fake.state["mood"] == "smile")
