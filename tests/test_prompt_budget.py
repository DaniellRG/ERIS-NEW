"""The system prompt keeps whole sections by priority instead of cutting its tail.

Gemini Live drops system instructions longer than about 40,000 characters, so
the Live prompt stays at ``MAX_SYSTEM_CHARS``; the text chat gets
``TEXT_SYSTEM_CHARS``. When the prompt does not fit, whole sections are chosen
by ``core/prompts/PRIORITY.txt`` (personality first) and kept in ORDER.txt
order, never cut in the middle.
"""

from __future__ import annotations

from core import context_builder as cb
from core import prompt_loader as pl
from tests.test_context_builder import quiet  # noqa: F401  (fixture)

REAL_LOAD = pl.load_system_prompt
VERACITY = "17-veracidad-jamás-inventes-ley-de-hierro.md"
INNER_LIFE = "23-vida-interior-y-gente-tenés-mundo-propio.md"


def _sections(tmp_path, order, priority, texts):
    (tmp_path / "ORDER.txt").write_text("\n".join(order), encoding="utf-8")
    if priority is not None:
        (tmp_path / "PRIORITY.txt").write_text("\n".join(priority), encoding="utf-8")
    for name, text in texts.items():
        (tmp_path / name).write_text(text, encoding="utf-8")


def _first_line(name: str) -> str:
    text = (pl.PROMPTS_DIR / name).read_text(encoding="utf-8")
    return next(ln for ln in text.splitlines() if ln.strip())


def test_budget_keeps_whole_sections_by_priority_in_order(tmp_path, monkeypatch):
    _sections(tmp_path, ["a.md", "b.md", "c.md"], ["c.md", "a.md"],
              {"a.md": "A" * 40, "b.md": "B" * 40, "c.md": "C" * 40})
    monkeypatch.setattr(pl, "PROMPTS_DIR", tmp_path)

    out = pl.load_system_prompt_within(85)

    assert out == "A" * 40 + "C" * 40


def test_sections_missing_from_priority_come_last(tmp_path, monkeypatch):
    _sections(tmp_path, ["a.md", "b.md", "c.md"], ["c.md"],
              {"a.md": "A" * 40, "b.md": "B" * 40, "c.md": "C" * 40})
    monkeypatch.setattr(pl, "PROMPTS_DIR", tmp_path)

    assert pl.load_system_prompt_within(85) == "A" * 40 + "C" * 40


def test_no_sections_means_no_budgeted_prompt(tmp_path, monkeypatch):
    monkeypatch.setattr(pl, "PROMPTS_DIR", tmp_path)

    assert pl.load_system_prompt_within(10_000) is None


def test_full_prompt_without_budget_is_unchanged(tmp_path, monkeypatch):
    _sections(tmp_path, ["a.md", "b.md"], ["b.md"], {"a.md": "AAA", "b.md": "BBB"})
    monkeypatch.setattr(pl, "PROMPTS_DIR", tmp_path)
    monkeypatch.setattr(pl, "_prompt_cache", {"mtime": -1.0, "size": -1, "text": None})
    monkeypatch.setattr(pl, "system_portrait_markdown", lambda: "")

    assert pl.load_system_prompt() == "AAABBB"


def test_live_prompt_keeps_personality_and_fits(quiet):  # noqa: F811
    quiet.setattr(pl, "load_system_prompt", REAL_LOAD)

    out = cb.build_system_prompt(None)

    assert len(out) <= cb.MAX_SYSTEM_CHARS
    assert _first_line(VERACITY) in out
    assert "[CONTEXTO TRUNCADO]" not in out


def test_text_prompt_gets_the_bigger_budget(quiet):  # noqa: F811
    quiet.setattr(pl, "load_system_prompt", REAL_LOAD)

    out = cb.build_system_prompt(None, max_chars=cb.TEXT_SYSTEM_CHARS)

    assert cb.MAX_SYSTEM_CHARS < len(out) <= cb.TEXT_SYSTEM_CHARS
    assert _first_line(VERACITY) in out
    assert _first_line(INNER_LIFE) in out
    assert "[CONTEXTO TRUNCADO]" not in out


def test_every_priority_entry_is_a_real_section():
    order = {ln.strip() for ln in (pl.PROMPTS_DIR / "ORDER.txt").read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.strip().startswith("#")}
    prio = [ln.strip() for ln in (pl.PROMPTS_DIR / "PRIORITY.txt").read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")]

    assert set(prio) <= order
    assert len(prio) == len(set(prio))


def test_text_chat_asks_for_the_text_budget(monkeypatch):
    from core.gemini_text_chat import GeminiTextChat

    seen = {}

    def fake_build(host=None, max_chars=cb.MAX_SYSTEM_CHARS):
        seen["max_chars"] = max_chars
        return "PROMPT"

    monkeypatch.setattr(cb, "build_system_prompt", fake_build)
    chat = GeminiTextChat.__new__(GeminiTextChat)
    chat._system = ""
    chat._backend = "gemini"

    assert chat.refresh_system_prompt() == "PROMPT"
    assert seen["max_chars"] == cb.TEXT_SYSTEM_CHARS
