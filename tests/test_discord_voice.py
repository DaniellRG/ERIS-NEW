"""ERIS in Discord voice calls: join, greet, say goodbye, leave alone
(odd/tasks/eris-discord.md S4-S5)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import numpy as np
import pytest

import core.discord_voice as dv

OWNER = 500
BOT = 900


def _member(mid, name="Juan", bot=False, guild_owner=OWNER):
    return NS(id=mid, display_name=name, bot=bot, guild=NS(id=77, owner_id=guild_owner))


def _vc(cid, members=()):
    return NS(id=cid, members=list(members))


def _state(channel):
    return NS(channel=channel)


def decide(member, before, after, bot_channel=None):
    return dv.voice_actions(member, _state(before), _state(after), bot_channel,
                            owner_id=OWNER, bot_id=BOT)


def test_she_follows_the_owner_into_a_call():
    room = _vc(1, [_member(OWNER, "Dani")])
    assert decide(_member(OWNER, "Dani"), None, room) == [("join", room)]


def test_she_does_not_follow_strangers_or_other_servers():
    room = _vc(1, [_member(42)])
    assert decide(_member(42), None, room) == []
    assert decide(_member(OWNER, guild_owner=1), None, room) == []


def test_someone_joining_her_call_is_greeted_by_name():
    room = _vc(1, [_member(OWNER, "Dani"), _member(42, "Juan")])
    acts = decide(_member(42, "Juan"), None, room, bot_channel=room)
    assert acts[0][0] == "say" and "Juan" in acts[0][1]


def test_someone_leaving_her_call_gets_a_goodbye():
    room = _vc(1, [_member(OWNER, "Dani"), _member(BOT, "Eris", bot=True)])
    acts = decide(_member(42, "Juan"), room, None, bot_channel=room)
    assert acts[0][0] == "say" and "Juan" in acts[0][1]


def test_when_the_last_person_leaves_she_leaves_too():
    room = _vc(1, [_member(BOT, "Eris", bot=True)])
    assert decide(_member(OWNER, "Dani"), room, None, bot_channel=room) == [("leave",)]


def test_other_bots_coming_and_going_are_ignored():
    room = _vc(1, [_member(OWNER, "Dani"), _member(7, "Music", bot=True)])
    assert decide(_member(7, "Music", bot=True), None, room, bot_channel=room) == []


def test_muting_or_moving_inside_the_same_call_is_not_a_join():
    room = _vc(1, [_member(OWNER, "Dani"), _member(42, "Juan")])
    assert decide(_member(42, "Juan"), room, room, bot_channel=room) == []


def test_when_the_owner_moves_to_another_call_she_follows():
    a, b = _vc(1, [_member(BOT, "Eris", bot=True), _member(42)]), _vc(2, [_member(OWNER, "Dani")])
    assert ("join", b) in decide(_member(OWNER, "Dani"), a, b, bot_channel=a)


@pytest.mark.parametrize("text,expected", [
    ("Eris vení a la llamada", "join"), ("eris entra al canal de voz", "join"),
    ("eris unite a la call", "join"), ("eris salite de la llamada", "leave"),
    ("eris andate del canal de voz", "leave"), ("eris contame un chiste", None),
    ("eris que llamada mas larga", None),
    ("entonces salte de la llamada", "leave"), ("desconectate eris", "leave"),
])
def test_voice_commands_in_text(text, expected):
    assert dv.voice_command(text) == expected


def test_pcm_is_converted_to_discords_48k_stereo():
    mono = (np.arange(480, dtype=np.int16) * 10).tobytes()  # 20 ms at 24 kHz
    out = dv.to_discord_pcm(mono, rate=24000)
    arr = np.frombuffer(out, dtype=np.int16).reshape(-1, 2)
    assert arr.shape == (960, 2)  # 20 ms at 48 kHz, two channels
    assert (arr[:, 0] == arr[:, 1]).all()
    assert len(out) % 3840 == 0  # whole 20 ms frames


def test_empty_audio_stays_empty():
    assert dv.to_discord_pcm(b"", rate=24000) == b""


def test_greetings_vary():
    seen = {dv.greeting("Juan") for _ in range(40)}
    assert len(seen) > 2 and all("Juan" in g for g in seen)


def test_the_speaker_plays_lines_in_order_and_survives_a_bad_one():
    played = []

    def synth(text):
        if text == "boom":
            raise RuntimeError("tts down")
        return text.encode()

    async def play(pcm):
        played.append(pcm)

    async def go():
        sp = dv.Speaker(synth=synth, play=play, log=lambda *_: None)
        sp.start()
        for t in ("hola", "boom", "chau"):
            sp.say(t)
        await sp.drain()
        await sp.close()
    asyncio.run(go())
    assert played == [b"hola", b"chau"]


def test_cancel_drops_what_she_was_going_to_say():
    import asyncio as aio
    played = []

    async def play(pcm):
        played.append(pcm)
        await aio.sleep(0.05)

    async def go():
        sp = dv.Speaker(synth=lambda t: t.encode(), play=play, log=lambda *a: None)
        sp.start()
        for line in ("uno", "dos", "tres"):
            sp.say(line)
        await aio.sleep(0.02)
        sp.cancel()
        await aio.sleep(0.2)
        sp.say("cuatro")
        await aio.sleep(0.1)
        await sp.close()
    aio.run(go())
    assert played == [b"uno", b"cuatro"]


def test_she_counts_as_speaking_while_her_line_is_still_being_made():
    import asyncio as aio
    import threading
    gate = threading.Event()
    seen = {}

    def synth(text):
        gate.wait(2)
        return text.encode()

    async def play(pcm):
        pass

    async def go():
        sp = dv.Speaker(synth=synth, play=play, log=lambda *a: None)
        assert sp.busy() is False
        sp.start()
        sp.say("hola")
        await aio.sleep(0.05)  # dequeued, synthesis running, nothing in the mixer yet
        seen["making"] = sp.busy()
        sp.cancel()
        seen["cancelled"] = sp.busy()
        gate.set()
        await sp.drain()
        seen["done"] = sp.busy()
        await sp.close()
    aio.run(go())
    assert seen == {"making": True, "cancelled": False, "done": False}
