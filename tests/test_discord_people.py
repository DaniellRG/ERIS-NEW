"""ERIS remembers each person on Discord between conversations
(odd/tasks/eris-foundations.md S11c)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

import core.discord_bot as db
from core import discord_people as dp

OWNER = 500
BOT = 900
DAY1 = datetime(2026, 12, 15, 20, 0)
DAY4 = datetime(2026, 12, 18, 21, 30)


@pytest.fixture
def people(tmp_path):
    return dp.People(tmp_path / "discord_people.json")


def test_a_stranger_has_nothing_to_recall(people):
    assert people.recall(42) == ""


def test_she_remembers_the_name_and_what_they_talked_about(people, tmp_path):
    people.seen(42, "Juan", "me compré una guitarra", "¡Qué lindo! ¿Eléctrica?", when=DAY1)
    note = people.recall(42, now=DAY4)
    assert "Juan" in note and "2026-12-15" in note and "hace 3 días" in note
    assert "me compré una guitarra" in note and "¿Eléctrica?" in note
    saved = json.loads((tmp_path / "discord_people.json").read_text(encoding="utf-8"))
    assert saved["42"]["name"] == "Juan" and saved["42"]["times"] == 1


def test_a_new_nickname_is_kept_with_the_old_ones(people):
    people.seen(42, "Juan", "hola", "hola", when=DAY1)
    people.seen(42, "Juancito", "che", "qué", when=DAY4)
    note = people.recall(42, now=DAY4)
    assert "Juancito" in note and "Juan" in note


def test_only_the_last_talks_are_kept_and_long_lines_are_cut(people):
    for i in range(dp.MAX_TALKS + 4):
        people.seen(42, "Juan", f"mensaje {i} " + "x" * 500, "ok", when=DAY1)
    person = people.get(42)
    assert len(person["talks"]) == dp.MAX_TALKS
    assert person["talks"][-1]["said"].startswith(f"mensaje {dp.MAX_TALKS + 3}")
    assert all(len(t["said"]) <= dp.MAX_LINE for t in person["talks"])
    assert person["times"] == dp.MAX_TALKS + 4


def test_an_unreadable_file_starts_empty_and_is_rewritten(tmp_path):
    path = tmp_path / "discord_people.json"
    path.write_text("{roto", encoding="utf-8")
    people = dp.People(path)
    assert people.recall(42) == ""
    people.seen(42, "Juan", "hola", "hola", when=DAY1)
    assert json.loads(path.read_text(encoding="utf-8"))["42"]["name"] == "Juan"


# In the conversation ---------------------------------------------------------

class Channel:
    def __init__(self, cid=1):
        self.id = cid
        self.sent = []

    async def send(self, text=None, **kwargs):
        self.sent.append(text)

    def typing(self):
        class _T:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False
        return _T()


def _msg(text, author=42, name="Juan", channel=None):
    return NS(content=text, author=NS(id=author, display_name=name, bot=False),
              guild=NS(id=77, name="soul", owner_id=OWNER), channel=channel or Channel(),
              mentions=[], reference=None, attachments=[])


def _core(people):
    seen = []

    def brain_factory(key):
        def brain(text):
            seen.append((key, text))
            return "jaja sí"
        return brain
    return db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=brain_factory,
                          people=people), seen


def test_her_memory_of_a_person_comes_once_per_conversation(people):
    people.seen(42, "Juan", "me compré una guitarra", "¿Eléctrica?", when=DAY1)
    core, seen = _core(people)
    asyncio.run(core.on_message(_msg("eris hola")))
    asyncio.run(core.on_message(_msg("eris cómo va")))
    assert "me compré una guitarra" in seen[0][1] and seen[0][1].endswith("Juan: eris hola")
    assert seen[1][1] == "Juan: eris cómo va"


def test_what_was_said_is_remembered_after_she_answers(people):
    core, _ = _core(people)
    asyncio.run(core.on_message(_msg("eris me gusta el rock")))
    talk = people.get(42)["talks"][-1]
    assert talk["said"] == "eris me gusta el rock" and talk["reply"] == "jaja sí"


def test_a_new_brain_for_the_same_channel_hears_the_memory_again(people, monkeypatch):
    monkeypatch.setattr(db, "_MAX_BRAINS", 1)
    people.seen(42, "Juan", "me compré una guitarra", "ok", when=DAY1)
    core, seen = _core(people)
    asyncio.run(core.on_message(_msg("eris a", channel=Channel(1))))
    asyncio.run(core.on_message(_msg("eris b", channel=Channel(2))))  # evicts channel 1
    asyncio.run(core.on_message(_msg("eris c", channel=Channel(1))))
    assert "guitarra" in seen[2][1]


def test_people_she_ignores_are_not_remembered(people):
    core, _ = _core(people)
    asyncio.run(core.on_message(_msg("hola a todos")))
    assert people.get(42) is None


def test_the_memory_reaches_the_call_too(people):
    from core import discord_ear
    people.seen(42, "Juan", "me compré una guitarra", "ok", when=DAY1)
    core, _ = _core(people)
    heard = []
    listener = discord_ear.Listener(
        transcribe=lambda pcm: "eris qué tal", brain=lambda t: heard.append(t) or "bien",
        say=lambda t: None, humans=lambda: 2, log=lambda *a: None,
        note=lambda uid: core.memory_note(("voice", 77), uid), remember=core.remember)
    listener.handle(42, "Juan", b"\0" * 10)
    listener.handle(42, "Juan", b"\0" * 10)
    assert "guitarra" in heard[0] and heard[0].endswith("(por voz) Juan: eris qué tal")
    assert heard[1] == "(por voz) Juan: eris qué tal"
    assert people.get(42)["talks"][-1] == {
        "when": people.get(42)["talks"][-1]["when"], "said": "eris qué tal", "reply": "bien"}


def test_the_note_says_old_talks_are_background(tmp_path):
    p = dp.People(tmp_path / "people.json")
    p.seen(7, "Juan", "las fixtures volando", "jaja")
    note = p.recall(7)
    assert "no los saques" in note
