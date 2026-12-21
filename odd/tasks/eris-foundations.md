# ERIS foundations and improvements (from the 2026-12-20 research report)

Objective: fix ERIS's foundations first, then add the improvements from `C:/Users/danie/Documents/reports/Mejoras para ERIS 2026.md`. Branch: `feature/eris-architecture-consolidation`. Delivery: ask-on-risk. Runner: `python -m pytest`, plus `python test_all.py` at close.

## Specs

- S1 Personality never cut: "arreglá lo de la personalidad cortada". The system prompt keeps whole sections chosen by priority (personality and critical rules first) instead of cutting the text at a fixed length; the text chat gets a bigger budget than Gemini Live (Live keeps its proven 30,000-character limit). This is task T7 of `eris-architecture-consolidation.md`.
- S2 Check the owner-only voice gate with the owner's real voice before changing it (the log rejected 108 of 108 utterances, possibly the phone-video test).
- S3 Tests never write ERIS's real runtime data (`data/tool_audit.jsonl`, `data/agent_traces/`).
- S4 A log that survives restarts with timestamps; the REST API binds 127.0.0.1 and stops raising `NoneType has no attribute 'write'`.
- S5 End of turn detected by a turn model (Smart Turn v3.2, CPU) instead of a fixed 0.7 s of silence.
- S6 Merge duplicate tool families behind dispatcher aliases (task T5 of `eris-architecture-consolidation.md`), after S3.
- S7 Computer use: a local click-finding model and a local vision fallback when Gemini answers 429.
- S8 Videos: frames picked at scene cuts and on-screen text read with OCR.
- S9 Successful `agent_loop` runs become skill proposals the owner approves.
- S10 ERIS's own tastes kept as dated records, changed only by a nightly job with a limit per night.
- S11 Discord: "no quiero esto Twitch ... lo que queria decir es mejorar lo de discord etc". Improve the Discord bot (first: listening in voice calls). Twitch is out of scope.

## Tasks

- T1 S1 Priority-based prompt sections and per-channel budget. Route: inline. — done (RED 7 failed → GREEN; suite 2020 passed)
- T2 S2 Live check of the voice gate with the owner. Route: inline. — done (live check 2026-12-21, see L6; owner approved 0.35)
- T3 S3 Real-data guard in tests/conftest.py plus temp paths for the 4 tests that needed the files. Route: inline. — done (RED 6 failed → GREEN; suite 2028 passed)
- T4 S4 Appending timestamped log owned only by ERIS; REST API on 127.0.0.1. Route: inline. — done (RED 6 failed → GREEN; suite 2039 passed; live check)
- T5 S5 Smart Turn end-of-turn model in the cascade voice. Route: inline. — done, RED 7 -> GREEN, live check L9-L10
- T6 S6 Consolidate duplicate tools. Route: inline (explorer mapped first). — done for the true duplicates (L11); follow-ups listed there
- T7 S7 Local grounding model and vision fallback. Route: inline. — pending
- T8 S8 Scene-cut frames and OCR in `video_analyzer`. Route: inline. — pending
- T9 S9 Skill proposals from successful agent runs. Route: inline. — pending
- T10 S10 Dated tastes store with nightly update. Route: inline. — pending
- T11 S11 Discord improvements (listen in calls first). Route: inline. — pending

## Log

