# AGENTS.md — ERIS AI Assistant

**Versión: 4.0.1 "Constellation Prime"** (2026-10-16) · fuente de verdad: `core/version.py`.

Windows desktop assistant (Python 3.12.10 in `.venv`, PyQt6). **557 tools**, NeuroSpheres brain, dual Ollama/Gemini chat. Active TTS is Gemini Live native audio (fallback `edge`); Kokoro-82M (ef_dora) remains available. También corre en Linux (`.venv-linux`) con scripts adaptados. **14 agentes** especializados, con empaquetado nativo (PKGBUILD), despliegue Docker y .desktop file para menú.

---

## Comandos

- **Run full test suite**: `python test_all.py` (baseline: ejecutar `python scripts/metrics_ssot.py` para métricas SSOT; en clon fresco fallan pruebas por archivos de datos ausentes — usar `python scripts/ci_seed.py` primero)
- **Run single test**: `python -m pytest tests/test_neurospheres.py -x` (pytest-compatible)
- **Compile check single file**: `python -m py_compile <file>.py`
- **Linux setup**: `./run_linux.sh` (crea .venv-linux, instala deps, arranca)
- **Windows**: `.venv\Scripts\python.exe main.py`

---

## Arquitectura

| File | Role |
|------|------|
| `main.py` | GUI entry point (~550 lines): imports, `ErisLive` (joins the `core/runtime/` mixins), `main()` |
| `core/runtime/` | `ErisLive` code moved verbatim from main.py (T4): `startup.py` (`__init__`), `run_loop.py` (`run`), `session.py`, `text_router.py`, `proactive_loops.py`, `routines.py`, `live_audio.py`, `cascade.py`, `speech.py`, `wake_gate.py`; shared `helpers.py`, `deps.py` (optional imports), `hardware.py`, `sound.py`. `main` re-exports every old name (`tests/test_main_contract.py`). A path built from `__file__` there uses `parents[2]` (repo root). `main_server.py` sets `core.runtime.live_audio._ws_broadcast_audio`. |
| `eris_cli.py` | CLI entry point (terminal, chat Ollama/Gemini) |
| `ui.py` | PyQt6 UI (~4769 lines, ErisUI class; widgets en gui/widgets/) |
| `core/tool_registry.py` | 557 tool callables |
| `core/tool_declarations.py` | 557 LLM-facing declarations (0 dupes, sync verificado) |
| `core/tool_dispatcher.py` | Executes tools by name |
| `core/action_imports.py` | Lazy registry of action modules (`_LAZY` + `__getattr__`, PEP 562) |
| `core/gemini_text_chat.py` | Dual Ollama (default) / Gemini (fallback) chat |
| `core/neuro_spheres.py` | Visual brain (self-growing), `learn_from_sessions()` |
| `core/prompt.txt` | System prompt (~2287 lines) |
| `core/emotional_core.py` | 12-emotion nucleus, learns daily |
| `core/agent_definitions.py` | 14 specialist agents |
| `core/agent_router.py` | Intent classification (`classify_intent()`, threshold ≥3) |
| `actions/` | 322 action modules (one tool per file) |
| `agents/` | 14 specialist agents + 29 sub-agents (`core/sub_agent_crew.py`) |
| `skills/` | Builtin + user_created skills (77 SKILL.md; 25 from addyosmani/agent-skills, see `skills/builtin/THIRD_PARTY_AGENT_SKILLS.md`) |
| `config/api_keys.json` | All API keys and settings (UTF-8 without BOM) |
| `data/knowledge/` | 81 knowledge .md files |
| `memory/` | Semantic, episodic, working memory + NeuroSpheres state |

## Task tracking

Feature work is tracked in `odd/tasks/<feature>.md`: `Specs` (numbered `S#`), `Tasks` (each linking its `S#`), and `Log` (verbatim user requests). Read that file before touching an in-flight feature.

---

## Non-obvious constraints

