# ERIS screen clips — "Eris, grabá" on demand

Objective: ERIS records the screen (and the PC's sound) only when the owner asks, by voice/text or a keyboard shortcut, until he says stop. Idea from Capri desktop's clips (ideas only, no code).
Branch: `feature/eris-architecture-consolidation` · delivery: ask-on-risk · runner: `.venv\Scripts\python.exe -m pytest`

## Specs

- S1 — Owner (verbatim): "el de hacer los clip en los juegos o en lo que sea, prefiero que no lo este haciendo cada rato sino cuando yo se lo pida o yo realice uns comando en el teclado o algo asi si me entiedes es para que Eris no este grabando la pantalla cada rato". He accepted option A with "ok ok dale". Option A (verbatim from the assistant): "Que grabe solo cuando se lo pidas. Le decís \"Eris, grabá\" o apretás un atajo, graba desde ese momento y para cuando decís \"listo\" o volvés a apretar el atajo. Nunca graba sin que se lo pidas."
- S2 — A tool starts, stops and reports a recording; only one recording at a time.
- S3 — A global keyboard shortcut toggles it (start, then stop).
- S4 — Never records without being asked: no background or rolling buffer; a recording ends by itself after a maximum time and she says so.
- S5 — The clip is an MP4 of the primary screen with the PC's sound, saved under the owner's Videos folder; she says where.
- S6 — Light on the PC: GPU capture and encoding when available, CPU fallback; a failure never crashes ERIS and is reported.
- Assumption A1: shortcut Ctrl+Alt+R (Insert is taken by ERIS's own shortcut); `clip_hotkey_enabled: false` turns it off.

## Tasks

- [x] T1 (S2, S4-S6) `core/screen_clip.py` recorder (ffmpeg ddagrab/NVENC with fallbacks + loopback WAV, mux at stop) + tool `screen_clip` + tests — inline
- [x] T2 (S3) global shortcut started at boot + tests + AGENTS.md — inline

Route evidence: one understood behavior; units depend on each other, no writer reason.

## Log

- L1 2026-12-24 Owner request (verbatim): see S1. Discovery: bundled ffmpeg 9.0.2 has `ddagrab` and `h264_nvenc`; a 3 s test capture gave 1920x1080 H.264 at 30 fps, about 2.7 Mbps.
- L2 2026-12-24 RED: tests/test_screen_clip.py collection error (module missing). GREEN: 16 passed; full suite 2772 passed, 1 skipped; validate_tools 560 == 560. Real check: a 3 s clip used h264_nvenc, saved one MP4 (1920x1080 H.264 ~30 fps + AAC stereo 44.1 kHz from the loopback), no .part files left; temp dir removed. Risk: none (new tool and new shortcut; the startup hook is wrapped in try/except).
