# -*- coding: utf-8 -*-
"""
rag_engine.py — RAG (Retrieval-Augmented Generation) de MEMORIA TOTAL de ERIS.
Indexa TODAS sus fuentes de conocimiento en un solo índice semántico:

  vault        — Obsidian real (via get_obsidian_vault)
  memoria      — memory/*.json (identidad, emociones, relaciones, estado)
  conocimiento — data/knowledge/*.md
  wiki         — vault/wiki/*.md (memoria destilada)
  episodica    — memory/compacted_episodic.json + data/episodic*.jsonl

Acciones:
  index   — Indexar/re-indexar todas las fuentes
  search  — Buscar por significado (query)
  recall  — Para inyección automática: top-K recuerdos relevantes cortos
  status  — Estado del índice
  stats   — Estadísticas por fuente
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
import os
import re
import time
import hashlib
import threading
from pathlib import Path
from typing import Any, Optional

_BASE = Path(__file__).resolve().parent.parent
_INDEX_DIR = _BASE / "data"
_EMBED_FILE = _INDEX_DIR / "rag_embeddings.npz"
_META_FILE = _INDEX_DIR / "rag_meta.json"

_model = None
_model_name = "all-MiniLM-L6-v2"
_load_lock = threading.Lock()


class _TfidfModel:
    """P4 FIX: fallback ligero (numpy puro) cuando sentence-transformers
    no está instalado (no requiere torch/sentence-transformers ~2GB).
    Implementa TF-IDF + cosine similarity con numpy.
    """
    def __init__(self, notes: list):
        import numpy as np
        from collections import Counter
        self._np = np
        # Tokenizar todos los chunks
        self._docs = [n.get("chunk", "") for n in notes]
        self._tokens = [self._tokenize(d) for d in self._docs]
        # Vocabulary
        self._vocab = {}
        for toks in self._tokens:
            for t in toks:
                if t not in self._vocab:
                    self._vocab[t] = len(self._vocab)
        V = len(self._vocab)
        # IDF
        self._idf = np.zeros(V, dtype=np.float64)
        N = max(len(self._docs), 1)
        import math
        for j, t in enumerate(self._vocab):
            df = sum(1 for toks in self._tokens if t in toks)
            self._idf[j] = math.log((N + 1) / (df + 1)) + 1.0
        # TF-IDF matrix
        self._tfidf = np.zeros((len(self._docs), V), dtype=np.float64)
        for i, toks in enumerate(self._tokens):
            c = Counter(toks)
            for t, f in c.items():
                j = self._vocab[t]
                self._tfidf[i, j] = f * self._idf[j]
        # Normalize rows
        norms = np.linalg.norm(self._tfidf, axis=1, keepdims=True) + 1e-10
        self._tfidf = self._tfidf / norms
        self._notes = notes

    @staticmethod
    def _tokenize(text: str) -> list:
        return _content_words(text)

    def encode(self, texts: list, **kwargs) -> "np.ndarray":
        """Devuelve embeddings TF-IDF para una lista de queries.
        Acepta **kwargs (show_progress_bar, batch_size) para compatibilidad
        con la interfaz de sentence-transformers (se ignoran)."""
        import numpy as np
        V = len(self._vocab)
        out = np.zeros((len(texts), V), dtype=np.float64)
        for i, text in enumerate(texts):
            toks = self._tokenize(text)
            c = {}
            for t in toks:
                c[t] = c.get(t, 0) + 1
            for t, f in c.items():
                if t in self._vocab:
                    j = self._vocab[t]
                    out[i, j] = f * self._idf[j]
            norm = np.linalg.norm(out[i]) + 1e-10
            out[i] = out[i] / norm
        return out


# Words that say nothing about a topic (and her own name, which is in every note).
_STOPWORDS = frozenset("""
a al algo ante asi aun bien como con contra cual cuando de del desde donde dos
el ella ellas ellos en entre era eres es esa ese eso esta estas este esto estoy
fue ha hay hola la las le les lo los mas me mi mis muy nada ni no nos o otra otro
para pero poco por porque que quien se sea ser si sin sobre son su sus tal tambien
te tengo ti tu tus un una uno unos y ya yo vos sos vas va voy tenes hace hacer
dale bueno che oye eris andas andar estas estan the and of to in is it for
""".split())


def _content_words(text: str) -> list:
    """Lowercase words without accents, minus stopwords and 1-2 letter words."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", (text or "").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-zñ_]+", plain)
            if len(w) > 2 and w not in _STOPWORDS]


def _get_vault_path() -> Path:
    """Resuelve el vault de Obsidian real (env o get_obsidian_vault)."""
    env = os.environ.get("ERIS_OBSIDIAN_VAULT")
    if env:
        return Path(env)
    try:
        from core.logging_setup import get_obsidian_vault
        vault = get_obsidian_vault()
        if vault and Path(vault).exists():
            return Path(vault)
    except Exception:
        pass
    return _BASE / "obsidian_vault"


