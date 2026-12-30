"""ERIS on Discord: images, the owner's private tools and remembering people
(odd/tasks/eris-foundations.md S11a-S11c)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

import core.discord_bot as db

OWNER = 500
BOT = 900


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

    async def send(self, text=None, **kwargs):
        self.sent.append(text)
        return NS(id=len(self.sent))

    def typing(self):
        class _T:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False
        return _T()


def _file(data=b"PNG", mime="image/png", size=None, name="foto.png"):
    async def read():
        return data
    return NS(content_type=mime, size=len(data) if size is None else size, filename=name, read=read)


def _msg(text, author=OWNER, name="Dani", dm=False, attachments=(), channel=None):
    guild = None if dm else NS(id=77, name="soul", owner_id=OWNER)
    return NS(content=text, author=NS(id=author, display_name=name, bot=False), guild=guild,
              channel=channel or Channel(), mentions=[], reference=None,
              attachments=list(attachments))


def _core(see=None):
    seen = []

    def brain_factory(key):
        def brain(text):
            seen.append((key, text))
            return "dale"
        return brain
    looked = []

    def default_see(image, mime, question):
        looked.append((image, mime, question))
        return "un gato naranja durmiendo"
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=brain_factory,
                          see=see or default_see)
    return core, seen, looked


def run(coro):
    return asyncio.run(coro)


# S11a: images ----------------------------------------------------------------

def test_she_looks_at_an_image_sent_with_her_name():
    core, seen, looked = _core()
    m = _msg("eris mirá mi gato", author=42, name="Juan", attachments=[_file(b"IMG")])
    assert run(core.on_message(m)) == "answered"
    assert looked == [(b"IMG", "image/png", "eris mirá mi gato")]
    turn = seen[0][1]
    assert turn.startswith("Juan: eris mirá mi gato")
    assert "Juan mandó una imagen" in turn and "un gato naranja durmiendo" in turn
    assert m.channel.sent == ["dale"]


def test_an_image_alone_in_private_is_described():
    core, seen, looked = _core()
    m = _msg("", dm=True, attachments=[_file(mime="image/jpeg")])
    assert run(core.on_message(m)) == "answered"
    assert looked[0][1] == "image/jpeg"
    assert "un gato naranja durmiendo" in seen[0][1]


def test_an_image_nobody_sent_to_her_is_not_looked_at():
    core, seen, looked = _core()
    m = _msg("miren esto", author=42, attachments=[_file()])
    assert run(core.on_message(m)) == "quiet"
    assert looked == [] and seen == []


def test_files_that_are_not_images_or_too_big_are_skipped():
    core, seen, looked = _core()
    m = _msg("eris fijate", attachments=[
        _file(b"%PDF", mime="application/pdf", name="a.pdf"),
        _file(b"BIG", size=db._IMAGE_MAX_BYTES + 1)])
    assert run(core.on_message(m)) == "answered"
    assert looked == [] and seen[0][1] == "Dani: eris fijate"


def test_at_most_three_images_are_looked_at():
    core, seen, looked = _core()
    m = _msg("eris", attachments=[_file(bytes([i])) for i in range(5)])
    run(core.on_message(m))
    assert len(looked) == 3


def test_when_no_vision_model_answers_she_says_so_and_skips_the_brain():
    def blind(image, mime, question):
        raise RuntimeError("cuota agotada")
    core, seen, _ = _core(see=blind)
    m = _msg("eris qué ves", attachments=[_file()])
    assert run(core.on_message(m)) == "unseen"
    assert seen == []
    assert m.channel.sent and m.channel.sent[0].startswith("No pude ver la imagen")


def test_the_default_eye_is_the_telegram_vision_with_a_discord_prompt(monkeypatch):
    from core import telegram_channel
    calls = []
    monkeypatch.setattr(telegram_channel, "see_image",
                        lambda image, mime, question="", intro=None: calls.append(intro) or "x")
    assert db.see_image(b"I", "image/png", "q") == "x"
    assert "discord" in calls[0].lower()


# S11b: the owner's private messages can run tools, with Yes/No buttons ------

class Msg:
    """A sent Discord message that can be edited."""

    def __init__(self, text, view):
        self.content, self.view, self.edits = text, view, []

    async def edit(self, content=None, view="keep"):
        self.edits.append((content, view))


class DMChannel(Channel):
    def __init__(self):
        super().__init__(cid=5)
        self.messages = []

    async def send(self, text=None, view=None, **kwargs):
        self.sent.append(text)
        m = Msg(text, view)
        self.messages.append(m)
        return m


def test_only_the_owners_private_chat_gets_tools():
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT)
    dm = core.brain_factory(("dm", OWNER))
    assert dm.tools is True and dm.ask == core.ask_owner
    for key in (("guild", 77, 1), ("voice", 77), ("dm", 42)):
        brain = core.brain_factory(key)
        assert brain.tools is False and brain.ask is None


def _fake_chat(monkeypatch):
    built = {}

    class Chat:
        def __init__(self, tool_dispatcher=None, offer_tools=True, recall_memories=False,
                     learning_channel=None):
            built.update(dispatcher=tool_dispatcher, offer_tools=offer_tools,
                         recall_memories=recall_memories, learning_channel=learning_channel)

        def refresh_system_prompt(self, extra=""):
            built["extra"] = extra

    class Dispatcher:
        def __init__(self, host):
            self.host = host
    import core.gemini_text_chat as gtc
    import core.tool_dispatcher as td
    monkeypatch.setattr(gtc, "GeminiTextChat", Chat)
    monkeypatch.setattr(td, "ToolDispatcher", Dispatcher)
    return built


def test_the_private_brain_uses_the_gated_dispatcher_and_asks_in_discord(monkeypatch):
    built = _fake_chat(monkeypatch)
    asked = []
    db.Brain(tools=True, ask=lambda q: asked.append(q) or True).warm()
    host = built["dispatcher"].host
    assert host.gate_global is False and host._session_id == "discord"
    assert host.ask("¿Abro el bloc de notas?") is True and asked == ["¿Abro el bloc de notas?"]
    assert built["offer_tools"] is True and built["extra"] == db._OWNER_ADDITION
    assert built["recall_memories"] is True


def test_a_server_brain_still_runs_no_tools(monkeypatch):
    built = _fake_chat(monkeypatch)
    db.Brain().warm()
    assert isinstance(built["dispatcher"], db.NoTools) and built["offer_tools"] is False
    assert built["extra"] == db._ADDITION


def test_a_server_brain_never_reads_the_owners_notes(monkeypatch):
    """Review R1-001: anyone in a server could ask about the owner's diary."""
    built = _fake_chat(monkeypatch)
    db.Brain().warm()
    assert built["recall_memories"] is False


