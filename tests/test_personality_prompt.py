"""Her humor rules: sane teasing with limits, and no ready-made lines to copy."""
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent.parent / "core" / "prompts"


def _section(prefix):
    return next(PROMPTS.glob(prefix + "-*.md")).read_text(encoding="utf-8")


def test_humor_allows_sane_teasing_with_limits():
    humor = _section("12")
    assert "BURLA E INSULTO SANO" in humor and "Nunca te burlás del cuerpo" in humor
    assert "cortás el chiste en esa misma frase" in humor


def test_humor_and_voice_hold_no_lines_she_would_copy():
    for prefix, lines in (("12", ["Qué haría sin mí", "Ahí está — casi tan rápido"]),
                          ("13", ["Café hecho, mundo listo", "Ahí quedamos.", "Mmm, buena pregunta"])):
        text = _section(prefix)
        assert not any(line in text for line in lines)


def test_built_prompt_matches_the_sections():
    built = (PROMPTS.parent / "prompt.txt").read_text(encoding="utf-8")
    assert "BURLA E INSULTO SANO" in built and "Qué haría sin mí" not in built


def test_channels_carry_the_same_humor():
    from core import discord_bot, telegram_channel
    assert "insultar en broma" in discord_bot._ADDITION and "burla sana" in discord_bot._ADDITION
    assert "burla sana" in telegram_channel._ADDITION
