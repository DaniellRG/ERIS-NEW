"""ERIS decides what her body does, knows it and looks at herself (core.body_mind)."""
import json
import time

import pytest

from core import body_mind as bm
from core import eris_body as eb
from core.now_playing import Track
from tests.test_eris_body import body, fake, tone, until  # noqa: F401  (fixtures and helpers)

DRAWN = ["peace", "shy", "sit", "yawn", "wave", "read", "music", "stretch", "hair", *(e for e, _ in eb.EMOTIONS.values())]


@pytest.fixture
def mind(body, fake, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(bm, "SELF_PATH", tmp_path / "body_self.json")
    monkeypatch.setattr(bm, "_idle_seconds", lambda: 0.0)
    monkeypatch.setattr(bm, "_playing", lambda: False)
    monkeypatch.setattr(bm, "_song", lambda: None)
    monkeypatch.setattr(bm, "_room", lambda: True)
    monkeypatch.setattr(bm, "_picture", lambda: "cGljdHVyZQ==")
    monkeypatch.setattr(bm, "_ask", lambda *a, **k: (None, "no model in tests"))
    monkeypatch.setattr(bm, "_enabled", lambda: True)
    fake.state["fidgets"] = list(DRAWN)
    body.order("state")
    return bm.Mind(body)


def plan(*steps, saw="Tengo el pelo plateado y estoy parada."):
    return json.dumps({"me_veo": saw, "plan": [{"que": q, "segundos": s, "porque": w} for q, s, w in steps]})


# ── every move goes through her ──

@pytest.mark.parametrize("name, cmd, fields", [
    ("Risa", "mood", {"value": "laugh"}), ("vergüenza", "mood", {"value": "embarrassed"}),
    ("sueño", "mood", {"value": "sleepy"}), ("beso", "mood", {"value": "kiss"}),
    ("paz", "fidget", {"name": "peace"}), ("leer", "fidget", {"name": "read"}),
    ("caminar izquierda", "walk", {"degrees": 270}), ("mirar derecha", "look", {"x": 1, "y": 0}),
    ("sonrisa", "mood", {"value": "smile"})])
def test_she_can_do_every_kind_of_move_by_name(mind, body, fake, name, cmd, fields):  # noqa: F811
    assert body.do(name, 5) == ""
    assert until(lambda: any(fields.items() <= m.items() for m in fake.orders(cmd)))


def test_an_emotion_lasts_what_she_wants_and_ends_by_itself(mind, body, fake):  # noqa: F811
    body.do("llanto", 6)
    assert fake.orders("mood")[-1]["seconds"] == 6
    assert "No" in body.do("volar")


def test_she_follows_the_mouse_when_she_wants_to(mind, body, fake, monkeypatch):  # noqa: F811
    at = [(0.8, -0.2)]
    monkeypatch.setattr(eb, "_to_cursor", lambda: at[0])
    body.do("mirar mouse", 30)
    assert until(lambda: (fake.orders("look")[-1]["x"], fake.orders("look")[-1]["y"]) == (0.8, -0.2))
    at[0] = (-0.5, 0.3)
    assert until(lambda: fake.orders("look")[-1]["x"] == -0.5)
    body.look_at("him")
    assert until(lambda: abs(fake.orders("look")[-1]["x"]) < 0.05)


def test_a_look_ends_and_she_faces_him_again(mind, body, fake):  # noqa: F811
    body.look_at((0, -1), 0.3)
    assert until(lambda: fake.orders("look")[-1]["y"] == -1)
    assert until(lambda: fake.orders("look")[-1]["y"] == 0)


# ── her own plan ──

def test_she_plans_her_moves_and_does_them_in_order(mind, body, fake, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(bm, "_ask", lambda prompt, picture, **k: asked.append((prompt, picture)) or (
        plan(("paz", 5, "estoy contenta"), ("volar", 5, "no existe"), ("risa", 4, "me acordé de un chiste")), None))
    monkeypatch.setattr(bm, "_offer", lambda body, avoid: ["paz", "risa", "leer"])
    monkeypatch.setattr(bm, "_PAUSE_S", (0.0, 0.0))
    mind.tick(100.0)
    assert fake.orders("fidget")[-1]["name"] == "peace"
    assert asked[0][1] and "paz, risa, leer" in asked[0][0]   # she sees herself while she decides
    mind.tick(500.0)
    assert fake.state["mood"] == "laugh"
    assert len(asked) == 1
    note = mind.note()
    assert "risa" in note and "me acordé de un chiste" in note and "pelo plateado" in note


def test_she_only_cries_or_rages_when_she_feels_it(mind, body, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bm, "_OFFERED", 99)
    offered = bm._offer(body, ["paz"])              # the fixture's feeling is "smile"
    assert "risa" in offered and "paz" not in offered
    assert not {"llanto", "furia", "susto", "triste", "cartel_no"} & set(offered)
    monkeypatch.setattr(eb, "_feeling", lambda: "sad")
    assert "llanto" in bm._offer(body, [])


def test_a_plan_with_something_else_inside_is_ignored(mind, monkeypatch):
    for answer in ("no sé", "[]", '{"plan": "leer"}', '{"plan": [1, {"que": 3}, {}]}'):
        monkeypatch.setattr(bm, "_ask", lambda *a, _answer=answer, **k: (_answer, None))
        mind._thought_at = -1e9
        mind._think(1000.0)
        assert not mind._plan


def test_without_a_model_she_still_decides_from_what_she_feels(mind, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bm, "_PAUSE_S", (0.0, 0.0))
    for i in range(6):
        fake.scene("")
        fake.state["walking"], fake.state["facing"] = False, 0
        mind.body.order("state")
        mind.body._walk_until = 0.0
        mind.tick(1000.0 * (i + 1))
    did = [act[1] for act in mind._acts]
    assert len(did) == 6 and len(set(did)) == 6   # she does not repeat herself
    assert all(why for _, _, why in mind._acts)


def test_the_model_rests_between_plans_and_while_he_plays_or_is_away(mind, body, fake, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(bm, "_ask", lambda *a, **k: asked.append(1) or (None, "x"))
    mind._think_if_due(1000.0, away=False)
    mind._think_if_due(1030.0, away=False)
    assert len(asked) == 1
    mind._think_if_due(5000.0, away=True)
    monkeypatch.setattr(bm, "_playing", lambda: True)
    mind._think_if_due(6000.0, away=False)
    assert len(asked) == 1


# ── the music of the PC ──

SONG = Track("Gasolina [HD]", "Daddy Yankee", "Firefox", True, 1, 192, "F")


def test_she_puts_her_headphones_on_when_music_starts(mind, body, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bm, "_song", lambda: SONG)
    monkeypatch.setattr(bm, "_PAUSE_S", (0.0, 0.0))
    mind.tick(100.0)
    order = fake.orders("fidget")[-1]
    assert order["name"] == "music" and order["seconds"] >= 60 and "sonaba «Gasolina (HD)»" in mind.note()
    fake.scene("")
    body.order("state")
    mind.tick(400.0)  # the same song: she goes on with her own things
    assert mind._acts[-1][1] != "musica"


def test_she_takes_them_off_when_the_music_ends_but_not_what_he_asked_for(mind, body, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bm, "_song", lambda: SONG)
    mind.tick(100.0)
    fake.scene("music")
    fake.got.clear()
    mind.tick(110.0)
    assert not fake.orders("stop")
    monkeypatch.setattr(bm, "_song", lambda: None)
    mind.tick(120.0)
    assert len(fake.orders("stop")) == 1
    fake.scene("music")  # this one he asked for
    mind.tick(130.0)
    assert len(fake.orders("stop")) == 1


def test_her_plan_knows_what_sounds(mind, monkeypatch):
    assert "Suena" not in mind._now()
    monkeypatch.setattr(bm, "_song", lambda: SONG)
    assert "Suena «Gasolina (HD)» de Daddy Yankee en Firefox." in mind._now()


def test_no_plan_when_the_pc_has_no_memory_left(mind, body, fake, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(bm, "_ask", lambda *a, **k: asked.append(1) or (None, "x"))
    monkeypatch.setattr(bm, "_room", lambda: False)
    mind._think_if_due(1000.0, away=False)
    assert asked == []
    monkeypatch.setattr(bm, "_room", lambda: True)
    mind._think_if_due(1010.0, away=False)
    assert asked == [1]


def test_the_memory_left_is_read_from_windows(monkeypatch):
    monkeypatch.setattr(bm, "_ROOM_GB", 0.0)
    assert bm._room()
    if bm.os.name == "nt":
        monkeypatch.setattr(bm, "_ROOM_GB", 10.0 ** 6)
        assert not bm._room()


def test_she_attends_him_before_her_own_things(mind, body, fake):  # noqa: F811
    fake.got.clear()
    body.turn_started()
    mind.tick(100.0)
    body.turn_ended()
    body.on_state("SPEAKING")
    mind.tick(200.0)
    body.on_state("LISTENING")
    mind.tick(200.0 + bm._AFTER_HIM_S / 2)      # a moment for him to answer
    fake.scene("read")                          # he asked her to read
    body.order("state")
    mind.tick(900.0)
    assert not mind._acts and not fake.orders("fidget") and not fake.orders("walk")


def test_her_own_pose_ends_when_she_talks_but_one_he_asked_for_stays(mind, body, fake):  # noqa: F811
    assert body.do("leer", 60, own=True) == ""
    body.on_state("SPEAKING")
    assert until(lambda: fake.state["scene"] == "")
    body.on_state("LISTENING")
    assert body.do("leer", 60) == ""
    body.on_state("SPEAKING")
    time.sleep(0.4)
    assert fake.state["scene"] == "read"


def test_he_can_turn_it_off(mind, monkeypatch):
    monkeypatch.setattr(bm, "_enabled", lambda: False)
    mind.tick(100.0)
    assert not mind._acts


# ── while she talks ──

def test_the_tag_is_hers_and_nobody_reads_it():
    assert bm.split("Jajaja, qué malo. [CUERPO: risa]") == (["risa"], "Jajaja, qué malo.")
    assert bm.split("Hola [cuerpo: sonrisa], ¿cómo va?") == (["sonrisa"], "Hola, ¿cómo va?")
    assert bm.split("Sin nada [1]") == ([], "Sin nada [1]")
    assert bm.split("¡Jajaja! *[Risa]*") == (["Risa"], "¡Jajaja!")
    assert bm.split("Mirá la lista [leído] y [x]") == ([], "Mirá la lista [leído] y [x]")
    moves, text = bm.split("[CUERPO: beso]")
    assert moves == ["beso"] and text and "[" not in text


def test_she_moves_with_her_words_after_saying_them(mind, body, fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(eb, "_CHEER_WAIT_S", 0.2)
    body.express(["risa"])
    body.on_state("SPEAKING")
    time.sleep(0.5)
    assert fake.state["mood"] != "laugh"        # it would cover her lips
    body.on_state("LISTENING")
    assert until(lambda: fake.state["mood"] == "laugh")


def test_a_face_in_the_tag_is_worn_while_she_talks(mind, body, fake):  # noqa: F811
    body.express(["triste"])
    body.saying("¡Qué alegría, genial!")
    body.on_state("SPEAKING")
    assert until(lambda: fake.state["mood"] == "sad")


def test_every_chat_drops_the_tag_and_only_his_move_her():
    import inspect
    from core import gemini_text_chat
    turn = inspect.getsource(gemini_text_chat.GeminiTextChat._with_turn_notes)
    assert "body_mind.split(reply)" in turn and "eris_body.express(" in turn


# ── she knows herself ──

def test_the_mirror_tells_her_how_she_looks_and_she_keeps_it(mind, body, monkeypatch):  # noqa: F811
    from actions.eris_body import eris_body
    monkeypatch.setattr(eb, "_body", body)
    body.mind = mind
    monkeypatch.setattr(bm, "_ask", lambda *a, **k: ("Llevo un top blanco y una pollera negra.", None))
    assert "top blanco" in eris_body({"action": "mirror"})
    assert "top blanco" in body.note()
    assert "top blanco" in bm.Mind(body).note()          # also after a restart
    monkeypatch.setattr(bm, "_picture", lambda: "")
    assert "No pude" in eris_body({"action": "mirror"})


def test_her_note_says_the_body_is_hers(mind, body, fake):  # noqa: F811
    body.mind = mind
    note = body.note()
    assert "[CUERPO:" in note and "risa" in note
    assert "laugh" not in note      # its own names are not "new gestures"


def test_the_tool_acts_an_emotion(mind, body, fake, monkeypatch):  # noqa: F811
    from actions.eris_body import eris_body
    monkeypatch.setattr(eb, "_body", body)
    assert eris_body({"action": "mood", "name": "vergüenza"}).startswith("Hecho")
    assert fake.state["mood"] == "embarrassed"
    assert "puchero" in eris_body({"action": "mood", "name": "xx"})
    assert eris_body({"action": "look", "name": "mouse"}).startswith("Hecho")


@pytest.mark.parametrize("text, move", [("jajaja", "laugh"), ("dame un beso", "kiss"), ("te odio", "cry"), ("sos fea", "pout")])
def test_his_words_reach_her_whole_body(mind, body, fake, text, move):  # noqa: F811
    body.heard(text)
    assert until(lambda: fake.state["mood"] == move)
