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


# ── S2: delegation ────────────────────────────────────────────────────────────

def _delegated_plan(monkeypatch, agent, extra_steps=()):
    steps = [{"step": 1, "description": "investigar precios", "tools": [],
              "status": "pending", "delegar": agent}]
    for i, d in enumerate(extra_steps, 2):
        steps.append({"step": i, "description": d, "tools": [], "status": "pending"})
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: [dict(s) for s in steps])


@pytest.fixture
def crew(monkeypatch):
    """Fake dispatch_to_sub_agent: records calls, answers per agent."""
    import core.sub_agent_crew as sc
    calls, answers = [], {}

    def dispatch(agent_key, task_params, registry=None, shared_context=None):
        calls.append((agent_key, task_params))
        ans = answers.get(agent_key, "Precio medio 800 USD (fuente: tienda.example)")
        if isinstance(ans, Exception):
            raise ans
        if callable(ans):
            return ans()
        return ans

    class _Registry:
        def get_all_agents(self):
            return {k: object() for k in aa.DELEGATE_AGENTS}

    monkeypatch.setattr(sc, "get_sub_agent_registry", lambda: _Registry())
    monkeypatch.setattr(sc, "register_all_sub_agents", lambda: pytest.fail("crew already registered"))
    monkeypatch.setattr(sc, "dispatch_to_sub_agent", dispatch)
    monkeypatch.setattr(aa, "_permission_denied", lambda name, args: None)
    return calls, answers


def test_parse_plan_keeps_the_delegation_marker():
    steps = aa._parse_plan('[{"descripcion": "investigar", "herramientas": [], "delegar": "ResearchAnalyst"}]')
    assert steps[0]["delegar"] == "ResearchAnalyst"


def test_planner_is_told_which_agents_it_may_delegate_to():
    assert "ResearchAnalyst" in aa._PLAN_SYS and "delegar" in aa._PLAN_SYS


def test_delegated_step_runs_the_sub_agent_and_is_recorded(loop_env, monkeypatch, no_skill, crew):
    calls, _ = crew
    _delegated_plan(monkeypatch, "ResearchAnalyst")
    monkeypatch.setattr(aa, "_chat", lambda *a, **k: pytest.fail("a delegated step must not run the LLM step loop"))
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    agent, params = calls[0]
    assert agent == "ResearchAnalyst"
    assert "investigar precios" in params["request"] and "comparar laptops" in params["request"]
    rec = _only_record(loop_env)
    d = rec["delegations"][0]
    assert d["step"] == 1 and d["agent"] == "ResearchAnalyst" and d["status"] == "ok"
    assert "800 USD" in d["result"] and d["elapsed"] >= 0
    assert rec["tools_called"][0]["tool"] == "delegate:ResearchAnalyst"
    assert rec["tools_called"][0]["outcome"] == "ok"
    assert rec["plan"][0]["status"] == "completed"
    assert "ResearchAnalyst" in out and "no verificado" in out


def test_delegated_answer_reaches_later_steps_marked_unverified(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "ResearchAnalyst", extra_steps=["armar informe"])
    sent = _capture_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    assert "800 USD" in sent[0] and "no verificado" in sent[0]


def test_non_allowlisted_agent_is_refused(loop_env, monkeypatch, no_skill, crew):
    calls, _ = crew
    _delegated_plan(monkeypatch, "EvolutionEngine")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "evolucionar"})

    rec = _only_record(loop_env)
    assert calls == []
    assert rec["delegations"][0]["status"] == "refused"
    assert rec["plan"][0]["status"] == "failed" and rec["state"] == "failed"


def test_sub_agent_error_is_explicit(loop_env, monkeypatch, no_skill, crew):
    _, answers = crew
    answers["CodeEngineer"] = RuntimeError("model offline")
    _delegated_plan(monkeypatch, "CodeEngineer")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "refactor"})

    d = _only_record(loop_env)["delegations"][0]
    assert d["status"] == "error" and "model offline" in d["result"]
    assert "error" in out


