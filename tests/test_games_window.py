"""The games window: mouse, keyboard, and the same table as her voice. Offscreen, no voice."""
import os
import random
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import ui  # noqa: F401  (Qt setup used by the other GUI tests)
from core import mini_games as mg
from gui.widgets import games_window as gw


@pytest.fixture
def window(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mg, "SCORES", tmp_path / "s.json")
    monkeypatch.setattr(mg, "_react", lambda who: None)
    monkeypatch.setattr(mg, "_table", mg.Table(rng=random.Random(4)))
    said = []
    monkeypatch.setattr(mg, "_speaker", said.append)
    monkeypatch.setattr(mg, "_spoke", 0.0)
    monkeypatch.setattr(gw, "PAUSE_S", 0.0)
    monkeypatch.setattr(gw, "_window", None)
    monkeypatch.setattr(gw, "_bridge", None)
    shown = gw.GamesWindow()
    shown.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    shown.show()
    app.processEvents()
    shown.said = said
    yield shown
    shown.close()
    shown.deleteLater()


def _until(check):
    for _ in range(250):
        QApplication.processEvents()
        if check():
            return True
        QTest.qWait(20)
    return False


def _click(window, spot):
    QTest.mouseClick(window.board, Qt.MouseButton.LeftButton, pos=window.board.where(spot).center().toPoint())


def _his_turn():
    return _until(lambda: mg.table().turn in ("vos", None))


def test_it_opens_with_a_game_ready(window):
    assert mg.table().game == "tateti" and window.games["tateti"].isChecked()
    assert mg.table().turn == "vos" and window.talk.text()


def test_a_game_with_the_mouse(window):
    _click(window, 4)
    assert mg.table().board.cells[4] == -mg.table().me
    assert _his_turn() and sum(map(abs, mg.table().board.cells)) == 2
    taken = next(n for n, cell in enumerate(mg.table().board.cells) if cell and n != 4)
    _click(window, taken)
    assert "ocupada" in window.talk.text() and sum(map(abs, mg.table().board.cells)) == 2


def test_connect_four_drops_in_the_column(window):
    window.games["cuatro"].click()
    _click(window, (2, 5))
    assert mg.table().board.at(2, 0) == -mg.table().me and _his_turn()


def test_chess_shows_where_a_piece_can_go(window):
    window.games["ajedrez"].click()
    _click(window, 12)
    assert window.board.picked == 12 and window.board.targets() == {20, 28}
    _click(window, 28)
    assert mg.table().board.board[28] == 1 and window.board.picked is None
    assert _his_turn() and mg.table().board.side == 1
    _click(window, 6)
    _click(window, 1)               # another piece of his: that one now
    assert window.board.picked == 1


def test_black_sees_the_board_from_its_side(window):
    mg.table().start("ajedrez", first="yo")
    QApplication.processEvents()
    assert window.board.where(0).top() < window.board.where(56).top()
    mg.table().start("ajedrez", first="vos")
    assert window.board.where(0).top() > window.board.where(56).top()


def test_rock_paper_scissors_goes_on_round_after_round(window):
    window.games["piedra"].click()
    for spot in (0, 1, 2):
        _click(window, spot)
    assert sum(mg.table().score("piedra").values()) == 3


def test_the_keyboard_is_enough(window):
    window.board.setFocus()
    QTest.keyClick(window.board, Qt.Key.Key_Left)
    QTest.keyClick(window.board, Qt.Key.Key_Up)
    QTest.keyClick(window.board, Qt.Key.Key_Return)
    assert mg.table().board.cells[0] == -mg.table().me
    window.games["ajedrez"].click()
    window.board.cursor_at = 12
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Up, Qt.Key.Key_Up, Qt.Key.Key_Return):
        QTest.keyClick(window.board, key)
    assert mg.table().board.board[28] == 1


def test_a_move_by_voice_is_drawn_too(window):
    from actions.mini_games import mini_games
    before = window.board.grab().toImage()
    worker = threading.Thread(target=lambda: mini_games({"action": "move", "move": "centro"}))
    worker.start()
    worker.join()
    assert _until(lambda: window.board.grab().toImage() != before) and "Te toca" in window.talk.text()


def test_the_level_and_the_buttons(window):
    window.level.setCurrentIndex(window.level.findData("dificil"))
    assert mg.table().level == "dificil"
    _click(window, 4)
    assert _his_turn()
    window.leave.click()
    assert mg.table().result == "yo" and not window.leave.isEnabled() and "yo 1" in window.score.text()
    window.again.click()
    assert mg.table().result is None


def test_she_speaks_when_it_begins_and_ends_not_at_every_move(window):
    window.said.clear()
    mg._spoke = 0.0
    window.again.click()
    assert len(window.said) == 1
    assert _his_turn()
    mg._spoke = 0.0
    _click(window, next(n for n, c in enumerate(mg.table().board.cells) if not c))
    assert _his_turn() and len(window.said) == 1
    window.leave.click()
    assert len(window.said) == 2


def test_every_game_is_drawn_without_errors(window, capsys):
    for key in mg.GAMES:
        window.games[key].click()
        assert not window.board.grab().isNull()
    assert "Traceback" not in capsys.readouterr().err


def test_show_reaches_it_from_any_thread(window, monkeypatch):
    assert gw.show() is False
    gw.install()
    opened = []
    monkeypatch.setattr(gw, "GamesWindow", lambda: opened.append(1) or window)
    worker = threading.Thread(target=gw.show)
    worker.start()
    worker.join()
    assert _until(lambda: opened)


def test_escape_leaves_the_piece_and_then_the_window(window):
    window.games["ajedrez"].click()
    _click(window, 12)
    QTest.keyClick(window.board, Qt.Key.Key_Escape)
    assert window.board.picked is None and window.isVisible()
    QTest.keyClick(window.board, Qt.Key.Key_Escape)
    assert not window.isVisible()


def test_the_middle_of_the_board_is_where_he_clicks(window):
    window.games["cuatro"].click()
    assert window.board.spot_at(QPoint(-5, -5)) is None


def test_a_signal_that_comes_late_changes_nothing(window, monkeypatch):
    monkeypatch.setattr(mg, "_table", mg.Table())     # no game started: an error here ends the program
    said = window.talk.text()
    window._refresh()
    assert window.talk.text() == said
