"""ERIS's chats, voice, small talk, permission gate and tools feed the learning log."""
import asyncio
import time

import pytest

from core import learning_log


@pytest.fixture
def events(monkeypatch):
    monkeypatch.setattr(learning_log, "_enabled_cache", (float("inf"), True))
    return lambda: list(learning_log.read_events())


def _chat(replies, *, owner=True, channel="pc_text", provider="gemini"):
    from core.gemini_text_chat import GeminiTextChat
    from core.turn_notes import ReplyMemory
    chat = GeminiTextChat.__new__(GeminiTextChat)
    chat._history = []
    chat._system = "BASE"
    chat._system_compact = None
    chat._turn_notes = True
    chat._recall_memories = owner
    chat._learning_channel = channel
    chat._replies = ReplyMemory()
    chat._use_gemini = provider == "gemini"
    chat._use_openrouter = chat._use_xkairo = chat._use_groq = False
    chat._use_ollama = provider == "ollama"
    answers = iter(replies)

    async def fake(text, on_token=None):
        return next(answers)

    async def no_compact():
        return False
    chat._chat_gemini = fake
    chat._chat_ollama = fake
    chat._compact_history = no_compact
    return chat


@pytest.fixture
def quiet_notes(monkeypatch):
    from core import turn_notes
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")


def test_an_owner_chat_reply_is_logged_with_the_backend_that_answered(events, quiet_notes):
    chat = _chat(["Son las tres de la tarde."], provider="ollama")
    reply = asyncio.run(chat.chat("qué hora es"))
    assert reply == "Son las tres de la tarde."
    [event] = events()
    assert event["channel"] == "pc_text"
    assert event["user_text"] == "qué hora es"
    assert event["context"]["provider"] == "ollama"
    assert event["context"]["latency_ms"] >= 0


def test_stream_chat_is_logged_too(events, quiet_notes):
    chat = _chat(["Hola, ¿cómo andás?"], channel="telegram")
    asyncio.run(chat.stream_chat("hola"))
    assert [e["channel"] for e in events()] == ["telegram"]


def test_a_tool_run_during_a_turn_is_linked_to_that_turns_reply(events, quiet_notes):
    from core.tool_dispatcher import _learn_tool
    chat = _chat([])

    async def with_tool(text, on_token=None):
        _learn_tool("system_volume", "ok")
        return "Subí el volumen."
    chat._chat_gemini = with_tool
    learning_log.decision("pc_text", user_text="hola", reply_text="Hola.")  # an earlier turn
    asyncio.run(chat.chat("subí el volumen"))
    *_, sig, decision = events()
    assert sig["kind"] == "tool_ok" and decision["type"] == "decision"
    assert sig["decision_id"] == decision["id"]


def test_a_chat_that_is_not_the_owners_logs_nothing(events, quiet_notes):
    chat = _chat(["Hola a todos en el server."], owner=False, channel=None)
    asyncio.run(chat.chat("hola"))
    assert events() == []


def test_a_voice_turn_is_logged_as_the_cascade_channel(events, quiet_notes):
    chat = _chat(["Te escucho."])
    with learning_log.channel("cascade"):
        asyncio.run(chat.chat("me escuchás"))
    assert [e["channel"] for e in events()] == ["cascade"]
    assert learning_log.current_channel() is None


