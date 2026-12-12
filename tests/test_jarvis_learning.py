"""
tests/test_jarvis_learning.py — T7/S6: ciclo de aprendizaje cerrado.

Verifica que el loop agéntico y el auto-corrector:
  - escriben a memoria episódica (SQLite) y procedimental (procedimientos),
  - usan una alternativa del auto-corrector para reintentar un paso fallido,
  - usan reflection() como crítica por objetivo,
  - cablean el auto-corrector en el planner.

Hermético: la persistencia real se inyecta/mockea, nunca toca la DB de
producción (~/Documents/ERIS_Data).
"""
from __future__ import annotations

import pytest


# ── AutoCorrector: escritura a memoria (S6) ──────────────────────────────────

def test_record_failure_writes_episodic(tmp_path):
    """record_failure escribe el fallo en memoria episódica cuando persist=True."""
    from core.auto_corrector import AutoCorrector

    calls = []
    ac = AutoCorrector(
        data_dir=tmp_path,
        persist=True,
        episodic_writer=lambda **kw: calls.append(kw),
    )
    ac.record_failure(tool="web_search", error="TimeoutError: boom")

    assert calls, "record_failure debería escribir en memoria episódica"
    assert "web_search" in calls[0]["event"]
    assert "TimeoutError" in calls[0]["event"]
    assert calls[0]["category"] == "auto_correction"


def test_learn_from_failure_writes_procedural(tmp_path):
    """learn_from_failure guarda un procedimiento reutilizable cuando hay alternativa."""
    from core.auto_corrector import AutoCorrector

    procs = []
    ac = AutoCorrector(
        data_dir=tmp_path,
        persist=True,
        procedural_writer=lambda **kw: procs.append(kw),
    )
    ac.learn_from_failure(
        tool="web_search",
        error="TimeoutError: boom",
        solution="usar browser_cdp",
        alternative="browser_cdp",
    )

    assert procs, "learn_from_failure debería guardar un procedimiento"
    pasos = procs[0]["pasos"]
    assert any(p.get("tool") == "browser_cdp" for p in pasos)


def test_no_writes_when_persist_disabled(tmp_path):
    """Con persist=False (default) no se toca memoria, aunque haya writers."""
    from core.auto_corrector import AutoCorrector

    calls = []
    ac = AutoCorrector(
        data_dir=tmp_path,
        episodic_writer=lambda **kw: calls.append(("ep", kw)),
        procedural_writer=lambda **kw: calls.append(("proc", kw)),
    )
    ac.record_failure(tool="x", error="E: y")
    ac.learn_from_failure(tool="x", error="E: y", solution="usar z", alternative="z")

    assert calls == []


# ── AgenticLoop: auto-corrección + aprendizaje + reflection ──────────────────

class _FailThenSucceedDispatcher:
    def __init__(self):
        self.calls = []

    def execute(self, name, params):
        self.calls.append(name)
        if name == "bad_tool":
            raise RuntimeError("tool rota")
        return {"status": "ok", "result": "listo"}


class _FakeCorrector:
    def __init__(self):
        self.failed = []

    def on_subtask_failed(self, tool, error, subtask_description=""):
        self.failed.append((tool, error))
        if tool == "bad_tool":
            return {"alternative": "good_tool", "solution": "usar good_tool"}
        return None


def _loop_with_steps(monkeypatch, steps, **kwargs):
    from core.agentic_loop import AgenticLoop

    loop = AgenticLoop(**kwargs)
    monkeypatch.setattr(loop, "_plan_steps", lambda goal: [dict(s) for s in steps])
    return loop


def _step(tool, description="algo"):
    return {
        "step": 1,
        "action": "execute",
        "description": description,
        "tool_hint": tool,
        "params": {},
        "status": "pending",
    }


def test_loop_retries_with_corrector_alternative(monkeypatch):
    """Ante un fallo de tool, el loop consulta el corrector y reintenta la alternativa."""
    dispatcher = _FailThenSucceedDispatcher()
    corrector = _FakeCorrector()
    loop = _loop_with_steps(
        monkeypatch,
        [_step("bad_tool")],
        tool_runner=dispatcher.execute,
        llm_chat_fn=None,
        auto_corrector=corrector,
        persist=False,
    )

    result = loop.run(goal="probar corrección", timeout=10.0)

    assert "good_tool" in dispatcher.calls
    assert result["results"][0].get("corrected_from") == "bad_tool"
    assert result["status"] in ("done", "partial")


def test_loop_writes_episodic_when_persist(monkeypatch):
    """Con persist=True el resultado del loop se registra en episódica."""
    episodic = []
    monkeypatch.setattr(
        "actions.eris_db.episodic_add",
        lambda event, **kw: episodic.append({"event": event, **kw}),
    )
    dispatcher = type("D", (), {"execute": lambda self, n, p: {"status": "ok", "result": "listo"}})()

    loop = _loop_with_steps(
        monkeypatch,
        [_step("ok_tool")],
        tool_runner=dispatcher.execute,
        llm_chat_fn=None,
        persist=True,
    )
    loop.run(goal="episódica", timeout=10.0)

    assert episodic, "el loop debería escribir el resultado en memoria episódica"
    assert "episódica" in episodic[0]["event"]


def test_loop_writes_procedural_on_success(monkeypatch):
    """En éxito con 2+ tools, el loop guarda un procedimiento reutilizable."""
    proc = []
    monkeypatch.setattr("actions.eris_db.episodic_add", lambda *a, **k: None)
    monkeypatch.setattr(
        "core.procedimientos.guardar_procedimiento",
        lambda **kw: proc.append(kw),
    )
    dispatcher = type("D", (), {"execute": lambda self, n, p: {"status": "ok", "result": "listo"}})()

    loop = _loop_with_steps(
        monkeypatch,
        [_step("tool_a"), _step("tool_b")],
        tool_runner=dispatcher.execute,
        llm_chat_fn=None,
        persist=True,
    )
    loop.run(goal="flujo de dos tools", timeout=10.0)

    assert proc, "el loop debería guardar un procedimiento al completar con éxito"
    tools = [p.get("tool") for p in proc[0]["pasos"]]
    assert "tool_a" in tools and "tool_b" in tools


def test_loop_uses_reflection_critique(monkeypatch):
    """El loop usa reflection() como crítica por objetivo al evaluar."""
    seen = {}

    def _fake_reflect(question, answer, max_retries=1):
        seen["q"] = question
        return {"ok": False, "issues": ["faltó verificar"], "score": 4}

    monkeypatch.setattr("core.reflection.reflect", _fake_reflect)
    dispatcher = type("D", (), {"execute": lambda self, n, p: {"result": "listo"}})()

    loop = _loop_with_steps(
        monkeypatch,
        [_step("ok_tool")],
        tool_runner=dispatcher.execute,
        llm_chat_fn=lambda prompt: "{}",
        persist=False,
    )
    result = loop.run(goal="reflexión", timeout=10.0)

    assert seen.get("q") == "reflexión"
    assert result["evaluation"].get("reflection", {}).get("issues") == ["faltó verificar"]


# ── Planner: auto_corrector cableado ─────────────────────────────────────────

def test_get_planner_wires_auto_corrector():
    """get_planner() inyecta el auto-corrector real, no deja el path muerto."""
    from core import planner

    planner._planner_instance = None
    try:
        p = planner.get_planner()
        assert p._auto_corrector is not None
    finally:
        planner._planner_instance = None
