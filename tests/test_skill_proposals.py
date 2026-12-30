"""Skill proposals from mature instincts (adapted from task-observer).

Hermetic: the instincts store and the user_created skills dir live in tmp_path.
"""
from __future__ import annotations

import pytest

from core import instincts as inst
from core import skill_proposals as sp
from skills import skill_registry as reg


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("ERIS_INSTINCTS_DIR", str(tmp_path / "instincts"))
    inst.set_store_dir(None)
    skills_dir = tmp_path / "user_created"
    monkeypatch.setattr(reg, "USER_CREATED_DIR", skills_dir)
    monkeypatch.setattr(reg, "_rebuild_index", lambda: [])
    monkeypatch.setattr(sp, "_load_runs", lambda: {})  # never the real agent_loops.json
    yield skills_dir
    inst.set_store_dir(None)


def _mature(trigger="cuando termine un cambio de código",
            action="correr las pruebas antes de declarar listo"):
    item = inst.add_instinct(trigger, action, confidence=0.5)
    for _ in range(6):
        inst.reinforce(item["id"], kind="correction", note="el dueño lo repitió")
    item = inst.get_instinct(item["id"])
    assert item["mature"] is True
    return item


def test_young_instinct_gets_no_proposal():
    inst.add_instinct("cuando algo", "hacer otra cosa", confidence=0.5)
    assert sp.refresh() == []
    assert sp.list_proposals() == []


def test_mature_instinct_gets_one_pending_proposal_with_evidence():
    item = _mature()
    created = sp.refresh()
    assert [p["instinct_id"] for p in created] == [item["id"]]
    proposal = sp.list_proposals()[0]
    assert proposal["status"] == "pending"
    assert proposal["slug"].startswith("instinto-")
    content = proposal["content"]
    assert content.startswith("---\nname: " + proposal["slug"] + "\n")
    assert "correr las pruebas antes de declarar listo" in content
    assert "cuando termine un cambio de código" in content
    assert "## Evidencia" in content and "el dueño lo repitió" in content
    # A second refresh does not duplicate it.
    assert sp.refresh() == []
    assert len(sp.list_proposals()) == 1


def test_nothing_is_installed_before_approval(isolated):
    _mature()
    sp.refresh()
    assert not isolated.exists() or not any(isolated.iterdir())


def test_approve_installs_the_skill_once(isolated):
    _mature()
    pid = sp.refresh()[0]["id"]
    out = sp.approve(pid)
    proposal = sp.get_proposal(pid)
    assert proposal["status"] == "approved"
    skill = isolated / proposal["slug"] / "SKILL.md"
    assert skill.read_text(encoding="utf-8") == proposal["content"]
    assert proposal["slug"] in out
    assert "ya fue" in sp.approve(pid)


def test_reject_keeps_it_out_and_is_not_proposed_again(isolated):
    _mature()
    pid = sp.refresh()[0]["id"]
    sp.reject(pid)
    assert sp.get_proposal(pid)["status"] == "rejected"
    assert sp.refresh() == []
    assert "ya fue" in sp.approve(pid)
    assert not isolated.exists() or not any(isolated.iterdir())


def test_approve_with_an_existing_skill_name_fails_and_stays_pending(isolated):
    _mature()
    proposal = sp.refresh()[0]
    (isolated / proposal["slug"]).mkdir(parents=True)
    out = sp.approve(proposal["id"])
    assert out.startswith("No se pudo")
    assert sp.get_proposal(proposal["id"])["status"] == "pending"


