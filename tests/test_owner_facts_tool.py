"""The owner sees, adds, corrects and deletes what she knows by talking (actions/owner_facts.py, eris-remembers S4, S6)."""
import asyncio
import types

import pytest

from actions.owner_facts import owner_facts as tool
from core import owner, owner_facts, owner_notes, turn_notes


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(owner_facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(owner_facts, "_OLD", {})
    monkeypatch.setattr(owner, "owner_name", lambda: "Ana")
    return tmp_path


def _texts():
    return [f.text for f in owner_facts.everything()]


def _some():
    for text, kind in (("Estudia enfermería", "quien"), ("Le gusta el sushi", "gusto"), ("Le gusta el café con leche", "gusto"), ("Su hermana se llama Laura", "persona")):
        owner_facts.add(text, kind)


def test_what_do_you_know_about_me():
    assert "no tengo nada anotado" in tool({"action": "list"}).lower()
    _some()
    said = tool({})
    assert all(text in said for text in _texts()) and said.index("Quién sos") < said.index("Tu gente") < said.index("Lo que te gusta")
    assert tool({"action": "list", "text": "mi hermana"}).count("\n- ") == 1
    assert "Estudia enfermería" in tool({"action": "list", "text": "mi trabajo"})     # nothing with those words: she sees it all


def test_remember_this():
    assert "Toca la guitarra" in tool({"action": "add", "text": "Toca la guitarra", "kind": "gusto"})
    assert [(f.kind, f.text) for f in owner_facts.everything()] == [("gusto", "Toca la guitarra")]
    assert "ya lo tenía" in tool({"action": "add", "text": "toca la guitarra"})
    assert "no las guardo" in tool({"action": "add", "text": "Su contraseña es perro123"}) and len(_texts()) == 1
    assert "qué tengo que recordar" in tool({"action": "add"})


def test_forget_this_and_bring_it_back():
    _some()
    said = tool({"action": "forget", "text": "que me gusta el sushi"})
    assert "Le gusta el sushi" in said and "deshacer" in said and "Le gusta el sushi" not in _texts()
    assert "Le gusta el sushi" in tool({"action": "undo"}) and "Le gusta el sushi" in _texts()
    assert "nada para deshacer" in tool({"action": "undo"})


def test_when_several_match_none_is_deleted():
    _some()
    said = tool({"action": "forget", "text": "lo que me gusta"})
    assert "sushi" in said and "café" in said and len(_texts()) == 4
    assert "Listo" in tool({"action": "forget", "text": "Le gusta el sushi"}) and "Le gusta el sushi" not in _texts()


def test_when_nothing_matches_she_says_it_and_shows_what_there_is():
    _some()
    said = tool({"action": "forget", "text": "la moto"})
    assert "No encontré" in said and "Le gusta el sushi" in said and len(_texts()) == 4
    assert "qué tengo que olvidar" in tool({"action": "forget"})


def test_correct_this():
    _some()
    said = tool({"action": "change", "text": "mi hermana", "new_text": "Su hermana se llama Lorena"})
    assert "Laura" in said and "Lorena" in said and "Su hermana se llama Lorena" in _texts() and len(_texts()) == 4
    assert "new_text" in tool({"action": "change", "text": "mi hermana"})
    assert "no las guardo" in tool({"action": "change", "text": "mi hermana", "new_text": "La clave de su hermana es casa99"})


def test_everything_is_only_deleted_from_the_window(monkeypatch):
    from gui.widgets import memories_window
    shown = []
    monkeypatch.setattr(memories_window, "show", lambda: shown.append(1) or True)
    _some()
    said = tool({"action": "forget", "text": "todo lo que sabés de mí"})
    assert shown and "ventana" in said and len(_texts()) == 4
    assert "ventana" in tool({"action": "show"}) and len(shown) == 2
    monkeypatch.setattr(memories_window, "show", lambda: False)
    assert "No pude abrir" in tool({"action": "show"})


def test_the_name_is_not_forgotten(monkeypatch):
    class Name:
        def read(self):
            return [("nombre", "quien", "Se llama Ana", "")]
    monkeypatch.setattr(owner_facts, "_OLD", {"trato": Name()})
    assert "nombre" in tool({"action": "forget", "text": "Se llama Ana"}) and _texts() == ["Se llama Ana"]


def test_noting_by_herself_is_turned_off_and_on(monkeypatch):
    seen = []
    monkeypatch.setattr(owner_notes, "turn", seen.append)
    assert "me lo pidas" in tool({"action": "off"}) and "sola" in tool({"action": "on"}) and seen == [False, True]
    assert "list" in tool({"action": "bailar"})


# ── every turn of the owner's chats carries it ──

def test_the_owners_chats_carry_what_she_knows_and_a_server_never(monkeypatch):
    for name in ("mood_line", "_recall", "_body", "_focus", "_study", "_music", "_his_words", "_by_voice"):
        monkeypatch.setattr(turn_notes, name, lambda *a: "")
    _some()
    memory = turn_notes.ReplyMemory()
    assert "[LO QUE SABÉS DE Ana]" in turn_notes.build("hola", memory, recall=True)
    assert "Laura" not in turn_notes.build("hola", memory, recall=False)


# ── the older tool writes in the same place ──

def test_the_older_save_tool_writes_here_and_keeps_her_lessons_apart(monkeypatch):
    from actions.save_memory import save_memory
    from memory import memory_manager
    kept = []
    monkeypatch.setattr(memory_manager, "remember", lambda *a: kept.append(a))
    assert "Ya no juega Aion" in save_memory({"category": "notes", "key": "user_game", "value": "Ya no juega Aion"})
    save_memory({"category": "preferences", "key": "color_favorito", "value": "verde"})
    save_memory({"category": "lecciones", "key": "git", "value": "no usar stash"})
    assert _texts() == ["Ya no juega Aion", "color favorito: verde"] and owner_facts.everything()[1].kind == "gusto"
    assert kept == [("lecciones", "git", "no usar stash")]
    assert "no las guardo" in save_memory({"key": "wifi", "value": "la clave es casa2026"})
    assert "Error" in save_memory({"key": "algo"}) and "Error" in save_memory({"value": "algo"})


def test_the_name_goes_where_the_name_lives(monkeypatch):
    from actions.save_memory import save_memory
    names = []
    monkeypatch.setattr(owner_facts, "rename", lambda name: names.append(name))
    assert "Ana María" in save_memory({"category": "user_info", "key": "user_name", "value": "Ana María"})
    assert names == ["Ana María"] and _texts() == []


def test_the_dispatcher_says_what_really_happened(monkeypatch):
    from core import tool_dispatcher
    monkeypatch.setattr(tool_dispatcher, "get_manager", lambda: types.SimpleNamespace(register_task=lambda *a, **k: None, task_completed=lambda *a, **k: None))
    ui = types.SimpleNamespace(muted=True, set_state=lambda *a: None, write_log=lambda *a: None, gate_global=False)
    dispatcher = tool_dispatcher.ToolDispatcher(types.SimpleNamespace(ui=ui))
    call = types.SimpleNamespace(id="1", name="save_memory", args={"key": "wifi", "value": "la clave es casa2026"})
    answer = asyncio.run(dispatcher.execute(call))
    assert "no las guardo" in answer.response["result"] and _texts() == []


def test_the_tool_is_offered_in_every_turn():
    from core import gemini_text_chat, tool_registry
    from core.tool_declarations import TOOL_DECLARATIONS
    declared = next(d for d in TOOL_DECLARATIONS if d["name"] == "owner_facts")
    assert "owner_facts" in gemini_text_chat._CORE_TOOLS and tool_registry.get_tool("owner_facts").__wrapped__ is tool
    for words in ("qué sabés de mí", "acordate de que", "olvidate de"):
        assert words in declared["description"]
