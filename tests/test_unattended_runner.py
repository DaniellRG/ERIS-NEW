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
        import core.permission_gate as pg
        calls.append({**params, "unattended_mode": pg.is_unattended()})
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
    # The runner itself enters unattended mode; no parameter can ask for it.
    assert all(c["unattended_mode"] is True and "unattended" not in c
               and c["workspace"] == "C:/ws" for c in queue["calls"])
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


# ── S5: report on return ───────────────────────────────────────────────────────

import core.pending_decisions as pd  # noqa: E402


@pytest.fixture
def report_env(queue, tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "PENDING_FILE", tmp_path / "pending.json")
    ur.add_tasks(["arreglar login", "subir a main", "migrar base", "documentar"])
    tasks = ur.list_tasks()
    aa._store_loop_record({
        "task_id": "L1", "id": "L1", "goal": "arreglar login", "state": "completed",
        "tools_called": [{"tool": "file_api", "outcome": "ok"}, {"tool": "run_checks", "outcome": "ok"}],
        "checks": [{"check": "run_checks", "kind": "test", "passed": True, "returncode": 0,
                    "timed_out": False}],
        "artifacts_changed": ["C:/ws/login.py"],
        "diff": {"stat": " login.py | 2 +-\n 1 file changed, 1 insertion(+), 1 deletion(-)"},
        "pending_decisions": [], "alternatives": []})
    pid = pd.add("L2", 1, "git_control", {"action": "push", "branch": "main"},
                 "[PERMISO DENEGADO] git_control: deferred: riesgo high: push a main", goal="subir a main")
    aa._store_loop_record({
        "task_id": "L2", "id": "L2", "goal": "subir a main", "state": "waiting_for_user",
        "tools_called": [], "checks": [], "artifacts_changed": [],
        "pending_decisions": [{"id": pid, "step": 1, "tool": "git_control",
                               "params": '{"action": "push", "branch": "main"}', "reason": "push a main"}],
        "alternatives": [{"step": 1, "choice": "commit local — reversible"}]})
    aa._store_loop_record({"task_id": "L3", "id": "L3", "goal": "migrar base", "state": "failed",
                           "tools_called": [], "checks": [], "artifacts_changed": [],
                           "pending_decisions": [], "alternatives": []})
    for task, (loop, state, result) in zip(tasks[:3], [
            ("L1", "completed", "..."), ("L2", "waiting_for_user", "..."),
            ("L3", "failed", "Estado final: FAILED\nSin verificar: verificación test falló (returncode 1)")]):
        task.update(loop_id=loop, state=state, result=result)
    queue["file"].write_text(json.dumps(tasks), "utf-8")
    return {"pid": pid}


def test_report_summarizes_every_task(report_env):
    from actions.unattended_tasks import unattended_tasks
    out = unattended_tasks({"action": "report"})
    assert "1 hechas, 1 esperan tu OK, 1 fallaron, 1 sin terminar" in out
    done = out.split("arreglar login", 1)[1]
    assert "HECHA" in done.splitlines()[0]
    assert "test: pasó" in done and "login.py" in done and "1 file changed" in done
    waiting = out.split("subir a main", 1)[1]
    assert "ESPERA TU OK" in waiting.splitlines()[0]
    assert report_env["pid"] in waiting and "push a main" in waiting
    assert "commit local — reversible" in waiting
    assert "diff:" not in waiting.split("- migrar base", 1)[0]
    assert f"action=approve id={report_env['pid']}" in waiting
    failed = out.split("migrar base", 1)[1]
    assert "FALLÓ" in failed.splitlines()[0] and "returncode 1" in failed
    assert "documentar" in out and "en cola" in out


def test_report_without_tasks(queue):
    from actions.unattended_tasks import unattended_tasks
    assert "No hay tareas" in unattended_tasks({"action": "report"})


def test_reject_closes_the_pending_decision(report_env):
    from actions.unattended_tasks import unattended_tasks
    out = unattended_tasks({"action": "reject", "id": report_env["pid"]})
    assert "descartada" in out.lower() and pd.list_open() == []


def test_approve_runs_the_call_through_the_gate(report_env, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    ran = []
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None, **k: ran.append((name, args, k)) or "pushed")
    out = unattended_tasks({"action": "approve", "id": report_env["pid"]})
    assert ran == [("git_control", {"action": "push", "branch": "main"}, {})]
    assert "pushed" in out and pd.list_open() == []


