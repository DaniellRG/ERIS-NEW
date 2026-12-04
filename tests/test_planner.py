"""
tests/test_planner.py — Tests T6: Planner jerárquico HTN.

Herméticos: sin LLM real, sin tools reales, sin filesystem de producción.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fake_llm_decompose(prompt: str) -> str:
    """LLM falso que devuelve un plan de 2 sub-tareas."""
    return json.dumps([
        {"id": "t1", "description": "Buscar información",
         "tool_hint": "web_search", "depends_on": [],
         "expected_outcome": "información encontrada"},
        {"id": "t2", "description": "Guardar resultado",
         "tool_hint": "file_manager", "depends_on": ["t1"],
         "expected_outcome": "archivo guardado"},
    ])


def _fake_llm_verify_yes(prompt: str) -> str:
    return "SI"


def _fake_llm_verify_no(prompt: str) -> str:
    return "NO"


# ── Tests de descomposición ───────────────────────────────────────────────────

def test_decompose_with_llm_returns_plan():
    """decompose con LLM crea un Plan con sub-tareas."""
    from core.planner import HierarchicalPlanner
    planner = HierarchicalPlanner(llm_fn=_fake_llm_decompose)
    plan = planner.decompose("buscar el clima de Madrid y guardarlo")
    assert plan.goal == "buscar el clima de Madrid y guardarlo"
    assert len(plan.subtasks) == 2
    assert plan.subtasks[0].id == "t1"
    assert plan.subtasks[1].depends_on == ["t1"]


def test_decompose_heuristic_fallback():
    """Sin LLM, _decompose_heuristic genera pasos genéricos."""
    from core.planner import HierarchicalPlanner
    planner = HierarchicalPlanner(llm_fn=None)
    plan = planner.decompose("buscar noticias en la web")
    assert len(plan.subtasks) >= 2
    assert any(t.id == "t1" for t in plan.subtasks)


def test_decompose_llm_bad_json_falls_back():
    """Si el LLM devuelve JSON inválido, cae a la heurística."""
    from core.planner import HierarchicalPlanner

    def _bad_llm(p): return "esto no es JSON"

    planner = HierarchicalPlanner(llm_fn=_bad_llm)
    plan = planner.decompose("crear un archivo de texto")
    assert len(plan.subtasks) >= 2  # heurística funcionó


# ── Tests de verificación post-acción ────────────────────────────────────────

def test_verify_outcome_success_heuristic():
    """Sin LLM, acepta resultado con señal positiva."""
    from core.planner import SubTask, _verify_outcome
    t = SubTask(id="t1", description="x", expected_outcome="ok",
                result="archivo creado exitosamente ✅")
    assert _verify_outcome(t, None) is True


def test_verify_outcome_fail_heuristic():
    """Sin LLM, rechaza resultado con señal de error."""
    from core.planner import SubTask, _verify_outcome
    t = SubTask(id="t1", description="x", expected_outcome="ok",
                result="Traceback (most recent call last): error")
    assert _verify_outcome(t, None) is False


def test_verify_outcome_llm_yes():
    """Con LLM que dice SI, verifica como True."""
    from core.planner import SubTask, _verify_outcome
    t = SubTask(id="t1", description="x", expected_outcome="archivo guardado",
                result="archivo.txt guardado en disco")
    assert _verify_outcome(t, _fake_llm_verify_yes) is True


def test_verify_outcome_llm_no():
    """Con LLM que dice NO, verifica como False."""
    from core.planner import SubTask, _verify_outcome
    t = SubTask(id="t1", description="x", expected_outcome="archivo guardado",
                result="no pude guardar el archivo")
    assert _verify_outcome(t, _fake_llm_verify_no) is False


# ── Tests del ciclo de ejecución ─────────────────────────────────────────────

def test_execute_plan_runs_all_subtasks():
    """execute() completa todos los pasos cuando el dispatcher devuelve éxito."""
    from core.planner import HierarchicalPlanner, Plan, SubTask

    mock_dispatcher = MagicMock()
    mock_dispatcher.execute.return_value = "resultado exitoso ✅"

    planner = HierarchicalPlanner(tool_dispatcher=mock_dispatcher, llm_fn=None)
    plan = Plan(
        id="test_plan",
        goal="tarea de prueba",
        subtasks=[
            SubTask(id="t1", description="paso 1", tool_hint="web_search",
                    expected_outcome="encontrado"),
            SubTask(id="t2", description="paso 2", tool_hint="file_manager",
                    depends_on=["t1"], expected_outcome="guardado"),
        ],
    )

    with patch("core.planner._PLANS_DIR", Path(tempfile.mkdtemp())):
        result = planner.execute(plan, timeout=30.0)

    assert result.status == "done"
    assert all(t.status == "done" for t in result.subtasks)


def test_execute_plan_respects_dependencies():
    """Si t1 falla, t2 (que depende de t1) queda como failed."""
    from core.planner import HierarchicalPlanner, Plan, SubTask

    mock_dispatcher = MagicMock()
    mock_dispatcher.execute.side_effect = RuntimeError("tool error")

    planner = HierarchicalPlanner(tool_dispatcher=mock_dispatcher, llm_fn=None)
    plan = Plan(
        id="dep_plan",
        goal="tarea con dependencia",
        subtasks=[
            SubTask(id="t1", description="paso 1", tool_hint="web_search",
                    expected_outcome="ok"),
            SubTask(id="t2", description="paso 2", tool_hint="file_manager",
                    depends_on=["t1"], expected_outcome="ok"),
        ],
    )

    with patch("core.planner._PLANS_DIR", Path(tempfile.mkdtemp())):
        result = planner.execute(plan, timeout=10.0)

    assert result.status in ("failed", "partial")
    assert plan.subtasks[0].status == "failed"
    assert plan.subtasks[1].status == "failed"


# ── Tests del tool entry point ────────────────────────────────────────────────

def test_htn_planner_tool_plan_action():
    """htn_planner action=plan devuelve JSON con sub-tareas."""
    from core.planner import htn_planner, get_planner
    # Reset singleton
    import core.planner as pm
    pm._planner_instance = HierarchicalPlanner_with_fake_llm()

    result = json.loads(htn_planner({"action": "plan", "goal": "buscar y guardar clima"}))
    assert "subtasks" in result
    assert result["count"] >= 2


def test_htn_planner_tool_missing_goal():
    """htn_planner sin goal devuelve error claro."""
    from core.planner import htn_planner
    result = json.loads(htn_planner({"action": "run"}))
    assert "error" in result


def test_htn_planner_tool_unknown_action():
    """htn_planner con acción desconocida devuelve error."""
    from core.planner import htn_planner
    result = json.loads(htn_planner({"action": "fly", "goal": "test"}))
    assert "error" in result


def test_htn_planner_tool_status_no_plans():
    """htn_planner action=status sin planes devuelve sin_planes."""
    from core.planner import htn_planner
    with patch("core.planner._PLANS_DIR", Path(tempfile.mkdtemp())):
        result = json.loads(htn_planner({"action": "status"}))
    assert "status" in result or "error" in result


# Helper para los tests del tool
class HierarchicalPlanner_with_fake_llm:
    def decompose(self, goal, context=""):
        from core.planner import Plan, SubTask
        return Plan(
            id="fake_plan",
            goal=goal,
            subtasks=[
                SubTask(id="t1", description="paso 1", tool_hint="web_search"),
                SubTask(id="t2", description="paso 2", tool_hint="", depends_on=["t1"]),
            ]
        )

    def run(self, goal, context="", timeout=180):
        from core.planner import Plan, SubTask
        p = Plan(id="fake_run", goal=goal, status="done",
                 subtasks=[SubTask(id="t1", description="x", status="done", result="ok")])
        return p

    _dispatcher = None
    _llm = None
