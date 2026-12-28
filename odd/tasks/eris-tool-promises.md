# ERIS's tools do what they offer

Objective: every action and parameter a tool offers the model exists in its code, and the tools that failed for real are repaired.
Branch: `feature/eris-architecture-consolidation`. Runner: `.venv/Scripts/python.exe -m pytest`. Delivery: local commits; push only when the owner says so.

## Specs

- S1 "bueno ahora si sigue arreglando": repair the pending faults found in ERIS.
- S2 A tool offers only actions its code knows and parameters its code reads (assumption: the declaration is corrected, no aliases, so the permission gate judges the same names the code runs).
- S3 The tools that failed in real use work: charts, feeds, translation, data tables.
- S4 In Discord calls, packets that are not audio are not taken for audio.
- S5 An action that becomes reachable and destroys something needs the owner.

## Tasks

- [x] T1 (S4) Drop call feedback packets, report the shape of what still fails. Inline.
- [x] T2 (S3) Install and list matplotlib, feedparser, deep-translator; `rss_reader` accepts `name`; `data_viz` reads text lists; `translator` has a second way. Inline.
- [x] T3 (S2) Correct the declarations of 118 tools; `tests/test_tool_promises.py` keeps it so. Inline.
- [x] T4 (S2, S3) Code that did not do what was offered: `call_mode`, `file_system`, `network_manager`, `file_organizer` rules, `memory_system` search, `project_builder`. Inline.
- [x] T5 (S5) `permission_gate._DESTRUCTIVE`. Inline. Risk: item 2 (guards).
- [ ] T6 (S4) Restart ERIS and check a real call: fewer `CryptoError` lines, and the new shape line if any packet still fails.

## Log

- L1 2026-12-27, the owner: "bueno ahora si sigue arreglando".
- L2 First count with a loose text search: 96 tools. The strict check (only strings really compared with the action) found 118. Before correcting, `chart_generator` and the feeds also failed because their libraries were never installed.
- L3 Offering the real names made some destructive actions reachable that the gate judged safe (`disk_wiper` trusted a `confirm` the model fills in). They are now critical or high; `wipe_disk` and `app_installer run` are not offered.
- L4 `project_builder` promised eight kinds of project and only made a Python folder in the current directory. It now says so, creates it on the desktop or where asked, and never writes over an existing folder.
- L5 Checks: 3633 tests in six parallel parts, 0 failures; `validate_tools.py` 565 == 565; charts and translation tried for real.
- L6 The call feedback cause is a well supported hypothesis, not proven on live packets yet (T6).
