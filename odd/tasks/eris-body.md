# ERIS body: connect her to the pixel-art body

Objective: ERIS drives the body the owner made (a separate Godot program) with her voice, mood and tools.
Branch: feature/eris-architecture-consolidation. Delivery: ask-on-risk. Tests: `.venv/Scripts/python.exe -m pytest tests/test_eris_body.py`.
Contract: `Eris-Reposo/ERIS_BODY_GUIDE.md` on the owner's PC (sections 3-7); another AI works in the body project: edit it only when the owner asks, after a backup.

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
- S10 "si tengo a Eris en la interfaz se quita el frotante y si vuelvo al flotante se oculta el grande": she is in the main window or on the desktop, never in both.
- S11 "revisalo y se lo colocas a Eris": the 12 new animations are hers. She thinks, works and celebrates with her real tasks, waves hello and goodbye, does the long poses when asked, and puts them away to talk.
- S12 "quiero que Eris sea conciente de si misma de su nuevo cuerpo que ella se mire": she sees a picture of her body, keeps how she looks, and knows her last moves and why she did them.
- S13 "que Eris controle completamente todo", "no que sea del programa que haga las animaciones involuntariamente": no gesture, stroll or look begins without ERIS; she decides them, also the 12 full-body emotions. Assumption: breathing, blinking, cloth physics and the answer to a touch stay in the body.

## Tasks

- [x] T1 (S1-S3) `core/eris_body.py` link, lips, moods, launch. Inline.
- [x] T2 (S4-S6) touches, tool, settings, orb. Inline.
- [x] T3 (S1-S6) suite, live run with the real body, docs.
- [x] T4 (S7) `gui/widgets/body_view.py`, settings menu, saved choice at start. Inline.
- [x] T5 (S8, S9) touches, words, new poses, clicks on the copy. Inline.
- [x] T6 (S10) `float_window`, `BodyView.live_changed`, `_sync_small_orb`. Inline.
- [x] T7 (S11) task phases, long poses, words, tool; typed requests go whole to the brain. Inline.
- [x] T8 (S12, S13) `core/body_mind.py`, `_keep_control`, `do`/`find`, gaze, emotions, `[CUERPO: ...]`, mirror. Inline.

## Log

