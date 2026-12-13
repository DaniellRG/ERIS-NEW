"""agent_loop done criterion and rounds (odd/tasks/eris-agent-loop-and-video.md, S1-S3)."""
import pytest

import core.agent_architecture as aa
from tests.test_coding_flow import _check
from tests.test_task_record import _done, _only_record, _plan, loop_env  # noqa: F401

CRITERION = "Acaba cuando todas las pruebas pasen"


def _turn(*calls):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "name": n, "arguments": a}
                                          for i, (n, a) in enumerate(calls)]}


def _agent(monkeypatch, rounds, verdict=True, done_text="Listo. FINALIZADO", **params):
    """Run agent_loop where round N makes the calls in rounds[N] = [(tool, args, result)].

    Returns (output, seen) with what the planner, the steps and the verifier received.
    """
    seen = {"plans": [], "steps": [], "verify": []}
    replies, results = [], []
    for calls in rounds:
        replies += [_turn(*[(n, a) for n, a, _ in calls]), _done(done_text)]
        results += [r for _, _, r in calls]
    replies_it, results_it = iter(replies), iter(results)

    def build_plan(goal, context, player=None):
        seen["plans"].append((goal, context))
        return _plan("programar")

    def chat(messages, *a, **k):
        seen["steps"].append(messages[-1]["content"])
        return next(replies_it)

    def verify(goal, log):
        seen["verify"].append(goal)
        return verdict, "SI" if verdict else "NO"

    monkeypatch.setattr(aa, "_build_plan", build_plan)
    monkeypatch.setattr(aa, "_chat", chat)
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: next(results_it))
    monkeypatch.setattr(aa, "_verify", verify)
    out = aa.agent_loop({"action": "run", "goal": "objetivo", **params})
    return out, seen


@pytest.fixture
def code_file(tmp_path):
    path = tmp_path / "mod.py"
    path.write_text("x = 1\n", "utf-8")
    return path


def _write(path):
    return ("file_api", {"action": "write", "path": str(path)}, "Archivo escrito.")


def _tests(passed):
    return ("run_checks", {"kind": "test"}, _check(passed))


READ = ("system_reader", {}, "CPU 10%")


# ── S1: the criterion reaches the planner, every step and the verifier ─────────

def test_done_when_reaches_planner_steps_and_verifier(loop_env, monkeypatch):
    _, seen = _agent(monkeypatch, [[READ]], done_when="existe el archivo informe.md")
    assert "existe el archivo informe.md" in seen["plans"][0][0]
    assert "existe el archivo informe.md" in seen["steps"][0]
    assert "existe el archivo informe.md" in seen["verify"][0]
    assert _only_record(loop_env)["done_when"] == "existe el archivo informe.md"


def test_without_done_when_goal_and_record_are_unchanged(loop_env, monkeypatch):
    _, seen = _agent(monkeypatch, [[READ]])
    assert seen["plans"][0][0] == "objetivo"
    assert seen["verify"][0] == "objetivo"
    rec = _only_record(loop_env)
    assert rec["done_when"] is None
    assert rec["state"] == "completed"


# ── S2: a criterion that names tests needs a passing test run ──────────────────

def test_test_criterion_without_a_test_run_is_not_completed(loop_env, monkeypatch):
    out, _ = _agent(monkeypatch, [[READ]], done_when=CRITERION, max_rounds=1)
    assert _only_record(loop_env)["state"] == "failed"
    assert "el criterio pide pruebas que pasen" in out


def test_test_criterion_with_a_passing_run_completes(loop_env, monkeypatch, code_file):
    _agent(monkeypatch, [[_write(code_file), _tests(True)]], done_when=CRITERION)
    assert _only_record(loop_env)["state"] == "completed"


def test_test_run_before_the_last_code_write_does_not_meet_the_criterion(loop_env, monkeypatch, code_file):
    _agent(monkeypatch, [[_tests(True), _write(code_file)]], done_when=CRITERION, max_rounds=1)
    assert _only_record(loop_env)["state"] == "failed"


