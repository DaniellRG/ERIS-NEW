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
- S9. "vamos a mejorar la interfaz de la configuracion que sea acorde a como es la barra tenga el diseño moderno bien trabajado": Settings wears the look and the colour of the bar, in sections with plain words; what no code reads any more is not offered, and its saved values stay.
- S10. "ya esa ventana como inicia Eris ya no la quiero ahora se va abrir directamente y se colocara la barra": who sees her as the bar gets no other window, at the start or later. The orb, the face, the body and the 3D model keep theirs (S4).
- S11. "la barra es donde se va controlar todo de Eris": a page of her own in the bar, with how she is, her switches and everything the window and the tray offered.
- S12. "vamos a seguir puliendo la barra": closed, it writes under it what it heard and what she says, while it is heard; it can be turned off. (What to polish was not said: S12 to S14 are the assumption.)
- S13. The line to ask her offers programs, pages, buttons, files and sums while he writes; Enter still hands the whole text to her.
- S14. Details: the name of a page under the mouse, whole names of programs and files, the wheel for the volume and the pages, keys for the pages, a sign that she is thinking in the talk.
- S15. "aqui poder controlar los videos [...] parece el boton de pausa no sirviera [...] necesito que sea moderno y que se pueda controlar desde hay los videos pasar y reporducir y pausar etc": every button of what plays does it and shows it at once, a paused video stays there to go on, and what the program does not allow is said.
- S16. "quiero poder desplender la barra de arriba arrastrarlo del maus y tenerlo afuera y quede la barra flotante asi [...] si yo vuelvo a arrastrar la barra flotante nuevamente y lo pegue en el borde queda nuevamente pegado [...] pegarlo a la izquierda de la pantalla o pegarlo a la derecha de la pantalla o pegarlo abajo de la pantalla": carried with the mouse it floats, and near any of the four edges it sticks.
- S17. "vamos a seguir puliendo la barra" (second time; what to polish was not said, this is the assumption): closed, which is how it is seen all day, it is alive. The bars dance with what plays in the colour of its cover, the name comes when the mouse stays, it slides to its new edge instead of jumping, long titles run, the line of the small player is dragged, and the right button has its places, looks, silence and Settings.

Plan of 2026-12-29, accepted by the owner ("si dale arranca con la etapa 1"); stages in this order, each with its own commit and its own question before restarting or uploading:

- S18 (stage 1). Jobs in progress: a small dot on the closed bar while something works; in Inicio what it does, how long it has been at it and a button to stop it (long requests to Eris, GPT, images, clips; Claude Code and Codex are only shown, never touched).
- S19 (stage 1). Microphone: a button in Controles and one in the right-button menu; silenced, a red mark stays in sight. Windows silences a microphone for every program or for none (measured, L15), so Eris does not hear either and it is said plainly. When Eris closes, it goes back to how it was.
- S20 (stage 2). "que ella peuda verme en la camara pueda detectar que hay camara en la pc y pueda verme [...] que uno pueda grabar tambie, hasta se pueda grabar un gameplay, o grabar normal": a camera page (live picture, photo, video, 3 s, mirror, choose, off), Eris looks when asked or while they talk if he turned it on, and three ways to record: normal, gameplay (60 frames, the game, his voice, the camera in a corner if he wants) and camera. The camera never turns itself on and a mark shows while it is on.
- S21 (stage 3). His own bar: which pages, in what order, three sizes; Inicio and Eris always stay.
- S22 (stage 4). Copy text from the screen: he marks a part, it is read on this PC and copied; the picture is deleted.
- S23 (stage 5). Notices of other programs: off until he turns it on, only of the programs he picks, never kept nor sent to any AI, optionally only the name of the program, none while he concentrates.
- S24 (stage 6). Wi-Fi and Bluetooth in Controles; turning off asks for a second press.

## Tasks

