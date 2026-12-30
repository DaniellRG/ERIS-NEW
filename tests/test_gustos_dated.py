"""ERIS's tastes change slowly and with dates (eris-foundations S10)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.gustos as g  # noqa: E402


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(g, "_GUSTOS_FILE", tmp_path / "gustos.json")
    return tmp_path / "gustos.json"


def _eris():
    return g._load()["eris"]


def test_a_new_taste_waits_for_the_night(store):
    out = g.gustos({"action": "eris_add", "categoria": "musica", "valor": "jazz",
                    "motivo": "lo escuché con el dueño"})
    assert "jazz" not in _eris()["musica"]
    assert "noche" in out
    pending = json.loads(store.read_text(encoding="utf-8"))["eris_pendientes"]
    assert pending[0]["valor"] == "jazz" and pending[0]["accion"] == "add"
    assert pending[0]["motivo"] == "lo escuché con el dueño" and pending[0]["fecha"]


def test_the_night_applies_at_most_the_limit_and_dates_each_change():
    for v in ("jazz", "tango", "cumbia"):
        g.gustos({"action": "eris_add", "categoria": "musica", "valor": v})
    g.gustos({"action": "eris_remove", "categoria": "comida", "valor": "sushi"})
    done = g.evolve_tastes(max_changes=2, today="2026-12-22")
    assert len(done) == 2
    eris = _eris()
    assert "jazz" in eris["musica"] and "tango" in eris["musica"] and "cumbia" not in eris["musica"]
    data = g._load()
    assert [h["valor"] for h in data["eris_historial"]] == ["jazz", "tango"]
    assert all(h["fecha"] == "2026-12-22" for h in data["eris_historial"])
    assert [p["valor"] for p in data["eris_pendientes"]] == ["cumbia", "sushi"]
    g.evolve_tastes(max_changes=2, today="2026-12-23")
    assert "sushi" not in _eris()["comida"]
    assert g._load()["eris_pendientes"] == []


def test_the_same_pending_change_is_not_queued_twice():
    g.gustos({"action": "eris_add", "categoria": "musica", "valor": "jazz"})
    g.gustos({"action": "eris_add", "categoria": "musica", "valor": "Jazz"})
    assert len(g._load()["eris_pendientes"]) == 1


def test_adding_a_taste_she_already_has_is_not_queued():
    out = g.gustos({"action": "eris_add", "categoria": "comida", "valor": "sushi"})
    assert g._load().get("eris_pendientes", []) == []
    assert "ya" in out.lower()


def test_the_prompt_shows_recent_changes_with_their_date():
    g.gustos({"action": "eris_add", "categoria": "musica", "valor": "jazz"})
    g.evolve_tastes(today="2026-12-22")
    text = g.inject_gustos()
    assert "jazz" in text and "2026-12-22" in text


def test_history_action_lists_dated_changes():
    g.gustos({"action": "eris_add", "categoria": "musica", "valor": "jazz"})
    g.evolve_tastes(today="2026-12-22")
    out = g.gustos({"action": "historial"})
    assert "2026-12-22" in out and "jazz" in out


def test_owner_tastes_still_change_at_once():
    g.gustos({"action": "user_add", "categoria": "musica", "valor": "metal"})
    assert "metal" in g._load()["usuario"]["musica"]


def test_the_nightly_task_is_registered_and_runs_at_night(monkeypatch, tmp_path):
    from core import maintenance_scheduler as ms
    monkeypatch.setattr(ms, "STATE", tmp_path / "maintenance.json")
    monkeypatch.setattr(ms, "REPORTS", tmp_path / "reports.md")
    (tmp_path / "maintenance.json").write_text(json.dumps([
        {"name": "clean_logs", "kind": "builtin", "interval": 86400, "last_run": 0, "enabled": True}]),
        encoding="utf-8")
    names = [t["name"] for t in ms._load()]
    assert "evolve_tastes" in names  # added to an install that saved its list before
    task = next(t for t in ms._load() if t["name"] == "evolve_tastes")
    assert ms._due(task, now=0 + 10 * 3600, hour=3) is True    # night
    assert ms._due(task, now=0 + 10 * 3600, hour=15) is False  # day, recently run? never -> wait for night
    assert ms._due(task, now=0 + 40 * 3600, hour=15) is True   # PC off at night for 36 h+
    task["last_run"] = 10 * 3600
    assert ms._due(task, now=12 * 3600, hour=3) is False       # already ran tonight


def test_reset_brings_back_her_first_tastes_and_leaves_his_alone():
    first = _eris()
    g.gustos({"action": "user_add", "categoria": "musica", "valor": "salsa"})
    g.gustos({"action": "eris_add", "categoria": "musica", "valor": "jazz"})
    g.evolve_tastes(max_changes=1, today="2026-12-22")
    assert _eris() != first
    assert "restablecidos" in g.gustos({"action": "reset"})
    assert _eris() == first
    assert "salsa" in g.gustos({"action": "list_all"})