- L1 (2026-12-20) "si dale, arreglá lo de la personalidad cortada / y no quiero esto Twitch: se puede armar con TwitchIO, copiando cómo está hecho el bot de Discord. / lo que queria decir es mejorar lo de discord etc / bueno este dale arranca desde el primer punto realiza un plan detallado de todo lo que planea ahcer y trabajas"
- L2 Measured on the real data: the built system text is 29,941 characters; the context head (memory, episodes, RAG) takes 14,342 and only 15,599 of the 178,319-character prompt survive, cut inside section 10. Humor (12), veracity (17), inner life (23) and the relationship section (16) never reach the model. The text chat (cascade voice, Telegram) uses the same 30,000 limit that exists only because Gemini Live drops longer instructions.
- L3 T1 result on real data: Live keeps 13 whole sections (00 02 03 05 09 10 12 13 14 16 17 34 36) in 29,864 characters; the text chat keeps 37 whole sections (every personality section 02-24 included) in 59,771 characters. No `[CONTEXTO TRUNCADO]`. Full suite 2020 passed, 1 skipped.
- L4 T3 evidence: an audit-hook probe over the full suite found writes to about 45 real files from 22 test files, including `memory/emotional_core.json`, `config/user_profile.json`, deletes of `memory/procedimientos.json` and `data/proactive_patterns.json`, and `tests/test_ns_fix.py` adding a fake node to the real NeuroSpheres on every run. With the guard, only 4 tests needed their file redirected; the rest swallow the refused write. `test_all.py` is not covered (separate script).
- L5 T4 evidence: `main.py` calls `setup_logging()` at import, so pytest and test_all opened `eris.log` with "w" and erased the running ERIS's log (the live log held pytest's `test_error_visibility` traceback). The `NoneType has no attribute 'write'` traceback was `logging.basicConfig` binding its handler to pythonw's `sys.stderr=None` before the tee. `config/api_server.json` itself said `0.0.0.0`; now `127.0.0.1`. Live check after two restarts: both session headers kept, every line stamped, port 8080 listening on 127.0.0.1, no NoneType traceback.
- L6 T2 live check 2026-12-21 (gate threshold 0.45): the owner spoke 5 times, 4 accepted and 1 rejected at 0.43 (he repeated it 6 s later and it passed). A video near the mic: 4 utterances rejected at 0.09-0.17. One noise before the test scored 0.11. Accepted scores are not logged. Gap between other voices (max 0.17) and the owner (min seen 0.43) suggests a threshold near 0.35. Whisper wrote "Eres" for "Eris" and once looped "o la o la".
- L7 2026-12-21 owner: "si dale, bajalo a 0.35". Set `voice_owner_threshold: 0.35` in `config/api_keys.json` (owner config, not committed; code default stays 0.45). ERIS restarted, gate active.
- L8 T5: `core/smart_turn.py` runs `pipecat-ai/smart-turn-v3` `smart-turn-v3.2-cpu.onnx` with the already installed onnxruntime 1.31; the numpy log-mel matches transformers 5.27 `WhisperFeatureExtractor(chunk_length=8)` within 6e-6 (scratch venv). Probe with Edge TTS phrases: finished ones 0.89-0.99, "Che, poné la música de, eh" 0.009, "Abrí la calculadora y después" 0.013; one TTS phrase cut mid-sentence read 0.98 (TTS ends with falling pitch). ~60 ms per check on CPU. Detector: check at 300 ms of silence, finished ends there, unfinished waits to 2 s, None keeps 0.7 s. Full suite 2055 passed, 1 skipped; 561 tools in sync.
- L9 2026-12-21 T5 live check by the owner: "mas o menos". The log showed the turn kept "Eris, abrí el bloc de notas y escribí cualquier cosa" whole, but Whisper `base` misheard often ("Y es el dime que eres", "el abren navegador", "Elcribir algo, el riso"). Owner chose only: "Avisarle a Whisper que va a escuchar el nombre \"Eris\"" (not `small`). Probe: `hotwords="Eris"` turned "Eres, que hora es?" into "Eris, ¿qué hora es?", no extra time, nothing invented on noise or silence.
- L10 2026-12-21 voice check now logs score and length. Owner turns: 0.46-0.51 (2.8-6.0 s), accepted. Rejected: 0.01-0.05 on 0.9-1.1 s clips (noise or her own voice), so the gate at 0.35 is right. Owner: "yo creo que ya, sigamos con las tareas que mas falta". T2 and T5 closed.
- L11 T6: an explorer mapped the families. Only `search_info` (thin wrapper over `web_search`) and `memory_search` (pointed at `memory_consolidation_tool`, which has no search: a search answered with consolidation status) were true duplicates; voice cloning, self-healing, browser, code and web designer families are distinct tools. New `core/tool_aliases.py`; both names left the registry and declarations (559 tools), resolved before the gate in the dispatcher and `_run_tool`, `get_tool(old)` wraps. RED: collection error -> GREEN 7 tests; full suite 2063 passed, 1 skipped. Real probe: `memory_search {query}` now searches. Follow-ups found, not done: `self_improve` duplicates `self_modify` (same callable); `self_modify`'s declaration lists actions it does not handle and its `apply` (edits ERIS's source) is not in the gate (defaults safe); `code_patcher` declares `old_code`/`new_code` that nothing reads; `tool_audit.py` has false positives (reads through `p = parameters` or `handler(page, params)`).
