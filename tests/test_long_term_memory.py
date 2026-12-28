"""Nothing kept in long-term memory is lost in silence (memory/memory_manager.py, eris-remembers S9)."""
import pytest

from memory import memory_manager as mm


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(mm, "MEMORY_PATH", tmp_path / "long_term.json")
    monkeypatch.setattr(mm, "_pending_memory", None)
    yield
    mm.load_memory()        # what waits to be saved goes to this test's folder


def _fill(n=60):
    mm.remember("identity", "name", "Ana")
    for i in range(n):
        mm.remember("lecciones", f"tema {i}", f"lección número {i} " + "x" * 100)


def test_a_full_memory_keeps_everything_the_name_first():
    _fill()
    kept = mm.load_memory()
    assert kept["identity"]["name"]["value"] == "Ana" and len(kept["lecciones"]) == 60


def test_the_prompt_gets_what_fits_the_name_and_the_newest():
    _fill()
    text = mm.format_memory_for_prompt(mm.load_memory())
    assert len(text) <= mm.MEMORY_MAX_CHARS + 200
    assert "name: Ana" in text and "tema 59:" in text and "tema 0:" not in text and "guardadas" in text


def test_a_small_memory_reads_as_before():
    mm.remember("identity", "name", "Ana")
    mm.remember("habits", "café", "a la mañana")
    assert mm.format_memory_for_prompt(mm.load_memory()) == (
        "[LONG-TERM MEMORY & USER CONTEXT]\n\n* HABITS:\n  - café: a la mañana\n\n* IDENTITY:\n  - name: Ana\n")
    assert mm.format_memory_for_prompt({}) == ""


def test_the_two_ways_to_write_it_never_lose_each_other():
    from core import memory_unified as mu
    mm.remember("identity", "name", "Ana")               # still waiting to be saved
    mu.long_term_set("habits", "café", "a la mañana")
    mm.remember("lecciones", "tema", "uno")
    kept = mm.load_memory()
    assert [kept[c][k]["value"] for c, k in (("identity", "name"), ("habits", "café"), ("lecciones", "tema"))] == [
        "Ana", "a la mañana", "uno"]
    assert mu.long_term_get("identity", "name") == "Ana" and mu.long_term_get("identity") == {"name": {"value": "Ana"}}
    assert mu.long_term_search("mañana")[0]["key"] == "café"


def test_what_happened_survives_a_half_written_file(monkeypatch, tmp_path):
    from core import memory_unified as mu
    path = tmp_path / "episodic.json"
    monkeypatch.setattr(mu, "_EPISODIC_FILE", path)
    path.write_text('[{"event": "rind', encoding="utf-8")
    mu.episodic_add("vio una película")
    assert (tmp_path / "episodic.broken").exists() and mu.episodic_recent(1)[0]["event"] == "vio una película"
