"""Tools that do not fit the request travel in few words (core/gemini_text_chat.py)."""
import copy
import json

import pytest

import core.gemini_text_chat as gtc
from core.tool_declarations import TOOL_DECLARATIONS


def whole(name):
    return next(d for d in TOOL_DECLARATIONS if d["name"] == name)


def offered(text, most=120):
    return {d["name"]: d for d in gtc._select_tools_for_intent(text, most)}


def weight(decls):
    return len(json.dumps(list(decls), ensure_ascii=False))


def test_the_tools_of_the_request_travel_whole():
    tools = offered("¿qué clima hace en Madrid?")
    assert tools["weather_report"] == whole("weather_report")
    assert tools["screen_mark"] == whole("screen_mark")  # a core tool, always whole
    assert offered("cierra la ventana")["window_manager"] == whole("window_manager")  # of its domain


@pytest.mark.parametrize("text", ["hola", "coloca una música en youtube", "abre el programa clipforge studio"])
def test_a_request_weighs_much_less_and_offers_the_same_tools(text):
    tools = offered(text)
    assert len(tools) == 120
    assert weight(tools.values()) < 0.75 * weight(whole(n) for n in tools)


def test_a_short_tool_can_still_be_called():
    for decl in TOOL_DECLARATIONS:
        short = gtc._in_short(decl)
        old, new = decl.get("parameters") or {}, short.get("parameters") or {}
        props = new.get("properties") or {}
        assert short["name"] == decl["name"] and short["description"]
        assert set(old.get("required") or []) <= set(props) and new.get("required") == old.get("required")
        assert all(props[k].get("type") == old["properties"][k].get("type") for k in props)
        assert all(props[k].get("enum") == old["properties"][k].get("enum") for k in props)
        assert weight([short]) <= weight([decl])


def test_the_actions_of_a_short_tool_are_kept():
    decl = {"name": "x", "description": "Hace cosas. " * 40, "parameters": {"type": "OBJECT", "properties": {
        "action": {"type": "STRING", "description": "abrir | cerrar | listar"},
        "ruta": {"type": "STRING", "description": "Dónde está el archivo que se quiere abrir"}}, "required": ["ruta"]}}
    short = gtc._in_short(decl)
    assert short["parameters"]["properties"]["action"]["description"] == "abrir | cerrar | listar"
    assert short["parameters"]["properties"]["ruta"] == {"type": "STRING"}
    assert len(short["description"]) <= 121 and short["description"].endswith("cosas…")


def test_the_registry_is_not_touched():
    before = copy.deepcopy(TOOL_DECLARATIONS)
    offered("hola")
    assert TOOL_DECLARATIONS == before


def test_a_tool_declared_again_is_shortened_again():
    first = {"name": "nueva_tool_x", "description": "Una cosa."}
    assert gtc._in_short(first)["description"] == "Una cosa."
    assert gtc._in_short({"name": "nueva_tool_x", "description": "Otra."})["description"] == "Otra."


@pytest.mark.parametrize("text, domain, there", [
    ("gracias por todo", "ia", False),            # "ia" inside "gracias"
    ("abre el programa", "codigo", False),        # "pr" inside "programa"
    ("¿qué opinas de la IA?", "ia", True),
    ("subí el PR", "codigo", True),
    ("abrí la calculadora", "sistema", True),     # the way he says it
    ("cerrá la ventana", "sistema", True),
    ("mandale un mensajito por whatsapp", "comunicacion", True),
    ("mis documentos", "archivos", True),
])
def test_a_domain_is_named_by_whole_words(text, domain, there):
    assert (domain in gtc._detect_domains(text)) is there
