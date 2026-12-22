"""Per-turn notes every chat adds to its prompt (`core/turn_notes.py`)."""
import asyncio

import pytest

from core import turn_notes
from core.turn_notes import ReplyMemory


def test_no_note_before_she_said_anything():
    assert ReplyMemory().note() == ""


def test_note_lists_how_her_last_replies_opened():
    mem = ReplyMemory()
    mem.add("¡Uy, qué buena pregunta! La salsa es lo mejor para bailar un rato.")
    mem.add("Mirá, te digo la verdad: hoy no tengo ganas de nada.")
    note = mem.note()
    assert note.startswith("[NO TE REPITAS]")
    assert "«¡Uy, qué buena pregunta! La salsa" in note
    assert "«Mirá, te digo la verdad: hoy" in note


def test_note_names_phrases_she_already_used_twice():
    mem = ReplyMemory()
    mem.add("Jaja, sos un genio del mal, te lo juro por mi vida entera.")
    mem.add("Bueno, otra vez sos un genio del mal, qué le vamos a hacer.")
    assert "«sos un genio del mal»" in mem.note() or "«un genio del mal»" in mem.note()


def test_memory_keeps_only_the_last_replies():
    mem = ReplyMemory(size=3)
    for i in range(6):
        mem.add(f"Respuesta numero {i} con algo de texto distinto")
    note = mem.note()
    assert "numero 5" in note and "numero 3" in note and "numero 2" not in note


@pytest.mark.parametrize("junk", ["", "ok", "Listo.", "No hay backend de lenguaje disponible.",
                                  "Error de Gemini: cuota agotada (429)"])
def test_errors_and_tiny_replies_are_not_remembered(junk):
    mem = ReplyMemory()
    mem.add(junk)
    assert mem.note() == ""


def test_build_joins_mood_recall_and_repetition(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "[ÁNIMO AHORA] contenta")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "[RECUERDOS RELEVANTES] perro" if "perro" in text else "")
    mem = ReplyMemory()
    mem.add("Hola, qué tal todo por ahí, contame.")
    out = turn_notes.build("y mi perro?", mem, recall=True)
    assert "[ÁNIMO AHORA] contenta" in out and "[RECUERDOS RELEVANTES] perro" in out
    assert "[NO TE REPITAS]" in out
    assert "[RECUERDOS" not in turn_notes.build("hola", mem)


def test_build_survives_broken_parts(monkeypatch):
    def boom(*a):
        raise RuntimeError("x")
    monkeypatch.setattr(turn_notes, "mood_line", boom)
    monkeypatch.setattr(turn_notes, "_recall", boom)
    assert turn_notes.build("lo que sea", ReplyMemory()) == ""


def test_mood_line_reads_her_feeling(monkeypatch):
    from core import emotional_core
    monkeypatch.setattr(emotional_core, "get_sentience", lambda: {
        "label": "divertida", "intensity": 0.7, "cause": "una broma de Daniel"})
    line = turn_notes.mood_line()
    assert "divertida" in line and "una broma de Daniel" in line


# ── wired into GeminiTextChat ──

class _Chat:
    """GeminiTextChat with one fake backend that records the system prompt."""

    def __new__(cls, replies, turn=True):
        from core.gemini_text_chat import GeminiTextChat
        chat = GeminiTextChat.__new__(GeminiTextChat)
        chat._history = []
        chat._system = "BASE"
        chat._system_compact = None
        chat._turn_notes = turn
        chat._replies = ReplyMemory()
        chat._use_gemini = True
        chat._use_openrouter = chat._use_xkairo = chat._use_groq = chat._use_ollama = False
        chat.seen = []
        answers = iter(replies)

        async def fake_gemini(text, on_token=None):
            chat.seen.append(chat._system)
            return next(answers)

        async def no_compact():
            return False
        chat._chat_gemini = fake_gemini
        chat._compact_history = no_compact
        return chat


