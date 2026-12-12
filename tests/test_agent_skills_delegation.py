"""agent_loop skills and sub-agent delegation (odd/tasks/eris-skills-delegation.md)."""
import json

import pytest

import core.agent_architecture as aa
from tests.test_task_record import _done, _only_record, _plan, _script_chat, _tc, loop_env  # noqa: F401

SKILL_MD = """---
name: systematic-debugging
description: Use when encountering any bug
---
# Systematic debugging
Reproduce the failure first, then find the root cause before fixing.
"""


@pytest.fixture
def one_skill(tmp_path, monkeypatch):
    """recommend_skills returns one skill backed by a real SKILL.md file."""
    import core.skill_recommender as sr
    path = tmp_path / "SKILL.md"
    path.write_text(SKILL_MD, "utf-8")
    calls = []

    def fake(query, top_n=3, min_score=2.0):
        calls.append((query, top_n, min_score))
        return [{"name": "systematic-debugging", "description": "bugs", "score": 6.5,
                 "confidence": 0.19, "source": "builtin", "path": str(path)}]

    monkeypatch.setattr(sr, "recommend_skills", fake)
    return calls


@pytest.fixture
def no_skill(monkeypatch):
    import core.skill_recommender as sr
    monkeypatch.setattr(sr, "recommend_skills", lambda *a, **k: [])


def _capture_plan(monkeypatch, steps):
    seen = {}

    def build(goal, context, player=None):
        seen["context"] = context
        return _plan(*steps)

    monkeypatch.setattr(aa, "_build_plan", build)
    return seen


def _capture_chat(monkeypatch, replies):
    it = iter(replies)
    sent = []

    def chat(messages, tools=None, max_tokens=2048):
        sent.append(json.dumps(messages, ensure_ascii=False))
        return next(it)

    monkeypatch.setattr(aa, "_chat", chat)
    return sent


# ── S1: skills ────────────────────────────────────────────────────────────────

def test_selected_skill_guides_planner_and_steps(loop_env, monkeypatch, one_skill):
    seen = _capture_plan(monkeypatch, ["reproducir el fallo"])
    sent = _capture_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "arreglá el bug del login"})

    assert "Reproduce the failure first" in seen["context"]
    assert "no amplía permisos" in seen["context"]
    assert "name: systematic-debugging" not in seen["context"]  # frontmatter stripped
    assert "Reproduce the failure first" in sent[0]
    rec = _only_record(loop_env)
    assert rec["skills_used"] == [{"name": "systematic-debugging", "source": "builtin", "score": 6.5}]
    assert "Skills aplicadas: systematic-debugging" in out


def test_no_matching_skill_runs_the_generic_flow(loop_env, monkeypatch, no_skill):
    seen = _capture_plan(monkeypatch, ["leer hora"])
    _capture_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "decime la hora"})

    assert "GUÍA DE SKILLS" not in (seen["context"] or "")
    assert _only_record(loop_env)["skills_used"] == []
    assert "flujo genérico" in out


def test_skill_retrieval_failure_falls_back_to_generic(loop_env, monkeypatch):
    import core.skill_recommender as sr

    def boom(*a, **k):
        raise RuntimeError("cache corrupt")

    monkeypatch.setattr(sr, "recommend_skills", boom)
    _capture_plan(monkeypatch, ["paso"])
    _capture_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "algo"})

    assert _only_record(loop_env)["state"] == "completed"
    assert "flujo genérico" in out


def test_skill_guidance_is_capped(tmp_path, monkeypatch):
    import core.skill_recommender as sr
    path = tmp_path / "SKILL.md"
    path.write_text("---\nname: big\n---\n" + "x" * 10000, "utf-8")
    monkeypatch.setattr(sr, "recommend_skills", lambda *a, **k: [
        {"name": "big", "score": 9.0, "source": "user_created", "path": str(path)}])

    skills = aa._select_skills("algo", "")

    assert len(skills[0]["guidance"]) <= aa.SKILL_GUIDANCE_CHARS


def test_skills_only_count_above_the_relevance_threshold(one_skill):
    aa._select_skills("arreglá el bug", "")
    assert one_skill[0][2] >= 5.0


def test_plan_action_shows_selected_skill(monkeypatch, one_skill):
    _capture_plan(monkeypatch, ["reproducir"])
    out = aa.agent_loop({"action": "plan", "goal": "arreglá el bug"})
    assert "Skills: systematic-debugging" in out
