"""ERIS on Discord, text part (odd/tasks/eris-discord.md S1-S3)."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

import core.discord_bot as db

OWNER = 500
BOT = 900
TOKEN = "fake-discord-token-for-tests-" + "z" * 24  # not token-shaped on purpose


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_STATE_PATH", tmp_path / "discord_state.json")
    monkeypatch.setattr(db, "_KEYS_PATH", tmp_path / "api_keys.json")
    from core import discord_people
    monkeypatch.setattr(discord_people, "PEOPLE_PATH", tmp_path / "discord_people.json")
    from core import discord_style
    monkeypatch.setattr(discord_style, "STYLE_PATH", tmp_path / "discord_style.json")
    return tmp_path


class Channel:
    def __init__(self, cid=1):
        self.id = cid
        self.sent = []

    async def send(self, text):
        self.sent.append(text)

    def typing(self):
        class _T:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False
        return _T()


def _msg(text, author=OWNER, name="Dani", guild_owner=OWNER, dm=False, bot=False,
         mentions=(), reply_to=None, channel=None):
    guild = None if dm else NS(id=77, name="soul", owner_id=guild_owner)
    ref = NS(resolved=NS(author=NS(id=reply_to))) if reply_to else None
    return NS(content=text, author=NS(id=author, display_name=name, bot=bot), guild=guild,
              channel=channel or Channel(), mentions=[NS(id=m) for m in mentions], reference=ref)


def _core(replies=None):
    seen = []

    def brain_factory(key):
        def brain(text):
            seen.append((key, text))
            return (replies or {}).get(text, f"eco: {text}")
        return brain
    return db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=brain_factory), seen


def run(coro):
    return asyncio.run(coro)


# S2: where she lives ---------------------------------------------------------

def test_she_answers_in_the_owners_server_when_named():
    core, seen = _core()
    m = _msg("Eris contame un chiste", author=42, name="Juan")
    assert run(core.on_message(m)) == "answered"
    assert seen == [(("guild", 77, 1), "Juan: Eris contame un chiste")]
    assert m.channel.sent == ["eco: Juan: Eris contame un chiste"]


def test_a_server_the_owner_did_not_create_is_ignored():
    core, seen = _core()
    m = _msg("eris hola", guild_owner=123)
    assert run(core.on_message(m)) == "ignored"
    assert seen == [] and m.channel.sent == []


def test_a_strangers_direct_message_is_ignored():
    core, seen = _core()
    m = _msg("hola eris", author=42, dm=True)
    assert run(core.on_message(m)) == "ignored" and seen == []


def test_the_owner_can_talk_to_her_in_private():
    core, seen = _core()
    m = _msg("hola", dm=True)
    assert run(core.on_message(m)) == "answered"
    assert m.channel.sent == ["eco: Dani: hola"]


def test_bots_and_herself_are_ignored():
    core, seen = _core()
    assert run(core.on_message(_msg("eris hola", author=BOT))) == "ignored"
    assert run(core.on_message(_msg("eris hola", author=7, bot=True))) == "ignored"
    assert seen == []


def test_without_a_paired_owner_nothing_is_answered():
    core = db.DiscordCore(owner_id=None, bot_id=BOT, brain_factory=lambda k: lambda t: "x")
    assert run(core.on_message(_msg("eris hola"))) == "ignored"


# S3: when she speaks ---------------------------------------------------------

@pytest.mark.parametrize("kwargs", [
    {"text": "che Eris, ¿qué opinás?"},
    {"text": "qué opinás", "mentions": (BOT,)},
    {"text": "jaja buena", "reply_to": BOT},
    {"text": "ERIS!!"},
])
def test_she_answers_when_addressed(kwargs):
    core, seen = _core()
    text = kwargs.pop("text")
    assert run(core.on_message(_msg(text, author=42, **kwargs))) == "answered"


@pytest.mark.parametrize("text", ["hola a todos", "la serie es buenísima", "prerisa"])
def test_she_stays_quiet_when_nobody_talks_to_her(text):
    core, seen = _core()
    assert run(core.on_message(_msg(text, author=42))) == "quiet"
    assert seen == []


def test_a_bot_mention_is_shown_as_her_name():
    core, seen = _core()
    run(core.on_message(_msg(f"<@{BOT}> hola", author=42, name="Juan", mentions=(BOT,))))
    assert seen[-1][1] == "Juan: Eris hola"


def test_each_channel_keeps_its_own_conversation():
    core, seen = _core()
    run(core.on_message(_msg("eris a", channel=Channel(1))))
    run(core.on_message(_msg("eris b", channel=Channel(2))))
    assert seen[0][0] != seen[1][0]


def test_a_long_answer_is_split_under_discords_limit():
    core, _ = _core(replies={"Dani: eris largo": "x" * 4500})
    m = _msg("eris largo")
    run(core.on_message(m))
    assert len(m.channel.sent) == 3 and all(len(p) <= 2000 for p in m.channel.sent)


def test_a_brain_failure_becomes_a_short_message_without_secrets(monkeypatch):
    monkeypatch.setattr(db, "get_token", lambda: TOKEN)

    def factory(key):
        def brain(text):
            raise RuntimeError(f"boom with {TOKEN}")
        return brain
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=factory)
    m = _msg("eris hola")
    run(core.on_message(m))
    assert m.channel.sent and TOKEN not in m.channel.sent[0]


# Brain: conversation only, no tools -----------------------------------------

def test_tools_are_refused_in_discord():
    out = run(db.NoTools().execute(NS(name="shell_session", args={"command": "dir"})))
    assert "no uso herramientas" in str(out.response).lower()


def test_the_discord_personality_is_in_the_prompt():
    note = db._ADDITION.lower()
    assert "discord" in note and "humor" in note and "herramienta" in note


# S1: setup -------------------------------------------------------------------

def test_the_token_is_saved_without_bom_keeping_other_keys(files):
    (files / "api_keys.json").write_text(json.dumps({"gemini": "k"}), encoding="utf-8")
    db.save_token(TOKEN)
    raw = (files / "api_keys.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    data = json.loads(raw)
    assert data == {"gemini": "k", "discord_bot_token": TOKEN}
    assert db.get_token() == TOKEN


def test_redact_hides_the_token():
    assert TOKEN not in db.redact(f"401 for {TOKEN}", TOKEN)


def test_the_owner_is_paired_only_with_the_exact_code_in_private():
    code = db.new_code()
    assert len(code) == 8 and code.isdigit()
    assert db.pair_from_message(_msg(f"vincular {code}", author=42, guild_owner=42), code) is None
    assert db.pair_from_message(_msg("vincular 00000000", dm=True), code) is None
    assert db.pair_from_message(_msg(f"vincular {code}", author=42, dm=True), code) == 42
    assert db.owner_id() == 42


def test_the_invite_link_asks_only_for_what_she_needs():
    url = db.invite_url(BOT)
    assert f"client_id={BOT}" in url and "scope=bot" in url
    perms = int(url.split("permissions=")[1].split("&")[0])
    assert perms & 0x8 == 0  # never administrator
    for needed in (1024, 2048, 1048576, 2097152):  # view, send, connect, speak
        assert perms & needed


# S4: voice commands written in the chat --------------------------------------

class FakeVoice:
    def __init__(self):
        self.calls = []

    async def join_member(self, member):
        self.calls.append(("join", member.id))
        return True

    async def leave(self, guild):
        self.calls.append(("leave", guild.id))
        return True


def test_asking_her_to_join_the_call_connects_without_the_brain():
    core, seen = _core()
    core.voice = FakeVoice()
    m = _msg("Eris vení a la llamada", author=42)
    assert run(core.on_message(m)) == "joined"
    assert core.voice.calls == [("join", 42)] and seen == []
    assert m.channel.sent


def test_asking_her_to_leave_the_call_disconnects():
    core, seen = _core()
    core.voice = FakeVoice()
    m = _msg("eris salite de la llamada", author=42)
    assert run(core.on_message(m)) == "left"
    assert core.voice.calls == [("leave", 77)] and seen == []


def test_voice_commands_only_count_in_the_owners_server():
    core, _ = _core()
    core.voice = FakeVoice()
    run(core.on_message(_msg("eris vení a la llamada", guild_owner=1)))
    assert core.voice.calls == []


# While she is in a Discord call the desktop voice stays quiet ----------------

class FakeUI:
    def __init__(self, muted=False):
        self.muted = muted


def test_the_desktop_is_muted_during_a_call_and_restored_after():
    ui = FakeUI(muted=False)
    mute = db.DesktopMute(lambda: ui.muted, lambda v: setattr(ui, "muted", v))
    mute(True)
    assert ui.muted is True
    mute(True)  # moving to another call changes nothing
    mute(False)
    assert ui.muted is False


def test_a_desktop_the_owner_had_muted_stays_muted_after_the_call():
    ui = FakeUI(muted=True)
    mute = db.DesktopMute(lambda: ui.muted, lambda v: setattr(ui, "muted", v))
    mute(True)
    mute(False)
    assert ui.muted is True


def test_her_own_voice_state_tells_the_desktop(monkeypatch):
    seen = []
    monkeypatch.setattr(db, "_CALL_HOOKS", [seen.append])
    core, _ = _core()
    vm = db.VoiceManager(client=None, core=core, log=lambda *_: None)
    guild = NS(id=77, owner_id=OWNER, voice_client=None)
    me = NS(id=BOT, display_name="Eris", bot=True, guild=guild)
    room = NS(id=1, members=[])
    run(vm.on_voice_state_update(me, NS(channel=None), NS(channel=room)))
    run(vm.on_voice_state_update(me, NS(channel=room), NS(channel=None)))
    assert seen == [True, False]


def test_a_failing_hook_does_not_break_the_bot(monkeypatch):
    def boom(active):
        raise RuntimeError("ui gone")
    monkeypatch.setattr(db, "_CALL_HOOKS", [boom])
    db._notify_call(True)  # no exception
