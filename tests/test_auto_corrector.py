"""
tests/test_auto_corrector.py — Tests T7: Auto-corrección + aprendizaje.

Herméticos: sin LLM real, sin tools reales, sin filesystem de producción.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch


# ── Tests de registro de errores ─────────────────────────────────────────────

def test_record_failure_stores_entry():
    """record_failure guarda una entrada con patrón y causa."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        entry = ac.record_failure(
            tool="web_search",
            error="ConnectionError: timeout",
            context={"query": "noticias"},
        )
        assert entry["tool"] == "web_search"
        assert "ConnectionError" in entry["error"]
        assert entry["id"].startswith("fail_")


def test_record_failure_persists_to_disk():
    """record_failure persiste en failures.json."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        ac.record_failure(tool="file_manager", error="FileNotFoundError: /x")
        # segunda instancia lee el mismo archivo
        ac2 = AutoCorrector(data_dir=Path(tmp))
        assert ac2.failure_count() == 1


def test_learn_from_failure_creates_rule():
    """learn_from_failure crea una regla 'nunca más' para el patrón."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        rule = ac.learn_from_failure(
            tool="file_manager",
            error="PermissionError: access denied",
            solution="Usar file_api con permisos elevados",
        )
        assert rule["trigger_tool"] == "file_manager"
        assert rule["pattern_fragment"] in "PermissionError: access denied"
        assert rule["preferred_alternative"] == "file_api"


def test_check_before_act_returns_warnings():
    """check_before_act retorna reglas activas para un tool/contexto dado."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        ac.learn_from_failure(
            tool="shell_session",
            error="Permission denied: sudo reboot",
            solution="No usar sudo reboot; usar pc_control con confirmacion",
        )
        warnings = ac.check_before_act("shell_session", "sudo reboot now")
        assert len(warnings) >= 1
        assert any("shell_session" in w["trigger_tool"] for w in warnings)


def test_check_before_act_no_match_returns_empty():
    """check_before_act no retorna nada cuando no hay coincidencias."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        warnings = ac.check_before_act("web_search", "clima hoy")
        assert warnings == []


# ── Tests de auto-corrección en planner ─────────────────────────────────────

def test_auto_corrector_wraps_tool_failure():
    """on_subtask_failed registra el error y sugiere alternativa."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        # Registrar una regla previa
        ac.learn_from_failure(
            tool="web_search",
            error="ConnectionError",
            solution="Usar super_search como alternativa",
            alternative="super_search",
        )
        suggestion = ac.on_subtask_failed(
            tool="web_search",
            error="ConnectionError: timed out",
            subtask_description="buscar noticias",
        )
        assert suggestion is not None
        assert suggestion["alternative"] == "super_search"


def test_auto_corrector_no_rule_returns_none():
    """on_subtask_failed retorna None cuando no hay regla para ese fallo."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        result = ac.on_subtask_failed(
            tool="web_search",
            error="SomeUnknownError",
            subtask_description="buscar algo",
        )
        assert result is None


# ── Tests de integración con planner ────────────────────────────────────────

def test_planner_uses_corrector_on_failure():
    """HierarchicalPlanner con corrector usa la alternativa cuando t1 falla."""
    from core.planner import HierarchicalPlanner, Plan, SubTask
    from core.auto_corrector import AutoCorrector

    call_log = []

    def dispatcher_factory(fail_tools):
        d = MagicMock()
        def _execute(tool, params):
            call_log.append(tool)
            if tool in fail_tools:
                raise RuntimeError(f"{tool} failed")
            return f"{tool} ok ✅"
        d.execute.side_effect = _execute
        return d

    dispatcher = dispatcher_factory(fail_tools=["web_search"])

    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        ac.learn_from_failure(
            tool="web_search",
            error="RuntimeError",
            solution="usar super_search",
            alternative="super_search",
        )

        planner = HierarchicalPlanner(
            tool_dispatcher=dispatcher,
            llm_fn=None,
            auto_corrector=ac,
        )
        plan = Plan(
            id="test_ac",
            goal="buscar noticias",
            subtasks=[
                SubTask(id="t1", description="buscar", tool_hint="web_search",
                        expected_outcome="resultado"),
            ],
        )
        with patch("core.planner._PLANS_DIR", Path(tmp)):
            result = planner.execute(plan, timeout=30.0)

    # web_search falló → usó super_search
    assert "super_search" in call_log


def test_auto_corrector_stats():
    """get_stats retorna conteos correctos."""
    from core.auto_corrector import AutoCorrector
    with tempfile.TemporaryDirectory() as tmp:
        ac = AutoCorrector(data_dir=Path(tmp))
        ac.record_failure(tool="file_manager", error="FileNotFoundError")
        ac.record_failure(tool="file_manager", error="PermissionError")
        ac.learn_from_failure(tool="file_manager", error="FileNotFoundError",
                              solution="verificar path primero")
        stats = ac.get_stats()
        assert stats["total_failures"] == 2
        assert stats["total_rules"] >= 1


# ── Tests del tool entry point ────────────────────────────────────────────────

def test_auto_corrector_tool_record_action():
    """auto_corrector action=record registra un fallo y retorna JSON."""
    from core.auto_corrector import auto_corrector_tool
    with tempfile.TemporaryDirectory() as tmp:
        with patch("core.auto_corrector._DEFAULT_DATA_DIR", Path(tmp)):
            result = json.loads(auto_corrector_tool({
                "action": "record",
                "tool": "web_search",
                "error": "ConnectionError",
            }))
            assert result.get("status") == "recorded" or "id" in result


def test_auto_corrector_tool_learn_action():
    """auto_corrector action=learn crea una regla y retorna JSON."""
    from core.auto_corrector import auto_corrector_tool
    with tempfile.TemporaryDirectory() as tmp:
        with patch("core.auto_corrector._DEFAULT_DATA_DIR", Path(tmp)):
            result = json.loads(auto_corrector_tool({
                "action": "learn",
                "tool": "file_manager",
                "error": "PermissionError",
                "solution": "usar sudo",
            }))
            assert "rule_id" in result or "trigger_tool" in result


def test_auto_corrector_tool_stats_action():
    """auto_corrector action=stats retorna estadísticas."""
    from core.auto_corrector import auto_corrector_tool
    with tempfile.TemporaryDirectory() as tmp:
        with patch("core.auto_corrector._DEFAULT_DATA_DIR", Path(tmp)):
            result = json.loads(auto_corrector_tool({"action": "stats"}))
            assert "total_failures" in result


def test_auto_corrector_tool_missing_action():
    """auto_corrector sin action retorna error claro."""
    from core.auto_corrector import auto_corrector_tool
    result = json.loads(auto_corrector_tool({}))
    assert "error" in result
