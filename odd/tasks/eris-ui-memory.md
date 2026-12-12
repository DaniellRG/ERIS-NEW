# ERIS — UI solid black, settings access, modern chrome, RAM diet

Objective: remove the glass look, make settings reachable, modernize the window chrome and cut the ~2 GB the wake-word recognizer holds in RAM (source of the "posible fuga" voice alert). Branch: `feature/eris-ui-memory` (stacked on `feature/eris-agent-runtime`). Delivery: `ask-on-risk`. Test runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x` (Qt tests with `QT_QPA_PLATFORM=offscreen`).

## Specs

- **S1 — Solid black, no glass.** User: "me gustaria que fuera negro solido que no tenga ese aspecto glass". Evidence: `main.py:5160` applies `setWindowOpacity(0.85)` ("Glassmorphism" patch) on top of the black `MainWindow`. Acceptance: main window opacity is 1.0; background stays `#000000`.
- **S2 — Less RAM / no false leak alert.** User: "obtimizar la interfaz de Eris para que no sconsuma tanta Ram, hay aveces, que sale un voz diciendo alerta memoria ram no se que 3.0 s de fuga". Evidence: `core/self_health.py:89` warns when process RSS > 3.5 GiB; live ERIS measured 3.52 GiB after ~15 min; `main.py:_init_vosk` loads `config/vosk_model_big` (2.3 GB) only to detect the wake word. Acceptance: wake detection uses the small model (58 MB) restricted to a grammar built from the wake phrases (`_GATE_WAKE_PHRASES`, `_GATE_WAKE_PHRASES_MULTI`) + `[unk]`; config `vosk_wake_model: "big"` restores the big model; process RSS after boot measured well below the 3.5 GiB alert.
- **S3 — Settings reachable.** User: "colcarle donde pueda tener la configuracion". Evidence: `SettingsDialog` exists but only opens with `Ctrl+,`; tray menu has Show/Quit only. Acceptance: a settings (gear) button in the title bar and a "Configuración" tray entry open the existing settings dialog.
- **S4 — More modern UI.** User: "mejorar la interfaz mas moderno". Acceptance (assumption, scoped): title bar shows a live status pill (Escuchando / Pensando / Hablando / Silenciada) and a mic mute toggle next to settings/minimize/close; ERIS's spoken reply is shown as a subtle subtitle line under the orb that fades out. No new heavy dependencies; orb unchanged.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| U1 | S2 | Small Vosk + wake grammar, config switch, tests | inline | none | pending | |
| U2 | S1 | Remove glass opacity patch, test | inline | none | pending | |
| U3 | S3, S4 | Title bar: status pill, mute, settings; tray entry; subtitles; tests | inline | none | pending | |
| U4 | S1–S4 | Run ERIS, measure RAM, screenshot, suite | inline | — | pending | |

## Log

- **L1** (2026-12-11) — User: "me gustaria [Image #1] tambien mejorar el diseño el fondo la interfaz es transparente   me gustaria que fuera negro solido que no tenga ese aspecto glass, obtimizar la interfaz de Eris para que no sconsuma tanta Ram, hay aveces, que sale un voz diciendo alerta memoria ram no se que 3.0 s de fuga etc mejorar la interfaz mas moderno etc tambien colcarle donde pueda tener la configuracion etc"
- **L2** (2026-12-11) — Measured live: python RSS 3.52 GiB, 168 threads; QtWebEngine children 0.69 GiB; mapped files ~1 GiB, rest private heap (Vosk big model). Wake recognizer is used only by `_has_wake_word` (`main.py:3566-3600`, `3756-3770`).
