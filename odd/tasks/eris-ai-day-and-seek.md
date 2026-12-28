# What the other AIs did today, and moving inside what plays

Objective: two more things Capri has and ERIS lacked. Branch `feature/eris-architecture-consolidation`; push only with the owner's OK; tests `python -m pytest tests/test_ai_day.py tests/test_pc_music.py tests/test_now_playing.py`. Ideas only, no code of Capri.

## Specs

- **S1** "¿qué hicieron las IA hoy?" / "¿qué hizo Claude ayer?": per project, what the owner asked, files edited, commands (and how many failed), commits and the last thing it answered, read from what Claude Code and Codex leave on this PC. Only read; keys, e-mails and the owner's folders are taken out before anything leaves the PC; transcripts of hundreds of MB never block the answer.
- **S2** "adelantá un minuto", "volvé 30 segundos", "andá al minuto 5", "ponelo desde el principio" on what sounds in any program, without touching the browser; the answer says where it really ended.

## Tasks

- [x] T1 (S1) inline
- [x] T2 (S2) inline
- [ ] T3 (S1-S2) real use, with the owner
- [ ] T4 Mute and deafen in the owner's Discord by voice: needs Discord open to learn the names of its buttons

## Log

- L1 (2026-12-28), verbatim: "ok dale, sigue con lo que falta de capri"
- L2 Real transcripts of this PC (numbers only): the day in 0.4 s, the day before in 1.3 s. Moving a real video was not tried: the owner was watching one.
