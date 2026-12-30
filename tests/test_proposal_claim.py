"""One persisted decision per proposal even when requests overlap."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from core import change_guard as guard


@pytest.fixture
def calls(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "STORE", tmp_path / "changes.json")
    monkeypatch.setattr(guard, "_notifier", lambda _: None)
    monkeypatch.setattr(guard, "he_approved", lambda _: True)
    ran = []
    monkeypatch.setitem(guard._RUN, "call", lambda what: (True, str(ran.append(what))))
    guard.propose_call("test", {"action": "probe"}, "test")
    return ran


def test_overlapping_approvals(calls, monkeypatch):
    ready = Barrier(2, timeout=5)
    monkeypatch.setattr(guard, "he_approved", lambda _: ready.wait() >= 0)
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(guard.approve, [1, 1]))
    assert len(calls) == 1
    assert sum("1 hecho" in answer for answer in answers) == 1
    assert "(done," in guard.listing(1)


def test_rejection_during_confirmation(calls, monkeypatch):
    monkeypatch.setattr(guard, "he_approved", lambda n: bool(guard.reject(n)))
    guard.approve(1)
    assert not calls
    assert "(rejected," in guard.listing(1)


@pytest.mark.parametrize("error,state", [(RuntimeError, "failed"), (SystemExit, "running")])
def test_failure_or_restart_does_not_replay(calls, monkeypatch, error, state):
    def run(what):
        calls.append(what)
        assert "(running," in guard.listing(1)
        raise error()

    monkeypatch.setitem(guard._RUN, "call", run)
    if error is SystemExit:
        with pytest.raises(SystemExit):
            guard.approve(1)
    else:
        guard.approve(1)
    guard.approve(1)
    guard.reject(1)
    assert len(calls) == 1
    assert f"({state}," in guard.listing(1)


def test_failed_claim_is_not_run(calls, monkeypatch):
    from core import safe_json

    def fail(*args):
        raise OSError("no space")

    monkeypatch.setattr(safe_json, "save", fail)
    assert "No hice nada" in guard.approve(1)
    assert not calls and len(guard.pending()) == 1


def test_tool_mutation_cannot_change_persisted_decision(calls, monkeypatch):
    def mutate(what):
        what.clear()
        return True, "ok"

    monkeypatch.setitem(guard._RUN, "call", mutate)
    guard.approve(1)
    assert "(done," in guard.listing(1)
    assert guard._load()["items"][0]["what"]["tool"] == "test"