- [x] T1 [S2] `core/voice_meter.py`, `MicSource.level`, one line in `cascade.py` — inline
- [x] T2 [S3] `core/bar_desk.py`, `music_watch.tracks`, tasks through `safe_json` — inline
- [x] T3 [S1, S2, S3] `gui/widgets/bar_parts.py`, `gui/widgets/eris_bar.py` — inline
- [x] T4 [S4] Settings, main window, Alt+Q, start — inline
- [x] T5 [S1, S5] seen on the owner's screen with ERIS running ("me gusta como quedo")
- [x] T6 [S6] `core/bar_pc.py`, `core/bar_keep.py`, `core/lyrics.py`, facts per page in `core/bar_desk.py` — inline
- [x] T7 [S6, S7] `gui/widgets/bar_pages.py`, `gui/widgets/eris_bar.py`, `gui/widgets/bar_parts.py` — inline
- [x] T8 [S8] tool `eris_bar`, its gate, turn note and tests — inline
- [ ] T9 [S6, S7] second round: pushed (`f8f20264`) and ERIS restarted with it on 2026-12-28; waits for what the owner says
- [x] T10 [S9] `gui/widgets/form_parts.py`, `gui/widgets/settings.py`, `gui/widgets/eleven_panel.py`; the windows of memories, bond and games wear the same — inline
- [x] T11 [S10] `bar_desk.alone`, `gui/widgets/main_window.py`, `gui/widgets/eris_ui.py`, `NoOrb` — inline
- [x] T12 [S11] `gui/widgets/bar_self.py`, `bar_desk.herself` and `set_switch`, tool `eris_bar` `settings` — inline
- [ ] T13 [S9, S10, S11] on the owner's screen: `b66186bd` starts as the bar only, with no error; Settings and the buttons of her page not tried live yet
- [x] T14 [S12] `core/captions.py`, `gui/widgets/eris_bar.py`, `ErisUI.saying`, `_announce`, switch in Settings; inline
- [x] T15 [S13] `core/bar_find.py`, `gui/widgets/bar_search.py`; inline
- [x] T16 [S14] `gui/widgets/bar_parts.py`, `gui/widgets/bar_pages.py`, `bar_pc.turn_volume`; inline
- [ ] T17 [S12, S13, S14] seen on the owner's screen with ERIS running
- [x] T18 [S15] `pc_music.press`, `bar_desk.track`, `music_watch.refresh`, `bar_parts.MusicCard`, `eris_bar._hope`; inline
- [x] T19 [S16] shape, place and drag in `gui/widgets/eris_bar.py`, `SoundBars.upright`, tool action `place`; inline
- [ ] T20 [S15, S16] seen on the owner's screen with ERIS running (2026-12-28: the owner carried it loose and to the bottom, and a paused video stayed; next and the pause of Firefox not seen yet)
- [x] T21 [S17] `SoundBars.play`/`Beat`/`lively`/`write_running` in `bar_parts.py`, `_slip_from`, `menu`, `_line` in `eris_bar.py`; inline; tests in `tests/test_eris_bar.py`
- [ ] T22 [S17] seen on the owner's screen with ERIS running
- [x] T23 [S18] `core/bar_jobs.py`, `turn_guard.running`, a stop for images in `flow_images`/`flow_site`, the row of jobs in Inicio, the dot; inline
- [x] T24 [S19] `core/mic_mute.py`, Controles, menu, red mark, Ctrl+Alt+S, tool `eris_bar`; inline
- [ ] T25 [S18, S19] seen on the owner's screen with ERIS running
- [x] T26 [S20] `core/camera.py`, `gui/widgets/bar_camera.py`, three ways of recording, `camera_bus`, green mark, `camera_local_only`; inline
- [ ] T31 [S20] the real camera and a real game tried by the owner
- [x] T27 [S21] three sizes (`bar_parts.Sized`), pages and their order in Settings, the menu and `eris_bar` (`size`, `pages`, `hide_page`, `add_page`, `move_page`), `tests/test_bar_sizes.py`; inline
- [ ] T32 [S21] the sizes and the pages seen by the owner on the screen
- [x] T28 [S22] inline: `core/screen_text.py`, `gui/widgets/text_grab.py`, `ocr_tool` `mark`; tests `tests/test_screen_text.py`, `tests/test_text_grab.py`, `tests/test_ocr_tool.py`
- [x] T29 [S23] Windows app notices, inline, on `feat(ui): notices of the programs the owner picks, on Eris's bar`. The real reader driven through the bar, with a program nobody has: 1.9 s to the first answer, ~90 MB, 2 % of one core, gone with the bar.
- [x] T30 [S24] Wi-Fi and Bluetooth, inline, on `feat(ui): Wi-Fi and Bluetooth in Eris's bar`. Windows accepted the order for a radio that was already on; turning one off for real is left to the owner.

## Log

