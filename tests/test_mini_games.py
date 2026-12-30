"""The other three games, the table and the tool: no window, no voice, no model."""
import json
import random
import threading

import pytest

from actions.mini_games import mini_games
from core import mini_games as mg


@pytest.fixture
def table(monkeypatch, tmp_path):
    monkeypatch.setattr(mg, "SCORES", tmp_path / "mini_games.json")
    monkeypatch.setattr(mg, "_react", lambda who: None)
    monkeypatch.setattr(mg, "_window", lambda: True)
    new = mg.Table(rng=random.Random(4))
    monkeypatch.setattr(mg, "_table", new)
    return new


# ── tic-tac-toe ──

def _ttt(cells, side):
    board = mg.TicTacToe()
    board.cells = [{"x": 1, "o": -1, ".": 0}[ch] for ch in cells]
    board.side = side
    return board


def test_tic_tac_toe_ends_in_a_line_or_a_draw():
    assert _ttt("xxx.oo...", -1).result() == 1 and _ttt("xxx.oo...", -1).line() == (0, 1, 2)
    assert _ttt("o.xxo.x.o", 1).result() == -1
    assert _ttt("xoxxoooxx", 1).result() == 0
    assert mg.TicTacToe().result() is None


def test_at_her_best_she_never_loses_at_tic_tac_toe():
    def go(board):
        """Every way he can play against her."""
        end = board.result()
        if end is not None:
            assert end != 1
            return
        if board.side == 1:
            for move in board.moves():
                go(board.after(move))
        else:
            go(board.after(board.think("dificil", random.Random(0))))
    go(mg.TicTacToe())


def test_easy_loses_sometimes_and_normal_blocks():
    for seed in range(8):
        assert _ttt("xx..o....", -1).think("normal", random.Random(seed)) == 2
        assert _ttt("oo.xx....", -1).think("normal", random.Random(seed)) == 2
    assert {_ttt("xx..o....", -1).think("facil", random.Random(seed)) for seed in range(30)} != {2}


def test_places_are_understood():
    read = mg.TicTacToe().read
    for text, cell in (("centro", 4), ("5", 4), ("al medio", 4), ("arriba a la izquierda", 0), ("Abajo a la derecha", 8),
                       ("la de arriba al medio", 1), ("izquierda", 3), ("fila 2 columna 3", 5), ("nueve", 8), ("casilla siete", 6)):
        assert read(text)[0] == cell, text
    for text in ("doce", "", "la que quieras"):
        assert read(text)[0] is None and read(text)[1]
    assert "ocupada" in _ttt("x........", -1).read("1")[1]


# ── connect four ──

def _four(columns, side=None):
    board = mg.ConnectFour()
    for column in columns:
        board = board.after(int(column) - 1)
    return board


def test_connect_four_in_every_direction():
    for columns in ("1213141", "1122334", "12234334454", "76654554434"):
        board = _four(columns)
        assert board.result() == 1 and len(board.line()) == 4, columns
        assert _four(columns[:-1]).result() is None
    full = mg.ConnectFour()
    assert full.moves() == [0, 1, 2, 3, 4, 5, 6]
    assert 0 not in _four("111111").moves() and "llena" in _four("111111").read("1")[1]


def test_the_quick_look_and_the_list_of_lines_agree():
    """`result` uses shifts of bits, `line` the 69 lines of the board: the same in 300 games."""
    rng, ends = random.Random(7), set()
    assert len(mg.ConnectFour.FOURS) == 69
    for _ in range(300):
        board = mg.ConnectFour()
        while board.result() is None:
            assert not board.line()
            board = board.after(rng.choice(board.moves()))
        assert bool(board.line()) == (board.result() != 0)
        ends.add(board.result())
    assert ends >= {1, -1}


def test_she_wins_and_blocks_at_connect_four():
    for level in ("normal", "dificil"):
        assert _four("171712").think(level, random.Random(1)) == 0      # three of the one who plays: wins
        assert _four("17171").think(level, random.Random(1)) == 0       # three of the other: blocks
        assert _four("1717273").think(level, random.Random(1)) == 6     # both: winning comes first


def test_columns_are_understood():
    read = mg.ConnectFour().read
    for text, column in (("columna cuatro", 3), ("4", 3), ("la del medio", 3), ("primera", 0), ("la última", 6), ("en la 7", 6)):
        assert read(text)[0] == column, text
    assert read("ocho")[0] is None


# ── the table ──

def test_a_whole_game_with_its_score(table):
    text = table.start("ta te ti", "facil")
    assert table.game == "tateti" and table.turn == "vos" and "ta-te-ti" in text
    while table.result is None:
        ok, _ = table.move(table.board.moves()[0])
        assert ok
        table.reply()
    assert table.turn is None and table.score("tateti")[table.result] == 1
    assert json.loads(mg.SCORES.read_text(encoding="utf-8"))["tateti"][table.result] == 1
    ok, why = table.move("1")
    assert not ok and "terminó" in why


def test_nothing_changes_with_a_wrong_move_or_out_of_turn(table):
    table.start("tateti")
    before = list(table.board.cells)
    assert table.move("la 14")[0] is False and table.board.cells == before
    assert table.move("5")[0]
    ok, why = table.move("1")
    assert not ok and "me toca" in why
    table.reply()
    assert table.reply() == "" and table.turn == "vos"


