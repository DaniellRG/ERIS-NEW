"""Ideas taken from videos of people who built their own AI (odd/tasks/eris-personality.md T5, T6).

T5: a reply never opens with the same short sentence as one of her last replies.
T6: in the owner's chats she writes her own memories ([RECORDAR: ...]) and
questions for later ([SEGUIMIENTO: ...]); the tags never reach the chat.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time

import pytest

from core import memory_tags, owner_facts, presence, turn_notes
from core.turn_notes import ReplyMemory


# ── T5: repeated openings ────────────────────────────────────────────────────

def _memory(*replies):
    m = ReplyMemory()
    for r in replies:
        m.add(r)
    return m


def test_a_repeated_opening_sentence_is_dropped():
    m = _memory("Listo, Soul. Pongo algo tranqui para arrancar la noche.")
    out = turn_notes.trim_repeated_opening("Listo, Soul. algo con energía para cambiar el aire.", m)
    assert out == "Algo con energía para cambiar el aire."


def test_an_answer_that_only_starts_like_an_old_one_is_kept():
    m = _memory("La capital de Francia es París. Es una ciudad hermosa y enorme.")
    reply = "La capital de Italia es Roma. Es una ciudad hermosa con mucha historia."
    assert turn_notes.trim_repeated_opening(reply, m) == reply


@pytest.mark.parametrize("reply", [
    "Listo, Soul. Dale.",                       # the rest is too short to stand alone
    "No, Soul. Eso no lo puedo hacer desde acá, sorry.",  # a negation carries meaning
    "Buenas noches. Hoy tenemos música nueva para la llamada.",  # never said before
    "Listo, Soul y compañía, acá vamos sin pausa con todo",  # one sentence only
])
def test_other_replies_stay_as_they_are(reply):
    m = _memory("Listo, Soul. Pongo algo tranqui para arrancar la noche.",
                "No, Soul. Ya te dije que no me sé esa canción.")
    assert turn_notes.trim_repeated_opening(reply, m) == reply


# ── T6: tags ─────────────────────────────────────────────────────────────────

def test_split_takes_the_tags_out_of_the_reply():
    facts, follow, clean = memory_tags.split(
        "¡Suerte mañana! [RECORDAR: Daniel tiene examen de cálculo el martes] "
        "Vas a romperla. [SEGUIMIENTO: ¿Cómo te fue en el examen de cálculo?]")
    assert facts == ["Daniel tiene examen de cálculo el martes"]
    assert follow == ["¿Cómo te fue en el examen de cálculo?"]
    assert clean == "¡Suerte mañana! Vas a romperla."


def test_a_reply_without_tags_is_unchanged():
    assert memory_tags.split("Hola, ¿todo bien?") == ([], [], "Hola, ¿todo bien?")


def test_a_reply_that_was_only_a_tag_still_says_something():
    _, _, clean = memory_tags.split("[RECORDAR: le gusta el reggaetón viejo]")
    assert clean.strip()


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_tags, "FOLLOWUPS_PATH", tmp_path / "followups.json")
    monkeypatch.setattr(memory_tags, "_vault_dir", lambda: tmp_path / "vault")
    monkeypatch.setattr(owner_facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(owner_facts, "_OLD", {})
    return tmp_path


def test_save_keeps_the_memory_with_the_others_and_the_question(store):
    now = time.mktime((2026, 12, 21, 21, 30, 0, 0, 0, -1))
    memory_tags.save(["Daniel tiene examen el martes"], ["¿Cómo te fue en el examen?"], now=now)
    assert [(f.text, f.day) for f in owner_facts.everything()] == [("Daniel tiene examen el martes", "2026-12-21")]
    kept = json.loads((store / "followups.json").read_text(encoding="utf-8"))
    assert [k["text"] for k in kept] == ["¿Cómo te fue en el examen?"]


def test_a_question_is_due_after_six_hours_and_asked_once(store):
    t0 = 1_800_000_000
    memory_tags.save([], ["¿Cómo te fue en el examen?"], now=t0)
    assert memory_tags.due_followup(now=t0 + 3600) is None          # too soon
    item = memory_tags.due_followup(now=t0 + 7 * 3600)
    assert item["text"] == "¿Cómo te fue en el examen?"
    memory_tags.mark_asked(item["id"])
    assert memory_tags.due_followup(now=t0 + 8 * 3600) is None      # never twice


def test_an_old_question_is_never_asked(store):
    t0 = 1_800_000_000
    memory_tags.save([], ["¿Cómo te fue en el examen?"], now=t0)
    assert memory_tags.due_followup(now=t0 + 15 * 86400) is None


def test_small_talk_asks_a_due_question_before_a_generic_line(store, monkeypatch):
    t0 = 1_800_000_000
    memory_tags.save([], ["¿Cómo te fue en el examen?"], now=t0)
    monkeypatch.setattr(memory_tags.time, "time", lambda: t0 + 7 * 3600)
    assert presence.next_small_talk(15) == "¿Cómo te fue en el examen?"
    assert presence.next_small_talk(15) in sum(presence._LINES.values(), [])


def test_only_the_owners_chats_are_told_about_the_tags(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    assert "[RECORDAR:" in turn_notes.build("hola", ReplyMemory(), recall=True)
    assert "[RECORDAR:" not in turn_notes.build("hola", ReplyMemory(), recall=False)


# ── wiring in every chat ─────────────────────────────────────────────────────

def _chat(monkeypatch, reply, recall):
    from core.gemini_text_chat import GeminiTextChat
    chat = object.__new__(GeminiTextChat)
    chat._turn_notes, chat._recall_memories, chat._replies = True, recall, ReplyMemory()
    monkeypatch.setattr(turn_notes, "build", lambda *a, **kw: "")
    saved = []
    monkeypatch.setattr(memory_tags, "save", lambda facts, follow, now=None: saved.append((facts, follow)))

    async def _failover(text):
        return reply

    chat._chat_failover = _failover
    return chat, saved


def test_the_owners_chat_saves_the_tags_and_never_shows_them(monkeypatch):
    chat, saved = _chat(monkeypatch, "¡Qué bueno! [RECORDAR: adoptó un gato llamado Miso]", True)
    assert asyncio.run(chat.chat("adopté un gato")) == "¡Qué bueno!"
    assert saved == [(["adoptó un gato llamado Miso"], [])]


def test_a_server_chat_never_saves_but_still_hides_the_tags(monkeypatch):
    chat, saved = _chat(monkeypatch, "¡Qué bueno! [RECORDAR: Soul adoptó un gato]", False)
    assert asyncio.run(chat.chat("adopté un gato")) == "¡Qué bueno!"
    assert saved == []


def test_the_chat_drops_a_repeated_opening(monkeypatch):
    chat, _ = _chat(monkeypatch, "Listo, Soul. Ahora va una de cumbia para levantar.", False)
    chat._replies.add("Listo, Soul. Pongo algo tranqui para arrancar la noche.")
    assert asyncio.run(chat.chat("otra")) == "Ahora va una de cumbia para levantar."


def test_a_question_about_a_day_waits_until_that_day_is_over(store):
    told = datetime.datetime(2026, 12, 26, 20, 0).timestamp()
    memory_tags.save([], ["¿Cómo te fue en el examen?"], now=told, about="2027-01-20")
    memory_tags.save([], ["¿Terminaste el libro?"], now=told)

    def asked(*moment):
        due = memory_tags.due_followup(datetime.datetime(*moment).timestamp())
        return due["text"] if due else None
    assert asked(2026, 12, 27, 9) == "¿Terminaste el libro?"      # not the exam, which is weeks away
    assert asked(2027, 1, 20, 18) is None                         # today: it may not be over
    assert asked(2027, 1, 21, 9) == "¿Cómo te fue en el examen?"  # older than 14 days, but fresh news
    assert asked(2027, 2, 10, 9) is None