_VAULT_PATH = _get_vault_path()


_tfidf_cache: dict = {}
_tfidf_lock = threading.Lock()


def _sentence_model():
    """The sentence-transformers model, or None when it is not installed."""
    global _model
    if _model is None:
        with _load_lock:
            if _model is None:
                try:
                    from sentence_transformers import SentenceTransformer
                    _model = SentenceTransformer(_model_name)
                except Exception:
                    _model = False
    return _model or None


def _encoder(notes: list):
    """The model that encodes queries for an index built from `notes`.

    The TF-IDF fallback has no learned weights: its vocabulary IS the indexed
    text. It is always built from the same notes the index holds, so a query
    vector has the index's width. Building it from today's files (as before)
    made every recall fail once a note changed after the last index.
    """
    st = _sentence_model()
    if st is not None:
        return st
    if not notes:
        return None
    key = hashlib.md5("".join(n.get("hash", "") for n in notes).encode()).hexdigest()
    with _tfidf_lock:  # chats on several threads recall at once
        if _tfidf_cache.get("key") != key:
            _tfidf_cache.clear()
            _tfidf_cache.update(key=key, model=_TfidfModel(notes))
        return _tfidf_cache["model"]


def _get_model():
    """Model for the saved index (or for today's notes when there is none)."""
    _, notes = _load_index()
    if not notes:
        try:
            notes = _collect_notes()
        except Exception:
            notes = []
    try:
        return _encoder(notes)
    except Exception:
        return None


def _index_vectors(model, embeddings):
    """The note vectors to search: TF-IDF recomputes them from the indexed text,
    so an index saved by an older vocabulary still works."""
    if isinstance(model, _TfidfModel):
        return model._tfidf
    return embeddings


def _query_vector(model, query: str, embeddings):
    """Encode `query`; None when it cannot be compared with `embeddings`."""
    try:
        vec = model.encode([query])[0]
    except Exception:
        return None
    if embeddings is None or len(embeddings) == 0 or vec.shape[0] != embeddings.shape[1]:
        return None
    return vec


