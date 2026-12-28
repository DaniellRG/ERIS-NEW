# ERIS tells the owner when another AI finishes or needs him

Objective: she says it aloud when Claude Code or Codex ends a job or waits for the owner.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "Avisarte cuando una IA termina o te necesita. Capri mira a Claude Code o Codex y dice en voz alta "terminó" o "necesita tu permiso"." (accepted proposal). Ideas only: no Capri code is copied.
- S2. Finished: a job of at least `ai_notice_min_seconds` (default 60, assumption) is said once, with the project's name; a short answer, a job he stopped himself and a sub-agent's job are not.
- S3. Needs him: Claude Code waiting for a permission or an answer is said once, after 5 s without him answering.
- S4. She only informs: nothing is approved, typed or read out from those programs, and what was already there when she starts is not announced.
- S5. He can turn it off and on by asking her, and ask how the AIs are doing (tool `ai_notice`).
- S6. Muted: log and tray only. Away for 5 minutes: Telegram too.

## Tasks

- [x] T1 (S1-S4, S6) `core/ai_notice.py`, wired in `core/runtime/startup.py`. Inline.
- [x] T2 (S5) Tool `ai_notice` (566 tools), AGENTS.md. Inline.
- [ ] T3 (S1-S3) Real use with a live Claude Code session.

## Log

- L1 (2026-12-27, verbatim): "si dale arranca con los avisos de las IA"
- Evidence: Claude Code keeps `~/.claude/sessions/<pid>.json` with `status` busy, waiting or idle and `statusUpdatedAt` (the same data as the documented `claude agents --json`; the file itself is not documented). Codex writes `task_started`, `task_complete` (with `duration_ms`) and `turn_aborted` in its session file; it does not record that it waits for an approval, so only its questions can be noticed.
- Evidence (2026-12-27): T1 and T2 done in `9ea5393e` (24 focused tests, 3657 in the full suite, 566 == 566 tools). CI run 52216661545 on `a68d5628` failed only in `tests/test_tool_promises.py` (a tool whose optional library is missing there reads as None): fixed in `0b683e8a`.