def test_chat_adds_the_turn_note_and_restores_the_prompt(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    chat = _Chat(["Primera respuesta bastante larga.", "Segunda respuesta distinta."])
    asyncio.run(chat.chat("hola"))
    asyncio.run(chat.chat("y ahora?"))
    assert chat.seen[0] == "BASE"
    assert chat.seen[1].startswith("BASE") and "«Primera respuesta bastante larga.»" in chat.seen[1]
    assert chat._system == "BASE"


def test_stream_chat_gets_it_too(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "[ÁNIMO AHORA] x")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    chat = _Chat(["Una respuesta cualquiera."])
    asyncio.run(chat.stream_chat("hola"))
    assert "[ÁNIMO AHORA] x" in chat.seen[0] and chat._system == "BASE"


def test_internal_chats_can_turn_it_off(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "[ÁNIMO AHORA] x")
    chat = _Chat(["Plan: paso uno, paso dos.", "otro"], turn=False)
    asyncio.run(chat.chat("planificá"))
    asyncio.run(chat.chat("seguí"))
    assert chat.seen == ["BASE", "BASE"]


def test_two_turns_at_once_never_keep_each_others_note(monkeypatch):
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    chat = _Chat([])
    gate = asyncio.Event()
    seen = {}

    async def slow_gemini(text, on_token=None):
        if text == "a":
            await gate.wait()
        seen[text] = chat._system
        gate.set()
        return f"Respuesta para {text} con texto suficiente."
    chat._chat_gemini = slow_gemini
    chat._replies.add("Algo que dijo antes de los dos turnos.")

    async def both():
        await asyncio.gather(chat.chat("a"), chat.chat("b"))
    asyncio.run(both())
    assert seen["a"].count("[NO TE REPITAS]") == 1 and seen["b"].count("[NO TE REPITAS]") == 1
    assert chat._system == "BASE"


def test_a_rebuilt_prompt_mid_turn_is_kept(monkeypatch):
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "[ÁNIMO AHORA] x")
    chat = _Chat([])

    async def rebuilding(text, on_token=None):
        chat._system = "NUEVO"
        return "Una respuesta cualquiera y larga."
    chat._chat_gemini = rebuilding
    asyncio.run(chat.chat("hola"))
    assert chat._system == "NUEVO"


def test_a_prompt_refreshed_inside_a_turn_never_keeps_the_note(monkeypatch):
    """Verifier probe: refresh on a compact backend read the note into the new base."""
    from core import context_builder
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "NOTE<Q>")
    monkeypatch.setattr(context_builder, "build_system_prompt", lambda host, max_chars=0: "BUILT")
    chat = _Chat([])
    chat._system_compact = "COMPACT"
    chat._backend = "ollama:x"

    async def refreshing(text, on_token=None):
        chat.refresh_system_prompt()
        return "Una respuesta cualquiera y larga."
    chat._chat_gemini = refreshing
    asyncio.run(chat.chat("hola"))
    assert "NOTE" not in chat.__dict__["_system_base"]
    assert "NOTE" not in chat.__dict__["_system_compact_base"]



def test_recall_only_when_the_chat_is_the_owners(monkeypatch):
    """Review R1-001: the owner's notes never reach a chat other people use."""
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "[RECUERDOS RELEVANTES] diario privado")
    assert "diario" not in turn_notes.build("y mi perro?", ReplyMemory())
    assert "diario" in turn_notes.build("y mi perro?", ReplyMemory(), recall=True)


def test_a_chat_reads_notes_only_when_built_for_the_owner(monkeypatch):
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "[RECUERDOS RELEVANTES] diario privado")
    for owner in (False, True):
        chat = _Chat(["Una respuesta cualquiera y larga."])
        chat._recall_memories = owner
        asyncio.run(chat.chat("y mi perro?"))
        assert ("diario" in chat.seen[0]) is owner


def test_owner_channels_turn_recall_on():
    """PC chat, Telegram and the CLI talk only with the owner."""
    import inspect
    from core import telegram_channel
    from core.runtime import startup
    for mod in (telegram_channel, startup):
        assert "recall_memories=True" in inspect.getsource(mod)
    from core.gemini_text_chat import GeminiTextChat
    assert inspect.signature(GeminiTextChat).parameters["recall_memories"].default is False
