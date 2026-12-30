"""What people told her is never half written nor written over (core/safe_json.py, eris-remembers S9)."""
import json

import pytest

from core import safe_json


def test_it_reads_what_it_wrote_and_leaves_nothing_else(tmp_path):
    path = tmp_path / "deep" / "a.json"
    assert safe_json.load(path) == {} and safe_json.load(path, list) == []
    safe_json.save(path, {"nombre": "Ana"})
    assert safe_json.load(path) == {"nombre": "Ana"} and [p.name for p in path.parent.iterdir()] == ["a.json"]
    path.write_bytes(b"\xef\xbb\xbf" + b'{"a": 1}')          # a BOM is not damage
    assert safe_json.load(path) == {"a": 1}


@pytest.mark.parametrize("damage", [b"{", b"", b"[1]", b"\xff\xfe\x00{", b"null"])
def test_a_file_it_cannot_understand_is_kept_aside(tmp_path, damage):
    path = tmp_path / "a.json"
    for _ in range(2):                                        # the second time the first one is still there
        path.write_bytes(damage)
        assert safe_json.load(path) == {} and not path.exists()
    assert (tmp_path / "a.broken").read_bytes() == damage and len(list(tmp_path.glob("*.broken"))) == 2


def test_a_file_somebody_holds_is_waited_for_and_never_taken_for_empty(tmp_path, monkeypatch):
    path = tmp_path / "a.json"
    safe_json.save(path, {"nombre": "Ana"})
    monkeypatch.setattr(safe_json, "_WAITS", (0, 0))
    real, tries = type(path).read_text, []

    def held(self, *a, **k):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError("held")
        return real(self, *a, **k)
    monkeypatch.setattr(type(path), "read_text", held)
    assert safe_json.load(path) == {"nombre": "Ana"}
    monkeypatch.setattr(type(path), "read_text", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("held")))
    with pytest.raises(PermissionError):
        safe_json.load(path)


# ── every place that keeps what the owner told her ──

def _relationship(monkeypatch, path):
    from actions import relationship
    monkeypatch.setattr(relationship, "RELATIONSHIP_FILE", path)
    return relationship.set_apodo, ("Anita",)


def _tastes(monkeypatch, path):
    from actions import gustos
    monkeypatch.setattr(gustos, "_GUSTOS_FILE", path)
    monkeypatch.setattr(gustos, "_DATA_DIR", path.parent)
    return gustos.gustos, ({"action": "user_add", "categoria": "comida", "valor": "pizza"},)


def _long_term(monkeypatch, path):
    from memory import memory_manager
    monkeypatch.setattr(memory_manager, "MEMORY_PATH", path)
    monkeypatch.setattr(memory_manager, "_pending_memory", None)

    def write(*args):
        memory_manager.remember(*args)
        memory_manager.load_memory()
    return write, ("identity", "name", "Ana")


def _statements(monkeypatch, path):
    from core import memory_unified
    monkeypatch.setattr(memory_unified, "_FACTS_FILE", path)
    return memory_unified.fact_add, ("Le gusta el café",)


def _questions(monkeypatch, path):
    from core import memory_tags
    monkeypatch.setattr(memory_tags, "FOLLOWUPS_PATH", path)
    return (lambda text: memory_tags.save([], [text])), ("¿Cómo te fue?",)


def _hers(monkeypatch, path):
    from core import owner_facts
    monkeypatch.setattr(owner_facts, "PATH", path)
    monkeypatch.setattr(owner_facts, "_OLD", {})
    return owner_facts.add, ("Le gusta el café",)


PLACES = [_relationship, _tastes, _long_term, _statements, _questions, _hers]


@pytest.mark.parametrize("place", PLACES)
def test_writing_after_damage_keeps_what_was_there(place, monkeypatch, tmp_path):
    path = tmp_path / "kept.json"
    write, args = place(monkeypatch, path)
    half = b'{"user_name": "Ana", "notes": {"trabajo": "hosp'        # the PC went off while it was written
    path.write_bytes(half)
    write(*args)
    assert (tmp_path / "kept.broken").read_bytes() == half
    assert str(args[-1] if isinstance(args[-1], str) else args[-1]["valor"]) in path.read_text(encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8")) and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("place", PLACES)
def test_nothing_is_written_over_a_file_that_is_held(place, monkeypatch, tmp_path):
    path = tmp_path / "kept.json"
    write, args = place(monkeypatch, path)
    write(*args)
    before = path.read_bytes()
    monkeypatch.setattr(safe_json, "_WAITS", (0, 0))
    real = type(path).read_text
    monkeypatch.setattr(type(path), "read_text", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("held")) if self == path else real(self, *a, **k))
    try:
        write(*args)
    except OSError:
        pass
    assert path.read_bytes() == before
