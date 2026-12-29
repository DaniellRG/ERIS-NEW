# ERIS voice follow-ups (barge-in, review advisories, orb color)

Objective: close the follow-ups left after the cascade voice: interrupt ERIS by voice, the review advisories, the orb color error.
Branch: `feature/eris-voice-followups` (from main c3a84672) · Delivery: ask-on-risk · Tests: `pytest tests` (offscreen, see AGENTS.md).

## Specs

- S1. "No la podés interrumpir mientras habla": in the cascade voice the owner can interrupt ERIS by speaking. ERIS's own voice picked up by the mic must not interrupt her: a heard utterance whose words are mostly in the reply being spoken is echo. A short stop phrase ("para", "basta", "callate", "silencio", "espera", "stop") only stops her; any other request stops her and is answered as a new turn.
- S2. "qué pasa si la voz falla a mitad de una frase": when the cloned voice fails after part of a block was played, the fallback must not repeat the whole block (review R3-004, R4-partial-stream-dup). It reports success when audio was already delivered.
- S3. A voice server that failed to load the model, or that is still loading long after it started, is restarted by `ensure_server` instead of answering "todavía está cargando" forever (review R3-003, R4-loading-forever).
- S4. Gemini Live path: a stop request cancels the cloned-voice sentences not yet spoken (review R3-002, R4-no-barge-in-cancel).
- S5. "Un aviso viejo sobre el color del orbe": no `'WebGLOrb' object has no attribute 'set_emotional_color'` error; the WebGL orb accepts the emotional color.
- S6. Keys: the owner rotates them on each provider's site (not code).
- Not done: R3-001 (transcript repeat threshold, no failing case known), R3-005 (cascade wiring is source-tested; covered by the live check).

## Tasks

- T1 [S2] partial playback counts as spoken (speak, feed_queue) + tests — inline — done f82ea093
- T2 [S3] ensure_server restarts a failed or stuck server + tests — inline — done f82ea093
- T3 [S4] Live stop cancels LiveSpeaker — inline — done f82ea093
- T4 [S1] cascade barge-in (echo check by text, stop phrases, interruptible speak) + tests — inline — done 3fd64f8a
- T5 [S5] WebGLOrb.set_emotional_color — inline — done be65688a
- T6 [S1-S5] docs (3fd64f8a), full suite, verifier, reviews review-5fd3ac1243046094 + review-d3ec4ca63368132a (approved), 5b0d5ace, 4e6b9857 (medium, under_budget), pushed — live check with the owner pending

## Log

