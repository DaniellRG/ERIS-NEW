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
| T1 | S1 | Failure-aware `_tool_outcome` + recovery flag | inline | none | pending | |
| T2 | S2 | `run_checks` tool (registry + declaration sync) + agent tool list + record checks | inline | item 4 (subprocess + timeout) | pending | |
| T3 | S3 | `_final_state` / summary driven by checks | inline | none | pending | |
| T4 | S4 | Workspace guard for writes + final git diff | inline | item 2 (write guard) | pending | |
| T5 | S1–S4 | Suite, live run, docs, verifier, review | inline | — | pending | |

## Log

- **L1** (2026-12-12) — User: "ok dale" (to: start plan delivery 4, coding flow: inspect, edit, authorized tests, diff).
- **L2** (2026-12-12) — Explorer map: `_tool_outcome` only knows `[ERROR]`/`[PERMISO DENEGADO]`, so `devops_pipeline` "Tests FALLARON:", `code_validator` "FALLO (…)", `git_control` "Error git:", `sandbox_execution` "Python ERROR (code N)" and file_controller "[PY_COMPILE] … ERROR DE SINTAXIS" all count as `ok` and a failing test can end `completed`. `AGENT_TOOL_NAMES` lacks `file_api` (backup + undo), `devops_pipeline`, `mission`, `code_validator`. No central workspace notion (`ERIS_WORKSPACE` only in `core/devops_pipeline.py:15`); writes anywhere are medium. Commit/push/`pip install` are medium, so autonomy runs them (open product decision, plan says they need separate permission).
