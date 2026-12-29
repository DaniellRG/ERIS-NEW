"""Her drawn face without a window: moods, springs, lips, signs and what floats around her."""
import random
import time

import numpy as np
import pytest

import face_effects
import face_pixels as px
from core import face_cues
from face_design import _EMOTION_RULES
from face_life import ASLEEP_AFTER, KEYS, REACTIONS, SLEEPY_AFTER, Life
from face_moods import ALIASES, MOODS, named


def _run(life, seconds, dt=1 / 60):
    for _ in range(round(seconds / dt)):
        life.step(dt)
    return life


def _life(expr="neutral"):
    return Life(expr, random.Random(3))


# ── the moods ─────────────────────────────────────────────────────────────

def test_every_mood_names_only_things_that_exist():
    for name, mood in MOODS.items():
        assert set(mood.face) <= set(px.REST), name
        assert mood.special in ("", "heart", "star", "spiral", "squeeze", "money"), name
        for kind in [*mood.steady, *(k for k, _ in mood.burst)]:
            assert kind in face_effects._WAYS, (name, kind)
        assert mood.icon == "" or mood.icon in face_effects.SPRITES, name
        assert mood.style in face_effects.STYLES, name


def test_every_name_eris_already_used_still_has_a_face():
    old = """neutral grinning rofl tears_of_joy wink smiling loved in_love kiss blush_smile smile_tear yum money
    hug thinking hmm rolling_eyes wry wry_shake wry_nod nausea hot cold party astonished flushed pleading
    holding_tears fearful relieved crying sobbing screaming pouting angry devil happy rest listening pondering
    success affection cool squint awkward_laugh embarrassed shocked surprised focus sleepy music""".split()
    assert [n for n in old if n not in MOODS] == []
    assert all(target in MOODS for target in ALIASES.values())
    assert all(expr in MOODS and reaction in (None, *REACTIONS) for _, expr, reaction in _EMOTION_RULES)
    assert named("DEVIOUS ") == "devil" and named("no such face") == "neutral"


def test_her_signs_can_all_be_written():
    for mood in MOODS.values():
        for text in mood.signs:
            assert all(c == " " or face_effects._letter(c) is not None
                       for c in text.upper()), text


# ── the drawing ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", sorted(MOODS))
def test_every_face_can_be_drawn_at_any_moment(name):
    life = _life()
    life.feel(name, 5)
    for _ in range(12):
        _run(life, 0.09)
        face, air = life.draw()
        for layer in (face, air):
            assert np.isfinite(layer.px).all()
            assert layer.px.min() >= -1e-4 and layer.px[..., 3].max() <= 1.001


def test_a_face_becomes_another_one_little_by_little():
    life = _run(_life(), 0.5)
    life.feel("grinning", 5)
    at = KEYS.index("mouth")
    seen = [life.now[at]]
    for _ in range(40):
        life.step(1 / 60)
        seen.append(life.now[at])
    assert max(abs(b - a) for a, b in zip(seen, seen[1:])) < 2.5     # never a jump
    assert seen[-1] == pytest.approx(13, abs=1.0)


def test_heart_eyes_grow_only_when_the_star_ones_are_gone():
    life = _life()
    life.feel("success", 9)
    _run(life, 1)
    life.feel("in_love", 9)
    assert life.special == "star"
    _run(life, 1)
    assert life.special == "heart" and life.numbers()["special"] > 0.9


# ── her voice ─────────────────────────────────────────────────────────────

def test_her_mouth_opens_with_her_voice_and_rests_when_it_stops():
    life = _run(_life(), 0.3)
    shut = life.numbers()["mouth"]
    life.set_state("speaking")
    life.audio_target = 0.6
    _run(life, 0.25)
    assert life.numbers()["mouth"] > shut + 3
    life.audio_target = 0.0
    _run(life, 0.5)
    assert life.numbers()["mouth"] < 1


def test_her_lips_change_shape_while_she_talks():
    life = _life()
    life.set_state("speaking")
    widths = set()
    for index in range(90):
        life.audio_target = 0.7 if index % 12 < 8 else 0.0
        life.step(1 / 30)
        if life.lips > 0.3:
            widths.add(round(life.numbers()["wide"]))
    assert len(widths) >= 3


def test_her_eyes_stay_open_while_she_listens_and_talks():
    for state in ("listening", "speaking"):
        life = _life()
        life.set_state(state)
        _run(life, 1)
        life.blink, life._blink_at = 0.0, None
        assert life.numbers()["open"] > 0.8


# ── feelings ──────────────────────────────────────────────────────────────

def test_a_feeling_goes_away_by_itself_but_not_in_the_middle_of_a_reply():
    life = _life()
    life.feel("loved", 2)
    assert life.expr == "loved"
    _run(life, 2.2)
    assert life.expr == "neutral"
    life.set_state("speaking")
    life.feel("loved", 2)
    _run(life, 4)
    assert life.expr == "loved"
    life.set_state("idle")
    _run(life, 2.5)
    assert life.expr == "neutral"


