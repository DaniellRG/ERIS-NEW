# Eris as a bar: one more look, simple and modern

Objective: whoever wants something clean chooses Eris as a floating bar at the top of the screen, with sound bars that move when she speaks. The orb, the face and the body stay as they are.
Branch: `feature/eris-architecture-consolidation` · Delivery: ask-on-risk, push only with the owner's yes · Tests: `pytest tests/test_eris_bar.py tests/test_bar_desk.py tests/test_voice_meter.py`

## Specs

- S1. "quiero crear una bar flotante": a black bar on the top edge, "algo simple pero moderno", "algo limpio no habra orbe, cara, cuerpo".
- S2. "la barra flotante tendra unas barritas de sonido que cuando hable Eris se movera".
- S3. "donde uno podra hacer cosas hay y Eris de igual manera podra hacer todo lo que hace": it opens, and there is what to use (music, weather, reminders, focus, tasks) and a line to ask her anything.
- S4. "no me vayas a quitar el orbe, la cara ni el cuerpo eso lo voy a conservar": it is one more option in Settings → Apariencia; nothing changes for who does not choose it.
- S5. Assumptions: it does not take the keyboard from what he is doing, hides over a full-screen program, and shares tasks, focus and reminders with her tools.

- S6. "colocarle mas herraminetas", "falta el calendario tambien": pages for music, calendar, files, clipboard, focus, controls, applications and chat, next to the start one.
- S7. "vamos a pulirlo mas que vea mejor": three looks (black, glass, light), one drawing style, short notices, a height for each page.
- S8. "en esa barrita tan pequeña se pueda hacer todo o casi todo y Eris pueda hacer todo": what the bar holds is hers too, through the tool `eris_bar`.

## Tasks

- [x] T1 [S2] `core/voice_meter.py`, `MicSource.level`, one line in `cascade.py` — inline
- [x] T2 [S3] `core/bar_desk.py`, `music_watch.tracks`, tasks through `safe_json` — inline
- [x] T3 [S1, S2, S3] `gui/widgets/bar_parts.py`, `gui/widgets/eris_bar.py` — inline
- [x] T4 [S4] Settings, main window, Alt+Q, start — inline
- [ ] T5 [S1, S5] seen on the owner's screen with ERIS running: waits for the owner's yes to restart
- [x] T6 [S6] `core/bar_pc.py`, `core/bar_keep.py`, `core/lyrics.py`, facts per page in `core/bar_desk.py` — inline
- [x] T7 [S6, S7] `gui/widgets/bar_pages.py`, `gui/widgets/eris_bar.py`, `gui/widgets/bar_parts.py` — inline
- [x] T8 [S8] tool `eris_bar`, its gate, turn note and tests — inline
- [ ] T9 [S6, S7] second round seen on the owner's screen: waits for the owner's yes to restart

## Log

- L1 2026-12-28, owner, verbatim: "vamos a crear otra secion algo distito algo nuevo pero sera simple pero inntuitivo algo simple pero moderno quiero crear una bar flotante asi parecido algo asi parecido eris estara hay Eris sera esa barra flotante donde uno podra hacer cosas hay y Eris de igual manera podra hacer todo lo que hace la barra flotante tendra unas barritas de sonido que cuando hable Eris se movera osea si pillas lo que estoy bsucando algo limpio no habra orbe, cara, cuerpo no habra nada de eso tan solo una barra Eris es esa barra cuando habla habra unas barritas que se muevan, etc osea si me entieendes a lo que quiero llegar sera posible" (with pictures of a bar with tabs, music, focus and tasks).
- L2 2026-12-28, owner, verbatim: "ojo mero no me vayas a quitar el orbe, la cara ni el cuerpo eso lo voy a conservar lo que vas a agregar una nueva sesion de como se va ver Eris para las personas que quieren algo simpre pero moderno y minimalistico".
- L3 2026-12-28, owner, verbatim: "me gusta como quedo se ve bien es lo que buscaba gracias, vamos a pulirlo mas que vea mejor, mejorarlo mas, colocarle mas herraminetas falta el calendario tambien te estoy dando Idea para que lo puedas implementar osea mi Idea que en esa barrita tan pequeña se pueda hacer todo o casi todo y Eris pueda hacer todo esa barrita tendra mil cosas sera algo utili la barra sera util en cosas etc" (with pictures of similar programs: ideas only, no code or drawings copied).
- L4 2026-12-28, evidence: whole suite 4718 passed, 1 skipped, 1 failed (`test_post_without_token_is_rejected`, a dropped connection under load; twice green alone); 571 tools in sync; every page drawn off screen in the three looks; under 2% of one core open or closed.
