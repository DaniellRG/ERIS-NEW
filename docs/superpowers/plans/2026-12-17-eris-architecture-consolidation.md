# ERIS Architecture Consolidation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate ERIS 4.0.1 into maintainable module boundaries by fixing the broken test gate, removing dead/shadowed code, finishing the `ui.py` -> `gui/widgets/` extraction, decomposing `ErisLive` in `main.py`, pruning/consolidating overlapping tools, automating tool declaration generation, modularizing `core/prompts/`, and organizing `core/` by domain.

**Architecture:** Incremental boundary consolidation on branch `feature/eris-architecture-consolidation` with zero big-bang rewrites. Each slice preserves public entrypoints (`main.py`, `ui.py`, `eris_cli.py`, `main_server.py`) and existing test imports via thin re-export facades until all callers migrate, gated at every step by `pytest`, `scripts/validate_tools.py`, and `python test_all.py`.

**Tech Stack:** Python 3.12.10 (`.venv`), PyQt6 (`QT_QPA_PLATFORM=offscreen` in tests), pytest, `tools/tool_audit.py`, `scripts/validate_tools.py`, `scripts/metrics_ssot.py`.

## Global Constraints

- `config/api_keys.json` must remain UTF-8 without BOM.
- Tool sync is strict: `len(core.tool_registry._TOOLS) == len(core.tool_declarations.TOOL_DECLARATIONS)` with 0 duplicates (`scripts/validate_tools.py` exit 0).
- Gemini declaration limit: `LIVE_TOOL_DECLARATIONS` and `_gemini_tools()` in `core/gemini_text_chat.py` cap at <= 120 declarations (`_GEMINI_TOOL_CAP = 120`), excluding `google*`, `_*`, `reset`, `default` names.
- Never commit `.venv/`, runtime secrets, or personal user files (`Desktop/`, `Documents/Historia_Simon_Bolivar.docx`, `backups/`) without explicit owner confirmation.
- Windows console is cp1252: set `PYTHONIOENCODING=utf-8` when running suites; keep `ctypes` guarded under `os.name == "nt"` and `pygetwindow`/`pyautogui` under `except Exception`.
- Preserve backwards-compatible imports (`from ui import ...`, `from main import ErisLive`, `main_server.py`, `run.py`) through explicit facade re-exports.

## Review Focus

- `tests/test_ide_full.py` previously crashed `pytest --collect-only` due to hardcoded `D:/Eris_Source` and `/home/soul/ERIS-NEW/TestErrores.cs` at module import time; verify `pytest --collect-only` exits 0 with 0 errors.
- `ui.py:4873-4916` currently re-exports 9 `gui/widgets/` modules that shadow inline classes (`L285-3189`), while recent commits (`77568c6c`, `cd5c161e`, `f7dabe8b`) edited `ui.py` (`MainWindow`, `_QuickMessage`) directly instead of `gui/widgets/main_window.py`; diff before deleting anything in `ui.py` so zero recent behavior is lost.
- `main_server.py:92-93, 167-168` mutates `main._ws_broadcast_audio` and instantiates `ErisLive` and `ErisUI` directly; preserve those attributes on the extracted facade.
- `actions/self_extend.py:85-137` splices text into `tool_registry.py`, `action_imports.py`, and `tool_declarations.py`; keep runtime custom tools (`actions/custom/`, `actions/custom_tools.json`) working when migrating to generated declarations.
- Never drop or alter `PermissionGate` fail-closed checks (`_RISKY_TOOLS`, `core/agent_architecture.py::_run_tool`, `core/standing_permissions.py`) during tool consolidation or `ErisLive` extraction.

---

### Task 1: Fix `pytest` Full Collection & Baseline Test Gate

**Files:**
- Modify: `tests/test_ide_full.py`
- Test: `tests/test_ide_full.py`

**Interfaces:**
- Consumes: `actions.ide_integration` (`detect_active_ide`, `ide_integration`)
- Produces: Clean `pytest` collection across all `tests/` (`0 errors` in `pytest --collect-only`)