def test_the_prompts_say_where_she_can_and_cannot_act():
    assert "privado" in db._ADDITION.lower()
    owner = db._OWNER_ADDITION.lower()
    assert "herramientas" in owner and "sí/no" in owner and "nunca digas que hiciste" in owner


def test_a_button_counts_only_from_the_owner_and_only_once():
    ap = db.Approvals()
    token, slot = ap.open()
    assert ap.press(token, user_id=42, owner_id=OWNER, yes=True) == "ignored"
    assert ap.press("other", user_id=OWNER, owner_id=OWNER, yes=True) == "stale"
    assert ap.press(token, user_id=OWNER, owner_id=OWNER, yes=False) == "denied"
    assert ap.press(token, user_id=OWNER, owner_id=OWNER, yes=True) == "stale"
    assert slot["event"].is_set() and slot["answer"] is False


def _bot_loop():
    import threading
    loop = asyncio.new_event_loop()
    th = threading.Thread(target=loop.run_forever, daemon=True)
    th.start()
    return loop, th


def _asking_core(timeout=2):
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT, brain_factory=lambda k: lambda t: "ok",
                          make_view=lambda token: ("VIEW", token))
    core.approvals.timeout = timeout
    loop, _ = _bot_loop()
    channel = DMChannel()
    core._loop, core._owner_dm = loop, channel
    return core, loop, channel


def _ask_in_background(core):
    import threading
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("r", core.ask_owner("¿Abro Spotify?")))
    th.start()
    return th, box


def _wait_for(cond):
    import time
    end = time.time() + 2
    while not cond() and time.time() < end:
        time.sleep(0.01)