- L1 2026-12-28, owner, verbatim: "vamos a crear otra secion algo distito algo nuevo pero sera simple pero inntuitivo algo simple pero moderno quiero crear una bar flotante asi parecido algo asi parecido eris estara hay Eris sera esa barra flotante donde uno podra hacer cosas hay y Eris de igual manera podra hacer todo lo que hace la barra flotante tendra unas barritas de sonido que cuando hable Eris se movera osea si pillas lo que estoy bsucando algo limpio no habra orbe, cara, cuerpo no habra nada de eso tan solo una barra Eris es esa barra cuando habla habra unas barritas que se muevan, etc osea si me entieendes a lo que quiero llegar sera posible" (with pictures of a bar with tabs, music, focus and tasks).
- L2 2026-12-28, owner, verbatim: "ojo mero no me vayas a quitar el orbe, la cara ni el cuerpo eso lo voy a conservar lo que vas a agregar una nueva sesion de como se va ver Eris para las personas que quieren algo simpre pero moderno y minimalistico".
- L3 2026-12-28, owner, verbatim: "me gusta como quedo se ve bien es lo que buscaba gracias, vamos a pulirlo mas que vea mejor, mejorarlo mas, colocarle mas herraminetas falta el calendario tambien te estoy dando Idea para que lo puedas implementar osea mi Idea que en esa barrita tan pequeña se pueda hacer todo o casi todo y Eris pueda hacer todo esa barrita tendra mil cosas sera algo utili la barra sera util en cosas etc" (with pictures of similar programs: ideas only, no code or drawings copied).
- L4 2026-12-28, evidence: whole suite 4718 passed, 1 skipped, 1 failed (`test_post_without_token_is_rejected`, a dropped connection under load; twice green alone); 571 tools in sync; every page drawn off screen in the three looks; under 2% of one core open or closed.
- L5 2026-12-28, owner, verbatim: "vamos a mejorar la interfaz de la configuracion [picture of the old Settings] que sea acorde a como es la barra tenga el diseño moderno bien trabajado ahora tambien otra cosa que te quiero pedir, es que ya no se va a necesitar esto [picture of the main window with only the sound bars] ya esa ventana como inicia Eris ya no la quiero ahora se va abrir directamente y se colocara la barra, ya la barra es donde se va controlar todo de Eris todo las cosas Ella hay podra hacer todo si me entiendes".
- L6 2026-12-28, found on the way: the Edge voice chosen in Settings was never used (always Elena); 'minimize' and 'show' asked by voice came from another thread and did nothing; `save_api_keys` over an unreadable file would have lost every key.
- L7 2026-12-28, measured off screen: as the bar her windows are made in 0.3 s instead of 2.7 s and take about 325 MB less (no web view is opened).
- L8 2026-12-28, owner, verbatim: "vamos a seguir puliendo la barra". No detail given; chosen by looking at every page: with no other window left, the closed bar did not show what was said, and the line only sent text.

