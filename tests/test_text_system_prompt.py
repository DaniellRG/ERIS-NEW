"""Text-chat system prompt shared by GUI and CLI (S4 of odd/tasks/eris-agent-runtime.md)."""
import pytest

import core.context_builder as cb
from core.gemini_text_chat import GeminiTextChat


def _chat(backend):
    c = object.__new__(GeminiTextChat)
    c._history = []
    c._system = "DEFAULT 6-LINE PERSONA"
    c._system_compact = "COMPACT PROMPT"
    c._backend = backend
    return c


@pytest.fixture
def builder(monkeypatch):
    calls = []

    def fake(host=None, max_chars=None):
        calls.append(host)
        return "[MEMORIAS]\n- nombre: Daniel\n" + "BASE PROMPT " * 2000

    monkeypatch.setattr(cb, "build_system_prompt", fake)
    return calls


def test_cloud_backend_gets_full_context(builder):
    c = _chat("gemini:gemini-3.1-flash-lite")
    host = object()
    c.refresh_system_prompt(host=host)
    assert c._system.startswith("[MEMORIAS]")
    assert "BASE PROMPT" in c._system
    assert builder == [host]


def test_local_backend_gets_compact_prompt_plus_memory_head(builder):
    c = _chat("ollama:qwen3:8b")
    c.refresh_system_prompt()
    assert c._system.startswith("COMPACT PROMPT")
    assert "nombre: Daniel" in c._system
    assert len(c._system) < 6000


def test_extra_instructions_are_appended(builder):
    c = _chat("gemini:x")
    c.refresh_system_prompt(extra="## MODO TERMINAL")
    assert c._system.rstrip().endswith("## MODO TERMINAL")


def test_refresh_is_cached_until_max_age(builder):
    c = _chat("gemini:x")
    c.refresh_system_prompt(max_age=300)
    c.refresh_system_prompt(max_age=300)
    assert len(builder) == 1
    c.refresh_system_prompt(max_age=0)
    assert len(builder) == 2


def test_builder_failure_keeps_previous_prompt(monkeypatch):
    def boom(host=None, max_chars=None):
        raise RuntimeError("no memory")

    monkeypatch.setattr(cb, "build_system_prompt", boom)
    c = _chat("gemini:x")
    c.refresh_system_prompt()
    assert c._system == "DEFAULT 6-LINE PERSONA"
