# A quiet switch and how close she feels

Objective: two things Capri has and ERIS lacks. Branch `feature/eris-architecture-consolidation`; delivery with the owner's OK before each push; tests `python -m pytest tests/test_focus_mode.py tests/test_quick_menu.py tests/test_bond.py`. Ideas only from Capri desktop, no code.

## Specs

- **S1 Quiet switch.** "no me hables hasta que te diga", Ctrl+Alt+P, the Alt+Q menu and the tray: she starts nothing by herself (small talk, comments, alerts of her own, the weekly report, game lines) until told otherwise or until the minutes given are over. She still answers, and what the owner asked for still sounds (reminders, "avisame cuando", clips, images). It survives a restart, and the places where it is turned on show that it is on.
- **S2 How close she feels.** A window and an answer by voice about the bond: a level that only grows with real things done together (days, talks, jobs, games, study, focus), never with invented numbers, never lowered nor complained about for being away.
- **S3 The year.** The same count for the current year, told when asked and once by herself at the end of the year.

- **S4 Found on the way.** Her saved state must survive a restart, and a notice of a muted ERIS must be seen in the tray.

## Tasks

- [x] T1 (S1) inline
- [x] T2 (S2) inline
- [x] T3 (S3) inline
- [x] T5 (S4) inline
- [ ] T4 (S1-S3) real use, with the owner

## Log

- L1 (2026-12-28), verbatim: "ok dale, sigue con lo que falta de capri"
- L2 Assumption: from what Capri has and ERIS lacks, these are the ones that are seen most and need nothing installed. Speaking in any call program needs a virtual microphone, which is the owner's decision.
- L3 Evidence: `eris.log` had "Identity restaurada: 6 archivos" 94 times; the only copy was from 2026-11-12, so `emotional_growth.json` still said 1 talk and her prompt "Desconocida (0 dias), cautelosa, formal". Now 27 days and "Familiar".
- L4 `_win.tray_icon` does not exist (`ErisUI.tray_icon` does): reminders and AI notices never reached the tray.
