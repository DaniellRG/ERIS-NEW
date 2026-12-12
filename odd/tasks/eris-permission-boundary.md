# ERIS — one permission boundary (plan delivery 1)

Objective: delivery 1 of `docs/plan_evolucion_agentica_eris.md` — replace the global 99,999-minute trust used when `ask_user_enabled=false` with risk-aware autonomy, and route MCP through the central gate with no unauthenticated tool execution. Branch: `feature/eris-permission-boundary` (stacked on `feature/eris-ui-memory`). Delivery: `ask-on-risk`. Runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`.

## Specs

- **S1 — Autonomy is not blanket trust.** Plan: "`ask_user_enabled=false` no habilita tools de alto riesgo ni elimina límites de tarea." Evidence: `core/tool_dispatcher.py:267-271` (uncommitted local change) calls `gate.trust_session('default', minutes=99999)`; live config has `ask_user_enabled: false`. Acceptance: with `ask_user_enabled=false` the gate never asks the user; safe/low and medium risk run; high and critical risk, policy `deny` and protected zones are denied (fail-closed) with a clear reason; no trusted session is created. With `ask_user_enabled` true or unset, behaviour is unchanged (ask with UI, deny medium+ without UI). The decision lives in `PermissionGate.check`, so every entry point (GUI dispatcher, agent loop, dashboard, MCP) gets the same policy. An explicit trusted session the user grants (`permission_policy`) keeps working. Loosening the policy through `permission_policy` (`trust`, `allow`, `reset`) is high risk: asked in asking mode, denied under autonomy; reading or tightening it stays free.
- **S2 — MCP behind the central gate, no anonymous execution.** Plan: "Token MCP vacío no deja una API de herramientas ejecutable sin auth." Evidence: `core/mcp_server.py::_call_tool` calls `get_tool_fn(name)` directly; `run_http_server` accepts every request when the token is empty, answers CORS `*` and parses any body as JSON; `main.py:1114` starts it on every boot; live config has no MCP token. Acceptance: every MCP tool call (HTTP, stdio, `mcp_server` tool action `call`) goes through the gate (fail-closed); over HTTP with no token configured `tools/call` is rejected (401) while `initialize`, `tools/list`, `ping` and `/health` keep working; with a token, a wrong/missing token gets 401 as before.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| P1 | S1 | Gate autonomy from config; dispatcher drops the 99,999-min trust; tests | inline | item 2 (permissions) | done (RED 6F: dispatcher ran `delete` → GREEN 17) | see git log |
| P2 | S2 | MCP `_call_tool` via gated `_run_tool`; no-token HTTP refuses `tools/call`; tests | inline | item 2 (auth) | done (RED 6F → GREEN 9) | see git log |
| P3 | S1–S2 | Independent verifier, suite, live check, docs (AGENTS.md) | inline + verifier | — | done | see git log |
| P4 | S1 | `permission_policy` trust/allow/reset is high risk (self-escalation found after verify) | inline | item 2 | done (RED 6F → GREEN 27) | see git log |

## Log

- **L1** (2026-12-12) — User: "mira revisa este plan_evolucion_agentica_eris.md." → after review, proposed delivery 1 (replace the 99,999-min trust with risk-aware autonomy; MCP through the gate, reject empty token). User: "ok dale".
- **L2** (2026-12-12) — Live config check (values not read): MCP token configured: False; `ask_user_enabled`: False. Both holes are open in the running setup.
- **L3** (2026-12-12) — Suite 572 passed, 1 skipped (excl. pre-existing `tests/test_ide_full.py` Linux-path error). Live ERIS on 8899 with no token: `/health` ok, `tools/list` 200, `tools/call` (application/json and text/plain) 401. AGENTS.md documents both rules. Independent verifier launched (S1, S2; baseline `569e27e9`).
- **L4** (2026-12-12) — Verifier: S1 PASS, S2 PASS, 74 tests passed; probes found no bypass of the specs. Non-blocking note followed up: `permission_policy` `trust`/`allow`/`reset` was assessed `safe`, so the model could grant itself a 99,999-min trust or allow `delete` in BOTH modes without asking (probed: allowed, reason `safe`). Fixed as P4 (S1 extended): those actions are high risk. Other notes (pre-existing, not fixed): with a valid token a batch array / non-dict params crashes the handler thread (no execution); CORS `*` kept (no tool runs without the Bearer token).
- **L5** (2026-12-12) — Native review (lenses risk + reliability, lineage `review-b1d173569fdaf175`, range `569e27e9..df73cf38`): user chose "Revisar este cambio"; **approved**, acknowledged (authority burned). Risk lens: no findings. Advisory, non-blocking follow-ups: R3-001 MCP test fixture uses random port + fixed 0.2 s wait (flaky risk); R3-002 in asking mode an MCP/HTTP call can block on the GUI ask dialog from the server thread (same pattern as the dashboard); R3-003 an owner `tool_risk.json` safe/allow rule for `permission_policy` re-enables self-escalation (owner's explicit choice); R3-004 `_autonomy_enabled()` reads config on every check (no cache).