def _clean_text(text: str, limit: int = 600) -> str:
    text = re.sub(r"^---.*?---", "", text, flags=re.DOTALL)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = re.sub(r"[#*_~>`\-|]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _add_source(notes: list[dict], name: str, content: str, path: str, source: str):
    chunk = _clean_text(content)
    if len(chunk) < 40:
        return
    notes.append({
        "name": name,
        "path": path,
        "chunk": chunk,
        "source": source,
        "hash": hashlib.md5(chunk.encode()).hexdigest(),
    })


def _collect_notes(cap_per_source: int = 2500) -> list[dict]:
    """Recolecta notas de todas las fuentes de conocimiento de ERIS."""
    notes = []
    seen_ids = set()

    def _dedup(note):
        key = note["source"] + "::" + note["path"]
        if key in seen_ids:
            return False
        seen_ids.add(key)
        return True

    # 1. Vault de Obsidian
    if _VAULT_PATH.exists():
        count = 0
        for md in sorted(_VAULT_PATH.rglob("*.md")):
            if "_INDEX.md" in str(md) or ".obsidian" in str(md) or "TRASH" in str(md).upper():
                continue
            try:
                rel = str(md.relative_to(_VAULT_PATH)).replace("\\", "/")
            except Exception:
                rel = md.name
            _add_source(notes, md.stem, _read(md), "vault/" + rel, "vault")
            count += 1
            if count >= cap_per_source:
                break
        print(f"[RAG] vault: {count} notas")

    # 2. memory/*.json — el estado vivo (identidad, emociones, relaciones)
    count = 0
    for jf in sorted((_BASE / "memory").glob("*.json")):
        if jf.stat().st_size > 300_000:
            continue
        content = _read(jf)
        try:
            data = json.loads(content)
            if isinstance(data, list):
                text = json.dumps(data[:50], ensure_ascii=False)[:6000]
            elif isinstance(data, dict):
                text = json.dumps(data, ensure_ascii=False)[:6000]
            else:
                text = str(data)
        except Exception:
            text = content[:6000]
        _add_source(notes, jf.stem, text, "memory/" + jf.name, "memoria")
        count += 1
        if count >= cap_per_source:
            break
    print(f"[RAG] memoria: {count} archivos")

    # 3. data/knowledge/*.md
    count = 0
    for md in sorted((_BASE / "data" / "knowledge").glob("*.md")):
        _add_source(notes, md.stem, _read(md), "cono/" + md.name, "conocimiento")
        count += 1
    print(f"[RAG] conocimiento: {count} notas")

    # 4. vault/wiki/*.md (memoria destilada) — si el vault repo local existe
    repo_wiki = _BASE / "vault" / "wiki"
    if repo_wiki.exists():
        count = 0
        for md in sorted(repo_wiki.rglob("*.md")):
            _add_source(notes, md.stem, _read(md), "wiki/" + md.name, "conocimiento")
            count += 1
        print(f"[RAG] wiki repo: {count} notas")

    # 5. Episódicas consolidadas
    for cand, tag in [
        (_BASE / "memory" / "compacted_episodic.json", "episodica"),
        (_BASE / "data" / "episodic.json", "episodica"),
    ]:
        if cand.exists():
            try:
                eps = json.loads(_read(cand))
                limit_eps = 400 if isinstance(eps, list) else 100
                chunk = json.dumps(eps[:limit_eps], ensure_ascii=False)[:8000] if isinstance(eps, list) else _read(cand)[:8000]
                _add_source(notes, cand.stem, chunk, cand.name, tag)
            except Exception:
                pass

    notes = [n for n in notes if _dedup(n)]
    return notes


def _save_index(embeddings, notes):
    _INDEX_DIR.mkdir(parents=True, exist_ok=True)
    import numpy as np
    np.savez_compressed(str(_EMBED_FILE), embeddings=embeddings)
    _META_FILE.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_index():
    import numpy as np
    if not _EMBED_FILE.exists() or not _META_FILE.exists():
        return None, []
    try:
        embeddings = np.load(str(_EMBED_FILE))["embeddings"]
        notes = json.loads(_META_FILE.read_text(encoding="utf-8"))
        return embeddings, notes
    except Exception:
        return None, []


def _cosine_search(query_emb, note_embs, top_k=5):
    import numpy as np
    if note_embs is None or len(note_embs) == 0:
        return []
    query_norm = query_emb / (np.linalg.norm(query_emb) + 1e-10)
    norms = np.linalg.norm(note_embs, axis=1, keepdims=True) + 1e-10
    note_norms = note_embs / norms
    scores = note_norms @ query_norm
    top_idx = np.argsort(scores)[::-1][:top_k]
    return [(int(i), float(scores[i])) for i in top_idx]


def index_todo() -> str:
    """Indexa todas las fuentes. Retorna resumen. (También se usa desde daemon.)"""
    notes = _collect_notes()
    if not notes:
        return "No encontré notas en ninguna fuente."
    model = _encoder(notes)
    if model is None:
        return "No pude cargar sentence-transformers."
    chunks = [n["chunk"] for n in notes]
    # P4: si el modelo es TF-IDF fallback, encode ignora show_progress_bar/batch_size
    try:
        embeddings = model.encode(chunks, show_progress_bar=False, batch_size=64)
    except TypeError:
        embeddings = model.encode(chunks)
    _save_index(embeddings, notes)
    by_src = {}
    for n in notes:
        by_src[n["source"]] = by_src.get(n["source"], 0) + 1
    parts = ", ".join(f"{s}={c}" for s, c in sorted(by_src.items()))
    return f"✅ Índice de MEMORIA TOTAL: {len(notes)} notas ({parts}). dim={embeddings.shape[1]}"


def recall(query: str, top_k: int = 3) -> Optional[list[dict]]:
    """Busca recuerdos relevantes SIN formatear (para inyección automática).
    Devuelve lista de dicts {name, path, source, score, chunk} o None si no hay índice."""
    query = (query or "").strip()
    if not query:
        return None
    embeddings, notes = _load_index()
    if notes is None or len(notes) == 0:
        return None
    model = _encoder(notes)
    if model is None:
        return None
    embeddings = _index_vectors(model, embeddings)
    q_emb = _query_vector(model, query, embeddings)
    if q_emb is None:
        return None
    results = _cosine_search(q_emb, embeddings, top_k)
    out = []
    for idx, score in results:
        n = notes[idx]
        out.append({"name": n["name"], "path": n["path"], "source": n.get("source", ""),
                    "score": round(score, 3), "chunk": n["chunk"][:300]})
    return out if out and out[0]["score"] > 0.25 else None


def recall_texto(query: str, top_k: int = 3) -> str:
    """Recuerdos formateados para inyectar como [RECUERDOS RELEVANTES]."""
    found = recall(query, top_k)
    if not found:
        return ""
    lines = ["[RECUERDOS RELEVANTES] (búsqueda semántica en mi memoria total):"]
    for r in found:
        src = {"vault": "vault", "memoria": "estado interno", "conocimiento": "conocimiento",
               "episodica": "memoria episódica"}.get(r["source"], r["source"])
        lines.append(f"• [{src}] {r['name']} (sim {r['score']}): {r['chunk'][:150]}")
    return "\n".join(lines)


# Notes that are logs of her own replies and tool runs, not memories: showing
# them back to her makes her repeat herself.
_NOT_MEMORIES = ("vault/NeuroSpheres/", "vault/Aprendizaje/", "vault/Logs/",
                 "vault/Crecimiento/")


def _is_memory(note: dict) -> bool:
    if note.get("source") == "memoria":
        return False
    path = note.get("path", "")
    return not path.startswith(_NOT_MEMORIES) and not note.get("name", "").startswith("correccion_")


def recall_for_chat(text: str, top_k: int = 3) -> str:
    """`[RECUERDOS RELEVANTES]` for one chat message, or "".

    Only notes worth remembering (diary, recipes, projects, knowledge and
    research), never her logs; a message without two real words gets none.
    """
    if len(_content_words(text)) < 2:
        return ""
    try:
        found = recall(text, 25) or []
    except Exception:
        return ""
    found = [r for r in found if r["score"] > 0.25 and _is_memory(r)][:top_k]
    if not found:
        return ""
    lines = ["[RECUERDOS RELEVANTES] Cosas que guardaste antes y vienen al caso. "
             "Usalas solo si sirven para esta respuesta, sin recitarlas ni nombrar la nota:"]
    for r in found:
        lines.append(f"- {r['name']}: {r['chunk'][:220]}")
    return "\n".join(lines)


def rag_engine(parameters: dict = None, player=None) -> str:
    """Tool: Búsqueda semántica (RAG) sobre la memoria total de ERIS."""
    params = parameters or {}
    action = str(params.get("action", "search")).lower().strip()

    if action == "status":
        has_index = _EMBED_FILE.exists() and _META_FILE.exists()
        count = 0
        if has_index:
            try:
                _, notes = _load_index()
                count = len(notes)
            except Exception:
                pass
        vault = str(_VAULT_PATH)
        return (f"RAG: {'índice activo' if has_index else 'sin índice'} ({count} notas). "
                f"Modelo: {_model_name}. Vault: {vault}")

    if action == "stats":
        embeddings, notes = _load_index()
        if notes is None or len(notes) == 0:
            return "Sin índice. Usá 'index' para crearlo."
        folders = {}
        for n in notes:
            src = n.get("source", "root")
            folders[src] = folders.get(src, 0) + 1
        top_folders = sorted(folders.items(), key=lambda x: -x[1])
        lines = [f"**RAG Stats:** {len(notes)} notas indexadas\n"]
        for f, c in top_folders:
            lines.append(f"  📁 {f}: {c} notas")
        avg_chunk = sum(len(n["chunk"]) for n in notes) // max(len(notes), 1)
        lines.append(f"\n  Promedio chars/nota: {avg_chunk}")
        return "\n".join(lines)

    if action == "index":
        return index_todo()

    if action in ("recall", "recuerdos"):
        query = str(params.get("query", "")).strip()
        if not query:
            return "Necesito una consulta: qué querés recordar."
        return recall_texto(query, int(params.get("top_k", 3))) or "Sin recuerdos relevantes (o sin índice)."

    if action == "search":
        query = str(params.get("query", "")).strip()
        top_k = min(int(params.get("top_k", 5)), 15)
        if not query:
            return "Necesito una consulta. Ej: 'cómo funciona el sistema digestivo'"
        embeddings, notes = _load_index()
        if notes is None or len(notes) == 0:
            return "Sin índice. Usá 'index' para crearlo."
        model = _encoder(notes)
        if model is None:
            return "No pude cargar el modelo de búsqueda."
        embeddings = _index_vectors(model, embeddings)
        q_emb = _query_vector(model, query, embeddings)
        if q_emb is None:
            return "El índice es de otro modelo. Usá 'index' para rehacerlo."
        results = _cosine_search(q_emb, embeddings, top_k)
        lines = [f"**Resultados semánticos: {query}**\n"]
        for idx, score in results:
            n = notes[idx]
            lines.append(f"**{n['name']}** ({n.get('source','?')}, sim: {score:.3f})")
            lines.append(f"  📄 {n['path']}")
            lines.append(f"  {n['chunk'][:200]}...\n")
        return "\n".join(lines)

    return "Acciones disponibles: index, search, recall, status, stats"


def _background_index_once():
    """Index inicial en background al arrancar (si no hay índice)."""
    try:
        embeddings, notes = _load_index()
        if notes is None or len(notes) == 0:
            print("[RAG] Sin índice — construyendo memoria total en background…")
            res = index_todo()
            print(f"[RAG] {res}")
        else:
            print(f"[RAG] Índice listo: {len(notes)} notas")
    except Exception as e:
        print(f"[RAG] background index falló: {e}")