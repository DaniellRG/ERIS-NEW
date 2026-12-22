"""`core/repetition_guard.py`: the last reply is judged against the ones before it."""
import pytest

from core import repetition_guard as rg


@pytest.fixture(autouse=True)
def _tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(rg, "_QUEUE_FILE", tmp_path / "rg.json")


def test_a_new_reply_is_not_judged_against_itself():
    rg.remember_reply("Hoy aprendí a cocinar unas empanadas buenísimas.")
    rg.remember_reply("El partido de anoche estuvo tremendo, ganamos tres a uno.")
    assert rg.block(rg.recent_replies()[-1]) == ""


def test_a_reply_that_repeats_an_earlier_one_is_flagged():
    rg.remember_reply("Uy, qué buena pregunta, dejame pensar un segundo nada más.")
    rg.remember_reply("Uy, qué buena pregunta, dejame pensar un segundo nada más.")
    assert rg.block(rg.recent_replies()[-1]).startswith("[NO TE REPITAS]")
