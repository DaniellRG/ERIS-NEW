"""`open_and_type` writes only into the app it was asked to open.

It used to accept any window from a fixed list (Word, Excel, Notepad...), so
"open Paint" could write into a document the owner had open. And text sent to
Paint landed in some box of its toolbar while ERIS said she was drawing.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from actions import computer_control as cc
from core import background_input


def _win(title, hwnd, visible=True):
    return SimpleNamespace(title=title, visible=visible, _hWnd=hwnd)


@pytest.fixture
def desk(monkeypatch):
    """``before`` is on screen already; launching the app adds ``opened``."""
    state = {"before": [], "opened": [], "launched": [], "wrote": []}
    monkeypatch.setattr(cc.time, "sleep", lambda s: None)
    monkeypatch.setattr(cc.subprocess, "Popen", lambda exe, **k: state["launched"].append(exe))
    monkeypatch.setattr(cc, "gw", SimpleNamespace(
        getAllWindows=lambda: state["before"] + (state["opened"] if state["launched"] else [])))

    def write(title, text, append=True):
        state["wrote"].append(title)
        return True, "background"

    monkeypatch.setattr(background_input, "write_to_window", write)
    return state


def test_another_open_document_is_never_written(desk):
    desk["before"] = [_win("Tesis - Word", 1), _win("Gastos - Excel", 2)]
    out = cc._open_app_and_type("notepad", "hola")
    assert desk["wrote"] == []
    assert "no escribí nada" in out


def test_it_writes_into_the_app_it_opened(desk):
    desk["before"] = [_win("Tesis - Word", 1)]
    desk["opened"] = [_win("Sin título: Bloc de notas", 9)]
    cc._open_app_and_type("bloc de notas", "hola")
    assert desk["wrote"] == ["Sin título: Bloc de notas"]


def test_the_new_window_wins_over_one_already_open(desk):
    desk["before"] = [_win("apuntes.txt - Notepad", 1)]
    desk["opened"] = [_win("Untitled - Notepad", 9)]
    cc._open_app_and_type("notepad", "hola")
    assert desk["wrote"] == ["Untitled - Notepad"]


def test_an_app_that_reuses_its_window_still_works(desk):
    desk["before"] = [_win("Untitled - Notepad", 1)]
    cc._open_app_and_type("notepad", "hola")
    assert desk["wrote"] == ["Untitled - Notepad"]


def test_the_name_must_be_a_whole_word(desk):
    desk["before"] = [_win("passwords.txt - Notepad", 1)]
    cc._open_app_and_type("word", "hola")
    assert desk["wrote"] == []


def test_paint_is_not_a_place_to_type(monkeypatch):
    from actions import uia_control
    monkeypatch.setattr(background_input.os, "name", "nt")
    monkeypatch.setattr(uia_control, "_get_desktop", lambda: None)
    monkeypatch.setattr(uia_control, "_find_window",
                        lambda d, t: SimpleNamespace(window_text=lambda: "Untitled - Paint"))
    monkeypatch.setattr(uia_control, "_walk", lambda w: pytest.fail("looked for a text box in Paint"))
    ok, why = background_input.write_to_window("Paint", "un gato")
    assert not ok
    assert "no dibujé" in why and "computer_use" in why
