# Mini games with ERIS

Objective: the owner plays tic-tac-toe, connect four, rock-paper-scissors and chess against her, with the mouse or by voice.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "sigue con lo que falta de capri": Capri's "Mini games: Chess, Connect four, Tic-tac-toe and Rock, paper, scissors". The rules and her moves are code of this repo: no model decides a move, nothing goes out of the PC.
- S2. One window: choose the game and how well she plays (easy, normal, hard), play with the mouse or the keyboard, start again, give up. It opens by asking her or from the tray menu.
- S3. By voice or chat too (tool `mini_games`): "jugamos al ta-te-ti", "columna cuatro", "caballo a efe tres", "piedra". The same game goes on in the window and in the talk. A move that is not allowed or can mean two things changes nothing and she says why.
- S4. She has something to say when a game starts and ends, not at every move. Muted: only written.
- S5. The score of each game is kept on this PC.
- S6. In the owner's chats she knows the board, whose turn it is and the score.
- S7. She chooses in rock-paper-scissors before knowing the owner's hand.
- S8. Thinking never freezes the window: at most about 2 seconds, in its own thread.

## Tasks

- [x] T1 (S1) `core/chess_rules.py`: rules, moves in words, her play. Inline.
- [x] T2 (S1, S3-S8) `core/mini_games.py`: the other three games and the table. Inline.
- [x] T3 (S2) `gui/widgets/games_window.py`, tray menu. Inline.
- [x] T4 (S3, S6) Tool `mini_games` (569 tools), turn note, AGENTS.md. Inline.
- [ ] T5 (S2-S4) The owner plays a real game.

## Log

- L1 (2026-12-28, verbatim): "ok dale, sigue con lo que falta de capri"
- 2026-12-28: `python-chess` is GPL-3 and this repo is Apache-2.0, so the rules are written here and checked with the published move counts (perft).
- 2026-12-28: move counts match the published ones in 5 positions. Self-play: hard beat normal, normal was ahead of easy. Whole suite: 4343 passed and 1 failed (one more tool in `_CORE_TOOLS` pushed web search out of a 40-tool request), so `mini_games` is offered when he speaks of playing or while a game goes on. The four games were rendered and looked at.
- Risk: none (new tool and window; nothing existing changed its behaviour).
