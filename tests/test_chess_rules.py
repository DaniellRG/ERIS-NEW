"""Chess: the rules against published move counts, moves in words, and how she plays."""
import random
import time

import pytest

from core import chess_rules as c


def _perft(game, depth):
    moves = game.moves()
    if depth == 1:
        return len(moves)
    total = 0
    for move in moves:
        game.push(move)
        total += _perft(game, depth - 1)
        game.pop()
    return total


# https://www.chessprogramming.org/Perft_Results
@pytest.mark.parametrize("fen, counts", [
    (c.START, (20, 400, 8902)),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", (48, 2039)),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", (14, 191, 2812)),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", (6, 264, 9467)),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", (44, 1486)),
])
def test_the_moves_are_the_ones_of_chess(fen, counts):
    game = c.Chess(fen)
    before = game.fen()
    assert tuple(_perft(game, n + 1) for n in range(len(counts))) == counts
    assert game.fen() == before


def _after(*texts, fen=c.START):
    game = c.Chess(fen)
    for text in texts:
        move, why = game.read(text)
        assert move is not None, (text, why)
        game.push(move)
    return game


def _place(game, square):
    return game.board[c.square(square)]


def test_moves_are_understood_as_people_say_them():
    for text in ("e4", "e2e4", "e2 e4", "peón a e4", "de e2 a e4", "e cuatro", "Peón a e cuatro."):
        assert _place(_after(text), "e4") == c.PAWN, text
    for text in ("caballo f3", "Cf3", "Nf3", "caballo a efe tres", "g1f3", "el caballo de g uno a f tres"):
        assert _place(_after(text), "f3") == c.KNIGHT, text
    game = _after("e4", "e5", "Cf3", "Cc6", "Ac4", "Ac5", "enroque")
    assert _place(game, "g1") == c.KING and _place(game, "f1") == c.ROOK
    game = _after("e4", "d5", "peón toma d5", "dama come d5")
    assert _place(game, "d5") == -c.QUEEN
    long = _after("enroque largo", fen="r3k3/8/8/8/8/8/8/R3K3 w Q - 0 1")
    assert _place(long, "c1") == c.KING and _place(long, "d1") == c.ROOK


def test_r_is_the_king_in_spanish_and_the_rook_when_only_that_fits():
    assert _place(_after("Re2", fen="4k3/8/8/8/8/8/8/R3K3 w - - 0 1"), "e2") == c.KING
    assert _place(_after("Ra5", fen="4k3/8/8/8/8/8/8/R3K3 w - - 0 1"), "a5") == c.ROOK


def test_a_small_letter_before_a_capture_is_the_pawn_of_that_file():
    fen = "4k3/8/8/3p4/2P1P3/2N5/8/4K3 w - - 0 1"
    for text, start in (("cxd5", "c4"), ("exd5", "e4"), ("Cxd5", "c3"), ("Nxd5", "c3")):
        move, why = c.Chess(fen).read(text)
        assert move and c.name_of(move[0]) == start, (text, why)


def test_a_doubtful_or_forbidden_move_is_explained():
    game = c.Chess("4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1")
    move, why = game.read("caballo d2")
    assert move is None and "b1" in why and "f1" in why
    assert game.read("caballo de b1 a d2")[0] and game.read("Cbd2")[0]
    for text in ("e5", "torre a4", "hola", ""):
        move, why = c.Chess().read(text)
        assert move is None and why, text
    pinned, why = c.Chess("4r1k1/8/8/8/8/8/4B3/4K3 w - - 0 1").read("alfil d3")
    assert pinned is None and "jaque" in why


def test_a_pawn_that_arrives_is_a_queen_unless_he_says_otherwise():
    fen = "8/P6k/8/8/8/8/8/K7 w - - 0 1"
    assert _place(_after("a8", fen=fen), "a8") == c.QUEEN
    assert _place(_after("a8 corono caballo", fen=fen), "a8") == c.KNIGHT


def test_how_a_game_ends():
    mate = _after("f3", "e5", "g4", "dama h4")
    assert mate.result() == ("mate", -1) and mate.in_check()
    assert c.Chess("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").result() == ("ahogado", 0)
    assert c.Chess("7k/8/6K1/8/8/8/8/8 w - - 0 1").result() == ("material", 0)
    assert c.Chess("7k/8/6K1/8/8/8/8/R7 w - - 100 80").result() == ("cincuenta", 0)
    again = _after(*("Cf3", "Cf6", "Cg1", "Cg8") * 2)
    assert again.result() == ("repetición", 0)
    assert c.Chess().result() is None


def test_her_move_is_told_in_words():
    game = _after("e4", "d5")
    assert game.tell(game.read("e4d5")[0]) == "peón toma peón en d5"
    assert game.tell(game.read("Cf3")[0]) == "caballo a f3"
    assert c.Chess("r3k3/8/8/8/8/8/8/R3K2R w KQ - 0 1").tell((4, 6, 0)) == "enroque corto"


def test_she_takes_what_is_free_and_finds_the_mate():
    free = c.Chess("4k3/8/8/3q4/4P3/8/8/4K3 w - - 0 1")
    mate = c.Chess("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    for level in ("normal", "dificil"):
        assert free.think(level, random.Random(1)) == free.read("e4d5")[0]
        assert mate.think(level, random.Random(1)) == mate.read("a1a8")[0]


def test_every_level_plays_a_legal_move_in_time_and_leaves_the_board_alone():
    game = c.Chess("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R b KQkq - 0 1")
    before = game.fen()
    for level in ("facil", "normal", "dificil"):
        start = time.perf_counter()
        assert game.think(level, random.Random(2)) in game.moves()
        assert time.perf_counter() - start < 6 and game.fen() == before
