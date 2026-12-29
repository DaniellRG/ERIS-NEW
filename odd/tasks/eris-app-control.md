# ERIS app control (browser from voice, real apps on the owner's PC)

Objective: ERIS opens, uses and closes the owner's programs from a voice or text turn, starting with the browser that failed from the cascade voice.
Branch: `feature/eris-app-control` (from `feature/eris-voice-followups` 44f6470c) · Delivery: ask-on-risk · Tests: `pytest tests` (offscreen, see AGENTS.md) + live tool runs against the real apps.

## Specs

- S1. Browser from voice: "le dijoe que abriela el navegador, que buscara en youtube". A browser tool called from a cascade turn must open the browser and search, not fail with "It looks like you are using Playwright Sync API inside the asyncio loop."
- S2. "realices pruebas con Eris utilizando todos los progrmas que tengo en la pc de que ella pueda utilizarlo abrirlos interactuar con esas aplicaciones saber como se maneja mira bien si encuetras fallas asi como paso conn el navegador o encutras otras para que corrijas todo de una buena vez": run ERIS's own tools (the same path a turn uses) against the installed programs, record what fails, and fix the failures.
- S2 scope (assumption, safety): tests are non-destructive. Open, read the window, type into a scratch document, close. Never send a message or email (WhatsApp, Discord, Outlook, Teams, Phone Link), buy, install or uninstall, change system settings, the registry, the firewall or the VPN, delete files, or start a game (launchers only).

## Tasks

- T1 [S1, S2] map how text chat runs tools and the app/browser tools (delegated explorer: understanding exceeds the inline budget) — done (explorer map: 10 bugs)
- T2 [S1] browser tools work from inside a running asyncio loop + tests — done d6d45622 (inline)
- T3 [S2] live tool sweep over the installed apps (inventory below), result table — done (Log L3-L5, inline)
- T4 [S2] fix each failure found in T3, one test per rule — done 9078254d, bbb901ee, b31ea62c, 0664c6ac (inline)
- T5 [S1-S2] docs, full suite, verifier, push, owner live check — in progress (AGENTS.md updated; verifier for Risk item 4 next)

## Inventory (2026-12-14)

Start Menu (.lnk): 7-Zip, Adobe Acrobat, AIDA64, NetBeans, Blender, CapCut, Discord, DLSS Swapper, Epic Games, Firefox, FxSound, Git Bash/GUI, GitHub, GOG GALAXY, IDLE/Python, Rider, LibreOffice (Writer, Calc, Impress, Draw, Base, Math), LocalSend, Microsoft Edge, MySQL Workbench, NVIDIA App, OBS Studio, Obsidian, OneDrive, VirtualBox, Orca, Proton VPN, RustDesk, Steam, Tailscale, Task Manager, VS Code, VLC, Voicebox, Wand, Windhawk, WinRAR, WSL, PowerShell, File Explorer, Control Panel and Windows tools.
Store apps: Calculator, Camera, Claude, Clock, Settings, Media Player, Clipchamp, Microsoft Store, Teams, To Do, Notepad, Outlook, Paint, Phone Link, Photos, Snipping Tool, Sound Recorder, Sticky Notes, Terminal, Weather, WhatsApp, Windows Security, XBOX.

## Log

- L1 (2026-12-14) user: "¿Querés que arregle el navegador ahora? si dale arregla eso y quiero que tambien mires realices pruebas con Eris utilizando todos los progrmas que tengo en la pc de que ella pueda utilizarlo abrirlos interactuar con esas aplicaciones saber como se maneja mira bien si encuetras fallas asi como paso conn el navegador o encutras otras para que corrijas todo de una buena vez"
- L2 Evidence for S1 (eris_run12 log): browser_unified -> "[BrowserManager] Start failed: It looks like you are using Playwright Sync API inside the asyncio loop."; ERIS fell back to shell_executor and web_navigation.
- L3 Baseline sweep (old open_app, 12 names): only Notepad confirmed; 6 apps opened but were reported as slow after 30 s; Spotify/Word (not installed) answered "abriendo"; Sticky Notes and Settings ran shell garbage; VLC no window.
- L4 New resolver (Start apps + AppID): 12-name sweep found 3 more failures, all fixed with tests: a script opened for "spotify", "antiword" launched for "word", another app's late window reported. Then broad sweep over 50 names: 44 open in 0.6-9 s with their own window; tray apps (FxSound, Voicebox) and already-open apps answer honestly; fixed: Chrome resolved to a tool's private Chromium after 52 s (now "not installed" in ~1 s, suggests Edge), "github desktop" alias, Blender reported NetBeans' window (now matched by owning program).
- L5 Interaction (gated `_run_tool`, scratch file in the session scratchpad): uia_control could not reach Notepad's text area (only first-level panes) — fixed 0664c6ac, live type then succeeds; window_manager list/maximize/close, desktop_control get_foreground/search/open_app work. Other explorer bugs fixed in bbb901ee: desktop_control open_app shell=True, accent-blind tool domains, browser_tools asyncio.run in a running loop, browser_extension get_event_loop. Not changed: the permission dialog call on the chat loop (gemini_text_chat ~1675) blocks only that turn's own loop.
- L6 Full suite 1208 passed, 1 skipped. Next: independent verifier (Risk item 4: browser thread pinning, extension server loop), push, restart ERIS, owner voice check.
