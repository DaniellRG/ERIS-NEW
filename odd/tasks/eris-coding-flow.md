# ERIS — verifiable coding flow in agent_loop (plan delivery 4)

Objective: delivery 4 of `docs/plan_evolucion_agentica_eris.md` ("Cerrar el flujo de programación: inspección, edición, pruebas autorizadas y diff", Fase 1) on `agent_loop` (`core/agent_architecture.py`). Branch: `feature/eris-coding-flow` (stacked on `feature/eris-skills-delegation`). Delivery: `ask-on-risk`. Runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`.

## Specs

- **S1 — A failed check is never success.** Plan Fase 1: "Una prueba fallida nunca se presenta como éxito; una prueba no ejecutada se indica como tal." Acceptance: tool results that report a failure in the tool's own words (`Tests FALLARON`, `FALLO (`, `FALLÓ (exit code`, `Error git:`, `Python ERROR`, `Timeout:`, `Comando denegado`, `ERROR DE SINTAXIS`, …) are classified `error`, not `ok`, both for the record and for error recovery.
- **S2 — Structured check runner.** Plan Fase 1: "Ejecutar verificaciones autorizadas y acotadas (tests pertinentes, lint, compilación o ejecución en sandbox)." / "reportar cada verificación con su resultado real." Acceptance: a new tool `run_checks` (`kind` test|lint|compile, `workspace`, optional `paths`, bounded `timeout`) runs a fixed argv with the project interpreter (no shell), kills on timeout, and returns a parseable header (`kind`, `command`, `returncode`, `passed`, `timed_out`) plus the output tail; `agent_loop` can call it (and `file_api` for edits with backup/undo); each run is stored in the record's `checks` with its real result.
- **S3 — Completion follows the checks.** Plan Fase 1: "Cada resultado incluye rutas, pruebas/verificaciones realmente ejecutadas, fallos y limitaciones." Acceptance: a check kind whose last run failed makes the run `failed`; a run that changed code files and ran no check is not `completed` and says the checks were not run; the summary lists every check as passed / failed / not run.
- **S4 — Workspace boundary and final diff.** Plan Fase 1: "Editar solo dentro del workspace autorizado" / "Inspeccionar el diff final, comprobar archivos creados/modificados". Acceptance: `agent_loop` takes `workspace` (default `ERIS_WORKSPACE`); when set, a write-like call whose path resolves outside it is denied before the tool runs; at the end of a run in a git workspace the record gets `diff` (`git status --short`, `git diff --stat`, HEAD before/after) and the summary shows it.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| T1 | S1 | Failure-aware `_tool_outcome` + recovery flag | inline | none | done (RED 14 → GREEN) | `98487df4` |
| T2 | S2 | `run_checks` tool (registry + declaration sync) + agent tool list + record checks | inline | item 4 (subprocess + timeout) | done (RED 12 → GREEN) | `71858cf8` |
| T3 | S3 | `_final_state` / summary driven by checks | inline | none | done (RED 7 → GREEN) | `ec79469d` |
| T4 | S4 | Workspace guard for writes + final git diff | inline | item 2 (write guard) | done (RED 8 → GREEN) | `89e96ead` |
| T4b | S2, S4 | `_run_tool` passes args to tools whose dict param is not `parameters` (file_api) | inline | item 3 (shared runner) | done (RED 2 → GREEN) | `3f3937a9` |
| T5 | S1–S4 | Suite, live run, docs, verifier, review | inline | — | in progress (docs `cd7a556d`) | |

## Log

- **L1** (2026-12-12) — User: "ok dale" (to: start plan delivery 4, coding flow: inspect, edit, authorized tests, diff).
- **L2** (2026-12-12) — Explorer map: `_tool_outcome` only knows `[ERROR]`/`[PERMISO DENEGADO]`, so `devops_pipeline` "Tests FALLARON:", `code_validator` "FALLO (…)", `git_control` "Error git:", `sandbox_execution` "Python ERROR (code N)" and file_controller "[PY_COMPILE] … ERROR DE SINTAXIS" all count as `ok` and a failing test can end `completed`. `AGENT_TOOL_NAMES` lacks `file_api` (backup + undo), `devops_pipeline`, `mission`, `code_validator`. No central workspace notion (`ERIS_WORKSPACE` only in `core/devops_pipeline.py:15`); writes anywhere are medium. Commit/push/`pip install` are medium, so autonomy runs them (open product decision, plan says they need separate permission).
- **L3** (2026-12-12) — T1–T4 done test-first. Suite 764 passed / 1 skipped; `tests/test_agentic_integration.py::test_controller_run_agentic_task_async` fails on the base too (duration 44–110 s > 30 s, environmental). `validate_tools.py`: 552 == 552.
- **L4** (2026-12-12) — Live LLM run impossible: OpenRouter free account answers 402 (prompt 8987 > 4932 tokens, also without the new tools), Ollama is not installed, Gemini had no answer; agent_loop ended FAILED honestly. End-to-end run with real `file_api`, `run_checks`, gate and git (model turns scripted) found that `_run_tool` always passed `parameters=` so `file_api(params)` raised TypeError (T4b). After the fix: test failed → file_api fixed calc.py → write outside denied (file absent) → test passed → COMPLETED with `git status`/stat in the summary.
- **L5** (2026-12-12) — Follow-ups: a step that exhausts its attempts is still marked OK ("Se agotaron los intentos"); shell commands and delegated sub-agents are not covered by the workspace guard; commit/push/pip install stay medium (product decision pending).
