"""agent_loop coding flow: failures, checks, workspace, diff (odd/tasks/eris-coding-flow.md)."""
import pytest

import core.agent_architecture as aa
from tests.test_task_record import _done, _only_record, _plan, _script_chat, _tc, loop_env  # noqa: F401


def _run(monkeypatch, plan, chat, tool_results, verdict=True, **params):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan(*plan))
    _script_chat(monkeypatch, chat)
    monkeypatch.setattr(aa, "_run_tool",
                        lambda name, args, player=None: tool_results[name])
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (verdict, "SI" if verdict else "NO"))
    return aa.agent_loop({"action": "run", "goal": "objetivo", **params})


# ── S1: a failure reported in the tool's own words is an error ─────────────────

FAILURES = [
    "Tests FALLARON:\nE   assert 1 == 2",
    "Tests FALLARON después de 3 intentos:\n\nfoo",
    "FALLÓ (exit code: 1):\nboom",
    "FALLO persistente:\nSyntaxError",
    "FALLO persistente (2/3):\nx",
    "Error git: fatal: not a git repository",
    "Python ERROR (code 1):\nTraceback (most recent call last):",
    "Timeout: código excedió 30 segundos",
    "Timeout: el comando tardó más de 60s",
    "Comando denegado por seguridad: rm -rf",
    "Error: Texto no encontrado en el archivo.",
    "Archivo editado: a.py\n[PY_COMPILE] ⚠️ ERROR DE SINTAXIS: invalid syntax (a.py, line 3)",
]

SUCCESSES = [
    "Tests PASARON:\n3 passed",
    "OK:\nhola",
    "CPU 10%",
    "Resultados: no hubo errores en el log",
    "El archivo describe el error de sintaxis más común.",
]


@pytest.mark.parametrize("text", FAILURES)
def test_failure_text_is_an_error(text):
    assert aa._tool_outcome(text) == "error"


@pytest.mark.parametrize("text", SUCCESSES)
def test_normal_results_stay_ok(text):
    assert aa._tool_outcome(text) == "ok"


def test_existing_markers_keep_their_outcome():
    assert aa._tool_outcome("[ERROR] x: boom") == "error"
    assert aa._tool_outcome("[PERMISO DENEGADO] x: riesgo alto") == "denied"


def test_failing_tests_never_complete_the_run(loop_env, monkeypatch):
    out = _run(monkeypatch, ["correr tests"],
               [_tc("devops_pipeline", {"action": "run_tests"}), _done("Tests corridos. FINALIZADO")],
               {"devops_pipeline": "Tests FALLARON:\nE   assert 1 == 2"})

    rec = _only_record(loop_env)
    assert rec["tools_called"][0]["outcome"] == "error"
    assert rec["state"] == "failed"
    assert "COMPLETED" not in out


def test_failure_text_triggers_error_recovery(loop_env, monkeypatch):
    seen = []

    def recovery(result, name, args):
        seen.append(name)
        return None

    monkeypatch.setattr(aa, "_try_error_recovery", recovery)
    _run(monkeypatch, ["git"],
         [_tc("git_control", {"action": "status"}), _done("FINALIZADO")],
         {"git_control": "Error git: fatal: not a git repository"})
    assert seen == ["git_control"]


def test_denial_is_not_sent_to_error_recovery(loop_env, monkeypatch):
    seen = []
    monkeypatch.setattr(aa, "_try_error_recovery", lambda r, n, a: seen.append(n))
    _run(monkeypatch, ["push"],
         [_tc("git_control", {"action": "push"}), _done("No pude.")],
         {"git_control": "[PERMISO DENEGADO] git_control: riesgo alto"})
    assert seen == []
