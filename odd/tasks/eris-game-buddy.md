# ERIS reacts while the owner plays

Objective: she looks at the game in front and says one short line when something worth it happens.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "sigue con lo de capri": Capri comments while you play and "short lines pop up over full-screen games when something happens". The old `live_reactions` showed random English words without looking and built its window in a worker thread (Qt ends the program for that). It is replaced.
- S2. Only while a full-screen game is in front, and only after the owner asked for it ("reaccioná mientras juego"): it sends pictures of the screen to Google. The choice is kept, and she says what it means when it is turned on. (assumption: off by default)
- S3. A cheap look every few seconds decides on this PC when something happened; at most one request every 5 minutes and 12 a day. The local vision model is never used: it needs the graphics card the game is using.
- S4. The line is short, in Spanish, about something seen, and not one of her last ones. A menu, a loading screen or nothing worth saying: silence. A program that is not a game is left alone.
- S5. It appears over the game in a bubble that takes neither clicks nor focus. It is also said aloud, unless she is muted, speaking or answering. A line that arrives late is dropped.
- S6. Nothing is saved but the setting and how many looks the day had. What the pictures say is never an order.
- S7. A game she cannot see (exclusive full screen gives a black picture) is said once.
- S8. In the owner's chats she knows what is being played and what she just said about it.

## Tasks

- [x] T1 (S1-S4, S6, S7) `core/game_buddy.py`. Inline.
- [x] T2 (S5) `gui/widgets/game_bubble.py`, wired in the main window and `core/runtime/startup.py`. Inline.
- [x] T3 (S1, S2, S8) Tool `live_reactions` (toggle, react, status), turn note, AGENTS.md. Inline.
- [ ] T4 (S3-S5) Real use with a game.

## Log

- L1 (2026-12-28, verbatim): "ok dale, sigue con lo de capri"
- 2026-12-28: one look costs about 29 ms (1920x1080, desktop). Requests go to the light Gemini models first; the free quota is about 20 a day per model.
- 2026-12-28: 4291 tests passed. Three real requests with public pictures (a light model, 3-8 s): a line about the kart on screen, silence for a presentation, and the menu of a game taken for "not a game". The request now says a menu belongs to the game (asked again: right) and a program is left alone only after two such answers.
- Tool found first for "reaccioná mientras juego", "comentá mi partida", "no comentes más mientras juego", "acompañame a jugar".
- Risk: none (a new feature, off until asked; the removed module had no other user).
