# ERIS — health fixes: give the agent hands and fix the verified bugs

Objective: fix every problem found by the 2026-12-12 health audit: the autonomous agent cannot call tools, real runtime bugs, inconsistent declarations, stale docs. Branch: `feature/eris-health-fixes` (stacked on `feature/eris-unattended-autonomy`). Delivery: `ask-on-risk`. Runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`.

## Specs

- **S1 — The agent can use tools with the provider that works.** Audit finding: `agent_loop` tries OpenRouter (402 Payment Required), then Ollama (not installed), then Gemini, which `core/agent_architecture.py:368` calls "fallback textual; sin tool-calling". Acceptance: `_chat` with tools returns Gemini `functionCall`s as `tool_calls`, sends tool results back as `functionResponse`, keeps Gemini thought signatures across turns, uses the system prompt as `systemInstruction`; Gemini (the provider that answers) is tried first, like the text chat failover; a model of the `agent` chain that answers 429 (free-tier quota) or 404 is skipped for a while and the next model is used. A live call with the real key returns a tool call.
- **S2 — Real runtime bugs are fixed.** Audit finding: undefined names that raise `NameError` when the line runs (global Insert hotkey in `main.py`, missing imports in `actions/code_validator.py`, `actions/obsidian_brain.py`, `agents/morning_digest.py`, `gui/widgets/*`, `core/tool_registry.get_permission_gate_with_mode`, others in the ruff F821 list). Acceptance: every F821 that is a real bug is fixed; false positives (dead code, string annotations) are listed with the reason; `ruff --select F821` reports only the listed false positives.
- **S3 — Declarations and tables are consistent.** Audit finding: repeated dictionary keys (F601), e.g. `core/tool_declarations.py:3774` declares `"required"` twice, so the first value is lost. Acceptance: no F601 left; each duplicate resolved to the intended value.
- **S4 — Docs match reality.** Audit finding: AGENTS.md says 531 tools, there are 553. Acceptance: AGENTS.md counts verified by command; the agent provider order documented.
- **S5 — Cleanup the audit flagged.** BOM in 10 files (`test_all.py` WARN). Acceptance: no BOM warnings. Not in scope (explained in Log): 945 unused imports (some are side-effect imports; a mass `--fix` is unsafe), NeuroSpheres node count (state data, grows with use).

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| T1 | S1 | Gemini tool-calling in `agent_architecture._chat_gemini`, provider order, model-chain fallback on quota | inline | item 6 partly (live provider); mocked HTTP tests + live probe | done (RED 5+1 → GREEN; live probe ok) | see git log |
| T2 | S2 | Fix real F821 bugs, list false positives | inline | none | pending | |
| T3 | S3 | Resolve F601 duplicate keys | inline | item 3 (tool declarations consumed by the LLM) | pending | |
| T4 | S4, S5 | AGENTS.md counts + BOM removal | inline | none | pending | |
| T5 | S1–S5 | Suite, test_all, live agent run, review, push | inline | — | pending | |

## Log

- **L1** (2026-12-12) — User: "si realiza un plan detallado y arregla todo" (answer to the audit report, which ended: "1. Darle manos al agente … 2. Arreglar los bugs reales … 3. Actualizar AGENTS.md").
- **L2** (2026-12-12) — T1: live probe found the second blocker: the free tier allows 20 requests/day for `gemini-flash-latest` (resolved to `gemini-3.8-flash`, HTTP 429 `GenerateRequestsPerDayPerProjectPerModel-FreeTier`); the text chat works because it uses a lite model with its own quota. Added: the agent walks the `agent` model chain and skips a 429/404 model for 1 h/24 h. Live: `_chat` with 42 agent tools → Gemini returned `file_api {action: list, path: .}` with a thought signature; the second turn with the tool result answered with the listing. Suite: 891 passed; `test_agentic_loop_full_cycle_mock` (mocked LLM, 30 s timeout) failed once under full-suite load and passes alone and in its file twice — timing flake like the already-deselected one.
