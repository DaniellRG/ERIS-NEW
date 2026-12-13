"""Unattended task queue (odd/tasks/eris-unattended-autonomy.md, S1 and S3)."""
import json

import pytest

import core.agent_architecture as aa
import core.unattended_runner as ur


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setattr(ur, "TASKS_FILE", tmp_path / "unattended_tasks.json")
    monkeypatch.setattr(aa, "LOOPS_FILE", tmp_path / "agent_loops.json")
    calls = []
    outcomes = {}

    def fake_loop(params, player=None):
        calls.append(dict(params))
        loop_id = f"L{len(calls)}"
        state = outcomes.get(params["goal"], "completed")
        if state == "crash":
            raise RuntimeError("boom")
        aa._store_loop_record({"task_id": loop_id, "id": loop_id, "goal": params["goal"],
                               "state": state})
        return f"Agente [{loop_id}] objetivo: {params['goal']}\nEstado final: {state.upper()}"

    monkeypatch.setattr(aa, "agent_loop", fake_loop)
    return {"calls": calls, "outcomes": outcomes, "file": tmp_path / "unattended_tasks.json"}


def test_tasks_persist_in_order(queue):
    added = ur.add_tasks(["arreglar login", "  ", "escribir informe"], workspace="C:/ws")
    assert [t["goal"] for t in added] == ["arreglar login", "escribir informe"]
    saved = json.loads(queue["file"].read_text("utf-8"))
    assert [t["state"] for t in saved] == ["queued", "queued"]
    assert saved[0]["workspace"] == "C:/ws"


def test_runner_goes_through_every_task_unattended(queue):
    ur.add_tasks(["uno", "dos", "tres"], workspace="C:/ws")
    queue["outcomes"]["dos"] = "waiting_for_user"
    assert ur.run_pending() == 3
    assert [c["goal"] for c in queue["calls"]] == ["uno", "dos", "tres"]
    assert all(c["unattended"] is True and c["workspace"] == "C:/ws" for c in queue["calls"])
    states = [(t["goal"], t["state"], t["loop_id"]) for t in ur.list_tasks()]
    assert states == [("uno", "completed", "L1"), ("dos", "waiting_for_user", "L2"),
                      ("tres", "completed", "L3")]


def test_a_crash_or_failure_does_not_stop_the_queue(queue):
    ur.add_tasks(["rompe", "falla", "sigue"])
    queue["outcomes"].update(rompe="crash", falla="failed")
    ur.run_pending()
    states = {t["goal"]: t["state"] for t in ur.list_tasks()}
    assert states == {"rompe": "failed", "falla": "failed", "sigue": "completed"}
    assert "boom" in next(t for t in ur.list_tasks() if t["goal"] == "rompe")["result"]


def test_refused_run_without_record_is_failed(queue, monkeypatch):
    monkeypatch.setattr(aa, "agent_loop", lambda params, player=None: "Error: el workspace no existe: X")
    ur.add_tasks(["x"])
    ur.run_pending()
    task = ur.list_tasks()[0]
    assert task["state"] == "failed" and "workspace no existe" in task["result"]


def test_interrupted_task_is_resumed_once_then_failed(queue):
    ur.add_tasks(["larga"])
    tasks = ur.list_tasks()
    tasks[0].update(state="running", attempts=1)
    queue["file"].write_text(json.dumps(tasks), "utf-8")
    assert ur.recover_interrupted() == 1 and ur.list_tasks()[0]["state"] == "queued"
    tasks = ur.list_tasks()
    tasks[0].update(state="running", attempts=ur.MAX_ATTEMPTS)
    queue["file"].write_text(json.dumps(tasks), "utf-8")
    ur.recover_interrupted()
    assert ur.list_tasks()[0]["state"] == "failed"


def test_start_runs_the_queue_in_one_background_thread(queue):
    ur.add_tasks(["a", "b"])
    assert ur.start() is True
    ur._thread.join(10)
    assert [t["state"] for t in ur.list_tasks()] == ["completed", "completed"]
    assert not ur.is_running()


def test_start_if_pending_resumes_after_restart(queue):
    ur.add_tasks(["a"])
    tasks = ur.list_tasks()
    tasks[0]["state"] = "running"
    queue["file"].write_text(json.dumps(tasks), "utf-8")
    assert ur.start_if_pending() is True
    ur._thread.join(10)
    assert ur.list_tasks()[0]["state"] == "completed"


def test_nothing_to_do_starts_nothing(queue):
    assert ur.start_if_pending() is False


# ── the tool the chat uses ─────────────────────────────────────────────────────

def test_tool_adds_goals_and_starts_the_runner(queue, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    started = []
    monkeypatch.setattr(ur, "start", lambda: started.append(1) or True)
    out = unattended_tasks({"action": "add", "goals": "arreglar login\nescribir informe",
                            "workspace": "C:/ws"})
    assert [t["goal"] for t in ur.list_tasks()] == ["arreglar login", "escribir informe"]
    assert started == [1] and "2 tareas" in out


def test_tool_accepts_a_json_list(queue, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    monkeypatch.setattr(ur, "start", lambda: True)
    unattended_tasks({"action": "add", "goals": json.dumps(["a", "b", "c"])})
    assert len(ur.list_tasks()) == 3


def test_tool_rejects_empty_goals(queue):
    from actions.unattended_tasks import unattended_tasks
    assert unattended_tasks({"action": "add", "goals": "  "}).startswith("Error")


def test_tool_lists_tasks(queue, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    ur.add_tasks(["uno"])
    out = unattended_tasks({"action": "list"})
    assert "uno" in out and "queued" in out


def test_tool_is_registered_declared_and_offered_in_chat():
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    from core.gemini_text_chat import _CORE_TOOLS
    assert "unattended_tasks" in get_all_tool_names()
    assert "unattended_tasks" in {d["name"] for d in TOOL_DECLARATIONS}
    assert "unattended_tasks" in _CORE_TOOLS
