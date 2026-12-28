"""What she knows about her owner, in one place they can see and correct (core/owner_facts.py, eris-remembers S3-S6, S8)."""
import json

import pytest

from core import memory_tags, owner
from core import owner_facts as facts

DAY = 1_800_000_000


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(facts, "_OLD", {})
    monkeypatch.setattr(owner, "owner_name", lambda: "Ana")
    return tmp_path


def _texts(kind=None):
    return [f.text for f in facts.everything() if kind in (None, f.kind) and not f.fixed]


def test_a_fact_is_kept_with_its_day_and_the_words_it_comes_from(store):
    kept = facts.add("Le gusta el reggaetón viejo", "gusto", said="a mí me encanta el reggaetón viejo", now=DAY)
    assert (kept.kind, kept.day, kept.said) == ("gusto", "2027-01-15", "a mí me encanta el reggaetón viejo")
    assert facts.everything()[-1] == kept and "reggaetón viejo" in (store / "about_owner.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("again", ["le gusta el Reggaeton viejo.", "Le gusta mucho el reggaetón viejo", "Le gusta el reggaetón"])
def test_the_same_thing_is_not_noted_twice(again):
    facts.add("Le gusta el reggaetón viejo", "gusto")
    assert facts.add(again, "gusto") is None and len(_texts()) == 1


def test_a_fact_with_more_in_it_or_the_opposite_takes_its_place():
    facts.add("Le gusta el sushi", "gusto")
    facts.add("Estudia enfermería", "quien")
    assert facts.add("Estudia enfermería en la universidad", "quien") and facts.add("Ya no le gusta el sushi", "gusto")
    assert _texts() == ["Ya no le gusta el sushi", "Estudia enfermería en la universidad"]


def test_a_short_word_is_still_a_taste():
    facts.add("Le gusta el sushi", "gusto")
    assert facts.add("Le gusta el té", "gusto") and facts.add("Le gusta Laura") and facts.add("A Laura le gusta el café")
    assert len(_texts()) == 4 and [f.text for f in facts.find("el té")] == ["Le gusta el té"]


def test_things_that_only_look_alike_are_two():
    facts.add("Su hermana se llama Laura", "persona")
    assert facts.add("Su prima se llama Laura", "persona") and facts.add("Su hermana vive en Cali", "persona")
    assert len(_texts("persona")) == 3


@pytest.mark.parametrize("secret", [
    "Su contraseña es perro123", "La clave del wifi es casa2026", "Su tarjeta es 4111 1111 1111 1111", "Su cédula es 1032456789",
    "token: gh" + "p_" + "a1B2" * 9, "El PIN del banco es 4321"])
def test_secrets_are_never_noted(secret):
    assert facts.add(secret) is None and not _texts()


@pytest.mark.parametrize("text", ["", "   ", "ok", "\n"])
def test_nothing_is_not_a_fact(text):
    assert facts.add(text) is None


def test_a_long_fact_is_one_line():
    kept = facts.add("Trabaja en una panadería\nlos sábados " + "y los domingos " * 40)
    assert "\n" not in kept.text and len(kept.text) <= facts.MAX_TEXT


def test_a_fact_is_corrected_in_its_place():
    first, _ = facts.add("Vive en Medellín", "quien"), facts.add("Le gusta el café", "gusto")
    assert facts.change(first.id, "Vive en Bogotá").text == "Vive en Bogotá"
    assert _texts() == ["Vive en Bogotá", "Le gusta el café"]
    assert facts.change("own:nada", "x y z") is None


def test_what_is_forgotten_can_be_brought_back_for_a_week(monkeypatch):
    kept = facts.add("Le gusta el sushi", "gusto", now=DAY)
    assert facts.forget(kept.id, now=DAY) == kept and _texts() == []
    assert facts.undo(now=DAY + 3600).text == "Le gusta el sushi" and _texts() == ["Le gusta el sushi"]
    assert facts.undo(now=DAY + 3600) is None
    facts.forget(facts.everything()[-1].id, now=DAY)
    assert facts.undo(now=DAY + 8 * 86400) is None
    facts.add("Juega ajedrez", now=DAY + 8 * 86400)
    assert "sushi" not in facts.PATH.read_text(encoding="utf-8")  # after a week it is gone from the disk too


def test_a_broken_file_is_kept_aside(store):
    facts.PATH.write_text("{", encoding="utf-8")
    assert _texts() == [] and facts.add("Le gusta el café")
    assert (store / "about_owner.broken").exists() and _texts() == ["Le gusta el café"]


@pytest.mark.parametrize("words, found", [
    ("el sushi", ["Le gusta el sushi"]), ("que me gusta el café", ["Le gusta el café con leche"]), ("mi hermana", ["Su hermana se llama Laura"]),
    ("me gusta", ["Le gusta el sushi", "Le gusta el café con leche"]), ("la moto", [])])
def test_a_fact_is_found_by_the_owners_words(words, found):
    for text in ("Le gusta el sushi", "Le gusta el café con leche", "Su hermana se llama Laura"):
        facts.add(text)
    assert sorted(f.text for f in facts.find(words)) == sorted(found)


# ── the note of each turn ──

def test_the_note_says_what_she_knows_and_how_to_use_it():
    assert facts.note("hola") == ""
    facts.add("Le gusta el sushi", "gusto")
    facts.add("Estudia enfermería", "quien")
    note = facts.note("hola")
    assert note.startswith("[LO QUE SABÉS DE Ana]") and note.index("Estudia enfermería") < note.index("Le gusta el sushi")
    assert "sin recitarlo" in note


def test_when_it_does_not_fit_what_the_message_names_goes_first():
    facts.add("Estudia enfermería", "quien")
    facts.add("Su perro se llama Rocco", "persona")
    for i in range(80):
        facts.add(f"Dato número {'abcdefghij'[i % 10]}{'klmnopqrst'[i // 10]} sobre cosas varias de la vida {i}", "cosa")
    note = facts.note("¿cómo anda Rocco?")
    assert len(note) <= facts.NOTE_CHARS + 400 and "Rocco" in note and "Estudia enfermería" in note and "vida 79" in note
    assert "vida 3\n" not in note + "\n"


def test_an_old_plan_is_not_told_any_more():
    facts.add("El 20 de enero viaja a Cali", "plan", now=DAY)
    assert "viaja a Cali" in facts.note("hola", now=DAY + 5 * 86400) and "15/01" in facts.note("hola", now=DAY + 5 * 86400)
    assert facts.note("hola", now=DAY + 60 * 86400) == "" and _texts() == ["El 20 de enero viaja a Cali"]


# ── what the older stores hold ──

@pytest.fixture
def old(store, monkeypatch):
    """The real adapters over files of this test."""
    import importlib

    from actions import eris_db, gustos, relationship
    from core import memory_unified
    from memory import memory_manager
    monkeypatch.setattr(facts, "_OLD", facts._stores())
    monkeypatch.setattr(memory_manager, "MEMORY_PATH", store / "long_term.json")
    monkeypatch.setattr(memory_manager, "_pending_memory", None)
    monkeypatch.setattr(memory_unified, "_FACTS_FILE", store / "facts.json")
    monkeypatch.setattr(relationship, "RELATIONSHIP_FILE", store / "relationship.json")
    monkeypatch.setattr(gustos, "_GUSTOS_FILE", store / "gustos.json")
    monkeypatch.setattr(gustos, "_DATA_DIR", store)
    monkeypatch.setattr(memory_tags, "FOLLOWUPS_PATH", store / "followups.json")
    monkeypatch.setattr(memory_tags, "_vault_dir", lambda: store / "vault")
    rows = {}
    monkeypatch.setattr(eris_db, "memory_all", lambda limit=50: [{"key": k, "value": v} for k, v in rows.items()])
    monkeypatch.setattr(eris_db, "memory_set", lambda key, value, *a, **k: rows.update({key: value}))
    monkeypatch.setattr(eris_db, "memory_delete", lambda key: rows.pop(key, None))
    importlib.reload(owner)
    memory_manager.save_memory({"identity": {"name": {"value": "Ana"}}, "preferences": {"color_favorito": {"value": "verde"}}})
    (store / "facts.json").write_text(json.dumps([{"statement": "Le dan miedo las arañas", "time": "2026-12-01 10:00:00"}]), encoding="utf-8")
    relationship.set_user_name("Ana")
    relationship.set_apodo("Anita")
    relationship.add_note("trabajo", "hospital")
    relationship.remember_moment("aprobó el examen final")
    gustos.gustos({"action": "user_add", "categoria": "comida", "valor": "pizza"})
    notes = store / "vault" / "Recuerdos"
    notes.mkdir(parents=True)
    (notes / "2026-12-02.md").write_text("# Recuerdos del 2026-12-02\n\n- 10:30 Tiene un gato gris\n- 11:00 Toca la guitarra\n", encoding="utf-8")
    memory_tags.save([], ["¿Cómo te fue con el turno?"])
    rows["cafe"] = "sin azúcar"
    return store


def test_everything_she_keeps_anywhere_is_in_the_list(old):
    listed = {f.text: f.kind for f in facts.everything()}
    assert listed == {
        "Se llama Ana": "quien", "Le gusta que le digas Anita": "quien", "color favorito: verde": "gusto", "trabajo: hospital": "cosa",
        "aprobó el examen final": "momento", "Le gusta (comida): pizza": "gusto", "Le dan miedo las arañas": "cosa",
        "Tiene un gato gris": "cosa", "Toca la guitarra": "cosa", "¿Cómo te fue con el turno?": "pregunta", "cafe: sin azúcar": "cosa"}
    assert facts.note("hola") == ""  # those already reach her prompt by their own way


def test_each_one_is_corrected_where_it_lives(old):
    by = {f.text: f for f in facts.everything()}
    new = {"Se llama Ana": "Se llama Ana María", "Le gusta que le digas Anita": "Le gusta que le digas Ani", "color favorito: verde": "color favorito: azul",
           "trabajo: hospital": "trabajo: clínica", "aprobó el examen final": "aprobó con diez", "Le gusta (comida): pizza": "Le gusta (comida): lasaña",
           "Le dan miedo las arañas": "Le dan miedo las abejas", "Tiene un gato gris": "Tiene un gato negro",
           "¿Cómo te fue con el turno?": "¿Cómo te fue en el hospital?", "cafe: sin azúcar": "cafe: con azúcar"}
    for before, after in new.items():
        assert facts.change(by[before].id, after), before
    assert {f.text for f in facts.everything()} == {*new.values(), "Toca la guitarra"}
    assert owner.owner_name() == "Ana María"


def test_each_one_is_forgotten_where_it_lives_and_comes_back(old):
    before = facts.everything()
    for f in before:
        assert facts.forget(f.id) == (None if f.fixed else f)
    assert [f.text for f in facts.everything()] == ["Se llama Ana"]  # she needs a name to call
    back = [facts.undo() for _ in before]
    assert back[-1] is None and {(f.kind, f.text) for f in facts.everything()} == {(f.kind, f.text) for f in before}


def test_an_old_store_that_fails_does_not_hide_the_others(old, monkeypatch):
    from actions import gustos
    monkeypatch.setattr(gustos, "_load", lambda: 1 / 0)
    assert "Le dan miedo las arañas" in {f.text for f in facts.everything()}


def test_forgetting_everything_leaves_only_the_name(old):
    kept = facts.add("Le gusta el café", "gusto")
    memory_tags.mark_asked(next(f for f in facts.everything() if f.kind == "pregunta").id.partition(":")[2])
    memory_tags.save([], ["¿Y el gato?"])
    facts.forget(kept.id)
    facts.add("Le gusta el té", "gusto")
    assert facts.forget_all() == 11 and [f.text for f in facts.everything()] == ["Se llama Ana"]
    assert facts.undo() is None and memory_tags._load() == [] and facts.reading()["until"] > 0


def test_her_own_tags_go_to_the_same_place(store, monkeypatch):
    monkeypatch.setattr(memory_tags, "FOLLOWUPS_PATH", store / "followups.json")
    memory_tags.save(["Tiene examen el martes"], [])
    assert "Tiene examen el martes" in _texts()