def test_sub_agent_error_text_is_an_error(loop_env, monkeypatch, no_skill, crew):
    _, answers = crew
    answers["CodeEngineer"] = "[CodeEngineer] Error: no pude"
    _delegated_plan(monkeypatch, "CodeEngineer")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "refactor"})

    assert _only_record(loop_env)["delegations"][0]["status"] == "error"


def test_sub_agent_timeout_is_explicit(loop_env, monkeypatch, no_skill, crew):
    import threading
    _, answers = crew
    release = threading.Event()
    answers["WebExtractor"] = lambda: release.wait(5) or "tarde"
    _delegated_plan(monkeypatch, "WebExtractor")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    monkeypatch.setattr(aa, "DELEGATE_TIMEOUT_MIN", 0.1)
    try:
        out = aa.agent_loop({"action": "run", "goal": "scrapear", "delegate_timeout": 0.2})
    finally:
        release.set()

    d = _only_record(loop_env)["delegations"][0]
    assert d["status"] == "timeout"
    assert "timeout" in out


def test_delegated_task_cannot_start_agent_loop(loop_env, monkeypatch, no_skill, crew):
    _, answers = crew
    nested = {}
    answers["CodeEngineer"] = lambda: nested.setdefault(
        "out", aa.agent_loop({"action": "run", "goal": "anidado"}))
    _delegated_plan(monkeypatch, "CodeEngineer")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "externo"})

    assert "delegada" in nested["out"]
    assert len(json.loads(loop_env.read_text("utf-8"))) == 1  # no nested run record


def test_delegation_registers_the_crew_in_a_fresh_process(monkeypatch):
    """Live bug: an empty registry made every delegation answer 'No existe el sub-agente'."""
    import core.sub_agent_crew as sc
    state = {"registered": False}

    class _Registry:
        def get_all_agents(self):
            return {"QualityCritic": object()} if state["registered"] else {}

    reg = _Registry()

    def register():
        state["registered"] = True
        return reg

    seen = {}

    def dispatch(agent_key, task_params, registry=None, shared_context=None):
        seen["registry"] = registry
        return "Sin problemas de calidad."

    monkeypatch.setattr(sc, "get_sub_agent_registry", lambda: reg)
    monkeypatch.setattr(sc, "register_all_sub_agents", register)
    monkeypatch.setattr(sc, "dispatch_to_sub_agent", dispatch)

    out = aa._delegate("QualityCritic", "revisar", 5)

    assert state["registered"] and seen["registry"] is reg
    assert out["status"] == "ok"


# ── Verifier blockers (B1, B2) ────────────────────────────────────────────────

@pytest.mark.parametrize("answer", ["Error: boom", "error al conectar", "No se pudo hacer",
                                    "Traceback (most recent call last):\n  File x"])
def test_sub_agent_failure_text_is_an_error(loop_env, monkeypatch, crew, answer):
    _, answers = crew
    answers["ResearchAnalyst"] = answer

    assert aa._delegate("ResearchAnalyst", "x", 5)["status"] == "error"


def test_ordinary_answers_mentioning_errors_stay_ok(crew):
    _, answers = crew
    answers["ResearchAnalyst"] = "El informe cubre los errores comunes de configuración."

    assert aa._delegate("ResearchAnalyst", "x", 5)["status"] == "ok"


def test_delegation_alone_is_not_completion_evidence(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "ResearchAnalyst")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    assert _only_record(loop_env)["state"] == "failed"
    assert "ResearchAnalyst" in out.split("Sin verificar:", 1)[1]


def test_delegated_answer_is_listed_as_unverified_even_when_completed(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "ResearchAnalyst", extra_steps=["armar informe"])
    _capture_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    assert _only_record(loop_env)["state"] == "completed"
    assert "ResearchAnalyst" in out.split("Sin verificar:", 1)[1]


# ── Review follow-ups (review-… 60463a26..3bc9d183) ───────────────────────────

@pytest.mark.parametrize("answer", ["Errores encontrados: falta validar la entrada.",
                                    "No pude verificar la fuente 2; la fuente 1 confirma 800 USD."])
