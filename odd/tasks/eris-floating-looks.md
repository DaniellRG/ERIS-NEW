# Eris always floating, without the big window

Objective: whatever look her owner chooses, Eris is only that, floating on the desktop.
Branch `feature/eris-architecture-consolidation` · one commit · tests with `python -m pytest`.

## Specs

- S1 No big black window, never: "ya no se endra esa venta negra asi en grande nooo ya no eso lo quitas".
- S2 Any look floats by itself: "de ahora en adelante cuando uno cambie de apariencia a Eris va ahcer tipo flotante".
- S3 One look at a time and one choice in Settings; an older file with two different looks keeps the chosen one (assumption: a look other than the orb, which was the usual value).
- S4 Everything that was reached from the window is still reached: write to her, a file, silence, Settings, her other windows, quit (menu of the right button, tray, Alt+Q).
- S5 She can be hidden and called back, by hand and by voice, and her look can be changed by voice.
- S6 The face and the orb stay where they were left; the face has sizes.
- S7 The other AI's unfinished work on her body is not touched or committed.
- S8 The floating looks work on Linux: "ok dale que funcione el linux".
- S9 No 3D model anywhere: "elimina todo del codigo todo lo que tenga que ver con el cuerpo 3d". The pixel art body stays.

## Tasks

- [x] T1 (S1-S3) `core/her_look.py`, hidden `MainWindow`, no splash, `_sync_look`; geometry, title bar, snap and subtitles of the window removed with their tests. Inline.
- [x] T2 (S2, S6) `gui/widgets/floating_face.py`, `gui/widgets/float_place.py`. Inline.
- [x] T3 (S3, S4) one row in Settings with the real face on its card, `gui/widgets/look_menu.py`, tray. Inline.
- [x] T4 (S5) `eris_ui_control` `look`/`show`/`hide`: its old actions never reached the interface (the dispatcher knew other names). Inline.
- [x] T5 (S8) `gpu_config.configure_windows`, `float_place.system_carries`/`cut`, `run_linux.sh`. Inline.
- [x] T6 (S9) `gui/widgets/vrm.py`, `core/vrm_server.py`, `assets/vrm/` and every use of them. Inline.

## Log

- L1 (2026-12-29, the owner, with a picture of the face inside the big window) "bueno vamos bien pero hay que cambiar unas cosas como ya sabes ya no se endra esa venta negra asi en grande nooo ya no eso lo quitas de ahora en adelante cuando uno cambie de apariencia a Eris va ahcer tipo flotante si la ventana esa en grande si me entiendes a lo que quiero llegar"
- L2 Evidence: `tests/test_her_look.py`. The face costs about 14 % of a core at rest and 18 % while it is animated (real window, 1.75 pixels per cell).
- L3 For whoever goes on with the body: `gui/widgets/body_view.py`, `eris_body.click` and the cards drawn inside her window served the live copy in the big window; nothing uses them now. They were left because `core/eris_body.py` had unfinished work.
- L4 The subtitles under the face went away with the window; the bar has its own (`bar_captions`).
- L5 2026-12-29, owner, verbatim: "se ve bien ponlo mas pequeño por que esta ocupando bastante espacion en la pantalla". Sizes are now 0.55 / 0.8 / 1.3 (were 1.15 / 1.75 / 2.6) and the wheel goes down to 0.4.
- L6 2026-12-29, owner, verbatim: "ok dale que funcione el linux". A Wayland program cannot place its own windows, so Qt goes through XWayland. Tried on a real Wayland desktop without a screen (labwc, in a throwaway WSL): face, orb and bar were carried exactly where the mouse went, the face came back to its place on the next starts, and the native Wayland fallback starts without `libxcb-cursor`. Hyprland could not be run there; its source (`CWindow::onConfigureRequest`, `X11Backend`) floats utility windows and accepts their moves. Sway does not.
- L7 2026-12-29, owner, verbatim: "oye ese cuerpo 3d eliminalo eso yo ya no lo necesito elimina todo del codigo todo lo que tenga que ver con el cuerpo 3d para eso yo ya estoy creando por aparte un cuerpo de pixel art". A PC that had it chosen shows the orb. The files remain in the git history.
