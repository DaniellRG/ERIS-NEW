# ERIS neural brain — phase 0: learning event log

Objective: give ERIS a small neural "personal brain" that really learns from use (report `reports/Red neuronal propia para Eris.md`, untracked). This document covers phase 0 (the learning log and the evaluation harness); later phases get their own specs when the owner approves them.
Branch: `feature/eris-architecture-consolidation` · delivery: ask-on-risk · runner: `.venv\Scripts\python.exe -m pytest`

## Specs

- S1 — User request (verbatim): "si dale, que tenga una red que aprenda de verdad tenga su redneuronal, anntes investiga, mira videos, repositorios, paginas busca en todas partes innformate coges ideas etc para que se lo puedas implemenntar a Eris pueda utilizarlo crear una red neuronal de verdad que de verdad aprenda entienda evolucione constantemente". Phase 0 approved with "ok dale" after the proposal "¿Arranco con la fase 1, el registro de aprendizaje?" (the report calls it phase 0).
- S2 — Decision log: every reply ERIS gives in an owner chat (PC text, cascade voice, Telegram, the owner's private Discord chat) is recorded once with an id, time, channel, what was decided (reply length, provider/model, latency) and the probability it was chosen with (1.0 while nothing is random). Never Discord servers or calls, web pages or tool output (report: "solo el dueño entrena").
- S3 — Signal log: later evidence about a decision is recorded linked to it: barge-in, stop phrase, the owner repeating the request in a short window, an explicit correction, small talk answered or unanswered, a permission approved or denied, a tool ok or error.
- S4 — Privacy: every text is passed through `ai_watch.redact` before it is written; the log is per PC (outside git), bounded in size, and `learning_log_enabled: false` turns it off.
- S5 — No behavior change: logging never alters a reply, never raises into the caller and never slows a turn noticeably.
- S6 — Evaluation harness: from a log it builds labeled examples (decision + its signals), daily signal counts and rates per opportunity (e.g. barge-ins per spoken reply), and a split by whole days for held-out evaluation. Tested on synthetic logs in `tmp_path`.
- Assumption A1: embeddings are computed at training time (phase 1) from the redacted text, not stored at log time.

## Tasks

- [x] T1 (S2, S4, S5) `core/learning_log.py`: event store (append JSONL, redact, size bound, flag) + tests — inline; RED (module missing) → GREEN 15 passed
- [x] T2 (S2, S3, S5) hooks: reply decisions in owner chats, barge-in/stop, repeat/correction, small talk, permission, tool outcome + tests — inline; RED 10 failed → GREEN 30 passed; full suite 2703 passed, 1 failed (Discord fake chat lacked the new optional argument, fixed: 23 passed)
- [ ] T3 (S6) `core/learning_eval.py` + `scripts/learning_report.py` + tests; AGENTS.md note — inline

Route evidence: one understood design per task, each under ~400 lines; no parallel units, so no writer reason. Forecast ~700 authored lines.

## Log

- L1 2026-12-24 User request (verbatim): "si dale, que tenga una red que aprenda de verdad tenga su redneuronal, anntes investiga, mira videos, repositorios, paginas busca en todas partes innformate coges ideas etc para que se lo puedas implemenntar a Eris pueda utilizarlo crear una red neuronal de verdad que de verdad aprenda entienda evolucione constantemente"
- L2 2026-12-24 Research done (deep-research, 4 researchers); report recommends a small CPU brain (frozen encoder + friction head + bandits) after a phase 0 log. User approved: "ok dale".
