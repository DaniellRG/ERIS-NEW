"""The terminal petal asks the permission gate before it runs any command."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import subprocess

import pytest
from PyQt6.QtWidgets import QApplication

from core import agent_architecture
from gui.widgets import chrome


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def term(app, monkeypatch):
    calls = []
    answers = {"denied": None, "value": "hola"}

    def fake_gate(name, args):
        calls.append(("gate", name, dict(args)))
        return answers["denied"]

    def fake_run(cmd, **kw):
        calls.append(("run", cmd, kw.get("timeout")))
        return subprocess.CompletedProcess(cmd, 0, stdout=answers["value"], stderr="")

    monkeypatch.setattr(agent_architecture, "_permission_denied", fake_gate)
    monkeypatch.setattr(subprocess, "run", fake_run)
    t = chrome._FloatingTerminal()
    t._start = lambda fn: fn()  # run the worker inline
    t.calls, t.answers = calls, answers
    yield t
    t.close()


def _type(t, text):
    t._inp.setText(text)
    t._run()


def test_a_command_goes_through_the_permission_gate(term):
    _type(term, "dir")
    assert term.calls == [("gate", "shell_session", {"action": "run", "command": "dir", "shell": "cmd"}),
                          ("run", "dir", 15)]
    assert "hola" in term._out.toPlainText()


def test_a_denied_command_shows_the_denial(term):
    term.answers["denied"] = "[PERMISO DENEGADO] shell_session: el dueño dijo que no"
    _type(term, "del x")
    assert "PERMISO DENEGADO" in term._out.toPlainText()
    assert [c[0] for c in term.calls] == ["gate"]  # never ran


def test_output_is_shown_as_text_not_as_html(term):
    term.answers["value"] = "<b>negrita</b>"
    _type(term, "echo")
    assert "<b>negrita</b>" in term._out.toPlainText()


def test_an_empty_command_does_nothing(term):
    _type(term, "   ")
    assert term.calls == []
