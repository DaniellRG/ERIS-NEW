"""Memory recall (`core/rag_engine.py`) with the TF-IDF fallback."""
import sys

import pytest

from core import rag_engine


def _note(name, text):
    import hashlib
    return {"name": name, "path": "vault/" + name + ".md", "chunk": text,
            "source": "vault", "hash": hashlib.md5(text.encode()).hexdigest()}


OLD = [
    _note("musica", "A Daniel le gusta la salsa y el reggaeton para entrenar"),
    _note("proyecto", "La pagina web de la tienda usa react y una base de datos"),
    _note("gatos", "El gato de Daniel se llama Michi y duerme en el teclado"),
]
NEW = OLD + [_note("viaje", "Daniel quiere viajar a Japon el proximo verano zorro")]


@pytest.fixture
def tfidf_only(tmp_path, monkeypatch):
    """No sentence-transformers, index files in a temp dir, a fresh process."""
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    monkeypatch.setattr(rag_engine, "_EMBED_FILE", tmp_path / "emb.npz")
    monkeypatch.setattr(rag_engine, "_META_FILE", tmp_path / "meta.json")
    monkeypatch.setattr(rag_engine, "_INDEX_DIR", tmp_path)
    monkeypatch.setattr(rag_engine, "_model", None)
    files = {"notes": OLD}
    monkeypatch.setattr(rag_engine, "_collect_notes", lambda *a, **k: list(files["notes"]))
    return files


def _restart(monkeypatch):
    monkeypatch.setattr(rag_engine, "_model", None)
    monkeypatch.setattr(rag_engine, "_tfidf_cache", {}, raising=False)


def test_recall_finds_a_note(tfidf_only):
    rag_engine.index_todo()
    found = rag_engine.recall("como se llama el gato", 1)
    assert found and found[0]["name"] == "gatos"


def test_recall_still_works_after_the_files_changed(tfidf_only, monkeypatch):
    rag_engine.index_todo()
    tfidf_only["notes"] = NEW          # the vault grew after the index was built
    _restart(monkeypatch)
    found = rag_engine.recall("que musica le gusta a daniel para entrenar", 1)
    assert found and found[0]["name"] == "musica"


def test_reindex_in_the_same_process_uses_the_new_words(tfidf_only):
    rag_engine.index_todo()
    rag_engine.recall("gato", 1)       # the old vocabulary is loaded now
    tfidf_only["notes"] = NEW
    rag_engine.index_todo()
    found = rag_engine.recall("japon verano zorro", 1)
    assert found and found[0]["name"] == "viaje"


def test_search_tool_uses_the_index_vocabulary(tfidf_only, monkeypatch):
    rag_engine.index_todo()
    tfidf_only["notes"] = NEW
    _restart(monkeypatch)
    out = rag_engine.rag_engine({"action": "search", "query": "pagina web tienda", "top_k": 1})
    assert "proyecto" in out and "Error" not in out


def test_recall_texto_without_index_is_empty(tfidf_only):
    assert rag_engine.recall_texto("lo que sea") == ""


CHAT = [
    _note("diario", "Hoy Daniel me conto que su perro Toby se enfermo y fue al veterinario"),
    _note("receta", "Receta: cuando la musica de Discord no suena, revisar el user agent de youtube"),
]
LOGS = [
    {**_note("traza_1", "Traza: le respondi a Daniel sobre su perro Toby y el veterinario"),
     "path": "vault/Aprendizaje/traza_1.md"},
    {**_note("codigo_1", "code assistant perro Toby veterinario resultado"),
     "path": "vault/NeuroSpheres/Codigo/codigo_1.md"},
    {**_note("estado", "perro Toby veterinario estado interno"), "source": "memoria",
     "path": "memory/estado.json"},
]


def test_chat_recall_skips_her_own_logs(tfidf_only):
    tfidf_only["notes"] = LOGS + CHAT + OLD
    rag_engine.index_todo()
    out = rag_engine.recall_for_chat("como sigue el perro Toby del veterinario")
    assert "diario" in out
    assert "traza_1" not in out and "codigo_1" not in out and "estado" not in out


def test_chat_recall_needs_real_words(tfidf_only):
    tfidf_only["notes"] = CHAT + OLD
    rag_engine.index_todo()
    assert rag_engine.recall_for_chat("hola") == ""
    assert rag_engine.recall_for_chat("y que tal, como andas") == ""


def test_chat_recall_tells_her_how_to_use_it(tfidf_only):
    tfidf_only["notes"] = CHAT + OLD
    rag_engine.index_todo()
    out = rag_engine.recall_for_chat("la musica de discord no suena")
    assert out.startswith("[RECUERDOS RELEVANTES]") and "receta" in out


def test_an_index_saved_with_another_vocabulary_still_answers(tfidf_only):
    import numpy as np
    rag_engine.index_todo()
    np.savez_compressed(str(rag_engine._EMBED_FILE), embeddings=np.ones((3, 7)))
    found = rag_engine.recall("como se llama el gato michi", 1)
    assert found and found[0]["name"] == "gatos"
