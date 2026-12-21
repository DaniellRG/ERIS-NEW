"""Her way of talking in Discord evolves from the group's conversations
(odd/tasks/eris-foundations.md T11d, eris-discord.md S6)."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from core import discord_people as dp
from core import discord_style as ds

NIGHT = datetime(2026, 12, 21, 3, 0)


@pytest.fixture
def people(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "STYLE_PATH", tmp_path / "discord_style.json")
    return dp.People(tmp_path / "discord_people.json")


def _talk(people, n, start=0, who=(42, "Juan")):
    for i in range(start, start + n):
        people.seen(who[0], who[1], f"che eris {i} jajaja posta", f"respuesta {i}",
                    when=datetime(2026, 12, 20, 10, i))


def test_without_traits_nothing_is_added_to_the_prompt(people):
    assert ds.inject() == ""


def test_a_quiet_day_changes_nothing_and_asks_no_model(people):
    _talk(people, ds.MIN_NEW_TALKS - 1)
    asked = []
    assert ds.evolve(ask=lambda p: asked.append(p) or "[]", people=people, now=NIGHT) == []
    assert asked == []


def test_the_night_adds_at_most_two_new_traits_dated(people):
    _talk(people, 6)
    asked = []
    answer = json.dumps(["Dicen 'posta' todo el tiempo", "Juan se ríe con 'jajaja'",
                         "Les gusta que los cargues", "x" * 500])
    added = ds.evolve(ask=lambda p: asked.append(p) or f"Claro:\n{answer}", people=people, now=NIGHT)
    assert [a["texto"] for a in added] == ["Dicen 'posta' todo el tiempo", "Juan se ríe con 'jajaja'"]
    assert all(a["desde"] == "2026-12-21" for a in added)
    assert "Juan: che eris 5 jajaja posta" in asked[0] and "Eris: respuesta 5" in asked[0]
    saved = json.loads(ds.STYLE_PATH.read_text(encoding="utf-8"))
    assert len(saved["rasgos"]) == 2 and saved["visto_hasta"].startswith("2026-12-20T10:05")


def test_talks_already_seen_are_not_used_again(people):
    _talk(people, 6)
    ds.evolve(ask=lambda p: '["uno"]', people=people, now=NIGHT)
    asked = []
    assert ds.evolve(ask=lambda p: asked.append(p) or '["dos"]', people=people, now=NIGHT) == []
    assert asked == []


def test_a_trait_she_already_has_is_not_added_twice(people):
    _talk(people, 6)
    ds.evolve(ask=lambda p: '["Dicen posta"]', people=people, now=NIGHT)
    _talk(people, 6, start=10)
    assert ds.evolve(ask=lambda p: '["dicen POSTA", "Nuevo"]', people=people, now=NIGHT)[0]["texto"] == "Nuevo"
    assert [r["texto"] for r in ds.load()["rasgos"]] == ["Dicen posta", "Nuevo"]


def test_only_the_newest_traits_are_kept(people):
    for night in range(ds.MAX_TRAITS):
        _talk(people, 6, start=night * 6)
        ds.evolve(ask=lambda p, n=night: json.dumps([f"rasgo {n}a", f"rasgo {n}b"]),
                  people=people, now=NIGHT)
    traits = [r["texto"] for r in ds.load()["rasgos"]]
    assert len(traits) == ds.MAX_TRAITS and traits[-1] == f"rasgo {ds.MAX_TRAITS - 1}b"


@pytest.mark.parametrize("ask", [lambda p: 1 / 0, lambda p: "no sé qué decirte"])
def test_a_model_failure_keeps_the_talks_for_another_night(people, ask):
    _talk(people, 6)
    assert ds.evolve(ask=ask, people=people, now=NIGHT) == []
    assert ds.load().get("visto_hasta") is None


def test_her_traits_reach_the_discord_prompt(people, monkeypatch):
    _talk(people, 6)
    ds.evolve(ask=lambda p: '["Dicen posta todo el tiempo"]', people=people, now=NIGHT)
    note = ds.inject()
    assert note.startswith("[ESTILO QUE FUISTE AGARRANDO EN DISCORD]")
    assert "- Dicen posta todo el tiempo" in note

    import core.discord_bot as db
    import core.gemini_text_chat as gtc
    extras = []

    class Chat:
        def __init__(self, tool_dispatcher=None, offer_tools=True):
            pass

        def refresh_system_prompt(self, extra=""):
            extras.append(extra)
    monkeypatch.setattr(gtc, "GeminiTextChat", Chat)
    db.Brain().warm()
    assert extras[0].startswith(db._ADDITION) and "Dicen posta todo el tiempo" in extras[0]


def test_the_nightly_task_is_registered_and_runs(monkeypatch, tmp_path):
    from core import maintenance_scheduler as ms
    task = next(t for t in ms._DEFAULTS if t["name"] == "evolve_discord_style")
    assert task["night"] is True and task["kind"] == "builtin"
    monkeypatch.setattr(ds, "evolve", lambda: [{"texto": "Dicen posta", "desde": "2026-12-21"}])
    reports = []
    monkeypatch.setattr(ms, "_append_report", reports.append)
    out = ms._run_builtin({"name": "evolve_discord_style"})
    assert "Dicen posta" in out and reports
    monkeypatch.setattr(ds, "evolve", lambda: [])
    assert "nada nuevo" in ms._run_builtin({"name": "evolve_discord_style"}).lower()