def test_the_owner_says_yes_with_the_button():
    core, loop, channel = _asking_core()
    th, box = _ask_in_background(core)
    _wait_for(lambda: channel.messages)
    msg = channel.messages[0]
    assert msg.content == "Necesito tu permiso:\n\n¿Abro Spotify?"
    token = msg.view[1]
    assert core.approvals.press(token, user_id=OWNER, owner_id=OWNER, yes=True) == "approved"
    th.join(2)
    loop.call_soon_threadsafe(loop.stop)
    assert box["r"] is True
    assert msg.edits == [("¿Abro Spotify?\n\nPermitido.", None)]


def test_no_answer_in_time_means_no():
    core, loop, channel = _asking_core(timeout=0.2)
    th, box = _ask_in_background(core)
    th.join(3)
    loop.call_soon_threadsafe(loop.stop)
    assert box["r"] is False
    assert channel.messages[0].edits[0][0].endswith("Sin respuesta: no lo hice.")
    assert core.approvals._pending == {}


def test_without_a_private_chat_to_ask_in_the_answer_is_no():
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT)
    assert core.ask_owner("¿Borro todo?") is False


def test_the_owners_private_message_sets_where_to_ask():
    core, _, _ = _core()
    channel = Channel(9)
    run(core.on_message(_msg("hola", dm=True, channel=channel)))
    assert core._owner_dm is channel and core._loop is not None


def test_the_real_buttons_ignore_a_stranger_and_obey_the_owner():
    pytest.importorskip("discord")
    core = db.DiscordCore(owner_id=OWNER, bot_id=BOT)

    class Response:
        def __init__(self):
            self.out = []

        async def send_message(self, text, ephemeral=False):
            self.out.append((text, ephemeral))

    async def press(view, label, user):
        button = next(b for b in view.children if b.label == label)
        response = Response()
        await button.callback(NS(user=NS(id=user), response=response))
        return response.out

    async def go():
        token, slot = core.approvals.open()
        view = core._buttons(token)
        assert await press(view, "Sí, dale", 42) == [("Solo mi dueño puede responder esto.", True)]
        assert not slot["event"].is_set()
        assert await press(view, "Sí, dale", OWNER) == [("Hecho", True)]
        assert slot["answer"] is True
        assert await press(view, "No", OWNER) == [("Esa pregunta ya no está esperando.", True)]
    run(go())


# odd/tasks/eris-discord-live.md S1, S6 --------------------------------------

def _answering_chat(monkeypatch, answer):
    built = _fake_chat(monkeypatch)
    import core.gemini_text_chat as gtc

    class Chat:
        def __init__(self, tool_dispatcher=None, offer_tools=True):
            pass

        def refresh_system_prompt(self, extra=""):
            pass

        async def chat(self, text):
            return answer
    monkeypatch.setattr(gtc, "GeminiTextChat", Chat)
    return built


def test_with_no_cloud_brain_she_answers_with_the_local_model(monkeypatch):
    _answering_chat(monkeypatch, "No hay backend de lenguaje disponible.")
    import core.local_vision as lv
    asked = []
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: (
        asked.append(parts[0]["text"]) or ("¡Qué onda, Juan!", None)))
    assert db.Brain()("Juan: hola Eris") == "¡Qué onda, Juan!"
    assert "Juan: hola Eris" in asked[0]


def test_with_no_brain_at_all_the_error_text_is_never_said(monkeypatch):
    _answering_chat(monkeypatch, "No hay backend de lenguaje disponible.")
    import core.local_vision as lv
    monkeypatch.setattr(lv, "ask", lambda parts, json_mode=False: (None, "Ollama apagado"))
    assert db.Brain()("Juan: hola") == ""


def test_a_normal_answer_never_reaches_the_local_model(monkeypatch):
    _answering_chat(monkeypatch, "Hola Juan")
    import core.local_vision as lv
    monkeypatch.setattr(lv, "ask", lambda *a, **k: pytest.fail("local model asked"))
    assert db.Brain()("Juan: hola") == "Hola Juan"


def test_the_prompts_say_she_cannot_watch_streams():
    for prompt in (db._ADDITION, db._OWNER_ADDITION):
        assert "transmisiones" in prompt and "imágenes" in prompt


def test_the_call_prompt_says_a_transcript_can_be_wrong():
    assert "transcripción" in db._ADDITION