- [ ] **Step 1: Verify RED baseline**
  Run: `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --collect-only -q`
  Expected: `ERROR tests/test_ide_full.py - FileNotFoundError`

- [ ] **Step 2: Convert `tests/test_ide_full.py` to isolated `pytest` tests**
  Replace top-level side-effect script and hardcoded `D:/Eris_Source` / `/home/soul/ERIS-NEW/TestErrores.cs` paths with pytest functions (`test_ide_read_with_stubbed_window`, `test_ide_edit_find_replace`, `test_ide_edit_line`, `test_ide_edit_lines`) using `tmp_path` and `monkeypatch` without touching real disk files or OS windows.

- [ ] **Step 3: Run targeted test and full collection**
  Run: `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest tests/test_ide_full.py -v`
  Run: `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --collect-only -q`
  Expected: `4 passed`, `0 errors` in collection.

- [ ] **Step 4: Commit**
  ```bash
  git add tests/test_ide_full.py
  git commit -m "test(ide): convert test_ide_full into isolated pytest cases"
  ```

---

### Task 2: Repo Hygiene & Dead Code Removal (`core/prompt/` + Stray Root Scripts)

**Files:**
- Remove: `core/prompt/__init__.py`, `core/prompt/builder.py`, `core/prompt/time_context.py`
- Remove: `test_eris_start2.py`, `test_eris_start3.py`, `TestErrores.cs` (only after verifying zero references in `tests/` and `core/`)
- Modify: `.gitignore` (if stray patterns need guarding)
- Flag for owner decision (do NOT delete autonomously): tracked `Desktop/`, `Documents/Historia_Simon_Bolivar.docx`, `CalculadoraEris/`, `src_clean/`, `backups/`

**Interfaces:**
- Consumes: `core/prompt_loader.py` + `core/prompts/` (verified active SSOT)
- Produces: Single prompt source of truth (`core/prompts/` -> `core/prompt.txt`)

- [ ] **Step 1: Verify zero callers of `core.prompt` and stray scripts**
  Run grep/search across `*.py` confirming 0 imports of `core.prompt`, `PromptBuilder`, `test_eris_start2`, `test_eris_start3`, `TestErrores.cs`.

- [ ] **Step 2: Remove dead `core/prompt/` package and stray root test scripts**
  Keep `core/prompts/` intact (`build.py`, `ORDER.txt`, `00..61*.md`).

- [ ] **Step 3: Verify `core/prompt_loader.py`, `test_all.py`, and `pytest` collection**
  Run: `$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python.exe test_all.py`
  Run: `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest -q tests/test_prompt_loader.py` (or relevant prompt tests)
  Expected: `FAIL: 0`, `0` import errors.

- [ ] **Step 4: Commit**
  ```bash
  git add -u core/prompt test_eris_start2.py test_eris_start3.py TestErrores.cs
  git commit -m "chore(cleanup): remove unused core/prompt package and stray root scripts"
  ```

---

### Task 3: Complete `ui.py` -> `gui/widgets/` Extraction (Eliminate ~2,900 Lines of Shadowed Duplicates)

**Files:**
- Modify: `ui.py`
- Modify (sync deltas before deleting from `ui.py`): `gui/widgets/main_window.py`, `gui/widgets/eris_ui.py`, `gui/widgets/chrome.py` (new: `_QuickMessage`, `_FloatingTerminal`, `_SnapHint`, `_SubtitleLabel`, `_WindowTitleBar`), `gui/widgets/floating.py`, `gui/widgets/orb.py`
- Test: `tests/test_floating_orb_petals.py`, `tests/test_quick_message.py`, `tests/test_settings_dialog.py`, `tests/test_title_bar.py`, `tests/test_window_geometry.py`, `tests/test_edge_cursor.py`

**Interfaces:**
- Produces: `ui.py` (<250L) re-exporting all public & test-imported symbols (`C`, `ErisUI`, `MainWindow`, `SettingsDialog`, `FloatingOrb`, `ParticleOrb`, `VrmAvatar`, `OptionDialog`, `_QuickMessage`, `_FloatingTerminal`, `_WindowTitleBar`, `_SubtitleLabel`, `_default_window_geometry`, `_clamp_window_geometry`, `_snap_target_for_rect`, etc.).