def test_what_she_just_felt_is_seen_before_she_starts_thinking():
    life = _life()
    life.feel("smiling", 5)
    life.set_state("thinking")
    _run(life, 1)
    assert life.expr == "smiling"
    _run(life, 2)
    assert life.expr == "thinking"


def test_signs_are_not_shown_one_after_another():
    life = _life()
    life.feel("happy", 2)
    assert life.sign is not None
    _run(life, 3)
    assert life.sign is None
    life.feel("angry", 2)
    assert life.sign is None
    life.feel("hug", 2, "¡VENÍ!")            # asked for: always
    assert life.sign.text == "¡VENÍ!"


def test_music_wins_over_everything_and_gives_her_face_back():
    life = _life()
    life.feel("angry", 9)
    life.set_music(1.0)
    assert life.expr == "music"
    life.set_music(0.0)
    assert life.expr == "angry"


def test_a_reaction_ends_and_another_one_does_not_cut_it():
    life = _life()
    assert life.react("yawn") == "yawn"
    assert life.react("laugh") == ""
    _run(life, REACTIONS["yawn"] + 0.1)
    assert life.reaction is None


def test_left_alone_she_dozes_and_wakes_up_when_called():
    life = _life()
    life.alone = SLEEPY_AFTER + 1
    life.step(1 / 60)
    assert life.expr == "sleepy"
    life.alone = ASLEEP_AFTER + 1
    life.step(1 / 60)
    assert life.expr == "asleep"
    life.set_state("listening")
    assert life.expr == "listening"


def test_she_does_not_doze_when_her_moods_are_off_or_she_is_busy():
    life = _life()
    life.mood = False
    _run(life, 1)
    assert life.alone == 0.0
    life.mood = True
    life.set_state("thinking")
    _run(life, 1)
    assert life.alone == 0.0


# ── what floats ───────────────────────────────────────────────────────────

def test_hearts_come_and_go_and_never_too_many():
    effects = face_effects.Effects(random.Random(1))
    effects.burst("confetti", 200)
    assert len(effects.bits) == face_effects.MOST
    for _ in range(200):
        effects.step(1 / 30)
    assert effects.bits == []
    effects.keep({"heart": 3.0})
    for _ in range(60):
        effects.step(1 / 30)
    assert 2 <= len(effects.bits) <= 8


def test_a_long_sign_is_cut_between_words_and_fits():
    lines = face_effects.lines_of("esto es demasiado largo para un solo cartelito de ella y sigue")
    assert len(lines) == 2 and all(len(line) <= face_effects.LINE for line in lines)
    assert lines[1].endswith("...")
    layer = px.Layer()
    sign = face_effects.Sign("W" * 80, "heart")
    sign.age = 1.0
    sign.draw(layer)
    assert layer.px[..., 3].any()
    assert face_effects.lines_of("") == []


# ── cues from the turn ────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _no_cues():
    face_cues.take()
    face_cues.finished(False)
    yield
    face_cues.take()


@pytest.mark.parametrize("said, mood", [
    ("Hola Eris", "smiling"), ("te quiero mucho", "in_love"), ("jajaja", "grinning"),
    ("¡Qué linda sos!", "blush_smile"), ("Muchas gracias", "loved"), ("sos una tonta", "pouting"),
])
def test_his_words_show_on_her_face(said, mood):
    face_cues.heard(said)
    assert [cue.mood for cue in face_cues.take()] == [mood]


@pytest.mark.parametrize("said", ["te quiero pedir un favor", "abrí la calculadora", "", "hola " + "a" * 90])
def test_other_words_do_not(said):
    face_cues.heard(said)
    assert face_cues.take() == []


def test_a_long_job_done_is_celebrated_and_a_short_one_is_not(monkeypatch):
    face_cues.tool_started("draw_picture")
    face_cues.finished(True)
    assert [c.mood for c in face_cues.take()] == [""]
    now = time.monotonic()
    face_cues.tool_started("draw_picture")
    face_cues.take()
    monkeypatch.setattr(face_cues.time, "monotonic", lambda: now + 60)
    face_cues.finished(True)
    assert [c.mood for c in face_cues.take()] == ["success"]


def test_a_cue_nobody_took_in_time_is_forgotten(monkeypatch):
    face_cues.heard("hola")
    later = time.monotonic() + 30
    monkeypatch.setattr(face_cues.time, "monotonic", lambda: later)
    assert face_cues.take() == []


# ── what it costs ─────────────────────────────────────────────────────────

def test_at_rest_half_of_the_pictures_are_enough():
    life = _run(_life(), 1.6)
    life.blink, life._blink_at = 0.0, None
    assert life.calm()
    life.feel("happy", 3)
    assert not life.calm()


def test_a_layer_gives_only_the_part_that_has_something():
    layer = px.Layer()
    assert layer.image() is None
    layer.put(10, 20, np.ones((3, 5), np.float32), (255, 0, 0))
    x, y, image = layer.image()
    assert (x, y, image.width(), image.height()) == (9, 19, 7, 5)
    assert image.pixelColor(1, 1).red() == 255
    layer.clear()
    assert layer.image() is None and not layer.px.any()
