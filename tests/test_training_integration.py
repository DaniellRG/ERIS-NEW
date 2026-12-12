"""
tests/test_training_integration.py -- Integración final del entrenamiento (P4).

Corre con: .venv/Scripts/python.exe -m pytest tests/test_training_integration.py -q --tb=short

Cubre:
1. Carga de mastery.json (mastery_summary).
2. La tool 'training_start' queda registrada y apunta al daemon en background.
3. El contexto compartido incluye el dominio (context_block + as_dict).
4. Smoke del import de los módulos integrados (training_daemon, registry, bridge).
5. training_start_bg corre el loop en un hilo en background.
"""
import importlib
import json
import time
from unittest.mock import patch

import actions.training_loop as tl
import actions.training_daemon as td
import actions.training_xp as tx
from core.shared_context import get_shared_context, reset_shared_context


# ── 1. Carga de mastery ─────────────────────────────────────────────────────

def test_mastery_summary_loads_from_disk(tmp_path):
    """mastery_summary lee mastery/xp/curriculum y devuelve el resumen correcto."""
    mastery = {
        "file_manager": {"mastered": True, "attempts": 2, "group": "g01"},
        "web_search": {"mastered": True, "attempts": 1, "group": "g02"},
        "no_dominada": {"mastered": False},
    }
    (tmp_path / "mastery.json").write_text(json.dumps(mastery), encoding="utf-8")
    (tmp_path / "xp_log.json").write_text(
        json.dumps({"total_xp": 40, "level": "Aprendiz", "achievements": [], "history": []}),
        encoding="utf-8")
    curriculum = {
        "version": 1, "total_tools": 3,
        "groups": [{
            "id": "g01", "name": "t", "exercises": [
                {"tool": "file_manager", "xp_base": 10},
                {"tool": "web_search", "xp_base": 10},
                {"tool": "no_dominada", "xp_base": 10},
            ],
        }],
    }
    (tmp_path / "curriculum.json").write_text(json.dumps(curriculum), encoding="utf-8")

    with patch.object(tl, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tl, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tl, "_CURRICULUM_FILE", tmp_path / "curriculum.json"):
        summary = tl.mastery_summary()

    assert summary["tools_mastered"] == 2
    assert summary["tools_total"] == 3
    assert summary["level"] == "Aprendiz"
    assert set(summary["mastered_tools"]) == {"file_manager", "web_search"}


def test_mastery_summary_empty_when_no_files(tmp_path):
    """Sin archivos, mastery_summary degrada a cero sin lanzar."""
    with patch.object(tl, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tl, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tl, "_CURRICULUM_FILE", tmp_path / "curriculum.json"):
        summary = tl.mastery_summary()
    assert summary["tools_mastered"] == 0
    assert summary["tools_total"] == 0
    assert summary["level"] == "Principiante"


# ── 2. Tool training_start registrada ────────────────────────────────────────

def test_training_start_tool_registered_to_daemon():
    """El registry mapea 'training_start' al daemon en background y resuelve."""
    from core.tool_registry import get_tool, _TOOLS

    assert "training_start" in _TOOLS
    assert _TOOLS["training_start"] == ("actions.training_daemon", "training_start_bg")

    func = get_tool("training_start")
    assert func is not None
    assert func.__name__ == "training_start_bg"

    # La declaración existe y menciona el background
    from core.tool_declarations import TOOL_DECLARATIONS
    decl = next((d for d in TOOL_DECLARATIONS if d.get("name") == "training_start"), None)
    assert decl is not None
    assert "background" in decl["description"]


# ── 3. El contexto incluye el dominio ──────────────────────────────────────

