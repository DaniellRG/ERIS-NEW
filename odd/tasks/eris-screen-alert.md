# ERIS screen alerts — "Avisame cuando…"

Objective: the owner asks ERIS to watch the screen until something happens ("avisame cuando termine la descarga") and she tells him when it does. Idea taken from Capri desktop (github.com/lachydotmcg/capri-desktop, PolyForm Noncommercial: ideas only, no code).
Branch: `feature/eris-architecture-consolidation` · delivery: ask-on-risk · runner: `.venv\Scripts\python.exe -m pytest`

## Specs

- S1 — User request (verbatim): "si dale reiniciala y segui con el avisame cuando". The proposal it accepts (verbatim, from the assistant's message the owner quoted back): "\"Avisame cuando…\". Le decís \"avisame cuando termine la descarga\" o \"cuando tenga poca vida en el juego\", y ella mira la pantalla hasta que pase."
- S2 — A tool starts a watch with a condition in the owner's words, lists running watches and cancels one; several watches may run at once (bounded).
- S3 — A background watcher looks at the primary screen every interval and asks a vision model whether the condition holds; when it does, ERIS tells the owner (voice when possible, plus the log/notification path reminders use) once, and the watch ends.
- S4 — Cost: the watcher uses the local vision model (owner rule: do not waste the Gemini free quota), asks only when the screen changed since the last check, and stops by itself after a maximum time, telling the owner it gave up.
- S5 — It never clicks or types, saves no screenshot to disk, and a failure of the model or the screenshot never crashes ERIS.
- Assumption A1: watching is read-only, so starting a watch is low risk in the gate.

## Tasks

- [x] T0 (S3) fix: `_announce` was silent in cascade mode (queued audio for Gemini Live only); now `CascadeVoice.announce` — inline; RED 4 failed → GREEN 59 passed; commit b225a31d
- [x] T1 (S2-S5) `core/screen_alert.py` watcher + tool `screen_alert` in registry and declarations + tests + AGENTS.md — inline; RED (module missing) → GREEN 16 passed; full suite 2740 passed, 1 skipped; validate_tools 558 == 558; real check with the local model: 22.5 s cold, 2.9 s warm, correct answers

Route evidence: one understood unit (~350 lines); no parallel units, so no writer reason.

## Log

- L1 2026-12-24 User request (verbatim): "si dale reiniciala y segui con el avisame cuando"
- L2 2026-12-24 Earlier the owner said about the Capri list (verbatim): "me interea todo" and "pero si dale empiesa por el 3" (backchannel done in 7ae2e31d).
- L3 2026-12-24 Found while mapping: `_announce` never spoke in cascade mode, so small talk and comments were only logged; fixed first (T0) because the alert needs it.
- L4 2026-12-24 Fix found by tests: a model failure on a still screen was never retried; now the next interval asks again.
