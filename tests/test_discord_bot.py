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

    async def join_owner(self):
        self.calls.append(("join_owner",))
        return self.owner_in_call

    async def leave_all(self):
        self.calls.append(("leave_all",))
        return True

    owner_in_call = True


def test_the_owner_can_ask_her_to_join_the_call_from_the_private_chat():
    core, seen = _core()
    core.voice = FakeVoice()
    m = _msg("no te veo, entra a la llamada", dm=True)
    assert run(core.on_message(m)) == "joined"
    assert core.voice.calls == [("join_owner",)] and seen == []
    assert m.channel.sent == ["¡Voy para allá!"]


def test_from_the_private_chat_she_says_when_the_owner_is_in_no_call_she_can_reach():
    core, seen = _core()
    core.voice = FakeVoice()
    core.voice.owner_in_call = False
    m = _msg("eris vení a la llamada", dm=True)
    assert run(core.on_message(m)) == "joined"
    assert seen == []
    assert "No te veo en ninguna llamada" in m.channel.sent[0]
    assert "llamadas privadas" in m.channel.sent[0]


def test_the_owner_can_send_her_out_of_the_call_from_the_private_chat():
    core, seen = _core()
    core.voice = FakeVoice()
    m = _msg("salite de la llamada", dm=True)
    assert run(core.on_message(m)) == "left"
    assert core.voice.calls == [("leave_all",)] and seen == []


def test_a_stranger_cannot_move_her_from_a_private_chat():
    core, seen = _core()
    core.voice = FakeVoice()
    assert run(core.on_message(_msg("entra a la llamada", dm=True, author=42))) == "ignored"
    assert core.voice.calls == [] and seen == []


def _voice_client(guilds):
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=lambda k: None)
    vm = db.VoiceManager(NS(guilds=guilds), core)
    joined = []

    async def join(channel):
        joined.append(channel.id)
    vm.join = join
    return vm, joined


def _guild(gid, owner, members):
    return NS(id=gid, owner_id=owner, voice_client=None,
              get_member=lambda uid: members.get(uid))


def test_join_owner_finds_the_owners_call_in_one_of_the_owners_servers():
    in_call = NS(voice=NS(channel=NS(id=5)))
    idle = NS(voice=None)
    vm, joined = _voice_client([_guild(1, OWNER, {OWNER: idle}), _guild(2, OWNER, {OWNER: in_call})])
    assert run(vm.join_owner()) is True and joined == [5]


def test_join_owner_never_follows_into_someone_elses_server():
    in_call = NS(voice=NS(channel=NS(id=5)))
    vm, joined = _voice_client([_guild(1, 1234, {OWNER: in_call})])
    assert run(vm.join_owner()) is False and joined == []


def test_both_discord_prompts_know_she_can_join_calls():
    for text in (db._ADDITION, db._OWNER_ADDITION):
        assert "llamadas de voz" in text and "solo de texto" in text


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


# Music (odd/tasks/eris-discord-music.md S4) ----------------------------------

class MusicVoice(FakeVoice):
    def __init__(self, reply="Pongo Despacito."):
        super().__init__()
        self.reply = reply

    async def music(self, guild, member, text, command=None):
        self.calls.append(("music", guild.id, member.id, command or text))
        return self.reply

    async def music_owner(self, text, command=None):
        self.calls.append(("music_owner", command or text))
        return self.reply


def test_asking_for_a_song_in_the_server_plays_it_without_the_brain():
    core, seen = _core()
    core.voice = MusicVoice()
    m = _msg("Eris poné despacito", author=42)
    assert run(core.on_message(m)) == "music"
    assert core.voice.calls == [("music", 77, 42, "Eris poné despacito")] and seen == []
    assert m.channel.sent == ["Pongo Despacito."]


def test_a_phrase_that_is_not_music_still_reaches_the_brain():
    core, seen = _core()
    core.voice = MusicVoice(reply=None)
    m = _msg("Eris contame algo", author=42)
    assert run(core.on_message(m)) == "answered" and seen