- [ ] **Step 1: Diff shadowed classes (`ui.py:285-3189`) against `gui/widgets/*.py`**
  Confirm whether any recent edits in `ui.py:285-3189` (e.g., `FloatingOrb`, `ParticleOrb`, `SettingsDialog`) were omitted from `gui/widgets/` and port any missing deltas to `gui/widgets/`.

- [ ] **Step 2: Remove shadowed duplicate classes from `ui.py:285-3189` (Slice 3a)**
  Keep `ui.py:4873-4916` re-exports intact and run all UI pytest suites (`QT_QPA_PLATFORM=offscreen`).

- [ ] **Step 3: Extract remaining inline chrome/window classes (`ui.py:3191-4870`) to `gui/widgets/` (Slice 3b)**
  - Move `_QuickMessage`, `_FloatingTerminal`, `_SnapHint`, `_SubtitleLabel`, `_WindowTitleBar` to `gui/widgets/chrome.py`.
  - Reconcile `ui.py`'s `MainWindow` + `ErisUI` (including recent `_quick_msg` / petal / tray changes) into `gui/widgets/main_window.py` and `gui/widgets/eris_ui.py`.
  - Re-export all moved symbols from `ui.py`.

- [ ] **Step 4: Verify all UI tests and `main_server.py` / `main.py` imports**
  Run: `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest tests/test_floating_orb_petals.py tests/test_quick_message.py tests/test_settings_dialog.py tests/test_title_bar.py tests/test_window_geometry.py tests/test_edge_cursor.py -v`
  Expected: All PASS.

- [ ] **Step 5: Commit in 2 clean slices (`3a` shadowed removal, `3b` chrome/window extraction)**

---

### Task 4: Decompose `ErisLive` in `main.py` Into `core/runtime/` Services

**Files:**
- Create: `core/runtime/__init__.py`, `core/runtime/eris_live.py`, `core/runtime/daemon_launcher.py`, `core/runtime/live_audio.py`, `core/runtime/proactive_loops.py`, `core/runtime/text_router.py`
- Modify: `main.py` (shrink from 5,551L to <800L compatibility facade), `core/app.py` (own application startup wiring while preserving lazy UI imports)
- Test: `tests/test_cascade_voice.py`, `tests/test_game_mode.py`, `tests/test_runtime_decomposition.py` (new unit tests for extracted modules)

**Interfaces:**
- Consumes: `core.controller.Controller`, `core.cascade_voice`, `core.gemini_text_chat`, `core.tool_dispatcher.ToolDispatcher`, `ui.ErisUI`
- Produces: `main.ErisLive`, `main.main`, and the `ErisLive` attributes/methods used by `main_server.py` (`_ws_broadcast_audio`, `_open_wake_gate`, `run`, `speak`, `_cascade_*`) remain compatible.

**Approaches considered:**
- Keep only the four originally named line ranges: least movement, but they cover 3,385 of 5,551 lines and cannot meet the `<800L` target.
- Extract all remaining runtime responsibilities and application startup in staged slices, with `main.py` re-exporting the established entrypoints: more work and concurrency-sensitive, but preserves the agreed size target without a one-shot rewrite. **Selected by the user.**

**Design:**
- `core/runtime/eris_live.py` owns the `ErisLive` runtime class; `main.py` re-exports it so imports from `main` and the existing server entrypoint continue to work.
- Keep shared runtime state on the `ErisLive` instance and split behavior into focused mixins in `live_audio.py`, `proactive_loops.py`, and `text_router.py`. This preserves existing bound methods and attribute access while moving implementation to its owning module.
- `daemon_launcher.py` owns idempotent, failure-isolated startup of optional background services and their shutdown events. Preserve the current startup order and service-specific guards; do not silently make one service failure block unrelated services.
- Move GUI/process startup from `main.py` into `core/app.py`, keeping UI imports lazy and GPU configuration before QApplication creation. Keep `main.py` as the compatibility entrypoint and retain only legacy aliases that have real callers.
- Move residual `ErisLive` methods and module-level helpers into the four owning runtime modules as needed; do not leave a second large implementation in `main.py`. Reuse `core.controller.Controller` for behavior it already owns.
- Implement in reviewable slices: launcher tests and extraction; live audio; proactive loops; text routing; residual runtime methods and application entrypoint. Keep T4 open until `main.py` is below 800 lines and compatibility checks pass.

