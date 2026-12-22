"""Fixed lines never come back too soon (`core/variety.py`)."""
import random

import pytest

from core import variety


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(variety, "_recent", {})


def test_no_line_repeats_within_half_the_list():
    options = [f"linea {i}" for i in range(10)]
    rng = random.Random(1)
    said = [variety.pick("x", options, rng=rng) for _ in range(60)]
    for i in range(len(said) - 5):
        assert len(set(said[i:i + 5])) == 5


def test_every_line_gets_its_turn():
    options = ["a", "b", "c", "d"]
    said = {variety.pick("x", options, rng=random.Random(i)) for i in range(40)}
    assert said == set(options)


def test_keys_are_separate():
    variety.pick("uno", ["a"])
    assert variety.pick("dos", ["a", "b"], rng=random.Random(0)) in ("a", "b")


def test_a_single_option_is_still_said():
    assert [variety.pick("x", ["solo"]) for _ in range(3)] == ["solo"] * 3


def test_small_talk_does_not_come_back_soon_and_never_says_che():
    from core import presence
    rng = random.Random(3)
    said = [presence.small_talk_line(hour=15, rng=rng) for _ in range(30)]
    for i in range(len(said) - 3):
        assert len(set(said[i:i + 3])) == 3
    assert not any("che" in s.lower().split(",")[0].split() for s in said)
    assert not any(s.lower().startswith("che") for s in sum(presence._LINES.values(), []))


def test_discord_arrivals_greetings_goodbyes_do_not_come_back_soon():
    from core import discord_voice as dv
    for make in (dv.arrival, lambda: dv.greeting("Ana"), lambda: dv.goodbye("Ana")):
        said = [make() for _ in range(12)]
        for i in range(len(said) - 2):
            assert len(set(said[i:i + 2])) == 2
        assert len(set(said[:3])) == 3
