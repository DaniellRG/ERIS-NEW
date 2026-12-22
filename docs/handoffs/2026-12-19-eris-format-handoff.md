# ERIS format handoff

Date: 2026-12-19

## Purpose

This file preserves the implementation state before formatting the PC.
It is not a list of instructions for the next session; it is the resume point
for `feature/eris-architecture-consolidation`.

## Repository state

- Remote: `https://github.com/DaniellRG/ERIS-NEW.git`
- Active branch: `feature/eris-architecture-consolidation`
- Branch status: local-only until this handoff is pushed
- Main remote head observed before publishing: `c3a8467297124a6eace2e47b85b3725d8392bc6d`
- T1-T3 commits are the validated local architecture work units:
  - `f50f061d` — isolate `test_ide_full.py` pytest collection
  - `0217e926` — remove verified dead prompt package and stray scripts
  - `31c41ee0` — finish the `ui.py` compatibility facade and GUI module extraction
  - `f8737584` — record T3 completion in the ODD task document

T1-T3 have no source behavior changes beyond test isolation, dead-code removal,
and the UI module extraction.

## Verified state

The T3 implementation was verified with:

- Full pytest: 1837 passed, 1 skipped, 2 warnings
- `python test_all.py`: 178 PASS, 0 FAIL, 2 WARN
- Tool validation: 561 registry entries equal 561 declarations, 0 duplicates
- `ui.py`: compatibility facade of 38 lines
- Canonical GUI modules: `gui/widgets/chrome.py`,
  `gui/widgets/main_window.py`, `gui/widgets/eris_ui.py`, and
  `gui/window_geometry.py`

## Current architecture plan

The complete plan is in:

- `odd/tasks/eris-architecture-consolidation.md`
- `docs/superpowers/plans/2026-12-17-eris-architecture-consolidation.md`

Task state:

- T1: done
- T2: done
- T3: done
- T4: blocked awaiting design approval
- T5: pending
- T6: pending
- T7: pending
- T8: pending

Do not infer T4 as approved or started.

## T4 design decision

T4 was expanded to include all responsibilities needed to reduce `main.py`
below 800 lines. The proposed design placed runtime behavior in:

- `core/runtime/eris_live.py`
- `core/runtime/daemon_launcher.py`
- `core/runtime/live_audio.py`
- `core/runtime/proactive_loops.py`
- `core/runtime/text_router.py`

It preserved `main.ErisLive`, `main.main`, `main_server.py`, `run.py`, and
existing cascade/game-mode behavior through compatibility imports.

The user selected "maintain under 800 lines and expand T4 into slices", then
declined the proposed implementation design. No T4 code was implemented.

Resume T4 only after the user approves a replacement design. The plan must
not remove features or capabilities as an optimization side effect.

## T5-T8

- T5: align active tool parameters and consolidate redundant tool families
  without breaking legacy callers or `PermissionGate`.
- T6: add a single-source tool generator and remove source-splicing in
  `actions/self_extend.py`.
- T7: implement profile-aware prompt section loading while preserving the
  existing prompt compatibility surface.
- T8: reorganize `core/` modules into domain subpackages with temporary
  compatibility shims and update `AGENTS.md`.

## Existing personal/runtime state

The format should not rely on the repository to reconstruct personal runtime
state. The current worktree contains generated or personal modifications in
areas such as:

- `.atl/`
- `.claude/`
- `config/`
- `data/`
- `memory/`
- `vault/`
- `skills/evolution_learning/`
- `Desktop/pagina_web/`

These are intentionally excluded from the architecture handoff commit unless
their owner explicitly decides otherwise. This avoids publishing API settings,
runtime logs, training traces, personal notes, or other local generated state.

## Resume procedure

1. Clone or fetch the repository.
2. Check out `feature/eris-architecture-consolidation`.
3. Read both architecture task documents listed above.
4. Use T3 as the last completed implementation baseline.
5. Read T4's `blocked` status and L7 explicitly.
6. Do not start T4 until the design is approved.
7. Preserve unrelated work; do not stage generated memory, vault, runtime
   logs, screenshots, or personal files.

## Branch publication

This handoff commit belongs on `feature/eris-architecture-consolidation`.
It is a documentation/work-state unit and should be pushed after staging
only the two architecture task documents and this handoff file.
