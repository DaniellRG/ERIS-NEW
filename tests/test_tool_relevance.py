"""Relevance-ranked tool selection (S5 of odd/tasks/eris-agent-runtime.md)."""
import pytest

import core.gemini_text_chat as gtc


def _d(name, desc):
    return {"name": name, "description": desc, "parameters": {"type": "OBJECT", "properties": {}}}


@pytest.fixture
def synthetic(monkeypatch):
    decls = [
        _d("alpha_noise", "Herramienta interna de introspeccion emocional."),
        _d("beta_noise", "Simula mundos internos y suenos."),
        _d("gamma_noise", "Ajusta la personalidad."),
        _d("spotify_control", "Reproduce, pausa o busca canciones y playlists en Spotify."),
        _d("pdf_converter", "Convierte documentos PDF a Word (docx) y viceversa."),
        _d("core_tool", "Siempre presente."),
    ]
    monkeypatch.setattr(gtc, "TOOL_DECLARATIONS", decls)
    monkeypatch.setattr(gtc, "_CORE_TOOLS", ["core_tool"])
    monkeypatch.setattr(gtc, "_TOOL_DOMAIN_MAP", {})
    monkeypatch.setattr(gtc, "_RELEVANCE_INDEX", None)
    return decls


def _names(tools):
    return [t["name"] for t in tools]


def test_core_tools_always_first(synthetic):
    assert _names(gtc._select_tools_for_intent("lo que sea", max_tools=3))[0] == "core_tool"


def test_relevant_tool_outranks_file_order(synthetic):
    names = _names(gtc._select_tools_for_intent("reproducí una canción en spotify", max_tools=2))
    assert names == ["core_tool", "spotify_control"]


def test_accents_and_inflections_match(synthetic):
    names = _names(gtc._select_tools_for_intent("convertí este PDF a word", max_tools=2))
    assert names == ["core_tool", "pdf_converter"]


def test_fill_keeps_file_order_after_ranked_tools(synthetic):
    names = _names(gtc._select_tools_for_intent("spotify", max_tools=10))
    assert names[:2] == ["core_tool", "spotify_control"]
    assert names[2:] == ["alpha_noise", "beta_noise", "gamma_noise", "pdf_converter"]


def test_cap_is_respected(synthetic):
    assert len(gtc._select_tools_for_intent("spotify pdf", max_tools=3)) == 3


def test_real_registry_offers_spotify_for_music_request():
    gtc._RELEVANCE_INDEX = None
    names = _names(gtc._select_tools_for_intent("poneme una canción en spotify", max_tools=30))
    assert "spotify_control" in names


def test_ollama_tool_cap_defaults_and_config(monkeypatch):
    import core.audio_config as ac
    monkeypatch.setattr(ac, "get_config", lambda: {})
    assert gtc._get_ollama_config()["max_tools"] == 40
    monkeypatch.setattr(ac, "get_config", lambda: {"ollama_max_tools": 25})
    assert gtc._get_ollama_config()["max_tools"] == 25
