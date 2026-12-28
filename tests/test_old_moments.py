"""She brings up something she was told days ago: no model, no real memories."""
import json
import random
from datetime import date

import pytest

from core import old_moments as om
from core import owner_facts, presence, turn_notes

DAY = 86400
NOW = 1_800_000_000.0           # 2027-01-15


def _fact(id, text, days_ago, kind="proyecto", **more):
    return owner_facts.Fact(id=id, kind=kind, text=text, day=date.fromtimestamp(NOW - days_ago * DAY).isoformat(), **more)


@pytest.fixture
def facts(monkeypatch, tmp_path):
    kept = [_fact("a", "Está armando una maqueta de un faro", 14, said="estoy armando una maqueta de un faro")]
    monkeypatch.setattr(om, "STATE", tmp_path / "old_moments.json")
    monkeypatch.setattr(om.owner_facts, "everything", lambda: list(kept))
    monkeypatch.setattr(om, "_enabled", lambda: True)
    return kept


def _says(text, asked=None):
    def ask(prompt):
        if asked is not None:
            asked.append(prompt)
        return text if text is None else json.dumps({"decir": text})
    return ask


def test_she_comes_back_to_what_he_told_her(facts):
    asked = []
    assert om.take(NOW) == ""
    assert om.prepare(NOW, _says("Hace dos semanas andabas con la maqueta del faro. ¿Cómo quedó?", asked))
    assert "maqueta de un faro" in asked[0] and "dos semanas" in asked[0]
    assert om.take(NOW + 60) == "Hace dos semanas andabas con la maqueta del faro. ¿Cómo quedó?"
    assert om.take(NOW + 60) == ""


def test_what_he_forgot_or_corrected_does_not_come_back(facts):
    om.prepare(NOW, _says("¿Cómo quedó la maqueta?"))
    gone = facts.pop()
    assert om.take(NOW) == ""
    facts.append(owner_facts.Fact(**{**gone.__dict__, "text": "Está armando un barco"}))
    assert om.take(NOW) == ""


def test_not_too_often_and_not_the_same_again(facts):
    facts.append(_fact("b", "Le gusta escalar los domingos", 20, "gusto"))
    om.prepare(NOW, _says("¿Y la maqueta del faro? ¿Seguís con escalar?"), random.Random(1))
    assert om.take(NOW)
    asked = []
    assert not om.prepare(NOW + DAY, _says("maqueta escalar", asked)) and not asked
    assert om.prepare(NOW + 3 * DAY, _says("maqueta faro escalar", asked)) and om.take(NOW + 3 * DAY)
    assert not om.prepare(NOW + 6 * DAY, _says("maqueta faro escalar", asked)) and len(asked) == 1
    assert om.prepare(NOW + 61 * DAY, _says("maqueta faro escalar", asked))


def test_only_what_is_a_week_old_and_worth_a_talk(facts):
    facts[:] = [_fact("n", "Se llama Ana", 30, "quien", fixed=True), _fact("q", "¿Cómo te fue?", 30, "pregunta"),
                _fact("r", "Empezó a leer un libro", 3), owner_facts.Fact("s", "cosa", "Tiene un gato")]
    asked = []
    assert not om.prepare(NOW, _says("libro gato", asked)) and not asked


def test_nothing_sad_is_brought_up_as_small_talk(facts):
    """A real light model asked how it was going with a dog that had died."""
    asked = []
    for text in ("Murió su perro Toby", "Se separó de su pareja", "Su abuela está internada", "Lo echaron del trabajo",
                 "Está en duelo por su tío", "Tuvo un accidente con la moto"):
        facts[:] = [_fact("t", text, 30, "persona", said="eso")]
        assert not om.prepare(NOW, _says(text, asked)), text
    assert not asked
    facts[:] = [_fact("t", "Está armando una maqueta", 30)]
    assert not om.prepare(NOW, lambda prompt: json.dumps({"triste": True, "decir": "¿Y la maqueta?"}))


def test_a_line_about_something_else_is_not_said(facts):
    for text in ("¿Cómo anda tu perro?", "", "x" * 300, "Mirá https://maqueta.com", None):
        assert not om.prepare(NOW, _says(text)) and om.take(NOW) == "", text


def test_a_failure_is_tried_again_another_time_not_every_minute(facts):
    asked = []
    om.prepare(NOW, _says(None, asked))
    om.prepare(NOW + 600, _says("la maqueta", asked))
    assert len(asked) == 1
    assert om.prepare(NOW + 7 * 3600, _says("¿Y la maqueta?", asked))


def test_how_long_ago_in_words():
    for days, words in ((7, "hace una semana"), (9, "hace unos días"), (14, "hace dos semanas"), (30, "hace un mes"), (75, "hace dos meses"),
                        (365, "hace un año"), (800, "hace dos años")):
        assert om.ago(days) == words


def test_small_talk_uses_it_after_the_questions(monkeypatch):
    from core import memory_tags
    started = []
    monkeypatch.setattr(memory_tags, "due_followup", lambda: None)
    monkeypatch.setattr(om, "take", lambda: "¿Y la maqueta?")
    monkeypatch.setattr(om, "prepare_later", lambda: started.append(1))
    assert presence.next_small_talk(15) == "¿Y la maqueta?" and not started
    monkeypatch.setattr(om, "take", lambda: "")
    assert presence.next_small_talk(15) in sum(presence._LINES.values(), []) and started


# ── what she said by herself ──

def test_her_chats_know_what_she_has_just_said(monkeypatch):
    monkeypatch.setattr(turn_notes, "_OWN", [])
    assert turn_notes._own_lines() == ""
    turn_notes.said_alone("¿Cómo te fue en el examen?")
    note = turn_notes._own_lines()
    assert note.startswith("[LO QUE DIJISTE RECIÉN]") and "¿Cómo te fue en el examen?" in note
    for n in range(5):
        turn_notes.said_alone(f"línea {n}")
    note = turn_notes._own_lines()
    assert "línea 4" in note and "línea 2" not in note
    turn_notes._OWN[:] = [(when - turn_notes.OWN_S - 1, text) for when, text in turn_notes._OWN]
    assert turn_notes._own_lines() == ""


def test_only_the_owners_chats_get_it(monkeypatch):
    monkeypatch.setattr(turn_notes, "_OWN", [])
    turn_notes.said_alone("¿Cómo te fue en el examen?")
    assert "examen" in turn_notes.build("bien", turn_notes.ReplyMemory(), recall=True)
    assert "examen" not in turn_notes.build("bien", turn_notes.ReplyMemory(), recall=False)


def test_every_line_she_starts_is_kept(monkeypatch):
    from core.runtime.speech import SpeechMixin
    monkeypatch.setattr(turn_notes, "_OWN", [])

    class Host(SpeechMixin):
        class ui:
            express_emotion = staticmethod(lambda text: None)

        class _cascade_voice_obj:
            announce = staticmethod(lambda text: True)
    Host()._announce("¿Y la maqueta?")
    assert "maqueta" in turn_notes._own_lines()
