"""Deterministic tests for core/semantic_memory.

Covers:
  - Real embedding dimension (768) and cosine sanity of the utility.
  - Episodic facet delegating persistence/search to the live SQLite brain
    (``actions.eris_db.episodic_*``) instead of an in-JSON pseudo-vector scan.
  - The flat ``SemanticMemorySystem.search`` evidence shape used by
    ``core/knowledge_verifier``.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.semantic_memory as sm  # noqa: E402
import actions.eris_db as eris_db  # noqa: E402


# ── Embedding utilities (still exported) ──────────────────────────────────────

def test_embedding_uses_full_768_dimensions() -> None:
    vec = sm._get_embedding("hola mundo")
    assert len(vec) == 768, f"expected 768-dim embedding, got {len(vec)}"


def test_cosine_self_is_one() -> None:
    vec = sm._get_embedding("texto de prueba")
    assert abs(sm._cosine_similarity(vec, vec) - 1.0) < 1e-6


# ── Episodic facet delegates to SQLite brain ──────────────────────────────────

def test_episodic_add_delegates_to_sqlite(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_add(event, category="general", context="", importance=0.5):
        calls.append({"event": event, "category": category,
                      "context": context, "importance": importance})
        return 42

    monkeypatch.setattr(eris_db, "episodic_add", fake_add)

    ep = sm.EpisodicMemory()
    rid = ep.add("el usuario pidió café", {"category": "gustos"}, 0.9)

    assert rid == 42
    assert calls == [{
        "event": "el usuario pidió café",
        "category": "gustos",
        "context": '{"category": "gustos"}',
        "importance": 0.9,
    }]


def test_episodic_add_accepts_string_context(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_add(event, category="general", context="", importance=0.5):
        calls.append({"event": event, "category": category, "importance": importance})
        return 1

    monkeypatch.setattr(eris_db, "episodic_add", fake_add)

    sm.EpisodicMemory().add("Aprendi sobre: X", "idle_learning", 0.7)

    assert calls[0]["category"] == "idle_learning"
    assert calls[0]["importance"] == 0.7


def test_episodic_search_maps_sqlite_rows(monkeypatch) -> None:
    def fake_search(query, limit=20):
        assert query == "café"
        assert limit == 3
        return [{"id": 7, "event": "prefiere café negro", "category": "gustos",
                 "importance": 0.8, "time": "2026-12-04 00:00:00"}]

    monkeypatch.setattr(eris_db, "episodic_search", fake_search)

    rows = sm.EpisodicMemory().search("café", limit=3)

    assert len(rows) == 1
    assert rows[0]["event"] == "prefiere café negro"
    assert rows[0]["importance"] == 0.8
    assert rows[0]["timestamp"] == rows[0]["time"] == "2026-12-04 00:00:00"


def test_episodic_get_recent_and_count(monkeypatch) -> None:
    monkeypatch.setattr(eris_db, "episodic_recent",
                        lambda limit=20: [{"id": 1, "event": "e", "category": "c",
                                           "importance": 0.5, "time": "t"}])
    monkeypatch.setattr(eris_db, "episodic_count", lambda: 5)

    ep = sm.EpisodicMemory()
    assert ep.get_recent(3)[0]["event"] == "e"
    assert ep.count() == 5


# ── Facade contract ───────────────────────────────────────────────────────────

def test_facade_search_returns_evidence_shape(monkeypatch) -> None:
    msys = sm.SemanticMemorySystem()
    monkeypatch.setattr(
        msys.episodic, "search",
        lambda query, limit=5: [{"event": "recuerdo relevante",
                                 "importance": 0.7, "time": "t"}],
    )

    hits = msys.search("algo", limit=3)

    assert hits == [{"content": "recuerdo relevante", "score": 0.7,
                     "source": "episodic", "time": "t"}]


def test_get_status_counts_episodic_via_sqlite(monkeypatch) -> None:
    monkeypatch.setattr(eris_db, "episodic_count", lambda: 12)
    msys = sm.SemanticMemorySystem()

    status = msys.get_status()

    assert status["episodic_entries"] == 12
    assert "semantic_facts" in status
