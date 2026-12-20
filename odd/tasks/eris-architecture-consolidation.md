Objective: Consolidate ERIS 4.0.1 architecture incrementally (test hygiene, dead code pruning, ui.py -> gui/widgets/, ErisLive -> core/runtime/, 561-tool consolidation + single-source generator, modular prompts, core/ domain layout).
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Test runner: pytest (QT_QPA_PLATFORM=offscreen) + python test_all.py

## Specs

- S1 Fix `pytest` full collection (`tests/test_ide_full.py` crashes collection with hardcoded `D:/Eris_Source` and `/home/soul/ERIS-NEW/TestErrores.cs`).
- S2 Remove verified dead code (`core/prompt/` with 0 external callers, stray root scripts `test_eris_start2.py`, `test_eris_start3.py`, `TestErrores.cs`); keep personal/unconfirmed tracked folders (`Desktop/`, `Documents/`, `CalculadoraEris/`, `src_clean/`, `backups/`) untouched until owner decides.
- S3 Finish `ui.py` -> `gui/widgets/` extraction: eliminate ~2,900L of shadowed duplicate classes (`ui.py:285-3189`), move remaining inline window/chrome classes to `gui/widgets/`, preserve all `from ui import ...` contracts.
- S4 Decompose `ErisLive` (`main.py:618-5230`) into `core/runtime/` (`daemon_launcher.py`, `live_audio.py`, `proactive_loops.py`, `text_router.py`) in incremental slices, reduce `main.py` below 800 lines, and preserve its `ErisLive`/entrypoint compatibility (`main_server.py`, `run.py`, `tests/test_cascade_voice.py`).
- S5 Align active tool parameters (`tools/tool_audit.py`) and consolidate redundant tool clusters behind `ToolDispatcher` aliases without breaking legacy callers or `PermissionGate`.
- S6 Build single-source-of-truth generator (`scripts/build_tools.py`) for `core/tool_declarations.py` and `core/tool_registry.py`, and remove fragile text-splicing from `actions/self_extend.py`.
- S7 Add profile-aware section loading in `core/prompts/` + `core/prompt_loader.py` while keeping `core/prompt.txt` compatible.
- S8 Reorganize `core/` top-level modules (305 `.py`) into existing domain subpackages with compatibility shims and update `AGENTS.md`.

## Tasks

- T1 S1 Convert `tests/test_ide_full.py` into isolated `pytest` tests (`tmp_path` + `monkeypatch`). Route: inline. — done (`f50f061d`, Risk: none; `pytest tests/test_ide_full.py` 4 passed; `pytest --collect-only` 1838 collected, 0 errors)
- T2 S2 Remove dead `core/prompt/` package and stray root scripts (`test_eris_start2.py`, `test_eris_start3.py`, `TestErrores.cs`). Route: inline. — done (`0217e926`, Risk: none; `test_all.py` 178 PASS/0 FAIL/2 WARN, `validate_tools.py` 561==561, `pytest` prompt+IDE 11 passed)
- T3 S3 Sync deltas to `gui/widgets/` and strip shadowed/inline duplicates from `ui.py`. Route: inline. — done (`31c41ee0`; Risk: none; full pytest 1837 passed / 1 skipped; `test_all.py` 178 PASS / 0 FAIL / 2 WARN; `validate_tools.py` 561==561)
- T4 S4 Extract all `ErisLive` responsibilities into `core/runtime/` in slices and reduce `main.py` below 800 lines. Route: inline. — blocked (proposed design not approved; no implementation started; Risk: item 4, startup/thread ordering)
- T5 S5 Fix `tool_audit.py` mismatches and consolidate redundant tool families with dispatcher aliases. Route: inline. — pending
- T6 S6 Create `scripts/build_tools.py` SSOT generator and remove `actions/self_extend.py` source splicing. Route: inline. — pending
- T7 S7 Implement profile-based filtering in `core/prompts/` and `core/prompt_loader.py`. Route: inline. — pending
- T8 S8 Group `core/` top-level modules into domain subpackages and refresh `AGENTS.md`. Route: inline. — pending

## Log

- L1 2026-12-17 User (verbatim): "realiza un plan detallado decada cosas una ves terminado el plan comienzas a trabajar"
- L2 2026-12-17 Baseline verified before edits: `python test_all.py` PASS 178 / FAIL 0 / WARN 2; `scripts/validate_tools.py` OK (561==561); `pytest --collect-only` 1834 tests collected, 1 error (`tests/test_ide_full.py`); `ui.py:4873-4916` already re-exports 9 `gui/widgets/` modules shadowing `L285-3189`; `core/prompt/` has 0 external callers; `core/tool_declarations.py` (8725L) has no generator despite `# Auto-generated` header; `ErisLive` in `main.py` spans `L618-5230` (4612L).
- L3 2026-12-17 T1 (`f50f061d`) and T2 (`0217e926`) done on `feature/eris-architecture-consolidation`. Verified: `pytest --collect-only` 1838 collected (0 errors), `pytest tests/test_ide_full.py tests/test_prompt_loader.py tests/test_text_system_prompt.py` 11 passed, `scripts/validate_tools.py` 561==561, `test_all.py` 178 PASS / 0 FAIL / 2 WARN. Next: T3 (`ui.py` -> `gui/widgets/`) and owner decision on tracked `Desktop/`, `Documents/`, `CalculadoraEris/`, `src_clean/`, `backups/`.
- L4 2026-12-17 T3 resumed after the prior session left only untracked `gui/window_geometry.py`; current `ui.py` already contains the committed 3a cleanup (`e7f73359`) but still owns window chrome and geometry tracking. Baseline UI regression command: 72 passed. Preserve the current unrelated worktree changes. Engram mirror pending: save was rejected because multiple active runtime sessions match this project; no session ID was available to disambiguate.
- L5 2026-12-17 T3 implementation verified: `ui.py` is a 38-line compatibility facade; chrome, geometry, `MainWindow`, and `ErisUI` live in canonical modules; `gui.*` wrappers import those modules directly to avoid an import cycle. Moved class ASTs match the pre-change source; shared theme data matches the original values. Updated the voice-clone settings test to inspect `gui/widgets/settings.py` (the base `ui.py` already lacked that source after 3a), and geometry tests now patch their canonical module. Checks: full pytest 1837 passed / 1 skipped / 2 warnings; `test_all.py` 178 PASS / 0 FAIL / 2 WARN; `validate_tools.py` 561==561, 0 duplicates; py_compile and scoped whitespace checks passed. Risk: none. Work-unit commit: `31c41ee0`. Engram mirror remains pending because multiple active runtime sessions match the project and no authoritative session ID was available.
- L6 2026-12-17 User decision (verbatim): "Mantener <800 líneas y ampliar T4 en slices". The named T4 ranges cover 3,385 of 5,551 lines in `main.py`, leaving 2,166 lines outside them; broaden T4 to cover the remaining runtime and application-entrypoint responsibilities while retaining compatibility. The detailed slice design is recorded in `docs/superpowers/plans/2026-12-17-eris-architecture-consolidation.md`; obtain approval before implementation.
- L7 2026-12-17 User did not approve the proposed T4 design (answer: `false`). No implementation started; T4 is blocked pending design changes/approval.
