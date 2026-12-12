# ERIS — Agent runtime (Jarvis phase 2: security + wire the agent brain)

Objective: close the verified P1 security/CI gaps and make the text/Ollama agent path actually agentic (correct memory of its own turns, real system prompt, relevant tools, access to the existing planner) by wiring existing modules, not duplicating them. Branch: `feature/eris-agent-runtime` (from `f6347aa1`, user's uncommitted work preserved and never committed by this feature). Delivery: `ask-on-risk`. Test runner: `.venv\Scripts\python.exe -m pytest tests/<file>.py -x`; full suite `-m pytest tests -q --ignore=tests/test_ide_full.py`.

## Specs

- **S1 — Dashboard security.** Audit P1: "El dashboard web inicia en todas las interfaces y su endpoint de ejecución de herramientas no muestra autenticación ni usa el dispatcher normal de permisos." Acceptance: the dashboard binds `127.0.0.1` by default (LAN only via explicit config); every POST (`/api/chat`, `/api/tool`) requires a token (`Authorization: Bearer` or the token the served page embeds) compared with `secrets.compare_digest`; POST rejects non-`application/json` bodies and foreign `Origin` headers (blocks browser CSRF); `/api/tool` goes through `ToolDispatcher`/permission gate instead of calling the registry directly. GET of the page and `/health` keep working.
- **S2 — CI runs again.** Audit P1: "El workflow de CI ejecuta un validador que no está presente en el repositorio; el trabajo de pruebas depende de ese job." Acceptance: `scripts/validate_tools.py` exists and exits non-zero when registry/declarations are out of sync or have duplicates, zero otherwise; CI uses the project's Python (3.12) instead of 3.14.
- **S3 — Ollama loop remembers correctly.** Verified bugs in `core/gemini_text_chat.py::_chat_ollama`: the assistant's final reply is not stored in history when the turn has no tool calls; tool results are dropped across turns; no `num_ctx`; temperature 0.7 for tool calling. Acceptance: after a turn, history holds `user` then `model` with the final reply (with or without tools); a compact trace of tool calls/results of the turn is kept in the model entry so later turns can refer to them; `num_ctx` (default 16384) and tool temperature (default 0.3) come from config keys `ollama_num_ctx` / `ollama_temperature`.
- **S4 — GUI text path gets the real system prompt.** Verified: `main.py` never sets `GeminiTextChat._system` (6-line persona only), while the CLI loads the full/compact prompt. Acceptance: one shared helper chooses compact prompt for local/limited backends and full prompt otherwise; both CLI and GUI use it; the GUI text path receives the same memory/context block the Live path builds (`core/context_builder`), capped to a safe size.
- **S5 — Relevant tool selection.** Verified: after core + keyword domains, the 120-tool list is filled in declaration-file order. Acceptance: fill is ranked by lexical relevance of the user text against tool name + description (accent/case-insensitive, deterministic, no new dependency); a request like "convertí este pdf a word" ranks document/pdf tools ahead of unrelated ones; core tools still always included; cloud cap unchanged (120). Assumption added during T5 (evidence: ~120 schemas ≈ 12K tokens, too much for `num_ctx` 16384 with an 8B model): Ollama gets at most `ollama_max_tools` (default 40) of the ranked list.
- **S6 — Planner reachable from the main flow.** Verified: `agent_loop`/`htn_planner` exist but only as ordinary tools that may never be offered. Acceptance: the multi-step planner tool is always offered on text paths (core tools) with a description telling the model to use it for multi-step goals; no auto-routing heuristics added.
- **S7 — Deferred, not lost.** Unifying the 5 per-backend tool loops into one shared loop, wiring `permission_modes` (NORMAL/AUTO/YOLO) into the dispatcher, browser/screen module consolidation and pruning introspection tools are recorded as follow-up phases (behavior-wide refactors that need their own review).
- **S8 — Constraints.** Never commit the user's pre-existing uncommitted changes; no new heavy dependencies; tool sync (registry == declarations) preserved; generated artifacts in English.

## Tasks

| ID | Spec | Task | Route | Risk | Status | Commit |
|---|---|---|---|---|---|---|
| T1 | S1 | Dashboard: localhost bind, token, JSON/Origin check, dispatcher path + tests | inline | item 2 (security) | pending | |
| T2 | S2 | `scripts/validate_tools.py` + CI python 3.12 + test | inline | item 5 (CI) | pending | |
| T3 | S3 | Ollama history/tool-trace/num_ctx/temperature + tests | inline | none | pending | |
| T4 | S4 | Shared text system-prompt helper used by CLI + GUI + context block + tests | inline | none | pending | |
| T5 | S5 | Lexical relevance ranking for tool fill + tests | inline | none | pending | |
| T6 | S6 | Planner tool in core tools + declaration guidance + test | inline | none | pending | |
| T7 | S1–S6 | Full suite, independent verifier for T1/T2, close + docs (AGENTS.md) | inline + verifier | — | pending | |
| T8 | S7 | Follow-up phases (loop unification, permission modes, consolidation) | — | — | deferred | |

Route evidence: each unit is an understood change < ~150 lines with no parallel writer reason → inline (Writer trigger not fired).

## Log

- **L1** (2026-12-11) — User: "quiero que revices este proyecto hay un archivo  que  se llama auditoria_integral_eris_handoff_2026-12-11.md.  se encuentra en la carpeta docs"
- **L2** (2026-12-11) — User: "este proyecto es una IA Agentica, y quiero que sea una IA Agentica como tal que pueda hacer todo y ayudarme en cualquier trabajo ... quiero que sea una IA Agentica  como un jarvis de Airoman que peuda ayudarme a realizar todo"
- **L3** (2026-12-11) — User: "ok dale dejo todo en tus manos a Eris, antes realiza un plan detallado de cada cosas que vas a realizar y despues continua con el proyecto lo dejo en tus manos". Authorizes plan + implementation; push/PR not authorized.
- **L4** (2026-12-11) — Evidence: audit P1s verified in code (`actions/dashboard_web.py:350` 0.0.0.0, no auth in `do_POST:304`, `/api/tool` → `core/agent_architecture._run_tool` direct registry call; `ci.yml:44` missing script). Extra: browser CSRF possible (body parsed without content-type/origin check). Two explorers mapped the agent core and capabilities (551 tools; 5+ disconnected loops; planner from `eris-jarvis-roadmap` T6/T7 built but not wired). Previous roadmap `odd/tasks/eris-jarvis-roadmap.md` is done; this feature continues it without duplicating (`core/planner.py`, `core/agentic_loop.py` reused).