**Acceptance and checks:**
- `main.py` is under 800 lines.
- `main.ErisLive`, `main.main`, `main_server.py`, and `run.py` retain their existing import/entrypoint behavior.
- `DaemonLauncher` tests prove idempotency and isolation when an optional service fails.
- Preserve cascade-before-Gemini selection, game-mode voice behavior, and existing `ErisLive` caller behavior.
- Run focused tests for each slice; at T4 closure run `pytest`, `python test_all.py`, tool validation, compile checks, and import checks for both entrypoints.

- [ ] **Step 1: Write unit tests for `DaemonLauncher` idempotency and failure isolation**
  Verify each daemon thread/server starts safely in isolation without requiring live Gemini/Discord/Telegram connections.

- [ ] **Step 2: Extract `core/runtime/daemon_launcher.py` (`main.py:688-1112`)**
  Consolidate the 20+ inline `threading.Thread` / server startups from `ErisLive.__init__` into a declarative service starter with clean shutdown events.

- [ ] **Step 3: Extract `core/runtime/live_audio.py` (`main.py:3486-4645`)**
  Move Gemini Live session config, `_listen_audio`, `_receive_audio`, `_play_audio`, `_drain_audio_queue`, `_resample_out_audio`.

- [ ] **Step 4: Extract `core/runtime/proactive_loops.py` (`main.py:1416-1673, 2742-3470`)**
  Move proactive observation, reminders, cognitive/autonomy cycles, sub-agent/routine loops, wiring into existing `core/controller.Controller`.

- [ ] **Step 5: Extract `core/runtime/text_router.py` (`main.py:1726-2538`)**
  Move `_on_text_command`, `_fire_phrase_triggers`, `_process_*_file`, `_run_agent_handoff`, `_gemini_get_response`.

- [ ] **Step 6: Verify `test_cascade_voice.py`, `test_game_mode.py`, `test_all.py`, and `main_server.py` import check**
  Commit one slice per extracted module (~200-400 lines per commit).

- [ ] **Step 7: Extract residual runtime behavior and entrypoint wiring**
  Inventory methods outside the original ranges, move each to its owning runtime mixin, and relocate GUI/process startup to `core/app.py`. Keep compatibility aliases in `main.py`; do not close T4 until the facade is below 800 lines.

---

### Task 5: Audit, Align & Consolidate the 561 Tools

**Files:**
- Modify: `core/tool_registry.py`, `core/tool_declarations.py`, `core/tool_dispatcher.py`, `core/gemini_text_chat.py` (`_CORE_TOOLS`, `_TOOL_DOMAIN_MAP`, `_GEMINI_PRIORITY_TOOLS`), `actions/*.py` (consolidated targets)
- Test: `scripts/validate_tools.py`, `tools/tool_audit.py`, `tests/test_tool_consolidation.py`

**Interfaces:**
- Consumes: `tools/tool_audit.py` alignment diagnostics + `ToolDispatcher.execute`
- Produces: Consolidated domain tools with backwards-compatible dispatcher aliases for deprecated names.

- [ ] **Step 1: Fix active tool signature/parameter mismatches reported by `tools/tool_audit.py`**
  Prioritize actively used tools (`code_graph`, `code_guard`, `computer_use`, `browser_cdp`, `code_sandbox`, `code_patcher`, etc.) and write unit tests pinning each fixed parameter key.

