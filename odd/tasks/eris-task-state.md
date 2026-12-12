# ERIS — task state, evidence and postconditions (plan delivery 2)

Objective: delivery 2 of `docs/plan_evolucion_agentica_eris.md` ("Definir task state, evidencia y postcondiciones del agente principal") on the loop users actually hit, `agent_loop` (`core/agent_architecture.py`), reusing its record store `memory/agent_loops.json`. Branch: `feature/eris-task-state` (stacked on `feature/eris-permission-boundary`). Delivery: `ask-on-risk`. Runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`.

## Specs

- **S1 — Task record.** Plan §3: "El agente debe conservar un registro de tarea con `task_id`, objetivo, plan, paso actual, tools llamadas, resultados, artefactos cambiados, decisiones de permiso, pruebas ejecutadas y estado final. Estados sugeridos: `queued`, `running`, `waiting_for_user`, `verifying`, `completed`, `failed`, `blocked`." Acceptance: every `agent_loop run` writes one record in `memory/agent_loops.json` with `task_id`, `goal`, `plan`, `current_step`, `tools_called` (step, tool, params preview, outcome `ok|error|denied`, result preview), `permission_decisions` (denials with reason), `artifacts_changed` (paths written by file tools), `checks` (verification checks with result) and `state` in that set; the record is saved at each state/step transition (a crash or a dispatcher timeout leaves `running`, not a final state); writes are locked and atomic.
- **S2 — Completion needs evidence.** Plan §3: "Una respuesta textual del modelo nunca basta para marcar una tarea como completada: el verificador necesita evidencia acorde al objetivo." Acceptance: `completed` only when every step finished, at least one tool call succeeded, no step failed, and — when the run changed artifacts — a verification tool ran or the files exist after the run; the model's yes/no verdict can only downgrade (never promote). Any permission denial that stopped a step → `blocked`; otherwise unmet evidence → `failed`. The returned summary states the final state and lists the evidence (tools that succeeded, artifacts, checks) and what was not verified.
- **S3 — One execution path.** Plan §3: "No conviene crear una segunda ruta paralela de ejecución que vuelva a saltarse las garantías de la primera." Evidence: `core/agentic_loop.py:162` calls `dispatcher.execute(tool_name, params)` but `ToolDispatcher.execute(fc)` is async with one argument → every real call errors; `agent_architecture._verify_tool_output` calls `maybe_fix_output(result, tool_name)` against signature `(tool_name, result, verification)` (silent no-op). Acceptance: `AgenticLoop` runs tools through the gated `_run_tool` (no dispatcher arity bug); the verification hook uses the correct signature.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| T1 | S1 | Locked atomic record store + record schema + per-transition saves in `agent_loop` | inline | item 1 (persisted format, additive) | done — RED 7/7 → GREEN 7/7 (`tests/test_task_record.py`) | 40e87d5a |
| T2 | S2 | Evidence-based final state; LLM verdict downgrade-only; summary lists evidence | inline | none | done — RED 6 → GREEN 17/17 | T2 commit |
| T3 | S3 | `AgenticLoop._call_tool` via `_run_tool`; fix `maybe_fix_output` call | inline | none | pending | |
| T4 | S1–S3 | Suite, live run, docs | inline | — | pending | |

## Log

- **L1** (2026-12-12) — User: "si claro dale" (to: start plan delivery 2, task state, evidence and postconditions, fixing the broken agentic loop on the way).
- **L2** (2026-12-12) — Explorer map: `agent_loop` (`core/agent_architecture.py:678`) is the loop reached from voice/GUI/text/dashboard via `ToolDispatcher._generic_dispatch` (60 s timeout, worker keeps running); done-ness today = step text has "FINALIZADO"/no "error" (`:647`) + LLM SI/NO (`_verify`, `:664`); record `memory/agent_loops.json` written only at the end, no lock. `AgenticLoop`/Controller not reachable from users; its `_call_tool` arity bug confirmed. `truth_audit` (`core/truth_audit.py`) is the existing evidence notion but only the dispatcher feeds it.
- **L3** (2026-12-12) — T1: record keeps the legacy keys (`id`, `status`, `steps`) next to the new ones so `status` and `_learn` keep working; `partial` is replaced by `failed` (T2 refines it). Artifacts = path params of an `ok` call with a write-like `action` or a `truth_audit._MUTATION_TOOLS` name.
- **L4** (2026-12-12) — T2: a check call = name in `truth_audit._VERIFY_TOOLS` (not with a write action) or action in verify/test/check/validate/read/exists/stat/lint; deleted paths are not expected to exist. `blocked` = a failed step had a denial. The model's line is now "Veredicto del modelo"; the state comes from evidence.