def test_a_logging_failure_never_changes_the_reply(events, quiet_notes, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("log broken")
    monkeypatch.setattr(learning_log, "decision", boom)
    chat = _chat(["Sigo acá."])
    assert asyncio.run(chat.chat("seguís ahí")) == "Sigo acá."


def test_owner_chats_name_their_learning_channel():
    import inspect

    import eris_cli
    from core import discord_bot, telegram_channel
    from core.runtime import startup
    for mod, name in ((startup, "pc_text"), (telegram_channel, "telegram"),
                      (discord_bot, "discord_owner"), (eris_cli, "cli")):
        assert f'learning_channel="{name}"' in inspect.getsource(mod), mod.__name__


def _cascade(heard):
    from core.cascade_voice import CascadeVoice
    voice = CascadeVoice(transcribe=lambda audio: heard, respond=lambda t: "", speak=lambda t: None,
                         interrupt=lambda: None)
    reply = "Hoy hace un día soleado en Buenos Aires, con veinte grados."
    voice._speaking = reply
    voice._spoke_at = time.monotonic() - 2.0
    return voice, reply


def test_a_stop_phrase_marks_the_reply_she_was_speaking(events):
    did = learning_log.decision("cascade", user_text="cómo está el clima", reply_text="Hoy...")
    voice, reply = _cascade("Para.")
    voice._barge(b"\x00" * 3200, reply)
    [sig] = [e for e in events() if e["type"] == "signal"]
    assert sig["kind"] == "stop_phrase"
    assert sig["decision_id"] == did
    assert sig["value"] >= 2.0


def test_talking_over_her_marks_the_reply_as_cut(events):
    did = learning_log.decision("cascade", user_text="cómo está el clima", reply_text="Hoy...")
    voice, reply = _cascade("Qué hora es en Madrid ahora")
    voice._barge(b"\x00" * 3200, reply)
    [sig] = [e for e in events() if e["type"] == "signal"]
    assert sig["kind"] == "barge_in"
    assert sig["decision_id"] == did


def test_her_own_voice_heard_back_is_no_signal(events):
    learning_log.decision("cascade", user_text="cómo está el clima", reply_text="Hoy...")
    voice, reply = _cascade("Hoy hace un día soleado en Buenos Aires")
    voice._barge(b"\x00" * 3200, reply)
    assert [e for e in events() if e["type"] == "signal"] == []


@pytest.fixture
def observer_state(tmp_path, monkeypatch):
    from core import observer
    monkeypatch.setattr(observer, "STATE_PATH", tmp_path / "observer.json", raising=False)
    monkeypatch.setattr(observer, "_load", lambda: dict(_store))
    monkeypatch.setattr(observer, "_save", lambda data: _store.update(data))
    _store.clear()
    _store.update(observer._fresh_state())
    return observer


_store: dict = {}


def test_a_spontaneous_line_is_a_decision_and_his_answer_marks_it(events, observer_state):
    observer_state.record_comment("¿Seguís con el código?", voice=True)
    observer_state.user_active()
    kinds = [(e["type"], e.get("kind")) for e in events()]
    assert kinds == [("decision", "spontaneous"), ("signal", "small_talk_answered")]
    decision, sig = events()
    assert decision["channel"] == "presence"
    assert sig["decision_id"] == decision["id"]


def test_speaking_again_without_a_pending_line_is_no_signal(events, observer_state):
    observer_state.user_active()
    assert events() == []


def test_a_line_he_never_answered_is_marked(events, observer_state):
    observer_state.record_comment("¿Querés un mate?", voice=True)
    assert observer_state.pop_pending_mimo(idle_seconds=10_000, trim_sec=60)
    assert observer_state.pop_pending_mimo(idle_seconds=10_000, trim_sec=60) is None
    kinds = [e.get("kind") for e in events() if e["type"] == "signal"]
    assert kinds == ["small_talk_unanswered"]


def test_the_owners_answer_to_a_permission_is_logged(events):
    from core.permission_gate import _learn_permission
    _learn_permission("system_volume", True, "user")
    _learn_permission("shell_session", False, "user_no")
    _learn_permission("web_search", True, "safe")  # no question was asked
    sigs = [(e["kind"], e["detail"]) for e in events()]
    assert sigs == [("permission_approved", "system_volume"),
                    ("permission_denied", "shell_session")]


def test_a_tool_result_is_logged_on_the_turn_channel(events):
    from core.tool_dispatcher import _learn_tool
    did = learning_log.decision("pc_text", user_text="subí el volumen", reply_text="Listo.")
    with learning_log.channel("pc_text"):
        _learn_tool("system_volume", "ok")
        _learn_tool("shell_session", "error")
    _learn_tool("web_search", "ok")  # outside an owner turn: not logged
    sigs = [(e["kind"], e["detail"], e["channel"]) for e in events() if e["type"] == "signal"]
    assert sigs == [("tool_ok", "system_volume", "pc_text"),
                    ("tool_error", "shell_session", "pc_text")]
    assert all(e["decision_id"] == did for e in events() if e["type"] == "signal")