def test_findings_that_start_like_errors_are_not_failures(crew, answer):
    _, answers = crew
    answers["QualityCritic"] = answer

    assert aa._delegate("QualityCritic", "x", 5)["status"] == "ok"


@pytest.mark.parametrize("name", ["researchanalyst", "Research Analyst", " ResearchAnalyst "])
def test_near_miss_agent_names_resolve_to_the_allowlisted_agent(crew, name):
    calls, _ = crew

    assert aa._delegate(name, "x", 5)["status"] == "ok"
    assert calls[-1][0] == "ResearchAnalyst"


def test_delegation_asks_the_permission_gate(crew, monkeypatch):
    calls, _ = crew
    monkeypatch.setattr(aa, "_permission_denied",
                        lambda name, args: f"[PERMISO DENEGADO] {name}: política")

    out = aa._delegate("ResearchAnalyst", "x", 5)

    assert out["status"] == "denied" and "PERMISO DENEGADO" in out["result"]
    assert calls == []


@pytest.mark.parametrize("raw, expected", [("inf", aa.DELEGATE_TIMEOUT), ("nan", aa.DELEGATE_TIMEOUT),
                                           ("-5", aa.DELEGATE_TIMEOUT_MIN), ("0", aa.DELEGATE_TIMEOUT),
                                           ("99999", aa.DELEGATE_TIMEOUT_MAX), ("30", 30.0)])
def test_delegate_timeout_is_bounded(raw, expected):
    assert aa._delegate_timeout(raw) == expected


def test_timed_out_delegation_is_flagged_as_still_running(loop_env, monkeypatch, no_skill, crew):
    import threading
    _, answers = crew
    release = threading.Event()
    answers["WebExtractor"] = lambda: release.wait(5) or "tarde"
    _delegated_plan(monkeypatch, "WebExtractor")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))
    monkeypatch.setattr(aa, "DELEGATE_TIMEOUT_MIN", 0.1)

    try:
        out = aa.agent_loop({"action": "run", "goal": "scrapear", "delegate_timeout": 0.2})
    finally:
        release.set()

    assert "sigue corriendo" in out.split("Sin verificar:", 1)[1]


def test_delegations_are_not_listed_as_own_successful_tools(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "ResearchAnalyst")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    out = aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    own = [l for l in out.splitlines() if "herramientas con éxito" in l][0]
    assert "delegate:" not in own


# ── Second review follow-ups ──────────────────────────────────────────────────

@pytest.mark.parametrize("answer", ["Error en la conexión con la fuente", "Error 500 del servidor",
                                    "No pude acceder a la página", "Exception occurred while scraping",
                                    "No existe el sub-agente 'X'."])
def test_failure_wordings_are_errors(crew, answer):
    _, answers = crew
    answers["WebExtractor"] = answer

    assert aa._delegate("WebExtractor", "x", 5)["status"] == "error"


def test_denied_delegation_blocks_the_run(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "ResearchAnalyst")
    monkeypatch.setattr(aa, "_permission_denied",
                        lambda name, args: f"[PERMISO DENEGADO] {name}: política")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    rec = _only_record(loop_env)
    assert rec["state"] == "blocked"
    assert rec["permission_decisions"][0]["tool"] == "delegate:ResearchAnalyst"


def test_real_gate_does_not_deny_a_delegation_request():
    from core.permission_gate import PermissionGate
    needs, risk, _ = PermissionGate().assess_risk(
        "agente_sub", {"action": "ejecutar", "agent": "ResearchAnalyst", "request": "investigar"})
    assert risk in ("safe", "medium")


def test_record_uses_the_resolved_agent_name(loop_env, monkeypatch, no_skill, crew):
    _delegated_plan(monkeypatch, "researchanalyst")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "comparar laptops"})

    rec = _only_record(loop_env)
    assert rec["delegations"][0]["agent"] == "ResearchAnalyst"
    assert rec["tools_called"][0]["tool"] == "delegate:ResearchAnalyst"
