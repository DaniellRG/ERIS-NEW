"""Expert reviewers ported from addyosmani/agent-skills personas.

AccessibilityAuditor, PerformanceAuditor and TestEngineer are new crew agents;
SecurityAuditor and QualityCritic gain the security and five-axis code review
checklists when a delegated step sends them only a request.
"""
import pytest

from core import agent_architecture as aa
from core import sub_agent_crew as crew

NEW_AGENTS = {
    "AccessibilityAuditor": "WCAG",
    "PerformanceAuditor": "Core Web Vitals",
    "TestEngineer": "Prove-It",
}


@pytest.fixture
def llm(monkeypatch):
    """Fake model chain: records (request, system) and answers `reply`."""
    import core.model_router as mr

    seen = {"calls": [], "reply": "Informe: 1 hallazgo crítico.", "error": None}

    def fake(request, system=None, task=None, **_):
        seen["calls"].append({"request": request, "system": system or "", "task": task})
        if seen["error"]:
            raise seen["error"]
        return seen["reply"]

    monkeypatch.setattr(mr, "quick_chat", fake)
    return seen


def _run(agent_cls, params):
    agent = agent_cls()
    task = crew.SubAgentTask(id="t1", agent_key=agent.key,
                             description=str(params.get("request", "")), params=params)
    return agent.execute(task, params)


@pytest.mark.parametrize("name, marker", NEW_AGENTS.items())
def test_new_expert_reviews_the_request_with_its_checklist(llm, name, marker):
    cls = getattr(crew, name)
    out = _run(cls, {"request": "def login(user): ..."})

    assert out == "Informe: 1 hallazgo crítico."
    call, = llm["calls"]
    assert "def login(user): ..." in call["request"]
    assert marker in call["system"]
    assert call["task"] == "agent"


@pytest.mark.parametrize("name", NEW_AGENTS)
def test_new_expert_is_registered_and_delegable(name):
    assert getattr(crew, name) in crew.SUB_AGENT_CLASSES
    assert name in aa.DELEGATE_AGENTS
    assert name in aa._PLAN_SYS


@pytest.mark.parametrize("name", NEW_AGENTS)
def test_new_expert_reports_a_failure_the_delegation_reads_as_error(llm, name):
    llm["error"] = RuntimeError("All model providers failed")
    out = _run(getattr(crew, name), {"request": "revisá esto"})
    assert out.startswith("No se pudo")
    assert aa._DELEGATE_FAILURE.match(out)

    llm["error"] = None
    empty = _run(getattr(crew, name), {"request": "   "})
    assert empty.startswith("No se pudo")
    assert len(llm["calls"]) == 1  # an empty request never reaches the model


def test_security_auditor_reviews_a_delegated_request(llm):
    out = _run(crew.SecurityAuditor, {"request": "query = f'SELECT * FROM u WHERE id={uid}'"})
    assert out == "Informe: 1 hallazgo crítico."
    assert "OWASP" in llm["calls"][0]["system"]


def test_security_auditor_explicit_actions_and_empty_request_unchanged(llm, monkeypatch):
    calls = []
    monkeypatch.setattr(crew, "_dispatch_tool", lambda name, params: calls.append((name, params)) or "ok")

    assert _run(crew.SecurityAuditor, {"action": "scan"}) == "ok"
    assert calls == [("security_scanner", {"action": "scan"})]
    assert _run(crew.SecurityAuditor, {"request": ""}).startswith("🛡️ AUDITORÍA DE SEGURIDAD")
    assert _run(crew.SecurityAuditor, {"action": "audit", "request": "x"}).startswith("🛡️ AUDITORÍA DE SEGURIDAD")
    assert llm["calls"] == []


def test_quality_critic_adds_a_five_axis_review_to_a_delegated_request(llm):
    out = _run(crew.QualityCritic, {"request": "def f():\n    return 1\n"})
    assert out.startswith("approve · OK (code). Sin issues críticos.")
    assert out.endswith("Informe: 1 hallazgo crítico.")
    system = llm["calls"][0]["system"]
    for axis in ("Corrección", "Legibilidad", "Arquitectura", "Seguridad", "Rendimiento"):
        assert axis in system


def test_quality_critic_keeps_its_verdict_when_the_model_fails(llm):
    llm["error"] = RuntimeError("down")
    out = _run(crew.QualityCritic, {"request": "def f():\n    return 1\n"})
    assert out.startswith("approve · OK (code). Sin issues críticos.")
    assert "revisión profunda no disponible" in out
    assert not aa._DELEGATE_FAILURE.match(out)  # the verdict still counts as an answer


def test_expert_tells_the_model_when_the_request_was_cut(llm):
    big = "x" * (crew._REVIEW_MAX_CHARS + 500)
    _run(crew.TestEngineer, {"request": big})
    sent = llm["calls"][0]["request"]
    assert sent.startswith("x" * crew._REVIEW_MAX_CHARS)
    assert f"primeros {crew._REVIEW_MAX_CHARS} de {len(big)} caracteres" in sent

    _run(crew.TestEngineer, {"request": "corto"})
    assert llm["calls"][1]["request"] == "corto"


def test_quality_critic_explicit_action_is_unchanged(llm):
    params = {"request": "def f():\n    return 1\n", "action": "review"}
    assert _run(crew.QualityCritic, params) == "approve · OK (code). Sin issues críticos."
    assert _run(crew.QualityCritic, {"request": "x", "known_error": "boom"}).startswith(
        "reject · revisión bloqueada por error conocido: boom")
    assert llm["calls"] == []


@pytest.mark.parametrize("text, expected", [
    ("auditá la accesibilidad de este formulario", "AccessibilityAuditor"),
    ("revisá el lector de pantalla y el contraste", "AccessibilityAuditor"),
    ("mejorá el rendimiento de la web, el LCP está alto", "PerformanceAuditor"),
    ("escribí pruebas unitarias para esta función", "TestEngineer"),
    ("revisá este texto", "QualityCritic"),
    ("cómo está el rendimiento del sistema y los procesos", "SystemOperator"),
    ("escaneá vulnerabilidades y puertos", "SecurityAuditor"),
    ("agendá una rutina diaria necesaria", "RoutineGovernor"),
    ("revisá la red, el servidor quedó inaccesible", "SystemOperator"),
])
def test_task_router_picks_the_expert(text, expected):
    assert crew.TaskRouter().classify(text)[0] == expected
