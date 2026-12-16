"""Shared test isolation: keep the suite from writing ERIS's real data files."""
import shutil

import pytest


@pytest.fixture(autouse=True)
def _isolate_runtime_files(tmp_path_factory, monkeypatch):
    """Redirect files that ERIS rewrites while running to a temp copy.

    - config/eris_style.json: greeting rotation is saved on every pick.
    - data/auto_corrector/: failures recorded by the agentic loop.
    """
    tmp = tmp_path_factory.mktemp("eris_runtime")

    from core import style_engine
    style_copy = tmp / "eris_style.json"
    if style_engine._STYLE_FILE.exists():
        shutil.copyfile(style_engine._STYLE_FILE, style_copy)
    monkeypatch.setattr(style_engine, "_STYLE_FILE", style_copy)

    from core import auto_corrector
    monkeypatch.setattr(auto_corrector, "_DEFAULT_DATA_DIR", tmp / "auto_corrector")
    monkeypatch.setattr(auto_corrector, "_instance", None)

    # memory/instincts/: corrections and skill proposals (the prompt builder
    # stages proposals for mature instincts).
    monkeypatch.setenv("ERIS_INSTINCTS_DIR", str(tmp / "instincts"))
    yield


@pytest.fixture(autouse=True)
def _no_live_llm(monkeypatch):
    """No test reaches a real model provider unless it patches one in itself.

    Live calls made "mocked" tests slow and flaky (a reflection step inside
    AgenticLoop reached Gemini) and spent the owner's daily free-tier quota.
    """
    import core.agent_architecture as aa
    monkeypatch.setattr(aa, "_openai_key", lambda: "")
    monkeypatch.setattr(aa, "_gemini_key", lambda: "")
    monkeypatch.setattr(aa, "_openrouter_key", lambda: "")
    monkeypatch.setattr(aa, "_ollama_available", lambda: False)