- **Console is cp1252**: emojis → `UnicodeEncodeError`. Use `$env:PYTHONIOENCODING="utf-8"` or write to file.
- **Video (`video_analyzer action=watch`)**: any link yt-dlp supports (TikTok, X, Instagram, Vimeo, YouTube) or a local `file`. Downloads ≤720p into `data/video_cache/<id>/watch/`, transcribes with faster-whisper on CPU (`whisper_model`, default `small`; the GPU has no CUDA libraries), extracts up to 12 frames with the bundled `imageio-ffmpeg` (one 0.3 s after each scene cut found by ffmpeg's `select='gt(scene,0.3)'`, filled with evenly spread ones, never closer than 1.5 s), reads the text on each frame with Windows' own OCR (`actions/ocr_reader._ocr_image`; repeated text listed once, `ocr: false` skips it) and adds it to the request and to a `Texto en pantalla` section, and sends frames + timed transcript to the Gemini `vision` chain (next model on 404/429/500/503; key in the `x-goog-api-key` header). Deletes the download unless `keep_video`. Needs `av<18`: faster-whisper 1.2 fails on PyAV 18+. Never fake an `ffprobe.exe` from the ffmpeg binary.
- **`.venv/` nunca se commitea**: está en `.gitignore`. Una vez quedó trackeado (~1.45 GB, DLLs >100 MB) y GitHub rechazó el push; no lo vuelvas a agregar.
- **UIA (Windows)**: tool `uia_control` (`actions/uia_control.py`) usa `pywinauto` con `Desktop(backend="uia")` — **no instalar `uiautomation`**. Lazy import + guard Windows; en Linux degrada a mensaje limpio. Acciones: `list_windows`, `inspect` (name/rol/bounds), `find`, `click`, `type`. `inspect`/`find`/`click`/`type` walk the element tree (depth 8, 600 nodes): apps nest controls in unnamed panes (Notepad's text area is `control_type="Document"`); `type` accepts a role without a name. Sync sagrado al añadir tools: actualizar AMBOS `core/tool_registry.py` y `core/tool_declarations.py` (conteo actual 557).
- **Typing and clicking without focus (`core/background_input.py`)**: `uia_control` type/click, `native_ui type_in_window`, `computer_control type` with `window` and `open_and_type` first use UI Automation patterns, which work on a window that is not in front (Win11 Notepad's `RichEditD2DPT` takes `ValuePattern.SetValue` even minimized; clicks use Invoke/Toggle/SelectionItem). Without a pattern they bring the window to the front (`AttachThreadInput` + `SetForegroundWindow`) and type only if it really is the foreground window; otherwise they answer `No escribí ...` and type nothing (they used to paste into whatever had focus). `uia_control type` without `name`/`control_type` writes into the window's text area; `mode=replace` overwrites. `send_message`, `whatsapp`, `browser_control`, `terminal_agent` and `computer_use target=pc` still act on the focused window.
- **Opening apps on Windows (`open_app`, `desktop_control open_app`)**: `actions/open_app._open_windows_app` resolves the spoken name against `Get-StartApps` (desktop and Store apps, cached 10 min; `_ALIASES` maps Spanish names, e.g. calculadora → Calculator) and launches `explorer.exe shell:AppsFolder\<AppID>` as a fixed argv, never a shell. Fallback `find_executable` only looks in Start menu/Desktop shortcuts, Program Files, `%LocalAppData%\Programs` and System32, matching whole words (never documents, scripts or tool caches). It confirms the window by title or owning program (`_window_program`), says when the app was already open, and when nothing is installed answers "No encontré…" with similar installed apps (Word/Excel/PowerPoint → LibreOffice, Chrome → Edge).
- **Browser from a voice turn**: `core.browser_manager.get_browser_manager()` pins every call to one `eris-browser` thread (Playwright's sync API binds to its thread and refuses one with a running loop). Playwright's own Chromium is not installed: `start()` falls back to the installed Edge (`channel="msedge"`), then Chrome, and stops Playwright after a failed start. The system-browser fallback uses `webbrowser.open`. `browser_tools` sync wrappers run their coroutine in a helper thread when a loop is running; `browser_extension` sends on its server loop.
- **Single-instance (Windows)**: `_claim_single_instance()` en `main.py` usa un mutex Win32 atómico vía `core/single_instance.py` (el handle se retiene a nivel de módulo para no liberar el mutex); en no-Windows cae a PID-file `memory/instance.lock`. El guard vive **dentro de `main()`** para cubrir `main.py`, `run.py` y `boot.py` (estos dos hacen `main.main()` y no pasan por `__main__`). Si no arranca, revisá `memory/instance.lock` y matá por `CommandLine -like '*main.py*'`.
- **Cloned voice (`tts_backend: "qwen_clone"`)**: ERIS speaks every answer with the owner's cloned voice. With Gemini Live connected, `main.py` discards Live's own audio and streams the transcription through `voice_clone_client.feed_queue()` into the player queue through `LiveSpeaker`: each finished sentence (or a clause of a long one; never a piece under 12 characters, the voice garbles a lone word) is spoken while the rest arrives at speaking pace, after a `voice_clone_start_delay` cushion (default 1.5 s) that avoids pauses; the Live model rejects TEXT-only replies, so the transcript cannot arrive faster. Chunks are joined by `core/live_transcript.append_chunk` (incremental, unspaced). Text chat uses `speak()`. `Controller.voice_resilient_fallback` treats `qwen_clone` as local and never replaces it (tests must swap `controller.CONFIG_PATH`: it writes the real config). `tools/voice_clone_server.py` runs Qwen3-TTS 0.6B through faster-qwen3-tts (CUDA graphs) in its own environment (`voice_clone_python`, e.g. `C:\Users\danie\tts\fast\.venv`: torch 2.14.1+cu130 for the RTX 5060, `transformers==5.15.1` — 5.24 and 4.57 both break it), cloning `voice_clone_ref_audio` with its exact words `voice_clone_ref_text`. `core/voice_clone_client.ensure_server()` starts it at ERIS startup (fixed argv, no shell, allowlisted env, per-launch token in `memory/voice_clone_server.json`); it binds 127.0.0.1:`voice_clone_port` (8771), refuses requests without the token, with an `Origin` header or without JSON, and answers 503 while loading (~35 s). `voice_clone_client.speak()` plays the PCM as it streams (first audio ~0.6–0.8 s); `tts_engine.synthesize(backend="qwen_clone")` returns the whole PCM; both fall back to Edge when the server cannot speak; when a stream breaks after some audio already played, they report it as spoken so that block is never repeated. `ensure_server()` restarts a server that failed to load or has been loading longer than `LOAD_TIMEOUT` (300 s), but only stops it when `/health` reports the pid ERIS started or that pid as its parent (`pid`/`ppid`: on Windows a venv `python.exe` is a launcher whose child is the server); it stops only the server that answered (never the launcher pid, which Windows may reuse), waits up to `STOP_WAIT` (10 s) for the port to free, then relaunches. The state file holds `pid` and `started`. Never commit the reference audio: it is the owner's voice.
- **Game mode (`core/game_mode.py`, `core/gemini_voice.py`)**: `GameModeWatcher` (started in `main.py`) checks the foreground window every 5 s; a full-screen program that is not the shell, a browser, the Snipping Tool or ERIS for 2 checks turns game mode on: `voice_clone_client.stop_server()` stops the voice server (only the one ERIS launched, same pid/ppid check as `ensure_server`) to free the GPU memory, and `stream_pcm` (so `speak`, `feed_queue`, `synthesize_pcm`) speaks with Gemini's speech-generation API instead (`game_voice_models`, default gemini-3.8-flash-tts → lite → 2.5-flash-preview-tts; a model answering 429 waits 1 h, 404 a day; `game_voice_name` default Kore); when Gemini cannot speak the callers fall back to Edge. `ensure_server` refuses while game mode is on. After 3 checks without a game it turns off and the cloned voice is started again. `game_mode_enabled: false` turns it off.
- **ERIS's tastes change slowly (`actions/gustos.py`)**: `eris_add`/`eris_remove` only queue a change (`eris_pendientes` in `data/gustos.json`, max 20, with `motivo`); the maintenance task `evolve_tastes` (`night: True`: runs between 00:00 and 05:59 once per night, or after 36 h if the PC is off at night) applies at most 2, oldest first, and keeps each one dated in `eris_historial`; the prompt shows the last 3 (`[GUSTOS QUE CAMBIARON]`); `historial` lists them. The owner's tastes (`user_*`) change at once. `maintenance_scheduler._load` adds built-in tasks missing from an older `memory/maintenance.json`.
- **Presence and small talk (`core/presence.py`, `core/observer.py`)**: once a minute `_proactive_observation` may start a short line on her own (`presence.small_talk_line`, by time of day, never the same twice in a row) after `small_talk_minutes` (default 20) with no word from either side, only while the mouse or keyboard was used in the last 2 min (`GetLastInputInfo`), not muted, not speaking/thinking and not in game mode (`small_talk_enabled: false` or `proactive_voice_enabled: false` turn it off). A line he does not answer within `comment_trim_sec` gets one goodbye (`pop_pending_mimo`) and sets `en_silencio`: `observer.is_away()` is then true and `should_voice` refuses every spontaneous line until the owner speaks again (`user_active`, called for typed turns and, through `_cascade_respond`, for spoken cascade turns).
- **Cascade voice (`voice_pipeline: "cascade"`)**: `run()` skips Gemini Live and runs `core/cascade_voice.CascadeVoice`: the mic (16 kHz) feeds `UtteranceDetector` (adaptive noise floor, ignores noises under 250 ms; after 300 ms of silence it asks the end-of-turn model `core/smart_turn.py` (Smart Turn v3.2, pipecat-ai, BSD-2, 8.7 MB int8 ONNX on CPU, ~60 ms, downloaded once to `data/models/smart_turn/`; Whisper log-mel features in numpy, no `transformers`): finished ends the turn there, unfinished waits up to 2 s of silence, and when the model is missing or fails the old 0.7 s rule applies; `cascade_turn_model: false` turns it off, `cascade_turn_threshold` default 0.5), faster-whisper on CPU (`cascade_stt_model`, default `base`, ~0.5 s for 4.5 s of speech, `hotwords="Eris"` so her name is not written "Eres"/"Aeris") writes the text, `is_phantom` drops Whisper's inventions on noise, `_gemini_get_response` answers (text chat: gated tools, provider failover) and `_cascade_speak` reads the whole reply with the cloned voice in blocks of ≤`VOICE_BLOCK_CHARS` (300) characters through `play_blocks`: a producer thread generates the next block while the current one plays, in one output stream (Edge for a block the voice cannot say). Never send the voice one long request: about 80 s of audio in one request fades and can turn into noise. Mute and wake-word mode work on the transcript. Barge-in (`cascade_barge_in`, default on): while ERIS speaks the mic keeps listening and each utterance is transcribed on its own thread; her own words heard back are ignored (`is_echo`: under 5 words, only her exact words in order; longer, at least 60% of the words of 3+ letters are in the reply being spoken; an utterance judged after that reply ended never stops the next one), a short stop phrase (`is_stop_phrase`: para, basta, callate, silencio, espera, stop; at most 3 words) only stops her, and anything else stops her and is answered as the next turn. `_cascade_interrupt` sets an event that cuts the playing block and skips the rest. While she thinks, and 0.6 s after she speaks, the mic is deaf. This exists because the Live transcript arrives at speaking pace, so a re-voiced Live reply always pauses.
- **Owner-only listening (`core/speaker_gate.py`)**: the cascade voice answers only the owner's voice, so the TV and other people are ignored. The owner enrolls once with `python scripts/voice_enroll.py` (reads 3 phrases through `mic_device`, downloads the sherpa-onnx CAM++ model to `data/models/speaker/` the first time); the averaged embedding goes to `data/voice_profiles/owner.json` (gitignored biometric data, re-read when it changes, no restart). `CascadeVoice` checks each utterance before Whisper runs, in normal turns and barge-in; cosine similarity below `voice_owner_threshold` (default 0.45) is ignored (`[ERIS] Heard (ignored, otra voz)` plus the score in the log). It fails open: no profile, no model, under 0.8 s of audio or a model error answers `None` and the turn goes through. `voice_owner_only: false` turns it off. `core/voice_biometrics.py` (tool `voice_biometrics`, resemblyzer, not installed) is separate and unused here.
- **VirtualBox lab (`actions/vm_lab.py`, `actions/vm_practice.py`)**: every `vm_*` tool takes `vm` (`windows` = "WINDOWS 11", default; `kali` = "kalilinux12"). Both restore snapshot `eris_lab_limpio`; the owner's earlier state is kept in `antes_de_eris_2026-12-14`, never restore or delete it. Guest user/password come from `vm_lab_credentials` in `config/api_keys.json` (overridden by `ERIS_VM_USER`/`ERIS_VM_PASS`); never print or commit them. VirtualBox 7.2: `guestcontrol run` rejects `--wait-exit`, args after `--` exclude argv0, the guest exit code arrives as 32+N, Windows output is cp850, and commands with double quotes go through a `.cmd` copied to `C:\Users\Public\` (trailing backslash required) and deleted afterwards. Kali ignores the ACPI button at its login screen: `vm_power_off` shuts it down from inside, then hard power off. `vm_practice` (medium risk) restores the VM, lets the model work with `vm_exec`/`vm_file_exists`/`vm_process_running` only, runs `check` (exit 0, optional `expect` text) and retries from a clean snapshot up to `max_attempts`; runs are logged in `memory/vm_practice.json`. Restore sets the lab network (`network`: `internet` by default, or `aislada`) on the powered-off VM through `_protect`, reads it back with `lab_network(vm)` and never starts a VM that did not end up protected. `internet`: NAT, no port forwards, nic2-4 none, clipboard/drag-and-drop off, host loopback blocked through extradata `VBoxInternal/Devices/e1000/0/LUN#0/Config/LocalhostReachable=0` (`modifyvm --nat-localhostreachable1 off` does not survive a reload on these VMs: their .vbox keeps `localhost-reachable="true"`), and the host firewall rules `ERIS-Lab-NoLAN-Headless`/`ERIS-Lab-NoLAN-VM` (outbound block for VBoxHeadless.exe/VirtualBoxVM.exe to 10/8, 172.16/12, 192.168/16, 169.254/16, 100.64/10, fc00::/7, fe80::/10; created once with admin rights, checked by `_host_firewall_ok`, cached 60 s). `aislada`: internal network `eris_lab`, no internet. While `lab_network` answers, the gate lets `vm_exec` run anything (`PermissionGate._lab_call_network` skips zones, standing permissions and shell patterns; an owner `deny`/`ask` still wins) except `core/lab_sources.lab_command_rule` with internet: a URL whose host is not in `TRUSTED_DOMAINS` (official sites and package registries; cloud buckets, file shares and shorteners never) and running an attack tool (nmap, hydra, sqlmap, metasploit...) are high risk. A VM that is not protected keeps the host rules. The Windows VM logs `eris` in automatically and has automatic updates off (a half-installed update plus hard power-offs broke its boot once); restore waits until `explorer.exe` runs as that user, because winget only works inside that desktop. Gate tests that do not test this pin `_lab_vm_network` to None; vm_lab tests stub `_host_firewall_ok`, `_protect` and `_desktop_ready` so they never touch the real firewall or VirtualBox.
- **Computer use in the lab VMs (`actions/computer_use.py`, `core/vbox_console.py`, `core/screen_grounding.py`)**: tool `computer_use` (`goal`, `vm`, `max_steps` ≤40, `refine`) loops screenshot → one Gemini vision request with JSON output (`next_action`: click/double_click/right_click/move/drag/scroll/type/key/wait/done/fail, points as `[y, x]` normalized 0-1000, converted to pixels; malformed output is an error, never a guessed click) → action → settle → `verify` of `expect`, fed back as history; after two failed steps the history gets an `ALERTA` listing them so the model changes strategy (English app names, pinned icons, Win+R). The VM backend is VirtualBox COM (pywin32, shared lock always released): fluid eased mouse path ending exactly on the target, `PutMouseEventAbsolute` (1-based), key combos by scancodes (modifiers first, released in reverse), free text through `controlvm keyboardputstring` (Unicode). It refuses a VM that is off or not `lab_network`-protected and never touches the host mouse or screen. Runs go to `memory/computer_use.json` (last 200). Medium risk in the gate. `target="pc"` drives the owner's real primary monitor through `core/pc_console.py` (high risk in the gate; full-size screenshots because `refine_point` crops in screen pixels; ctypes cursor/buttons/wheel, pyautogui keys, `SendInput` Unicode text): it stops when the cursor reaches a screen corner or moves more than 30 px from where ERIS left it (the owner took over), and refuses to type unless UI Automation says the focused field is not a password field.
- **GUI training in the lab VMs (`actions/gui_train.py`, `core/gui_curriculum.py`, `core/gui_memory.py`, `core/lab_check.py`)**: tool `gui_train` trains ERIS on one graded GUI exercise (by `exercise` id, or `os`+`tier`): restore the clean snapshot (network default `aislada`) → run the exercise `setup` → `computer_use` pursues the visual `goal` → `core.lab_check.check_task` runs the exercise `check` inside the VM (exit 0 + optional `expect`) and **only that decides success**, never the vision model → on failure the lesson is kept and the run retries, feeding every lesson into the next `computer_use` (new `lessons` param threaded to `screen_grounding.next_action`). `gui_memory.seed_lessons` seeds the next run with the last failed run's lessons and a hint when it was solved before; XP via `training_xp.xp_add` on success. Runs go to `memory/gui_training.json`; `gui_training_report` (safe, read-only) summarizes them. `gui_curriculum.EXERCISES` are graded facil/medio/dificil/extra per app and OS; Windows checks are cmd, Kali checks are shell. `gui_train` is medium risk in the gate. **Prepared copies (`core/gui_prepare.py`)**: tool `gui_prepare_app` (start = medium risk, `action=status` safe) installs an exercise's app once on a daemon thread and returns at once: restore the clean base with internet, install unless `app_check` already passes, prove it, power off and save the VM as lab snapshot `eris_lab_<bundle>` (`vm_lab.snapshot_take`; Writer and Calc share the `LibreOffice` bundle). State in `memory/gui_prepared.json` (preparing/ready/failed; preparing without a live job reads as interrupted). A finished job adds an `[APPS PREPARADAS EN SEGUNDO PLANO]` line to the system prompt until `status` is read. `gui_train` waits while the VM is busy and restores a ready copy offline (`vm_snapshot_restore` `snapshot=`), skipping the install. Only names starting `eris_lab` can be restored or saved: the owner's snapshots are never touched. Both VMs boot isolated (fixed: `_protect` deletes the NAT-only e1000 `LocalhostReachable` extradata when attaching the internal network).
- **Code sync between the owner's PCs (`core/code_sync.py`, `gui/widgets/update_card.py`)**: Windows and Linux run the same branch from GitHub. Only code travels: the `.gitignore` section "Each PC keeps its own" is the one rule for per-PC files (memory, ERIS's data and notes, `vault/`, `skills/evolution_learning`, config she rewrites, `core/sub_agent_registry.json`, `actions/custom_*.json`, `actions/data/*.json`); product content travels (`data/knowledge` except `*_vivo.md`, `data/skills`, `data/training/curriculum.json`, `skills/builtin`, `skills/user_created`); `tests/test_sync_paths.py` pins it. `Watcher` (started in `core/runtime/startup.py`) fetches every `sync_check_minutes` (default 10; `sync_enabled: false` turns it off) and shows a floating card once per new remote head: `update` offers "Actualizar", `diverged` (new commits on both PCs) only explains, never merges. `update()` backs up every file the incoming commits delete to `backups/sync/<time>/`, resets per-PC files this PC edited (judged by the incoming `.gitignore`), runs `merge --ff-only`, puts the per-PC ones back, and installs `requirements.txt` (Windows) / `requirements-linux.txt` (Linux) when it changed; any other unsaved edit to a changed file stops it. Then `restart()` starts a helper that waits for this ERIS to exit and relaunches it with the same argv. The tray menu has "Buscar actualizaciones" and "Subir mis cambios": `upload()` refuses on `main`/`master`, when GitHub has new commits (update first) and when added lines look like a key or token; it stages tracked changes plus new files in code folders (`CODE_DIRS`; others listed as skipped), commits (default `chore(sync): changes from the Windows|Linux PC`) and pushes the current branch; a failed push keeps the commit and the next upload sends it. Uploads by hand or by an AI with plain git reach the other PC the same way. git runs as a fixed argv with `GIT_TERMINAL_PROMPT=0`; on Windows `check-ignore --stdin` needs `-z` (a text pipe adds `\r`). Tests use real git repos in `tmp_path` (`tests/test_code_sync.py`, `tests/test_update_card.py`). `scripts/ci_seed.py` also creates the per-PC folders modules make at import (a fresh clone has none).
- **Local vision fallback (`core/local_vision.py`)**: when every Gemini vision model failed (429, 404, 5xx, no key), `actions/video_analyzer._gemini_vision` (photos in Telegram and Discord, video watch) and `core/screen_grounding._ask` (computer_use clicks, `refine_point`, `verify`) ask `qwen3-vl:4b-instruct` on Ollama (`/api/chat`, images as base64 shrunk to 1280 px, text and images kept in order, `keep_alive` 2 min so the GPU is freed; ~3 s per click, 5.6 GB of VRAM at `num_ctx` 16384, fits next to the voice server). Use the `instruct` tag: the plain `4b` tag thinks for minutes even with `think: false`. Qwen3-VL points as `[x, y]`, so the grounding request asks for that order and the answer is swapped back to Gemini's `[y, x]`. When both fail the error names both reasons. `local_vision_enabled: false` turns it off; `local_vision_model`, `local_vision_num_ctx` override. Tests block it (`local_vision._server_ready` is patched to False in `tests/conftest.py`).
- **Busy animation**: both orbs load `assets/sphere.html` (the floating one with `#float&r=`). In `THINKING` it keeps the gray palette and adds a bright sweep of particles circling the sphere plus a comet-tail ring (`sweep`, `drawSpinner`); `SPEAKING` keeps the colored, voice-driven look. `_gemini_get_response` sets `_turn_busy` for the whole turn, so the dispatcher returns to `THINKING` (not `LISTENING`) after each tool, and an empty reply ends in `LISTENING`.
- **Telegram (`core/telegram_channel.py`, tool `telegram_bot`)**: pair once with `python scripts/telegram_pair.py` (BotFather token typed hidden, checked with getMe, saved as `telegram_bot_token` without BOM; whoever sends `/start <code>` becomes the owner in `data/telegram_state.json`). ERIS answers only the paired owner: sender and private chat must both match, anything else is dropped before the brain. Messages go to the desktop's `GeminiTextChat` with a `ToolDispatcher` whose host has `gate_global = False`, on one worker thread that keeps the conversation; long-polling runs on its own thread and stops on 409 (another reader such as the Termux bot). Voice notes are transcribed with faster-whisper on CPU (`cascade_stt_model`) and answered only with an OGG/Opus voice note (ERIS's voice, ffmpeg; text only if the voice fails); a text that asks for an audio (`wants_voice`) gets only a voice note too, any other text gets only text, and the prompt tells her never to use a tool for it nor claim a send that did not happen. Photos (the largest size) and images sent as files (`image/*`, up to 10 MB) are downloaded and described by `see_image` (Gemini `vision` chain through `video_analyzer._gemini_vision`, visible text copied verbatim, the caption as the question); the brain gets that description plus the caption (`photo_turn`) and answers in text, or in voice when the caption asks for an audio. When no vision model answers she says `No pude ver la foto: …` and skips the brain. `send` retries a reply twice (after 2 s and 5 s) when Telegram fails with no answer, 429 or 5xx (`TelegramError.transient`, `code` = Telegram's error code); a 4xx refusal is not retried. A tool that needs permission asks the owner with Yes/No buttons (120 s, no answer = no, only the owner's press counts, each button once). `PermissionGate.check(..., ask=)` lets a call ask its own owner; the dispatcher binds the global desktop callback only when `ui.gate_global` is not False. Tools that run tools by themselves (agent_loop, routines) still ask on the desktop. The token is scrubbed from every error (`redact`). `main.py` starts the channel at boot when paired.
- **Discord (`core/discord_bot.py`, `core/discord_voice.py`)**: set up with `python scripts/discord_setup.py` (token typed hidden, checked against `/users/@me`, saved as `discord_bot_token`; prints the invite link, which never asks for administrator; whoever DMs the bot `vincular <code>` becomes the owner in `data/discord_state.json`). The Developer Portal bot needs **Message Content Intent** on. ERIS lives only in servers whose Discord owner is the paired owner, plus the owner's DMs; she answers when named (`eris`), mentioned or replied to, one brain per channel (`GeminiTextChat` with `NoTools`: in servers and calls she runs no tools for anyone) and a playful prompt (`_ADDITION`). Only the owner's private chat gets tools (`Brain(tools=True)`: the gated `ToolDispatcher` with `telegram_channel.RemoteHost(session="discord")`, prompt `_OWNER_ADDITION`); a tool that needs permission posts Yes/No buttons in that chat (`DiscordCore.ask_owner`, `Approvals`: 120 s, no answer = no, only the owner's press counts, each question once). Voice (discord.py 2.7.1 with `davey` for DAVE-encrypted calls): she follows the owner into a call (a fresh connect forgets the last call's conversation, `DiscordCore.forget`, and says one of `discord_voice._ARRIVALS`, never the same twice in a row), joins or leaves on "Eris vení/salite de la llamada" (also from the owner's private chat: `VoiceManager.join_owner` finds the owner's call in one of the owner's servers; bots cannot join private Discord calls; both Discord prompts say she can join calls), greets whoever joins, says goodbye to whoever leaves and leaves when no human is left (`voice_actions`); she speaks with the desktop TTS converted to 48 kHz stereo (`to_discord_pcm`) through one `Speaker` queue per server. When a message addressed to her (or a private one from the owner) carries images (`image/*`, up to 10 MB, at most 3), she looks at them through `telegram_channel.see_image` with a Discord prompt and the brain gets each description after the text; when no vision model answers she says `No pude ver la imagen: …` and skips the brain. She remembers each person (`core/discord_people.py`, `data/discord_people.json`, gitignored): names used, first and last time, how many talks and the last 6 exchanges (200 characters each); the first time someone speaks in a conversation (a channel, the DMs or a call; again after that brain is evicted) the brain gets a `[LO QUE RECORDÁS DE …]` note before the turn, and every answered turn is kept. Her Discord style evolves (`core/discord_style.py`): the night maintenance task `evolve_discord_style` reads the talks not read yet (at least 4), one model request (`model_router.quick_chat`) picks at most 2 new group traits (inside jokes, expressions, topics), the newest 8 stay in `data/discord_style.json` (gitignored) and every Discord brain gets them as `[ESTILO QUE FUISTE AGARRANDO EN DISCORD]`; a model failure keeps the talks for another night. Music in calls (`core/discord_music.py`): "Eris, poné <canción>" (a name, a YouTube video or playlist link, or a Spotify track/album/playlist link, whose songs are read from `open.spotify.com/embed/...` without keys and found on YouTube by "artist - title") plays it; pausa, seguí, siguiente, pará la música, volumen N/subí/bajá, qué suena, cola (also colocá/metele; the play word must open the request; controls only act while music plays, otherwise the phrase goes to the brain; "poné una cualquiera" goes to the brain, which picks a concrete song and writes `[MUSICA: artista - canción]` (or `[MUSICA: pausa|siguiente|parar|volumen 30]`); `discord_music.split_music_tag` runs it and strips the tag from the chat, the spoken reply and her memory; several tags queue every song; "poné A y después B, luego C" queues them in order; a song asked for while paused resumes, "reproducí la cola"/"poné la cola" resume; every brain turn in a call or server chat starts with `MusicPlayer.state()` (`[MÚSICA EN LA LLAMADA: suena X (en pausa); en cola: ...]`) so she never claims music that is not playing; she never drives other music bots such as Jockie: Discord bots cannot command other bots); by chat when named, from the owner's private chat and by voice in the call; anyone in the owner's servers may control it. Other links are refused before yt-dlp runs. Audio is streamed (yt-dlp `bestaudio` URL into `discord.FFmpegPCMAudio` with the bundled imageio-ffmpeg, URL as one argv item, with `-user_agent` set to the User-Agent yt-dlp got the link for: without it YouTube answers 403 and the song used to end silently), never saved; `_open` reads the first frame and a stream with no audio is an error, so the next search result is tried and a total failure says "No pude poner esa canción."; a playlist adds at most 50 songs, the queue holds 100. Discord takes one audio source per bot, so `Mixer` is the call's only source: her voice is added over the music, which drops to 25% while she speaks; `VoiceManager._kick` restarts the player when the mixer ran dry and gets something new (`Mixer.cleanup` is a no-op on purpose: Discord calls it every stop). She also listens in calls (`core/discord_ear.py`, `discord-ext-voice-recv`; Whisper is given `hotwords="Eris"` and the name check accepts "Eri"/"Aeris"/"Heris" and a called-out "Eres,"/"Eres!"; `install_dave` patches in the DAVE decryption discord.py leaves out): each person's audio is cut into utterances, transcribed with faster-whisper and answered by voice when she is named, only one person is with her, or that person talked with her in the last `discord_ear.TALK_WINDOW` (20 s); without her name a phrase needs Latin letters and 2 words (alone with her) or 3 (in a group), so Whisper's noise ("Caimucho", Cyrillic) is neither answered nor cuts her; a spoken reply goes through `discord_ear.voice_parts` (cut at a sentence end after `SPOKEN_MAX` 350 characters, first piece ≤ `FIRST_PIECE` 70 so her voice starts sooner); a bare "Eris" gets a short `ACKS` line (never twice in a row, no brain) and opens that window. Barge-in: while her voice plays (`Mixer.speaking`, or `Speaker.busy`: a line of hers being made, played or waiting), `BargeIn` cuts her when her conversation partner speaks over her for ~0.7 s (35 frames of 20 ms over RMS 600; 0.3 s of quiet resets), and a transcript naming her or from her partner cuts her too (a stop phrase only stops, also when it arrives within `CUT_GRACE` (3 s) after a cut); `VoiceManager.interrupt` runs `Speaker.cancel` (drops queued lines by generation) and `Mixer.clear_voice` (the music goes on). A YouTube video that refuses ("Sign in to confirm you're not a bot") is replaced by the next `ytsearch4` result for the same title. When no cloud brain answers (`No hay backend…`/`Error de …`), `Brain` asks the local Ollama model through `local_vision.ask` (`_local_answer`, ~16 s cold, ~3 s warm); with nothing at all a call stays silent and a chat gets `_STUCK`, never the error text. Both prompts say Discord gives bots no video (no streams, screen shares or cameras; images in the chat yes) and the call prompt says a voice transcript can be wrong. `main.py` starts the bot at boot when it has a token and an owner.
- **Disguised shell commands**: the gate judges every raw shell command (`DANGEROUS_COMMANDS`) and the zone text (`zone_policy.texto_de`) both as written and through `core/shell_unmask.unmask` (removes `\` before a letter, quotes, `^`, backticks, `'s' + 'udo'`, `${IFS}`, `$@`). It only adds a second text to judge; a shell has endless spellings, so it is best-effort.
- **config/api_keys.json**: must be UTF-8 **without BOM**. BOM → crash on load. Write with `Path.write_text(json, encoding="utf-8")`.
- **`eris.log` keeps history**: `core/logging_setup.setup_logging(log_path=None)` appends (a `===== ERIS session <date> (pid N) =====` header per start, rotation at 2 MB to `eris.log.1`/`.2`) and stamps every line `HH:MM:SS`. With no `log_path` it only takes over `eris.log` when the process entry is `run.py`/`main.py`/`boot.py`/`eris_cli.py` (pytest and `test_all.py` import `main` and used to erase the running ERIS's log); tests pass `log_path=tmp_path/...`. `logging.basicConfig` is re-run after the tee so warnings under pythonw reach the log instead of a `None` stderr.
- **REST API (8080) is local**: started without a host, so `actions/api_server` uses `config/api_server.json` (`host` 127.0.0.1). `/api/chat` only echoes the message.
- **Web dashboard (8888) is local + token**: binds `127.0.0.1` unless `dashboard_host` is set; every POST needs the per-process token (`X-ERIS-Token` or `Authorization: Bearer`, embedded in the served page), `application/json`, a same-origin `Origin` and an allowed `Host` (`dashboard_allowed_hosts` adds names). `/api/tool` asks the permission gate.
- **Agent tool calls are gated**: `core.agent_architecture._run_tool` (agent_loop, orchestrator, parallel agents, routines) and `LocalBrain._run_tool` ask the permission gate, fail-closed. Pass `gated=False` only when the caller already checked the gate for that call.
- **`agent_loop` keeps a task record and needs evidence to finish**: each run is one record in `memory/agent_loops.json` (`task_id`, `plan`, `current_step`, `tools_called` with `ok|error|denied`, `permission_decisions`, `artifacts_changed`, `checks`, `state`), saved at every transition under a lock with an atomic replace. `completed` needs every step finished, a successful tool call and changed files checked or present; the model's SI/NO verdict can only downgrade. A denial that stopped a step gives `blocked`. Classify a tool outcome before `_verify_tool_output`: it can strip `[ERROR]`.
- **`agent_loop` skills and delegation**: before planning it calls `core.skill_recommender.recommend_skills` (score ≥ 5, max 2) and passes the SKILL.md bodies (capped) to the planner and every step as advisory text; skills never change the tool list or the gate (`skills_used` in the record, "flujo genérico" when none). A plan step with `"delegar": "<Agent>"` runs on `core.sub_agent_crew` through `_delegate` (allowlist `DELEGATE_AGENTS`, `delegate_timeout` default 120 s, crew registered on demand); its answer is recorded in `delegations` and treated as unverified. `agent_loop` refuses to start inside a delegated task (thread-local guard).
- **`code_graph`** (`actions/code_graph.py`): runs the graphify CLI (`uv tool install graphifyy`, found on PATH or in `~/.local/bin`) as a fixed argv in the workspace, no shell, with only an allowlisted environment (`_ENV_ALLOW`: paths, temp dirs, locale; no keys or tokens). Timeouts: 600 s for build, 60 s for lookups. `build` (`graphify update .`, medium risk in the gate) writes `<workspace>/graphify-out/` (gitignored); def/callers/callees/importers/tests/outline/affected/explain/path/chain/query/god_nodes read `graphify-out/graph.json` (`query` also stamps `graphify-out/cache/`). Outside `agent_loop` a lookup on any workspace is safe in the gate: it only reads an existing graph. Exit codes 3 (ambiguous) and 4 (no match) are answers; anything else is `[ERROR]`. `agent_loop` fills in and guards its `workspace` like `run_checks` (`_WORKSPACE_TOOLS`).
- **Expert reviewers** (`core/sub_agent_crew.py`, personas adapted from addyosmani/agent-skills): `AccessibilityAuditor`, `PerformanceAuditor` and `TestEngineer` answer the request with a checklist report through `quick_chat(task="agent")` and run no tools. `SecurityAuditor` and `QualityCritic` apply the security and five-axis code review checklists only when the task has no `action` (what a delegated `agent_loop` step sends); explicit actions keep their old behavior, and `QualityCritic` keeps its quick verdict first. A missing request or a model failure answers `No se pudo …`, which delegation reads as an error. All five are in `DELEGATE_AGENTS`; the crew has 29 sub-agents.
- **Skill proposals from instincts** (`core/skill_proposals.py`, idea from rebelytics/task-observer): when an instinct in `core/instincts.py` matures (confidence ≥ 0.8, hits ≥ 5), ERIS drafts a SKILL.md with its trigger, action and evidence under `<instincts store>/skill_proposals/<id>.json` (`refresh()`, called by `pending_hint()` from the system prompt builder, which adds a `[PROPUESTAS DE SKILL]` line while any is pending). Nothing is installed until the owner approves: tool `skill_proposals` list/view/reject are safe, `approve` is medium risk and installs into `skills/user_created/<slug>/` through `skill_manage create` (optional `name`). Approved or rejected proposals are never proposed again. Successful `agent_loop` runs are proposed too (`run-<task_id>`, kind `agent_run`): state `completed`, at least 2 plan steps and 2 different tools with outcome `ok`; the SKILL.md lists the goal, the steps, the tools that worked and `done_when`; a goal whose words overlap 60% with an earlier run proposal (any status) is skipped, max 3 per refresh. Tests patch `skill_proposals._load_runs`. Tests isolate the store through `ERIS_INSTINCTS_DIR` (set in `tests/conftest.py`).
- **Skill recommendations** (`core/skill_recommender.py`): `data/skills_cache.json` is rebuilt whenever a `SKILL.md` under `skills/builtin/` or `skills/user_created/` is newer than it. Add a `tags: [...]` line with Spanish words to a skill's frontmatter so Spanish goals reach it: tags weigh most in the score. Skills that cover the same topic (e.g. `tdd`/`test-driven-development`, `code-review`/`code-review-and-quality`/`review`) form a family in `SKILL_FAMILIES`: only the best-scoring member of a family is recommended. Add a new near-duplicate skill to its family.
- **`agent_loop` coding flow**: `_tool_outcome` also reads failures that tools report in their own words (`Tests FALLARON`, `FALLÓ (exit code`, `Error git:`, `Python ERROR`, `Timeout:`, `[CHECK] ... passed=false`, …) as `error`. The `run_checks` tool (`actions/run_checks.py`, kind test|lint|compile) runs a fixed argv with the workspace's Python, no shell, timeout 5–900 s, and answers with a parseable `[CHECK]` header; each run lands in `record["checks"]`. A run is `completed` only if the last run of every check kind passed and, when code files changed, a check ran after the last code write. `workspace` (default `ERIS_WORKSPACE`) makes relative write paths absolute under it, denies write-like calls whose path (`_PATH_KEYS`, rename `new_name`) resolves outside it, denies undo actions and a `run_checks` on another directory, and records the final `git status`/`diff --stat`/HEAD in `record["diff"]`. Shell commands and delegated sub-agents are not covered by the workspace guard (the permission gate still judges them).
- **`agent_loop` done criterion and rounds**: `done_when` (e.g. "cuando todas las pruebas pasen") is appended to the goal the planner, every step and the verifier see, and stored in the record. With it, a round that ends `failed` re-plans from what was missing (unverified items, last failed check) and runs again: `max_rounds` default 3, at most 5, and always 1 without `done_when`; a pending OK or any permission denial stops the rounds even next to a failed check, `max_steps` bounds the whole run, each round lands in `record["rounds"]`. A criterion that names tests (pruebas/tests/pytest) needs the last `run_checks` kind=test to pass after the last code write. `unattended_tasks add` takes `done_when` for every task of that call.
- **Unattended work never waits for the owner**: `unattended_tasks` (add/list/start/report/approve/reject) queues goals in `memory/unattended_tasks.json`; one daemon thread (`core/unattended_runner.py`, resumed from `main.py` at startup) runs each `agent_loop` inside `unattended_mode()`; no tool parameter can turn that mode on, and `unattended_tasks add/start` is medium risk (asked once when the owner hands over the tasks, unless `ask_user_enabled=false`). `permission_gate.unattended_mode()` (thread-local, inherited by delegated sub-agents) makes the gate never ask and answer `deferred:`; those calls go to `memory/pending_decisions.json` and the run continues, ending `waiting_for_user`. After a deferral the model must write `ALTERNATIVA: <elegida> — <por qué>` and the same effect (push/install/delete, `core.standing_permissions.classify_effect`) is refused by any other route for the rest of the run. `approve` re-runs the kept call through the gate (the decision stays open if it is refused or fails); approve, reject and queuing more tasks are refused inside an unattended run.
- **Standing permissions** (`config/standing_permissions.json`, first matching rule wins, then a fixed fallback that asks for any push/install/delete; missing file = defaults, unreadable or invalid = only the asking rules): push to `feature/*` allow, to `main`/`master` ask, any other or unproven push ask (refspecs are normalized to the destination; a push without a branch is unproven), installs ask, deletes ask. `allow` needs a proven effect (structured tool with known branch/venv), never a raw shell command; shell spellings are matched by pattern and cannot be closed completely. Changing ERIS's permission files (`standing_permissions.json`, `tool_risk.json`, `permission_rules.json`, `zone_policy.json`) is high risk even over a tool_risk "safe". Evaluated in `assess_risk` after `tool_risk.json` and zones. `dependency_manager install/auto` is high risk like `autonomy install`.
- **`AgenticLoop` runs tools through `tool_runner`** (default: the gated `_run_tool`); `tool_dispatcher` only turns tool execution on. Never call `ToolDispatcher.execute` with `(name, params)`: it is async and takes one FunctionCall.
- **`ask_user_enabled=false` is risk-aware autonomy, not trust**: `PermissionGate.check` reads it on every call — it never asks, runs safe/medium risk, and denies high/critical risk, policy denials and protected zones. Never reintroduce `trust_session(...)` as a way to silence questions.
- **MCP (8899) is gated and needs a token to run tools**: every `tools/call` (HTTP, stdio, `mcp_server` action `call`) goes through `core.agent_architecture._run_tool` (gate, fail-closed). With no `mcp_token`/`ERIS_MOBILE_TOKEN`, HTTP answers `initialize`/`tools/list`/`ping` but `tools/call` returns 401.
- **Any code that runs a tool by name asks the gate first**: use `core.agent_architecture._run_tool` or `_permission_denied(name, params)` before `get_tool(name)(...)` (text chat without dispatcher, batch_executor, error_recovery, barrier_engine, specialist agents already do). A dispatcher error never falls back to ungated execution. Direct calls are only for fixed-name read-only actions. Package installs (`autonomy install/auto_repair`) and loosening `permission_policy` are high risk.
- **Merged tools keep their old names** (`core/tool_aliases.py`): `search_info` runs `web_search`, `self_improve` runs `self_modify`, `action_history` runs `flow_recorder` (same function, same declaration) and `memory_search` runs `memory_unified` search (other actions: `memory_consolidation`; it used to answer every search with consolidation status). Old names are not in the registry or declarations, so the model never sees them; the dispatcher and `agent_architecture._run_tool` resolve them before the permission gate, and `tool_registry.get_tool(old)` returns a wrapper. To merge another tool, remove it from both files and add its mapper to `ALIASES`.
- **ERIS changing her own code (`self_modify`, ungated by the owner's choice)**: apply/modify, add_function and add_import need a `reason`, only touch files inside the repo (not `.git`/`.venv`), and are checked before they stay: the file compiles, its module imports in a fresh interpreter, and the tests named after it or importing it (max 15 files, 300 s) fail no more than before the change; otherwise the file is restored at once and the error comes back. `dry_run=true` runs the checks and restores the file. Backups are listed in `memory/self_modify_backups/index.json`, so `rollback` restores the right file. Tests patch `_BASE`, `_CORE`, `_BACKUPS`, `_STATE_FILE`, `_LOG_FILE` to a temp repo.
- **One argument rule for every tool call** (`core/tool_args.build_kwargs`): the chat dispatcher and agent work (`agent_architecture._run_tool`, so agent_loop, MCP, routines) build a tool's arguments the same way from its signature: `parameters` (anywhere in the signature) or `params` gets the dict, a tool without parameters gets nothing, several required named arguments are taken from the dict, `player`/`speak` only when asked for. Tools the dispatcher used to unpack by hand (browser_navigate/search, stt_transcribe, desktop_companion, live_reactions, screen_companion) and the ones that never took a dict (ast_analyze, task_engine, pipecat_voice) have dict wrappers in `core/tool_wrappers.py`; the dispatcher runs the first six without its 60 s cap. `tools/tool_audit.py` uses the same rule. `workflow_engine` only stores and lists steps: `run` says it runs no tool.
- **CI validator**: `python scripts/validate_tools.py` exits 1 on registry/declaration desync or duplicates, and on a tool ERIS created herself that shadows a core tool, points outside `actions/` or has no declaration (a custom declaration with no code is only a warning).
- **Tools ERIS creates herself (`self_extend register/extend`)** live in `actions/custom_registry.json` (name -> module, func) and `actions/custom_tools.json` (declarations), loaded at startup by `tool_registry.install_custom_tools` and `tool_declarations.load_custom_tools`; she never edits `tool_registry.py`, `tool_declarations.py` or `action_imports.py`. Register refuses a core tool's name, a module outside `actions/` and a function that does not exist; `revert` restores both files and drops the tool from the running process.
- **Tool sync is sacred**: after adding/removing tools, edit BOTH `core/tool_registry.py` AND `core/tool_declarations.py`, then verify `len(registry) == len(declarations)` and 0 duplicates. Restart Eris.
- **Gemini limita a 128 function_declarations**: envía subconjunto priorizado ≤120 vía `_gemini_tools()` en `core/gemini_text_chat.py`. No revertir a `TOOL_DECLARATIONS` completo.
- **ARRAY type rejected by Gemini**: use `STRING` with JSON-encoded content in declarations.
- **Ollama tool_calls**: `arguments` arrives as `dict` (not string) — check `isinstance(raw_args, dict)` before `json.loads`.
- **edge-tts `synthesize()` is async**: call with `asyncio.run(...)`.
- **Vosk**: `KaldiRecognizer` takes a `Model` object, not a string path.
- **pycaw**: use `AudioUtilities.GetSpeakers()` → `.EndpointVolume`.
- **weather_report**: requires User-Agent `curl/8.0`.
- **Rutas portables, nunca hardcodeadas**: usar `BASE = Path(__file__).resolve().parent.parent`, env vars `ERIS_WORKSPACE` / `ERIS_OBSIDIAN_VAULT`. Guard `ctypes` tras `if os.name == "nt"`.
- **Deps opcionales = guard TODO**: si un action module importa algo opcional en `try/except ImportError`, ninguna referencia a nivel de módulo puede usar esos nombres fuera del guard. Patrón: guard + `if _OK:`. Ver `actions/spreadsheet_generator.py`.
- **pyautogui/pygetwindow = guard `except Exception`, NO `except ImportError`**: en Wayland sin X11, `import pyautogui` levanta `Xlib.error.XauthError` (no ImportError). Todos los imports de pyautogui/pygetwindow deben quedar en `try/except Exception: X = None`. `core/action_imports.py` es lazy (`_LAZY` + `__getattr__`, PEP 562) con `except Exception:` — no revertir a ImportError.
- **GUI-automation NO funciona en Wayland**: pyautogui/pygetwindow dependen de X11. En Linux quedan degradados, NO crashean.
- **Linux system controls**: `system_volume` → pactl, `window_manager` → hyprctl (Hyprland ≥0.55 `dispatch` es Lua: `hyprctl dispatch 'hl.dsp.focus({ window = "address:0x..." })'` — legacy CRASHEA rc 7), `desktop_notifications` → notify-send, `screen_control` → brightnessctl.
- **Terminal Linux**: `core/shell_session.py` lanza `/bin/bash --norc --noprofile` persistente. `SUDO_ASKPASS=tools/eris_askpass.py` → `sudo` abre diálogo gráfico. Nunca usar `echo "password" | sudo -S`.
- **`_handle_*` legacy eliminados**: tools `translator`, `meeting_transcriber`, `network_monitor`, `quick_actions`, `pdf_editor` ahora delegan a `_generic_dispatch`. No reintroducir imports legacy.
- **7 `None` en venv Linux**: `aprendizaje_videos`, `audio_diagnostic`, `system_status`, `eye_tracking`, `micro_movement`, `task_simplify`, `routine_gamify`. `screen_vision` ya resuelve (usa grim en Wayland).

## Model routing

- **Agent provider order** (`core/agent_architecture.py::_chat`, used by `agent_loop`, the unattended runner and reflection): GPT first when `openai_api_key` and `openai_agent_model` are both set and the call runs inside `agent_work()` (paid, agent work only: `agent_loop` and the steps it delegates; tools a conversation calls, such as verify, search or review, keep the free providers; set up with `python scripts/openai_setup.py`, which checks the key against `/v1/models`, lists the chat models and saves the chosen one; a failed GPT call logs only the HTTP code and falls through) → Gemini with tool calling (walks the `agent` chain of `core/model_config.py`; a model that answers 429 free-tier quota or 404 is skipped for 1 h / 24 h) → OpenRouter → Ollama. The free tier allows about 20 requests/day per model, so a long agent run can exhaust the first model.
- **Tests never change ERIS's real data**: `tests/conftest.py` installs an audit hook for the whole pytest process that raises `PermissionError` on any write, delete, rename or mkdir under `data/`, `memory/`, `config/`, `vault/` or `skills/` (reading stays allowed; `ERIS_TESTS_ALLOW_REAL_DATA=1` turns it off). Most modules swallow the error; a test that needs the file patches the module's path constant to `tmp_path`. `python test_all.py` is a separate script and is not covered.
- **Tests never reach a live model**: `tests/conftest.py` blanks the agent providers (`_gemini_key`, `_openrouter_key`, `_ollama_available`); a test that needs one patches it in.
- **Text chat failover** (`core/gemini_text_chat.py::chat`): Gemini (`model_for_conversation`, then the `chat` chain of `core/model_config.py`: a model answering 429 rests 1 h, 404 a day, `_MODEL_COOLDOWN`; no waiting while another model is left) → OpenRouter → xKiro → Groq → Ollama (`qwen3:8b`, last resort, only if the server answers). A Gemini 429 gets one retry after 2 s and then returns `Error de Gemini: cuota agotada (429)`, so the turn moves to the next provider (it used to wait 30+60+120 s, leaving the cascade voice deaf and silent); Gemini requests time out after 60 s (`_GEMINI_TIMEOUT_MS`). OpenRouter tries `openrouter_model`, then free models (`openrouter_fallback_models`, default `_OPENROUTER_FREE_FALLBACKS` in `core/gemini_text_chat.py`) when a model answers 402 (no credit), 404, 429 or 5xx; the free list changes over time.
- **Ollama options** (`config/api_keys.json`): `ollama_num_ctx` (default 16384), `ollama_temperature` (default 0.3), `ollama_max_tools` (default 40 tools per request).
- **System prompt budget**: `build_system_prompt(host, max_chars=)` keeps the context blocks (memory, digest, relationship) and fills the rest with whole prompt sections picked in `core/prompts/PRIORITY.txt` order (identity, veracity, tool rules, voice, humor and personality first; reference catalogs last), kept in `ORDER.txt` order and never cut mid-section. Live uses `MAX_SYSTEM_CHARS` (30,000: Gemini Live stops answering over ~40K); the text chat uses `TEXT_SYSTEM_CHARS` (60,000). A new section goes in both `ORDER.txt` and `PRIORITY.txt`.
- **Text system prompt**: `GeminiTextChat.refresh_system_prompt()` reuses `core/context_builder.build_system_prompt` (same as Live). GUI refreshes it every 5 min; Ollama/Groq get `prompt_compact.txt` + the context head.
- **Tool offering**: core tools (incl. `agent_loop`) + lexical relevance ranking (`_rank_tools`) + keyword domains, cap 120 (cloud) / `ollama_max_tools` (Ollama).
- **TTS**: audio nativo de Gemini Live (`tts_backend: "gemini"`). Fallback local: `edge` (`es-AR-TomasNeural`).
- **Config**: `config/api_keys.json`

## Ollama

- Exe: `C:\Users\danie\AppData\Local\Programs\Ollama\ollama.exe` (0.40.25, installed 2026-12-21 with the signed installer from ollama.com; no winget on this PC; its tray app starts at login)
- Pulled: `qwen3-vl:4b-instruct` (local vision, below). `qwen3:8b` is not pulled.
- Models: `qwen3:8b` (primary, 37-66 tok/s), `qwen3:14b` (slow, ~10 tok/s)
- Start: `ollama serve`

## Testing

`test_all.py` verifica: tool registry (557), declarations (557), sync, sin duplicados, core modules, agents, NeuroSpheres, CLI, action imports, data files, knowledge, Python env, compile check, BOM check, GUI window, sesión summaries, rutinas, cerebro, vida interior, relaciones, mundo nuevo I/II.

### Commands

- **Run full test suite**: `python test_all.py`
- **Run single test**: `python -m pytest tests/test_neurospheres.py -x`
- **Compile check single file**: `python -m py_compile <file>.py`

### Linux dev setup

- **Venv**: `.venv-linux` (NOT `.venv`) — activate with `source .venv-linux/bin/activate`
- **Entrypoint**: `python main.py` (GUI) or `./run_linux.sh`
- **System packages**: `portaudio`, `pipewire-pulse`, `espeak-ng`, `brightnessctl`, `grim`, `nmcli`, `rfkill`, `libnotify`, `wireplumber`, `hyprland` (install via `pacman -S`)
- **API server ports**: 8080 (REST API + web dashboard), 8765 (health + mobile_server `/chat`), 8888 (web dashboard)

### Verificación de voz/audio (Linux)

- `sounddevice` + `numpy` deben estar en `.venv-linux`. Instalar: `.venv-linux/bin/pip install sounddevice numpy`
- Reproduce audio vía `pacat`: `ps aux | grep pacat` → debe ver `pacat --rate=24000 --format=S16LE --channels=1`
- Test voz sin GUI: `curl -X POST http://127.0.0.1:8765/chat -H "Content-Type: application/json" -d '{"text":"Hola Eris, habla algo"}'`
- Probar TTS local: `.venv-linux/bin/python -c "from core.tts_engine import synthesize; import asyncio; pcm=asyncio.run(synthesize('Hola', backend='kokoro')); print(len(pcm) if pcm else 'empty')"`

## Avatar VRM 3D (flotante, Eris.vrm)

- El modelo 3D NO va en la ventana principal. Solo el orbe flotante se conmuta a "Modelo 3D (VRM)" desde Ajustes → combo "Flotante" (`floating_visual`, default `orb`).
- **VrmAvatar** (`ui.py:2441`): ventana 340×480 frameless, transparente, carga `assets/vrm/viewer.html` servido por `core/vrm_server.py`.
- **BUG ABIERTO**: el avatar carga pero NO se ve en Linux/Wayland. Debug: servir `assets/vrm/` con `python -m http.server`.
- **GPU**: `core/gpu_config.py` debe correr ANTES de crear QApplication. En Linux fuerza `QSG_RHI_BACKEND=software` + flags Chromium. NO usar `opengl`/d3d11 en Linux.

---

## Nuevas capacidades implementadas (Fases 5-6)

### Permisos granulares (`core/permission_modes.py`)
- **NORMAL**: cada tool de riesgo medio/alto pregunta al usuario
- **AUTO**: el sistema decide automáticamente usando reglas predefinidas
- **YOLO**: permite ejecutar herramientas de riesgo medio/alto sin preguntar, pero respeta guardias de seguridad destructivas

```python
from core.permission_modes import PermissionMode, PermissionGate
gate = PermissionGate(mode=PermissionMode.AUTO)
allowed = gate.check(tool_name="shell_session", parameters={...})
```

### Model Profiles con fallback automático
```python
from core.model_profiles import ModelProfile, ModelProfileManager
manager = ModelProfileManager()
manager.register_profile("chat_fast", ["qwen3:8b", "gemini-2.5-flash"])
best = manager.select_model(capabilities=["tools"], max_cost=0.001, language="es")
```

### Audio Notifications
```python
from core.audio_notifications import AudioNotifier, RedactionMode
notifier = AudioNotifier()
notifier.notify("task_completed", "Tarea completada")
```

### Background Jobs
```python
from core.background_jobs import BackgroundJobManager, BackgroundJob
manager = BackgroundJobManager()
job_id = manager.start_job("mi_tarea", mi_funcion, arg1, arg2)
result = manager.get_job_result(job_id)
```

### Workspace Changes (Gentle Changes)
```python
from core.workspace_changes import WorkspaceChangeTracker
tracker = WorkspaceChangeTracker()
changes = tracker.get_changes()
```

### Session Tracker (Gentle Tower)
```python
from core.workspace_tracker import SessionTracker
tracker = SessionTracker()
tracker.register_session("agente_1", "investigación", "web_search")
```

---

## Quick Reference

| Command | Description |
|---------|-------------|
| `python main.py` | GUI completa (PyQt6) |
| `.venv\Scripts\python.exe main.py` | Windows |
| `python test_all.py` | Suite completa (≈177 PASS / 0 FAIL / 1–2 WARN) |
| `python -m pytest tests/test_neurospheres.py -x` | Test unitario |
| `python -m py_compile <file>.py` | Compile check |
| `python scripts/ci_seed.py` | Sembrar datos de prueba |
| `python scripts/metrics_ssot.py` | Métricas SSOT |

---

## Comandos útiles

```bash
# Linux setup
./run_linux.sh  # crea .venv-linux, instala deps, arranca

# Windows
.venv\Scripts\python.exe main.py

# Test suite completa
python test_all.py

# Tests unitarios
python -m pytest tests/test_neurospheres.py -x

# Compile check
python -m py_compile core/tts_engine.py

# Lint
ruff check .
ruff check --fix .

# Formatear
black .
isort .
```

---

## Variables de entorno críticas

```bash
# Windows
set PYTHONIOENCODING=utf-8

# Linux
export PYTHONIOENCODING=utf-8
export PYTHONPATH=/path/to/ERIS-NEW

# Ollama
export OLLAMA_HOST=http://localhost:11434
# Models: qwen3:8b (primary), qwen3:14b (slow)

```

---

## Reglas de oro

1. **Tool sync es sagrado**: tras añadir/quitar tools, editar AMBOS `core/tool_registry.py` Y `core/tool_declarations.py`, luego verificar `len(registry) == len(declarations)` y 0 duplicados.
2. **Gemini limita a 128 function_declarations**: envía subconjunto priorizado ≤120 vía `_gemini_tools()` en `core/gemini_text_chat.py`. No revertir a `TOOL_DECLARATIONS` completo.
3. **config/api_keys.json**: UTF-8 sin BOM. BOM → crash on load.
4. **ARRAY type rejected by Gemini**: use `STRING` with JSON-encoded content in declarations.
5. **Ollama tool_calls**: `arguments` arrives as `dict` (not string) — check `isinstance(raw_args, dict)` before `json.loads`.
6. **edge-tts `synthesize()` is async**: call with `asyncio.run(...)`.
7. **Vosk**: `KaldiRecognizer` takes a `Model` object, not a string path.
8. **pycaw**: use `AudioUtilities.GetSpeakers()` → `.EndpointVolume`.
9. **weather_report**: requires User-Agent `curl/8.0`.
10. **Rutas portables, nunca hardcodeadas**: usar `BASE = Path(__file__).resolve().parent.parent`, env vars `ERIS_WORKSPACE` / `ERIS_OBSIDIAN_VAULT`. Guard `ctypes` tras `if os.name == "nt"`.

---

## Tests

```bash
# Suite completa
python test_all.py
# ≈177 PASS / 0 FAIL / 1–2 WARN (GUI window / neuro nodes)

# Tests unitarios
python -m pytest tests/test_neurospheres.py -x

# Compile check
python -m py_compile core/tts_engine.py
```

---

## Última actualización

**2026-12-12** — Conteos verificados por comando (553 tools, main.py 5340, ui.py 4769, prompt.txt 2287, actions 320); el agente usa Gemini con herramientas; sin BOM en el código.
**2026-12-03** — Conteos reales verificados (527 tools; main.py 5174, ui.py 4053, prompt.txt 2258, knowledge 81); intérprete `.venv` = Python 3.12.10; TTS activo = Gemini Live nativo (fallback `edge`). Añadidos gotchas de `.venv/` y del single-instance roto.
**2026-12-02** — Limpieza de líneas duplicadas en este archivo y fix de la colisión `core/telemetry.py` vs `core/telemetry/` que rompía `import core`.
**2026-11-28** — Fase 6 completada: Seguridad avanzada, Sesiones, Operadores, Skills, STT, System, Templates, Sandbox, Sessions, Analytics, Video Editing.

---

> **Nota**: Este archivo se actualiza automáticamente tras cada implementación significativa. Última actualización: 2026-12-12.