- [ ] **Step 2: Consolidate redundant tool families behind dispatcher aliases**
  - Curiosity cluster (`curiosity_fact`, `curiosity_fun`, `curiosity_joke`, `curiosity_trending` -> `curiosity_engine` actions).
  - Web framework designers (`react_designer`, `angular_designer`, `vue_designer`, `next_designer` -> `web_designer(framework=...)`).
  - Browser cluster (`browser_auto`, `smart_browser`, `web_scraper` -> `browser_unified` per its own docstring).
  - Window/App/Memory overlaps audited one family at a time with `ToolDispatcher` alias forwarding before removing redundant declarations from `_TOOLS` and `TOOL_DECLARATIONS`.

- [ ] **Step 3: Verify `scripts/validate_tools.py`, `test_all.py`, and `_gemini_tools()` domain maps**
  Commit per consolidated family.

---

### Task 6: Single-Source-of-Truth Tool Generator (`scripts/build_tools.py`)

**Files:**
- Create: `core/tools_manifest/` (domain manifests or `@tool_spec` metadata) and `scripts/build_tools.py`
- Modify: `core/tool_declarations.py` (truly generated!), `core/tool_registry.py`, `actions/self_extend.py` (remove fragile source-code text splicing), `scripts/validate_tools.py` (`--check-generated`)
- Test: `tests/test_build_tools.py`, `scripts/validate_tools.py`

- [ ] **Step 1: Write failing test verifying deterministic generation of `TOOL_DECLARATIONS`, `LIVE_TOOL_DECLARATIONS`, and `_TOOLS`**
  Pin Gemini constraints (`len(LIVE_TOOL_DECLARATIONS)` rules, no `google*`/`_*`/`reset`/`default` names, no `ARRAY` types).

- [ ] **Step 2: Implement `scripts/build_tools.py` and migrate declarations out of manual 8,725-line edits**

- [ ] **Step 3: Update `actions/self_extend.py` to write `actions/custom/` + `actions/custom_tools.json` only**
  Stop text-splicing `core/tool_registry.py`, `core/action_imports.py`, and `core/tool_declarations.py` at runtime.

- [ ] **Step 4: Run `scripts/validate_tools.py`, `pytest`, and commit**

---

### Task 7: Profile-Aware Modular Prompts (`core/prompts/`)

**Files:**
- Modify: `core/prompts/ORDER.txt` (or add `core/prompts/profiles.json`), `core/prompts/build.py`, `core/prompt_loader.py`, `core/context_builder.py`
- Test: `tests/test_prompt_profiles.py`

- [ ] **Step 1: Classify the 61 `core/prompts/*.md` sections by profile (`base`, `voice_live`, `text_chat`, `agent_loop`, `channel_minimal`)**
  Verify byte-identical full build remains available in `core/prompt.txt`.

- [ ] **Step 2: Implement profile filtering in `core/prompt_loader.py` & wire into `core/context_builder.py`**
  Reduces unnecessary tool/persona prompt bloat for constrained contexts (Ollama `prompt_compact`, Telegram/Discord, `agent_loop`).

- [ ] **Step 3: Verify `test_all.py` and `tests/test_prompt_profiles.py`, commit**

---

### Task 8: Organize `core/` (305 Flat `.py` Files) Into Domain Subpackages

**Files:**
- Move/re-organize within existing subpackages (`core/memory/`, `core/security/`, `core/speech/`, `core/learning/`, `core/channels/`, `core/workflow/`, `core/lab/`)
- Temporary compatibility shims at `core/<old>.py` (or batch import migration) + remove verified runtime-orphan modules (`audio_notifications`, `background_jobs`, `loop_guard`, `model_profiles`, `tool_annotations`, `tool_resolver`, `workspace_changes`, `workspace_tracker` — only after confirming test/feature intent with owner)
- Test: Full `pytest` + `python test_all.py`

- [ ] **Step 1: Migrate one domain cluster per commit (starting with `lab/` and `speech/`)**
  Preserve imports via thin shims until all callers (`actions/`, `tests/`, `main.py`) are updated.

- [ ] **Step 2: Update `AGENTS.md` and `scripts/metrics_ssot.py` baseline after consolidation**