- L1 (2026-12-13) user: "si dale realiza todo esto Lo que quedó anotado para más adelante (nada urgente): No la podés interrumpir mientras habla. Hay unos detalles menores que marcó la revisión, por ejemplo qué pasa si la voz falla a mitad de una frase. Un aviso viejo sobre el color del orbe, que ya estaba antes. [...] Lo último lo decidís vos: todo esto está en la rama feature/eris-cloned-voice y todavía no está en la rama principal (main). ¿Querés que lo pase a main?"
- L2 main fast-forwarded to c3a84672 (voice branch), secrets scan 0, no voice files.
- L3 (2026-12-13) T1-T3 committed in f82ea093; suite 1143 passed, 1 skipped.
- L4 (2026-12-14) T4: barge-in in core/cascade_voice.py (is_echo, is_stop_phrase, barge thread) and main.py (_cascade_hush event, _cascade_interrupt, `cascade_barge_in` switch, default on). RED 5 failed -> GREEN. T5: WebGLOrb.set_emotional_color stores the tint (sphere.html has no tint API); RED on base, GREEN with fix. The test that imports main restores TOOL_DECLARATIONS: importing main loads the owner's custom tools. Suite 1151 passed, 1 skipped.
- L5 (2026-12-14) Review review-5fd3ac1243046094 (c3a84672..be65688a, lenses risk/resilience/reliability) approved and acknowledged; advisories R1-001, R3-001..004, R4-001, R4-002. Fixed R3-002/R4-002 (relaunch before the old server freed its port): STOP_WAIT loop.
- L6 (2026-12-14) Independent verifier: S3 blocker (on Windows a venv python.exe is a launcher, so /health pid never equals the recorded Popen pid; reproduced on both venvs), S4 unmet (stop then turn_complete with no new fragment flushed the sentences), S1 advisories (short follow-ups taken as echo; a late barge cut the next reply). One correction batch in 5b0d5ace: /health ppid + match on pid or ppid, terminate the real server then the launcher; older state without `started` counts as stuck; stopped Live turn cancels instead of finish; short utterances are echo only as an exact phrase; _barge interrupts only the reply it heard. Parent recheck: real Popen pid == child ppid on both venvs; suite 1157 passed, 1 skipped. Open advisories: _Counted.delivered counts a handed-off chunk, not a played one; Edge fallback block not interruptible mid-block; stop() may wait 5 s.
- L7 (2026-12-14) Owner pasted new Gemini and OpenRouter keys; both checked with free endpoints (200) and stored in config/api_keys.json (gitignored, no BOM). Values never printed or committed.
- L8 (2026-12-14) Review review-d3ec4ca63368132a on 5b0d5ace approved and acknowledged; its R1-001 led to 4e6b9857 (never terminate the launcher pid, it may be reused); assess medium/under_budget. Suite 1157 passed, 1 skipped. Secret scan 0, voice files 0. Pushed feature/eris-voice-followups at 4e6b9857. ERIS restarted in cascade mode ("Voz en cascada activa"). Next: owner tests barge-in; ask before merging to main.
- L9 (2026-12-14) user: "le dije que me contara una historia algo largita, ella comenzo hablar normalmente en excelente pero cuando la historia iba por la mitad ya todo se distorciono comenso a salir un sonido raro que nno era la voz de Eris no se  entendia una cosa fea ya la voz dejo de servir era una distorcion algo mal mal"
- L10 (2026-12-14) Cause: _cascade_speak sent blocks of up to 1500 chars, one request each (~80 s of audio). Reproduced the drift: a 1471-char request faded from rms 0.087 to 0.018 by 80 s (an unlucky sample turns it into noise). Fix d0989c71: VOICE_BLOCK_CHARS=300 and play_blocks (producer generates the next block while the current one plays, one stream, Edge per failed block, hush stops both). Real check with the server: 8 blocks, first audio 0.76 s, 0 underruns, rms steady 0.05-0.09 for 100 s, Whisper reads start/middle/end correctly. Suite 1161 passed, 1 skipped. Assess medium/under_budget (pending slice 5b0d5ace..d0989c71); Risk item 4 -> independent verifier running. Pushed; ERIS restarted.
- L11 (2026-12-14) Verifier on d0989c71: met, no blockers; advisories fixed in 0577c2e9 (hush noticed while a block generates, failing fallback skips only its block, a block that raised after queuing audio is not replayed), each with a RED test. Suite 1164 passed, 1 skipped. Pushed. Running ERIS still has d0989c71 (restart pending, the owner may be testing).
- L12 (2026-12-14) user: "estaba hablando con Eris con normalidad, le dijoe que abriela el navegador, que buscara en youtube, que tambien buscara una informacion de agujero negro me explico osea estabamos hablando bien ahora cuando termino de hablar le dije que me digiera que pasaba si uno se acerba a un agujero negro y se quedo callada , le estoy hablando y hablando pero no me responde que paso de repente? hubo algun problema ?"
- L13 (2026-12-14) Cause (log): Gemini 429 after several tool rounds; _chat_gemini slept 30/60/120 s while the cascade was busy (deaf), its quota message did not start with "Error de Gemini" so chat() never failed over to OpenRouter, and the genai client had no timeout (log silent 5 min after the first retry). Fix 44f6470c: one retry after 2 s, then "Error de Gemini: cuota agotada (429)" -> failover; client timeout 60 s. RED 3 -> GREEN; suite 1167 passed, 1 skipped; assess medium/under_budget; pushed; ERIS restarted. Separate bug seen in the same log: browser_unified fails with "Playwright Sync API inside the asyncio loop" when called from the cascade turn (the responder runs inside loop.run_until_complete) — not fixed yet.
