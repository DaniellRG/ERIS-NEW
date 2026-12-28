"""Tool ``mini_games``: play against the owner by voice or chat, on the same table as the window."""
from __future__ import annotations

from core import mini_games as _mg


def mini_games(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "start").strip().lower()
    game, move = str(p.get("game") or "").strip(), str(p.get("move") or "").strip()
    table = _mg.table()
    if action == "start":
        if game and not _mg.find_game(game):
            return f"Error: ese juego no lo sé jugar. Sé: {', '.join(_mg.GAMES.values())}."
        said = table.start(game or table.game or "tateti", str(p.get("level") or ""), _first(str(p.get("first") or "")))
        _mg._window()
        return f"{said} {table.reply()}".strip()
    if action == "move":
        if not move:
            return "Error: falta la jugada (move)."
        if (table.board is None or table.game != "piedra") and _is_hand(move) and _mg.find_game(game or "piedra") == "piedra":
            table.start("piedra")
        done, said = table.move(move)
        return f"{said} {table.reply()}".strip() if done else said
    if action == "status":
        return table.status()
    if action == "resign":
        return table.resign()
    if action == "score":
        return " ".join(f"{name.capitalize()}: {_mg.told_score(table, key)}" for key, name in _mg.GAMES.items())
    if action == "show":
        return "Te abrí la ventana de juegos." if _mg._window() else "No pude abrir la ventana: solo existe con la ventana de Eris."
    return f"Error: acción desconocida ({action})."


def _is_hand(move: str) -> bool:
    return _mg.fold(move).strip(" .!¡") in ("piedra", "papel", "tijera", "tijeras")


def _first(text: str) -> str:
    text = _mg.fold(text)
    return "yo" if text in ("yo", "eris", "vos empezas") else "vos" if text in ("vos", "owner", "usuario", "user", "dueno") else ""