def test_the_owner_can_ask_for_music_from_the_private_chat():
    core, seen = _core()
    core.voice = MusicVoice()
    m = _msg("poné despacito", dm=True)
    assert run(core.on_message(m)) == "music"
    assert core.voice.calls == [("music_owner", "poné despacito")] and seen == []


class _VC:
    def __init__(self, channel=None):
        self.channel = channel
        self.played = []

    def is_connected(self):
        return self.channel is not None

    def is_playing(self):
        return False

    def play(self, source, after=None):
        self.played.append(source)


class _Player:
    def __init__(self, busy=False):
        self.busy = busy
        self.handled = []

    async def handle(self, cmd):
        self.handled.append(cmd)
        return f"ok {cmd[0]}"


def _music_vm(vc=None, owner_member=None):
    guild = NS(id=3, owner_id=OWNER, voice_client=vc, get_member=lambda uid: owner_member)
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=lambda k: None)
    vm = db.VoiceManager(NS(guilds=[guild]), core, log=lambda *a: None)
    joined, player = [], _Player()

    async def join(channel):
        joined.append(channel.id)
        guild.voice_client = _VC(channel)
    vm.join = join
    vm._player = lambda g: player
    vm._players[guild.id] = player
    return vm, guild, joined, player


def test_a_song_request_brings_her_into_the_callers_call():
    vm, guild, joined, player = _music_vm()
    member = NS(id=42, voice=NS(channel=NS(id=8, guild=guild)))
    assert run(vm.music(guild, member, "Eris poné despacito")) == "ok play"
    assert joined == [8] and player.handled == [("play", "despacito")]


def test_a_song_request_from_someone_outside_any_call_says_how():
    vm, guild, joined, player = _music_vm()
    reply = run(vm.music(guild, NS(id=42, voice=None), "Eris poné despacito"))
    assert "canal de voz" in reply and joined == [] and player.handled == []


def test_controls_without_music_are_left_to_the_brain():
    vm, guild, _, player = _music_vm(vc=_VC(NS(id=8)))
    assert run(vm.music(guild, NS(id=42, voice=None), "Eris pausa")) is None
    player.busy = True
    assert run(vm.music(guild, NS(id=42, voice=None), "Eris pausa")) == "ok pause"


def test_music_from_the_private_chat_goes_to_the_owners_call():
    owner = NS(id=OWNER, voice=NS(channel=NS(id=8)))
    vm, guild, joined, player = _music_vm(owner_member=owner)
    owner.voice.channel.guild = guild
    assert run(vm.music_owner("poné despacito")) == "ok play" and joined == [8]


def test_music_from_the_private_chat_with_no_call_says_so():
    vm, *_ = _music_vm(owner_member=NS(id=OWNER, voice=None))
    assert "No te veo en ninguna llamada" in run(vm.music_owner("poné despacito"))
    assert run(vm.music_owner("contame algo")) is None


def test_her_voice_goes_through_the_mixer():
    vc = _VC(NS(id=8))
    vm, guild, *_ = _music_vm(vc=vc)

    async def go():
        task = asyncio.get_running_loop().create_task(vm._play(guild, b"\x01\x00" * 1920))
        await asyncio.sleep(0.01)
        mixer = vc.played[0]
        mixer.read()
        await asyncio.wait_for(task, 1)
    run(go())


def test_when_her_brain_asks_for_music_in_the_chat_it_plays():
    core, seen = _core(replies={"Juan: Eris usá Jockie y poné algo":
                                "[MUSICA: Daft Punk - One More Time] ¡Va!"})
    core.voice = MusicVoice(reply=None)
    m = _msg("Eris usá Jockie y poné algo", author=42, name="Juan")
    core.voice.reply = None
    run(core.on_message(m))
    assert ("music", 77, 42, ("play", "Daft Punk - One More Time")) in core.voice.calls
    assert m.channel.sent == ["¡Va!"]