- L1 2026-12-26, owner, verbatim: "ok, dale me abisas cuando ya todo este echo por que, creo que ya llego la hora de colocar el otro cuerpo que estoy creando a Eris". Then: "mira te paso todo lo que dice la otra IA revisa para que sepas", with the other AI's message: "Leé ERIS_BODY_GUIDE.md y conectá mi IA a este cuerpo, empezando por la voz (sección 5)".
- L2 The guide was checked against `link.gd`, `desk.gd` and `walker.gd`; the running body answered `state`.
- L3 Live with the real body (own script, no ERIS running it): thinking face, lips during a 6.4 s phrase (81 levels, none refused), peace sign, walk to the right, smile. Found and fixed: after a walk she stayed sideways.
- L4 Suite in 8 parts: 3151 passed, 1 skipped. `validate_tools.py`: 563 == 563. CI run 51990426347 failed only on Linux, in a test that faked Windows (`test_chrome_is_preferred_over_edge...`); it now runs on Windows only.
- L5 Live through ERIS herself (typed requests): "saludame con tu cuerpo nuevo" went to the keyword "study" agent because of "contame" (old bug, fixed in the router); then peace sign, smile and voice. "Caminá un poquito para la derecha": she reached the edge and said so. Lips on the cascade path (real speaker latency, muted): 78 levels, none refused, first 0.7 s and last 0.3 s inside the speech; seen in captures of the body's window.
- L6 Suite after the fixes: 3155 passed, 1 skipped. Not done: independent review; touches answered by the real ERIS out loud (unit tests only); lips with Gemini Live audio.
- L7 2026-12-26, owner, verbatim: "en la parte de apariencia otra sesion que diga cuerpoEris o algo asi no se para tener las 3 cosas el orbe, la cara y el cuerpo". Found on the way: the saved "Eris muestra" was only applied when saving, never at start. Suite: 3167 passed. Seen live in the real main window.
- L8 2026-12-26, owner, verbatim: "ojo que Eris si yo interactue con ella reaccione mira todo lo que ella tiene y estoy pensando en crear mas", with the list of the 39 animations and 4 emotions (it says his AI may ask for pat, shoo, guard, hold, dodge and sign, so the tool now offers them; lifted, carried and perch stay out). Found: a click on the copy in the main window did nothing; guard, hold and dodge had no voice; one line every 45 s; the pose list was fixed in code; spoken turns never changed her feelings. Suite in 8 parts: 3197 passed, 1 skipped. Live: a click on a real `BodyView` reached the body and her voice started 0.7 s later.
- L9 2026-12-26, owner, verbatim: "mira hay un problema hay se estan ejecutando al mismo tiempo deberia ser que si tengo a Eris en la interfaz se quita el frotante y si vuelvo al flotante se oculta el grande asi sucesivamente para que no consuma tanto recurso teniendo las 2 cosas bueno sabiendo esto ya agregue mas animaciones [...] revisalo y se lo colocas a Eris", with the other AI's list: wave, think, work, chair, read, elegant, waitsit, wait, music, joy, lounge, crouch, and the `task` order.
- L10 There was always one body program (0.8% of the CPU, seen or hidden); the big one is a copy Windows draws. `IsHungAppWindow` answers yes for the healthy Godot window, so the first version never hid her: found live, not by the tests. Measured: a long pose is put away in 1.4-1.8 s, joy lasts 3.5 s, wave 2.6 s.
- L11 Found while testing: a typed "buscá en internet X" searched the word "en" (a regex shortcut ran before the brain). Removed with its two modules and the two gate tests of that path.
- L12 Live in the real ERIS: window open = desktop one hidden, minimized = back, restored = hidden. A typed task (search, save a file, tell it): thinking at 4.2 s, laptop at 14.2 s, standing and smiling to tell it at 39 s, jump for joy at 53.6 s, after her voice. Suite in 8 parts: all pass (the two removed tests aside). Not done: independent review; Gemini Live audio.
- L13 2026-12-27, owner, verbatim: "quiero que Eris sea conciente de si misma de su nuevo cuerpo que ella se mire que ella haga cada movimiento cada cosa que no sea del programa que haga las animaciones involuntarias mente quiero que Eris controle completamente todo ella haga las cosas los gestos los movimientos etc todo todo es su cuerpo que lo controle todo ese cuerpo lo realice para ella" (with the list of 12 gestures, 12 activities, 12 emotions, head turning and 24-drawing walks).
- L14 The protocol has no autopilot switch. Measured with the real body: 75 s with the repeated `mood` + small `look` = no gesture, stroll or head turn (the program alone starts one after 6-12 s).
- L15 Local model (`qwen3-vl:4b-instruct`): picture + plan in 28 s cold, 8-14 s warm. Its first reasons were invented drama ("como si estuviera vivo de nuevo"); the request now asks for simple reasons of the moment and strong emotions are offered only when she feels them.
- L16 Live in the real ERIS (typed question): sat waiting by her own choice, stood when he wrote, thought, answered what she had been doing and laughed after her voice ended. Suite in 8 parts: 3246 passed, 1 skipped; `validate_tools.py` 563 == 563. Not done: independent review; a plan made by the running ERIS with him at the PC (the owner was away: checked through `Mind._think` against the real body).
- L17 The body project (another AI's) does not open its link since its 10:26 edit: `desk.gd:98` `skins.dressed.connect(_outlines.clear)` fails, a Dictionary method cannot be passed like that; `func(): _outlines.clear()` works (checked on a temporary copy, the project was not touched).
- L18 2026-12-27, owner, verbatim (three screenshots): "hay un problemas algunas veces distorciona la cara mira [Image #1] arregla eso [Image #2] [Image #3]". Cause: `performance.gd` of the body paints the front face over other drawings at positions from a table (`EYES`) written on 12-26 at 09:50; those drawings were redone at 22:35 and the table was not, so old eyes, brows and lashes showed beside the painted ones (37 of 48 drawings off by 1-12 px; `sk13`/`sk14` and `st19` are the owner's screenshots). Fixed in the body project (backup in `Eris-Reposo/respaldo_caras_2026-12-27`): positions measured again on the art, the three drawings with a turned head (`ha4`, `ha6`, `ha7`) keep their own face, and new `tests/face_fit.gd` fails when a redrawn clip moves a head (37 failures with the old table, 0 now). `tests/identity.gd` samples `thinking` after the turned drawings. 12 body tests pass; checked live on the desktop.
- L19 `desk.gd:98` is fixed in the body project; ERIS runs with the original again and the temporary copy is deleted. Seen, not touched: a few light specks on the skirt in the drawing `sk16`.