def test_shared_context_includes_mastery():
    """set_training_mastery + context_block: ERIS ve sus tools dominadas."""
    ctx = reset_shared_context()
    ctx.set_training_mastery({
        "tools_mastered": 12,
        "tools_total": 545,
        "level": "Aprendiz",
        "xp_total": 160,
        "mastered_tools": ["file_manager", "web_search"],
    })

    block = ctx.context_block()
    assert "Entrenamiento: 12/545 tools dominadas" in block
    assert "nivel: Aprendiz" in block
    assert "file_manager" in block

    as_dict = ctx.as_dict()
    assert as_dict["training_mastery"]["tools_mastered"] == 12

    assert ctx.get_training_mastery()["level"] == "Aprendiz"
    reset_shared_context()


def test_context_bridge_exposes_training_mastery(tmp_path, monkeypatch):
    """resume_session_context incluye el resumen de dominio (P4)."""
    mastery = {"file_manager": {"mastered": True, "attempts": 1, "group": "g01"}}
    (tmp_path / "mastery.json").write_text(json.dumps(mastery), encoding="utf-8")
    (tmp_path / "xp_log.json").write_text(
        json.dumps({"total_xp": 15, "level": "Principiante", "achievements": [], "history": []}),
        encoding="utf-8")
    (tmp_path / "curriculum.json").write_text(
        json.dumps({"version": 1, "total_tools": 1,
                    "groups": [{"id": "g01", "exercises": [{"tool": "file_manager", "xp_base": 10}]}]}),
        encoding="utf-8")

    monkeypatch.setattr(tl, "_MASTERY_FILE", tmp_path / "mastery.json")
    monkeypatch.setattr(tl, "_XP_FILE", tmp_path / "xp_log.json")
    monkeypatch.setattr(tl, "_CURRICULUM_FILE", tmp_path / "curriculum.json")

    from core import context_bridge
    ctx = context_bridge.resume_session_context()
    assert ctx["training_mastery"]["tools_mastered"] == 1
    assert "file_manager" in ctx["training_mastery"]["mastered_tools"]


# ── 4. Smoke del import ─────────────────────────────────────────────────────

def test_import_smoke():
    """Los módulos integrados importan limpio (training_daemon, registry, bridge)."""
    for mod in (
        "actions.training_daemon",
        "actions.training_loop",
        "core.tool_registry",
        "core.context_bridge",
        "core.shared_context",
    ):
        assert importlib.import_module(mod) is not None


# ── 5. El daemon corre en background ───────────────────────────────────────

def test_training_start_bg_runs_loop_in_thread(monkeypatch, tmp_path):
    """training_start_bg arranca el loop en un hilo y retorna de inmediato."""
    called = {}

    def _fake_start(params, player=None):
        called["params"] = params
        return {"group": params.get("group_id") or "auto", "mastered": 0,
                "xp_earned": 0, "time_minutes": 0.0, "failed_tools": []}

    monkeypatch.setattr(td.training_loop, "training_start", _fake_start)

    result = td.training_start_bg({"group_id": "g01"})
    assert result["started"] is True
    assert result["group"] == "g01"

    # El hilo corre el loop de verdad (espera breve, es un mock instantáneo)
    deadline = time.time() + 5
    while "params" not in called and time.time() < deadline:
        time.sleep(0.05)
    assert called["params"] == {"group_id": "g01"}

    # Esperar que el hilo termine para no filtrarlo a otros tests
    deadline = time.time() + 5
    while td.is_running() and time.time() < deadline:
        time.sleep(0.05)
    assert not td.is_running()


def test_training_start_bg_rejects_double_start(monkeypatch):
    """Con el loop ya corriendo, un segundo arranque devuelve el estado sin duplicar."""
    import threading
    release = threading.Event()

    def _slow_start(params, player=None):
        release.wait(5)
        return {"group": "g01", "mastered": 0, "xp_earned": 0,
                "time_minutes": 0.0, "failed_tools": []}

    monkeypatch.setattr(td.training_loop, "training_start", _slow_start)
    first = td.training_start_bg({})
    assert first["started"] is True
    second = td.training_start_bg({})
    assert "ya está corriendo" in second["message"]

    release.set()
    deadline = time.time() + 5
    while td.is_running() and time.time() < deadline:
        time.sleep(0.05)
    assert not td.is_running()