def test_the_prompt_teaches_her_the_music_tag_and_that_she_plays_it_herself():
    assert "[MUSICA:" in db._CALLS and "Jockie" in db._CALLS


def test_the_chat_brain_sees_what_music_is_playing():
    core, seen = _core()
    core.voice = MusicVoice(reply=None)
    core.voice.music_state = lambda guild: "[MÚSICA EN LA LLAMADA: suena A]"
    run(core.on_message(_msg("Eris qué onda", author=42)))
    assert seen and seen[0][1].startswith("[MÚSICA EN LA LLAMADA: suena A]")


def test_interrupting_stops_her_voice_but_not_the_music():
    vm, guild, *_ = _music_vm(vc=_VC(NS(id=8)))
    calls = []
    vm._speakers[guild.id] = NS(cancel=lambda: calls.append("cancel"))
    vm._mixers[guild.id] = NS(clear_voice=lambda: calls.append("clear"))
    vm.interrupt(guild)
    assert calls == ["cancel", "clear"]


def test_the_voice_prompt_asks_for_natural_talk():
    for phrase in ("Nunca te quejes de que te llamen", "No repitas", "mamando gallo"):
        assert phrase in db._ADDITION


def test_she_counts_as_speaking_while_her_next_line_is_being_made():
    vm, guild, *_ = _music_vm(vc=_VC(NS(id=8)))
    vm._mixers[guild.id] = NS(speaking=lambda: False)
    vm._speakers[guild.id] = NS(busy=lambda: True)
    assert vm._speaking(guild) is True
    vm._speakers[guild.id] = NS(busy=lambda: False)
    assert vm._speaking(guild) is False


def test_an_empty_brain_answer_in_the_chat_becomes_a_short_natural_line():
    core, _ = _core()
    core.brain_factory = lambda key: (lambda text: "")
    m = _msg("Eris hola", author=42, name="Juan")
    run(core.on_message(m))
    assert m.channel.sent == [db._STUCK]


# odd/tasks/eris-discord-live.md S9-S10 ---------------------------------------

def _joining_vm(monkeypatch):
    guild = NS(id=3, owner_id=OWNER, voice_client=None)
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=lambda k: object())
    vm = db.VoiceManager(NS(guilds=[guild]), core, log=lambda *a: None)
    said = []
    vm._listen = lambda g: None
    vm._speaker = lambda g: NS(say=said.append)

    async def no_report(g):
        return None
    vm._dave_report = no_report

    async def connect(cls=None):
        guild.voice_client = _VC(channel)
        return guild.voice_client
    channel = NS(id=8, guild=guild, connect=connect)
    import core.discord_ear as de
    monkeypatch.setattr(de, "install_dave", lambda: None)
    return vm, core, channel, said


def test_a_new_call_starts_without_the_old_calls_talk(monkeypatch):
    vm, core, channel, _ = _joining_vm(monkeypatch)
    old = core._brain(("voice", 3))
    core._introduced[("voice", 3)] = {42}
    run(vm.join(channel))
    assert ("voice", 3) not in core._introduced  # she recalls each person once more
    assert core._brain(("voice", 3)) is not old


def test_a_call_that_fails_once_is_tried_again(monkeypatch):
    vm, _, channel, said = _joining_vm(monkeypatch)
    monkeypatch.setattr(db, "JOIN_RETRY_WAIT", 0)
    works, tries = channel.connect, []

    async def connect(cls=None):
        tries.append(cls)
        if len(tries) == 1:
            raise OSError(22, "no resources")
        return await works(cls)
    channel.connect = connect
    run(vm.join(channel))
    assert len(tries) == 2 and len(said) == 1


def test_her_arrival_line_changes_from_call_to_call(monkeypatch):
    vm, core, channel, said = _joining_vm(monkeypatch)
    for _ in range(12):
        channel.guild.voice_client = None
        run(vm.join(channel))
    assert len(set(said)) >= 4
    assert all(a != b for a, b in zip(said, said[1:]))
    assert "¡Hola! Ya llegué. ¿De qué estamos hablando?" not in said