def test_approve_accepts_a_custom_name(isolated):
    _mature()
    pid = sp.refresh()[0]["id"]
    sp.approve(pid, name="Probar Antes")
    assert (isolated / "probar-antes" / "SKILL.md").exists()
    assert sp.get_proposal(pid)["slug"] == "probar-antes"
    text = (isolated / "probar-antes" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: probar-antes\n")


def test_unknown_id_and_bad_name_are_refused():
    assert sp.approve("nope").startswith("No se pudo")
    assert sp.reject("nope").startswith("No se pudo")
    _mature()
    pid = sp.refresh()[0]["id"]
    assert sp.approve(pid, name="../../evil").startswith("No se pudo")
    assert sp.get_proposal(pid)["status"] == "pending"


def test_pending_hint():
    assert sp.pending_hint() == ""
    _mature()
    hint = sp.pending_hint()
    assert "Hay 1 propuesta(s)" in hint and "skill_proposals" in hint
    sp.reject(sp.list_proposals()[0]["id"])
    assert sp.pending_hint() == ""


def test_system_prompt_mentions_pending_proposals():
    from core.context_builder import build_system_prompt
    assert "[PROPUESTAS DE SKILL]" not in build_system_prompt()
    _mature()
    assert "[PROPUESTAS DE SKILL] Hay 1 propuesta(s)" in build_system_prompt()


def test_approve_survives_an_install_exception(monkeypatch):
    _mature()
    pid = sp.refresh()[0]["id"]

    def boom(_params):
        raise OSError("disk full")
    monkeypatch.setattr(reg, "skill_manage", boom)
    out = sp.approve(pid)
    assert out.startswith("No se pudo") and "disk full" in out
    assert sp.get_proposal(pid)["status"] == "pending"


def test_one_bad_instinct_does_not_block_the_others(monkeypatch):
    good = _mature()
    bad = dict(good, id="inst_bad", confidence="not-a-number")
    real = inst.list_instincts
    monkeypatch.setattr(inst, "list_instincts", lambda **kw: [bad, *real(**kw)])
    assert [p["id"] for p in sp.refresh()] == [good["id"]]


def test_tool_actions(isolated):
    from actions.skill_proposals import skill_proposals
    assert "No hay propuestas" in skill_proposals({"action": "list"})
    _mature()
    listing = skill_proposals({"action": "list"})
    pid = sp.list_proposals()[0]["id"]
    assert pid in listing and "pending" in listing
    assert "## Evidencia" in skill_proposals({"action": "view", "id": pid})
    assert "instalada" in skill_proposals({"action": "approve", "id": pid})
    assert "Acción" in skill_proposals({"action": "zap"})


def test_gate_asks_only_for_approve():
    from core.permission_gate import PermissionGate
    gate = PermissionGate()
    needs, level, _ = gate.assess_risk("skill_proposals", {"action": "approve", "id": "x"})
    assert (needs, level) == (True, "medium")
    for action in ("list", "view", "reject"):
        assert gate.assess_risk("skill_proposals", {"action": action})[:2] == (False, "safe")


def test_tool_is_registered_and_declared():
    from core.tool_declarations import TOOL_DECLARATIONS
    from actions.skill_proposals import skill_proposals
    from core.tool_registry import get_tool
    assert get_tool("skill_proposals").__wrapped__ is skill_proposals
    assert any(d["name"] == "skill_proposals" for d in TOOL_DECLARATIONS)


# ── Successful agent_loop runs (eris-foundations S9) ──

def _run(task_id="loop_1", goal="Ordenar las descargas por tipo de archivo", state="completed",
         tools=(("file_controller", "ok"), ("run_checks", "ok")), steps=3):
    return {
        "task_id": task_id, "goal": goal, "state": state, "status": state,
        "created": "2026-12-21T10:00:00",
        "plan": [{"step": i + 1, "description": f"paso {i + 1} de {goal[:20]}",
                  "tools": [tools[i % len(tools)][0]], "status": "completed"}
                 for i in range(steps)],
        "tools_called": [{"tool": t, "outcome": o} for t, o in tools],
        "checks": [{"kind": "test", "passed": True}],
        "done_when": "cuando quede ordenado",
    }


def test_a_successful_run_becomes_a_pending_proposal(monkeypatch, isolated):
    monkeypatch.setattr(sp, "_load_runs", lambda: {"loop_1": _run()})
    created = sp.refresh()
    assert [p["id"] for p in created] == ["run-loop_1"]
    p = sp.get_proposal("run-loop_1")
    assert p["status"] == "pending" and p["kind"] == "agent_run"
    content = p["content"]
    assert content.startswith("---\nname: " + p["slug"] + "\n")
    assert "Ordenar las descargas por tipo de archivo" in content
    assert "paso 1" in content and "file_controller" in content and "run_checks" in content
    assert "cuando quede ordenado" in content
    assert not any(isolated.iterdir()) if isolated.exists() else True
    assert sp.refresh() == []


def test_failed_short_or_single_tool_runs_are_not_proposed(monkeypatch):
    runs = {
        "a": _run("a", state="failed"),
        "b": _run("b", goal="Otra cosa distinta para probar", steps=1),
        "c": _run("c", goal="Una tarea con una sola herramienta", tools=(("web_search", "ok"),)),
        "d": _run("d", goal="Herramientas que fallaron todas", tools=(("x", "error"), ("y", "denied"))),
    }
    monkeypatch.setattr(sp, "_load_runs", lambda: runs)
    assert sp.refresh() == []


def test_the_same_kind_of_task_is_proposed_once(monkeypatch):
    runs = {"a": _run("a"), "b": _run("b", goal="Ordenar las descargas por tipo de archivo hoy")}
    monkeypatch.setattr(sp, "_load_runs", lambda: runs)
    assert len(sp.refresh()) == 1
    sp.reject(sp.list_proposals()[0]["id"])
    monkeypatch.setattr(sp, "_load_runs", lambda: {"c": _run("c", goal="ordenar descargas por tipo de archivo")})
    assert sp.refresh() == []


def test_a_run_proposal_installs_only_on_approval(monkeypatch, isolated):
    monkeypatch.setattr(sp, "_load_runs", lambda: {"loop_1": _run()})
    sp.refresh()
    out = sp.approve("run-loop_1", name="ordenar-descargas")
    assert "instalada" in out
    skill = isolated / "ordenar-descargas" / "SKILL.md"
    assert skill.exists()
    text = skill.read_text(encoding="utf-8")
    assert text.startswith("---\nname: ordenar-descargas\n") and "paso 1" in text


def test_unreadable_runs_never_break_the_prompt_hint(monkeypatch):
    def boom():
        raise OSError("locked")
    monkeypatch.setattr(sp, "_load_runs", boom)
    assert sp.pending_hint() == ""
