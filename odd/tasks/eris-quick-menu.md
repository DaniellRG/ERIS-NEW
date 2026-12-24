# ERIS quick menu — Alt+Q over whatever is in front

Objective: a small panel opened with Alt+Q over any window (games included) with the quick actions. Idea from Capri desktop (ideas only, no code).
Branch: `feature/eris-architecture-consolidation` · delivery: ask-on-risk · runner: `.venv\Scripts\python.exe -m pytest`

## Specs

- S1 — Owner (verbatim): "Menú rápido con Alt+Q. Aparece encima de lo que estés usando, juegos incluidos, con botones como grabar clip, silenciarla o marcar algo en la pantalla. No necesita instalar nada."
- S2 — Alt+Q opens it; Alt+Q again, Esc or a click elsewhere closes it.
- S3 — Buttons: record/stop clip, mute/unmute, hush, mark something, clear marks, open ERIS; plus one line to ask her anything.
- S4 — It closes after an action and gives the focus back to the window that had it.
- Assumption A1: `quick_menu_enabled: false` turns the shortcut off; exclusive full-screen games cannot show any overlay.

## Tasks

- [x] T1 (S1-S4) `gui/widgets/quick_menu.py` + shared `core/hotkeys.py` (clip shortcut reuses it) + startup wiring + tests + AGENTS.md — inline

Route evidence: one understood behavior; no writer reason.

## Log

- L1 2026-12-24 Owner request (verbatim): see S1.
- L2 2026-12-24 RED: tests/test_quick_menu.py collection error. GREEN: 13 passed (+16 clip); full suite 2785 passed, 1 skipped. Real check: the panel opened active at the top centre (470x183), screenshot looked right, closing gave the focus back to the previous window. Risk: none (new shortcut and panel; startup hook wrapped in try/except).