def test_who_starts_takes_turns_and_can_be_chosen(table):
    table.start("ajedrez", "facil")
    assert table.turn == "vos" and table.me == -1
    table.start("ajedrez", "facil")
    assert table.turn == "yo" and table.me == 1
    table.start("ajedrez", first="vos")
    assert table.turn == "vos" and table.level == "facil"
    table.start("ajedrez", first="yo")
    assert table.turn == "yo"


def test_giving_up_counts_and_an_empty_game_does_not(table):
    table.start("cuatro en linea")
    table.resign()
    assert table.score("cuatro") == {"vos": 0, "yo": 0, "empate": 0}
    table.start("cuatro en linea", first="vos")
    table.move("4")
    assert "rendiste" in table.resign() and table.score("cuatro")["yo"] == 1 and table.result == "yo"


def test_a_reply_for_a_game_that_was_changed_is_dropped(table, monkeypatch):
    table.start("tateti", first="yo")
    think = mg.TicTacToe.think

    def slow(self, level, rng):
        table.start("tateti", first="vos")
        return think(self, level, rng)
    monkeypatch.setattr(mg.TicTacToe, "think", slow)
    assert table.reply() == "" and not any(table.board.cells)


def test_the_window_hears_of_every_change(table):
    seen = []
    table.listen(lambda: seen.append((table.game, table.turn)))
    table.start("tateti", first="vos")
    table.move("5")
    table.reply()
    assert seen == [("tateti", "vos"), ("tateti", "yo"), ("tateti", "vos")]


def test_a_damaged_score_never_stops_a_game(table):
    mg.SCORES.write_text('{"tateti": 5, "cuatro": {"vos": "x"}}', encoding="utf-8")
    table.start("tateti")
    assert table.score("tateti") == {"vos": 0, "yo": 0, "empate": 0} == table.score("cuatro")


# ── rock, paper, scissors ──

def test_her_hand_is_chosen_before_his(table):
    table.start("piedra papel o tijera")
    beats = {"piedra": "tijera", "papel": "piedra", "tijera": "papel"}
    for _ in range(12):
        hers = table.board.hers
        his = next(hand for hand, loses in beats.items() if loses == hers)
        ok, text = table.move(his)
        assert ok and hers in text and table.result == "vos"
    assert table.score("piedra")["vos"] == 12
    assert table.move("TIJERAS!")[0] and table.move("pozo")[0] is False


def test_all_her_hands_come_out(table):
    table.start("piedra")
    seen = set()
    for _ in range(40):
        seen.add(table.board.hers)
        table.move("piedra")
    assert seen == {"piedra", "papel", "tijera"}


# ── the tool ──

def test_a_game_by_voice(table):
    said = mini_games({"action": "start", "game": "ta-te-ti", "level": "difícil", "first": "vos"})
    assert "Empezás vos" in said and table.level == "dificil"
    said = mini_games({"action": "move", "move": "centro"})
    assert "Jugaste" in said and "yo" in said.lower() and "Te toca" in said and table.turn == "vos"
    assert "Te toca" in mini_games({"action": "status"})
    assert "ocupada" in mini_games({"action": "move", "move": "centro"})
    mini_games({"action": "resign"})
    assert "Vos 0" in mini_games({"action": "score"}) and "yo 1" in mini_games({"action": "score"})


def test_when_she_starts_her_move_is_already_made(table):
    said = mini_games({"action": "start", "game": "cuatro en línea", "first": "yo"})
    assert "columna" in said and table.turn == "vos"


def test_a_hand_is_enough_to_play(table):
    assert "saqué" in mini_games({"action": "move", "move": "piedra"}) and table.game == "piedra"


def test_what_she_does_not_know_is_said(table):
    assert mini_games({"action": "start", "game": "truco"}).startswith("Error") and table.game == ""
    assert "ningún juego" in mini_games({"action": "move", "move": "4"})
    assert "ningún juego" in mini_games({"action": "status"})
    assert mini_games({"action": "volar"}).startswith("Error")


def test_her_chats_know_the_board(table):
    assert mg.note() == ""
    table.start("tateti", first="vos")
    table.move("centro")
    table.reply()
    note = mg.note()
    assert note.startswith("[JUGÁS CON") and "mini_games" in note and "le toca" in note and "X" in note and "O" in note
    table.touched -= mg.NOTE_S + 1
    assert mg.note() == ""


def test_the_tool_is_offered_to_play_and_during_a_game(table):
    from core.gemini_text_chat import _select_tools_for_intent as choose

    def offered(text):
        return "mini_games" in {t["name"] for t in choose(text, max_tools=40)}
    for text in ("jugamos a algo?", "juguemos al ajedrez", "jugamos un ta te ti", "piedra papel o tijera", "cuatro en línea"):
        assert offered(text), text
    assert not offered("dale, ahí")
    table.start("cuatro", first="vos")
    assert offered("dale, ahí")


def test_two_threads_never_play_the_same_turn(table):
    table.start("tateti", first="vos")
    table.move("5")
    threads = [threading.Thread(target=table.reply) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(map(abs, table.board.cells)) == [0] * 7 + [1] * 2
