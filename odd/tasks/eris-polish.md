# ERIS polish

Objective: find what is rough or broken in ERIS from evidence (eris.log, learning log, tests, static checks, live runs) and fix it, one work unit per commit.
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Runner: `.venv/Scripts/python.exe -m pytest tests -q`

## Specs

- S1. "vamos a pulir a Eris, todo de ella todo todo todo": every fix starts from evidence (a log line, a failing run, a measured delay); assumption: no new features, only what already exists working better.
- S2. Gemini one-shot calls reach a model that exists and answers without wasted requests or long waits (evidence: eris.log 2026-12-26 09:38 `gemini-flash-latest ... not found for API version v1`, every call; a live call took 77 s on a busy model).

- S3. Tools that touch widgets never build or change them off the GUI thread (evidence: AGENTS.md noted `desktop_companion action=draw` builds its widget off the GUI thread; the overlay had no owner).
- S4. "no se revisa mira por hay": sweep of eris.log, tool audit, storage and git history. Reminders are said out loud at the asked time; text goes only into the app she opened; tools do what their declaration says; no token in the log; backups also run in short sessions.

## Tasks

- [x] T1 (S2) inline: one Gemini client helper pinned to v1beta; quick_chat moves to the next model at once and rests failing ones. Commit: see Log L3.
- [x] T2 (S3) inline: desktop_companion draw/hologram/head_pat run on the GUI thread (`core/gui_thread.run_on_gui`); the overlay is kept until it closes.
- [x] T3 (S4) inline: one reminder engine behind six tools (`core/reminder_engine.py`).
- [x] T4 (S4) inline: `open_and_type` never writes into another open document; Paint is refused.
- [x] T5 (S4) inline: `file_organizer` previews by default, never overwrites, can undo; mobile token out of eris.log; first backup check after 5 min.
- [ ] T6 (S4) waits for the owner: revoke an old Telegram bot token still in the public git history (`mobile/eris_mobile.config.json`); delete two old 2 GB backups.

## Log

- L1 (2026-12-26) "vamos a pulir a Eris, todo de ella todo todo todo"
- L2 (2026-12-26) Evidence sweep: 55 sessions of eris.log. Discord DAVE CryptoError spam only on 2026-12-21 (gone since); tracebacks are Discord DNS outages logged by discord.py; learning log 0% friction (15 decisions). Real finding: google-genai 3.2.0 defaults to API v1, where the `*-latest` aliases 404; 8 modules built their own client without v1beta (the text chat and Live already pinned it). After pinning, a live call showed `gemini-flash-latest` busy (503 after ~25 s, asked 3 times = 77 s; later 504 after 60 s) while the lite models answered in 1.1-1.5 s.
- L3 (2026-12-26) T1 done: `model_config.gemini_client`, `_quick_gemini` one try per model, 30 s timeout, rests 429 1 h / 404 1 day / 5xx 2 min / timeout+504 10 min, `gemini_ok()` false while all rest. Full suite 2892 passed, 1 skipped; validate_tools 561 == 561.
- L4 (2026-12-26) T1 commit 9ef4f65e. T2 done: tests/test_gui_thread.py (real offscreen Qt, worker thread) RED then GREEN; full suite 2896 passed, 1 skipped.
- L5 (2026-12-26) "no se revisa mira por hay, otra cosa que queria preguntarte ya Eris esta completa ya no hay mas nada que se le tenga que hacer o agregar o cambiar o mejorar..."
- L6 (2026-12-26) Evidence: at 10:25 she typed text into Paint and answered that she had started drawing; tool audit found declared arguments nobody reads (mostly false positives through helpers; real: task_scheduler, file_organizer). All tests: 2963 passed, 1 skipped; validate_tools 561 == 561.