- L9 2026-12-28, owner, verbatim: "vamos a seguir puliendo la barra, otra que quiero mejorar aqui poder controlar los videos [Image #1] parece el boton de pausa no sirviera le di pausa y mira como quedo [Image #2] osea el boton parece de papel no hace nada necesito que sea moderno y que se pueda controlar desde hay los videos pasar y reporducir y pausar etc [Image #3] otra cosa a mejorar o quiero agregar quiero poder desplender la barra de arriba [Image #4] arrastrarlo del maus y tenerlo afuera y quede la barra flotante asi [Image #5] en tonces si yo vuelvo a arrastrar la barra flotante nuevamente y lo pegue en el borde queda nuevamente pegado como esta [Image #6] pero la cosa no queda hay, quiero que lo pueda desplender y pegarlo a la izquierda de la pantalla o pegarlo a la derecha de la pantalla o pegarlo abajo de la pantalla si me entiendes lo que trato de decir" (picture 5 is another program: an idea only).
- L10 2026-12-28, cause of the button of paper: `bar_desk.track` dropped a video as soon as it was paused ("No suena nada"), the picture of the button waited for two looks (up to 2 s), and next/previous were offered although Firefox said it did not take them.
- L11 2026-12-28, owner, verbatim: "vamos a seguir puliendo la barra".
- L12 2026-12-28, measured with the window not shown: 1.4 % of a core at rest, 1.9 to 2.3 % dancing; it danced with the real sound of the PC. The pictures showed a black block after a move with Windows' animations off (an animation of no time already at its end sends no value), and a red bubble (a brush left behind): both fixed with a test.
- L13 2026-12-28, owner, verbatim, about the line of progress on the closed bar: "no me gusto esa barrita quítaselo". Taken out on every edge; the small player keeps the one it had.
- L14 2026-12-29, owner, verbatim: "ok me interesa todo lo que digiste realiza un plan de tallado de cada cosa como vas ahcer he implementar para que todo salga bien"; then: "aaa otra cosa que ella peuda verme en la camara pueda detectar que hay camara en la pc y pueda verme [Image #1]  que uno pueda grabar tambie, hasta se pueda grabar un gameplay, o grabar normal, o que me pueda ver normal en la camara pero quiero que tenga esa opción agrega esta opcion en plan detallado"; then: "si dale arranca con la etapa 1".
- L15 2026-12-29, measured with two processes that only read how loud the microphone is: `ISimpleAudioVolume.SetMute` on the capture session of one program silences the whole microphone (its `IAudioEndpointVolume` says muted and the other program gets zeros too), with MME and with WASAPI. There is no "only for Discord" on Windows. Notices of Windows can be read (access `Allowed`), the radios answer, one camera (1920x1080 at 30).
- L16 2026-12-29, stage 1 written. The microphone drawing now means only the real microphone; Eris's own silence is the sound bars with a line across. Rendered in black, glass and light on every edge: the red mark ran into the buttons of the small player and of the docked bar, so on the player it is a badge in the corner of the cover and on the docked bar the buttons make room. The real microphone was only read, never silenced, in the tests.
- L17 2026-12-29, first start with stage 1: another program of the owner's PC already had Ctrl+Alt+M, so the shortcut is Ctrl+Alt+S (of "silenciar"), free there.
- L18 2026-12-29, "si dale arranca con la etapa 2". ffmpeg opens the camera by itself (no new dependency); listing the cameras takes 0.27 s and does not turn them on. Old clips had the sound more than half a second early: measured and fixed. `camera_bus` lost its motion watch, which its declaration never offered.
- L19 2026-12-29, stage 2 written. Tried whole with a made-up camera (page, photo, video, closing while it records, leaving, killing ERIS): it goes off every time. That trial found two options pressed in a row overwriting each other in `data/camera.json`; they are saved one after the other now. The real camera was never turned on.
- L20 2026-12-29, GitHub's tests of `013ad7fe` failed on one test: `tests/test_bar_jobs.py` left a turn open and the next file saw it. The program was right; the test cleans up now.
- L21 2026-12-29, "si dale arranca con la etapa 3". Stage 2 was delivered before it: `3f5d0497` pushed and running, GitHub's tests passed on Windows and Linux. The normal size was compared picture by picture with the bar before the change (123 pictures, three looks): the same, but for one notice that had already gone. Letters are drawn without hinting when the bar is not in its normal size: their gaps came out uneven. Risk: none (new settings; the ones that were there keep their meaning).
- L22 2026-12-29, "si dale arranca con la etapa 4". Stage 3 was delivered before it: `b63b4fd1` pushed and running. Findings: Windows read Spanish with its English reader (the first of the list), so study mode and the text of videos read it badly too, and lost every accent (PowerShell wrote with the old letters of the console); now they start with the language of the PC and keep them; and `ocr_tool` needed programs that only Linux has, so on Windows it always failed: it reads with Windows now. Read for real with a made-up picture; the marking was drawn and tested out of sight, not tried on the owner's screen because the PC was in use. Risk: none (the order of the languages is asked for by S22; Linux keeps its reader).
- L23 2026-12-29, "mira por donde quedo la otra IA si quieres puedes continuar". Handoff: "La que sigue es la etapa 5: ver en la barra los avisos de los programas que elijas." T28 is at 99e545c6 on this branch and its local tracking ref. The GitHub result is unknown. Continue T29 locally. Keep the Windows reader off until enabled and test without fetching personal notices.
- L24 2026-12-29, "mira yo le pedi a la otra ia que continuara" (its report pasted) and "Continue where you left off. Retry with the same models you were using, including for subagents." The other AI left the reader, the group in Settings and their tests. Added: the voice actions, a reader that starts again by itself, boxes that can be seen in the list. Found by driving the real reader: its first notice never came, because PowerShell does not wake up on a pipe of `QProcess` it is already waiting on (the test wrote before it was waiting); the pipe is `subprocess` now and the test waits first. No personal notice was read: only counts. GitHub's Linux run of `99e545c6` failed on one test of stage 4 that expected a button Linux does not show; the program was right, the test asks for the system now. Risk: none (new and off by default).
- L25 2026-12-29, "ok dale" (start stage 6). Stage 5 was delivered before it: `aeb4676b` pushed and running. Found: by voice `pc_control` turned them off through netsh and a service, which need an administrator, and said "Bluetooth apagado" without looking; both ways use the same switch now and only say it when it is so. New package `winrt-Windows.Devices.Radios`, of the same family and version as the ones of the music. Risk: item 5 (one more dependency) and item 2, only stricter (turning one off by voice is medium risk in the gate now).