def test_criterion_without_tests_needs_no_test_run(loop_env, monkeypatch):
    _agent(monkeypatch, [[READ]], done_when="cuando sepas el uso de CPU")
    assert _only_record(loop_env)["state"] == "completed"


# ── S3: loop until done ────────────────────────────────────────────────────────

def test_failed_round_replans_and_the_next_round_completes(loop_env, monkeypatch, code_file):
    out, seen = _agent(monkeypatch, [[_write(code_file), _tests(False)],
                                     [_write(code_file), _tests(True)]], done_when=CRITERION)
    rec = _only_record(loop_env)
    assert rec["state"] == "completed"
    assert [r["state"] for r in rec["rounds"]] == ["failed", "completed"]
    assert len(seen["plans"]) == 2
    assert "test" in seen["plans"][1][1] and "falló" in seen["plans"][1][1]
    assert "Ronda 2" in out


def test_rounds_stop_at_max_rounds(loop_env, monkeypatch, code_file):
    failing = [_write(code_file), _tests(False)]
    _agent(monkeypatch, [failing, failing], done_when=CRITERION, max_rounds=2)
    rec = _only_record(loop_env)
    assert rec["state"] == "failed"
    assert len(rec["rounds"]) == 2


def test_max_rounds_is_capped_at_five(loop_env, monkeypatch, code_file):
    failing = [_write(code_file), _tests(False)]
    _agent(monkeypatch, [failing] * 5, done_when=CRITERION, max_rounds=50)
    assert len(_only_record(loop_env)["rounds"]) == 5


def test_default_is_three_rounds_with_a_criterion(loop_env, monkeypatch, code_file):
    failing = [_write(code_file), _tests(False)]
    _agent(monkeypatch, [failing] * 3, done_when=CRITERION)
    assert len(_only_record(loop_env)["rounds"]) == 3


def test_without_criterion_a_failed_run_is_not_repeated(loop_env, monkeypatch, code_file):
    _, seen = _agent(monkeypatch, [[_write(code_file), _tests(False)]])
    rec = _only_record(loop_env)
    assert rec["state"] == "failed"
    assert len(rec["rounds"]) == 1
    assert len(seen["plans"]) == 1


def test_blocked_run_never_starts_another_round(loop_env, monkeypatch):
    denied = ("git_control", {"action": "push"}, "[PERMISO DENEGADO] git_control: riesgo alto")
    _, seen = _agent(monkeypatch, [[denied]], done_when=CRITERION,
                     done_text="No pude hacer push: error de permiso.")
    rec = _only_record(loop_env)
    assert rec["state"] == "blocked"
    assert len(rec["rounds"]) == 1
    assert len(seen["plans"]) == 1


# ── verifier probes (L5) ───────────────────────────────────────────────────────

def test_pending_decision_stops_the_rounds_even_with_a_failed_check(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_unattended", lambda: True)
    import core.pending_decisions as pd
    monkeypatch.setattr(pd, "add", lambda *a, **k: "pid1")
    deferred = ("git_control", {"action": "push"},
                "[PERMISO DENEGADO] git_control: deferred: push needs the owner")
    _, seen = _agent(monkeypatch, [[deferred, _tests(False)], [_tests(True)]], done_when=CRITERION)
    rec = _only_record(loop_env)
    assert len(rec["rounds"]) == 1 and len(seen["plans"]) == 1
    assert rec["pending_decisions"]


def test_max_rounds_without_a_criterion_is_one_round(loop_env, monkeypatch, code_file):
    failing = [_write(code_file), _tests(False)]
    _, seen = _agent(monkeypatch, [failing, failing], max_rounds=4)
    assert len(_only_record(loop_env)["rounds"]) == 1
    assert len(seen["plans"]) == 1