def test_approve_refused_while_unattended(report_env, monkeypatch):
    import core.permission_gate as pg
    from actions.unattended_tasks import unattended_tasks
    monkeypatch.setattr(aa, "_run_tool", lambda *a, **k: pytest.fail("must not run"))
    with pg.unattended_mode():
        out = unattended_tasks({"action": "approve", "id": report_env["pid"]})
    assert out.startswith("Error") and len(pd.list_open()) == 1


def test_approve_unknown_id(report_env):
    from actions.unattended_tasks import unattended_tasks
    assert unattended_tasks({"action": "approve", "id": "nope"}).startswith("Error")


def test_chat_prompts_route_done_questions_to_the_report():
    from pathlib import Path
    for name in ("prompt.txt", "prompt_compact.txt"):
        text = Path("core", name).read_text("utf-8")
        assert "unattended_tasks" in text and "action=report" in text, name


# ── verifier findings (L9) ─────────────────────────────────────────────────────

def test_approve_keeps_the_decision_open_when_the_gate_refuses(report_env, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    monkeypatch.setattr(aa, "_run_tool",
                        lambda name, args, player=None, **k: "[PERMISO DENEGADO] git_control: deny_autonomous: riesgo high")
    out = unattended_tasks({"action": "approve", "id": report_env["pid"]})
    assert "no se ejecutó" in out.lower()
    assert [p["id"] for p in pd.list_open()] == [report_env["pid"]]


def test_unattended_run_cannot_reject_or_queue(report_env):
    import core.permission_gate as pg
    from actions.unattended_tasks import unattended_tasks
    with pg.unattended_mode():
        assert unattended_tasks({"action": "reject", "id": report_env["pid"]}).startswith("Error")
        assert unattended_tasks({"action": "add", "goals": "otra"}).startswith("Error")
    assert len(pd.list_open()) == 1


def test_queued_tasks_survive_the_size_cap(queue, monkeypatch):
    monkeypatch.setattr(ur, "MAX_TASKS", 5)
    ur.add_tasks([f"g{i}" for i in range(8)])
    assert [t["goal"] for t in ur.list_tasks()] == [f"g{i}" for i in range(8)]


def test_waiting_task_also_shows_what_failed(report_env):
    from actions.unattended_tasks import unattended_tasks
    tasks = ur.list_tasks()
    tasks[1]["result"] = "Estado final: WAITING_FOR_USER\nSin verificar: pasos sin completar: [2]; 1 acción(es) pendiente(s) de tu OK"
    report_env_file = ur.TASKS_FILE
    report_env_file.write_text(json.dumps(tasks), "utf-8")
    out = unattended_tasks({"action": "report"})
    waiting = out.split("subir a main", 1)[1].split("- migrar base", 1)[0]
    assert "pasos sin completar: [2]" in waiting


# ── done criterion (odd/tasks/eris-agent-loop-and-video.md, S4) ───────────────

def test_done_when_is_stored_and_passed_to_the_agent(queue):
    ur.add_tasks(["arreglar login"], workspace="C:/ws", done_when="cuando pasen las pruebas")
    saved = json.loads(queue["file"].read_text("utf-8"))
    assert saved[0]["done_when"] == "cuando pasen las pruebas"
    ur.run_pending()
    assert queue["calls"][0]["done_when"] == "cuando pasen las pruebas"


def test_task_without_done_when_runs_as_before(queue):
    ur.add_tasks(["uno"])
    ur.run_pending()
    assert "done_when" not in queue["calls"][0]
    assert ur.list_tasks()[0]["done_when"] is None


def test_tool_add_carries_done_when_to_every_task(queue, monkeypatch):
    from actions.unattended_tasks import unattended_tasks
    monkeypatch.setattr(ur, "start", lambda: True)
    out = unattended_tasks({"action": "add", "goals": "arreglar login\nescribir informe",
                            "done_when": "cuando todas las pruebas pasen"})
    assert [t["done_when"] for t in ur.list_tasks()] == ["cuando todas las pruebas pasen"] * 2
    assert "cuando todas las pruebas pasen" in out
