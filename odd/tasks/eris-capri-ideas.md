# ERIS: self-check, focus, study and weekly report

Ideas from the Capri videos (ideas only, no code copied). Branch `feature/eris-architecture-consolidation`,
work-unit commits, tests with `python -m pytest` (`.venv`). User-facing strings and prompts in Spanish.

## Specs

- S1 Self-check: "Eris, probá tu configuración" really tests the microphone, her voice, her ear, the brain and the internet (plus Discord, Telegram, body, disk) and says in plain Spanish what fails and what to do. Nothing is changed or restarted by it.
- S2 Focus mode: "Eris, concentración 25 minutos": she stays quiet (no small talk, comments or alerts by voice), announces the break and goes on. Reminders and "avisame cuando" still sound because he asked for them. Minutes are recorded.
- S3 Study mode: a PDF: she explains it by parts, asks questions one at a time and gives a mark. Results are kept.
- S4 Weekly report: `informe_semanal` already writes one on Sunday; it must include how much he studied and concentrated and what they did together, and she must tell it to him.
- S5 CLI-Anything: try it with one program first.
- S6 Voice with emotion: investigate; her cloned voice stays.
- S7 Lips moving while she sits on a window; her body on Linux; the fast brain (needs about two weeks of data).
- S8 Old backups the user named: deleted.

## Tasks

- [x] T1 (S1) self-check, inline
- [x] T2 (S2) focus mode, inline
- [x] T3 (S3) study mode and working PDF reading, inline
- [x] T4 (S4) weekly report, inline
- [x] T5 (S5) CLI-Anything trial
- [x] T6 (S6) emotion research
- [x] T7 (S7) what can be done now
- [x] T8 (S8) `backups/workspace_20261211_2341.tar.gz` deleted after looking inside; `backup_20261214_103634` was already removed by ERIS's own cleanup

## Log

- L1 (2026-12-27, user) "que mas queda pendiente por hacerle a ERris lo que averiguste", then "sii arraca con todo, borra las copias viejas y etc y sigue con lo demas".
- L2 Found while exploring: no PDF library was installed, so every PDF tool failed; `informe_semanal` wrote its report but never told it.
- L3 (2026-12-27) T1-T4 in `7d1f552c`, PDF tools and LibreOffice conversion in `6bd4f127`. Suite in 10 parallel parts: 3565 passed, 1 skipped, 1 failed (`test_voice_clone::test_server_refuses_bad_requests`, WinError 10053 under load; passed 3 of 3 alone). Tried inside the running ERIS: the self-check answered all parts well in one call; focus, study and the weekly summary answered. The brain picked the right tool for "concentración 25 minutos para matemática" (2.6 s) and "abrí el apunte de fotosíntesis y tomame una prueba" (32 s: one Gemini model hung, so the questions now ask the light models first).
- L4 T5: CLI-Anything's OBS package only writes its own JSON project and never talks to OBS, so it is of no use here. Its LibreOffice package works (document to PDF, checked), and the idea was built in `core/office.py` without the dependency.
- L5 T6: the voice model accepts an instruction ("habla triste"...). 30 samples (5 instructions, 2 phrases, 3 seeds) measured: only "triste" changed anything (15% slower, 14% softer); joy, anger and whisper stayed inside the noise between seeds. Not adopted. What would work is a second short reference recording per emotion, by the owner of the voice.
- L6 T7: her lips move while she sits on a window (`walker.gd`, `expression.gd`, `tests/desk.gd`, `README.md` in the body's project; backup `respaldo_labios_ventana_2026-12-27` next to it; its 9 test scripts pass, seen in a render). Not done: her body on Linux (cannot be tried here) and the fast brain (needs about two weeks of data).
