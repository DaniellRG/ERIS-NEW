# ERIS body: connect her to the pixel-art body

Objective: ERIS drives the body the owner made (a separate Godot program) with her voice, mood and tools.
Branch: feature/eris-architecture-consolidation. Delivery: ask-on-risk. Tests: `.venv/Scripts/python.exe -m pytest tests/test_eris_body.py`.
Contract: `Eris-Reposo/ERIS_BODY_GUIDE.md` on the owner's PC (sections 3-7); the body project is never edited from here.

## Specs

- S1 Voice first ("empezando por la voz (sección 5)"): the lips follow the audio she plays, 30 levels per second; they close when she ends or is cut.
- S2 Mood: `thinking` while she thinks, her feeling while she speaks, `neutral` after. A refused order is tried again; a walk or a gesture in progress is not broken by a mood.
- S3 The body may be closed at any moment: ERIS keeps working and connects again by herself. She starts it when it is the chosen visual, and never runs two.
- S4 Touches reach her: she answers a pat or a NO sign with a short line (not too often, not when muted) and knows about it in her next turn.
- S5 Tool `eris_body`: gesture, mood, walk, stop, look, show, hide, status. No order skips the body's limits (guide section 7).
- S6 The body takes the place of the small orb (Settings, "Flotante"); without it the orb comes back.
- S7 "Eris muestra" offers the three: "para tener las 3 cosas el orbe, la cara y el cuerpo". The body is shown live in the main window; the saved choice is there when ERIS opens.
- S8 "ojo que Eris si yo interactue con ella reaccione": every touch has her voice, face and feeling, and what he says shows on her body at once. All 18 poses her program can ask for are in the tool; "estoy pensando en crear mas": new ones work by their own name.
- S9 A click on her copy in the main window reaches the body like a click on the desktop.

## Tasks

- [x] T1 (S1-S3) `core/eris_body.py` link, lips, moods, launch. Inline.
- [x] T2 (S4-S6) touches, tool, settings, orb. Inline.
- [x] T3 (S1-S6) suite, live run with the real body, docs.
- [x] T4 (S7) `gui/widgets/body_view.py`, settings menu, saved choice at start. Inline.
- [x] T5 (S8, S9) touches, words, new poses, clicks on the copy. Inline.

## Log

- L1 2026-12-26, owner, verbatim: "ok, dale me abisas cuando ya todo este echo por que, creo que ya llego la hora de colocar el otro cuerpo que estoy creando a Eris". Then: "mira te paso todo lo que dice la otra IA revisa para que sepas", with the other AI's message: "Leé ERIS_BODY_GUIDE.md y conectá mi IA a este cuerpo, empezando por la voz (sección 5)".
- L2 The guide was checked against `link.gd`, `desk.gd` and `walker.gd`; the running body answered `state`.
- L3 Live with the real body (own script, no ERIS running it): thinking face, lips during a 6.4 s phrase (81 levels, none refused), peace sign, walk to the right, smile. Found and fixed: after a walk she stayed sideways.
- L4 Suite in 8 parts: 3151 passed, 1 skipped. `validate_tools.py`: 563 == 563. CI run 51990426347 failed only on Linux, in a test that faked Windows (`test_chrome_is_preferred_over_edge...`); it now runs on Windows only.
- L5 Live through ERIS herself (typed requests): "saludame con tu cuerpo nuevo" went to the keyword "study" agent because of "contame" (old bug, fixed in the router); then peace sign, smile and voice. "Caminá un poquito para la derecha": she reached the edge and said so. Lips on the cascade path (real speaker latency, muted): 78 levels, none refused, first 0.7 s and last 0.3 s inside the speech; seen in captures of the body's window.
- L6 Suite after the fixes: 3155 passed, 1 skipped. Not done: independent review; touches answered by the real ERIS out loud (unit tests only); lips with Gemini Live audio.
- L7 2026-12-26, owner, verbatim: "en la parte de apariencia otra sesion que diga cuerpoEris o algo asi no se para tener las 3 cosas el orbe, la cara y el cuerpo". Found on the way: the saved "Eris muestra" was only applied when saving, never at start. Suite: 3167 passed. Seen live in the real main window.
- L8 2026-12-26, owner, verbatim: "ojo que Eris si yo interactue con ella reaccione mira todo lo que ella tiene y estoy pensando en crear mas", with the list of the 39 animations and 4 emotions (it says his AI may ask for pat, shoo, guard, hold, dodge and sign, so the tool now offers them; lifted, carried and perch stay out). Found: a click on the copy in the main window did nothing; guard, hold and dodge had no voice; one line every 45 s; the pose list was fixed in code; spoken turns never changed her feelings. Suite in 8 parts: 3197 passed, 1 skipped. Live: a click on a real `BodyView` reached the body and her voice started 0.7 s later.
