# ERIS learns by watching other AIs work

Objective: at night ERIS reads the session transcripts of the coding AIs on this PC (Claude Code, Codex), keeps what worked and proposes it as skills the owner approves.
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Runner: `.venv/Scripts/python.exe -m pytest`

## Specs

- S1 Reads the transcripts other AIs leave on this PC: Claude Code (`~/.claude/projects/**/*.jsonl`) and Codex (`~/.codex/sessions/**/*.jsonl`). For each session it keeps the owner's requests, the commands and file edits the AI ran, and whether each one worked or failed. Images and the model's private reasoning are skipped. A session still being written (changed in the last 30 min) waits. User: "que ella aprenda los comando que tu ejecutas las cosas como las hace y tambien las otra IA de como ahce las cosa".
- S2 Secrets never leave the transcript: keys, tokens, passwords, Bearer headers and private keys are replaced by `[REDACTED]`, and the home folder becomes `~`, before anything is kept or sent to a model. My promise (L2): "esas sesiones a veces muestran claves o contraseñas. Habría que borrarlas antes de que ella las guarde, y que todo se quede en tu PC."
- S3 Runs at night as a maintenance task (`learn_from_ais`, `night: True`), at most 4 sessions per night. The cloud (`model_router.quick_chat`) reads at most 2 sessions per night (2 of the ~20 free daily requests); the local model (`local_vision.ask`, Ollama) reads the rest and any session the cloud could not read. A session no model could read is tried again another night. `ai_watch_enabled: false` turns it off. My promise (L2): "el análisis lo haría el modelo local (Ollama) o pocas veces por noche". Changed by L5.
- S4 What worked becomes a skill proposal (kind `ai_lesson`) in the existing `skill_proposals` store: nothing is installed until the owner approves; at most 3 new per night; a lesson whose trigger overlaps 60% with an earlier one is skipped. A command that failed and then worked in a changed form within the next steps is kept as an error→fix lesson without any model. My promise (L2): "Con eso te propone habilidades nuevas. Ella no se cambia sola: vos aprobás cada una".
- S5 Docs: AGENTS.md bullet; the `[PROPUESTAS DE SKILL]` hint mentions what she saw other AIs do.

## Tasks

- T1 S1-S2 transcript readers + redaction (`core/ai_watch.py`) — inline — done (tests 17 passed)
- T2 S3-S4 night task, model step, error→fix lessons, proposals (`skill_proposals.add_lesson`, `maintenance_scheduler` learn_from_ais) — inline — done
- T3 S5 docs, full suite, independent verifier (Risk item 2: secret redaction) — inline + verifier — done (suite 2670 passed, 1 skipped; 557 == 557)

## Log

- L1 (2026-12-22) "una paregunta yo tengo a Eris hay [Image #1] normal pero que hace, espera indicaciones ? almenos si no esta haciendo nada hay almenos mire lo que estoy haciendo con tigo o con las otras IA etc que ella aprenda los comando que tu ejecutas las cosas como las hace y tambien las otra IA de como ahce las cosa etc ella aprenda evolcion comprenda entienda"
- L2 (2026-12-22) My proposal, accepted: read the sessions at night, take out what worked (steps that worked, common errors and their fix, most used commands), propose skills the owner approves; redact secrets and keep everything on the PC; local model or a few times per night. Owner: "si dale armalo".
- L3 Found on this PC: Claude Code 126 jsonl (tool_use/tool_result blocks, `is_error`), Codex 68 jsonl (`custom_tool_call` `exec` whose JS input calls `tools.exec_command({cmd:...})` and `tools.apply_patch`; outputs carry `Process exited with code N`). Kiro only keeps security events, Gemini/Antigravity keeps no transcript: not read.
- L4 Engram mirror pending: `mem_save` refuses while several sessions match this project.
- L5 (2026-12-22) Evidence on the real sessions (read-only dry run, nothing saved): 186 finished sessions in 14 days; redacted digests of all 186 hold no key, username or e-mail (after adding Git Bash paths, the username and e-mails to `redact`). The local `qwen3-vl:4b-instruct` answered `[]` for 4 of 5 sessions and trivial lessons ("usar grep") for the fifth; one Gemini request on the same kind of session gave two full procedures with their reason. So the cloud goes first for at most 2 sessions a night and the local model reads the rest (S3 rewritten). Deterministic error→fix lessons now need an error-looking line, single commands, and never count a `--help` run as the fix: before that they picked harness noise ("Script completed").
- L6 (2026-12-22) Independent verifier (Risk item 2): S1 S3 S4 S5 PASS, S2 FAIL. Leaks: Slack tokens (reached a stored proposal end to end), quoted `Authorization` JSON keys, `curl -u a:b`, env names with a keyword inside (`CLIENT_SECRET_VALUE`, `$env:`), `mysql -pX`, `sshpass -p`, `ConvertTo-SecureString`, quoted values with spaces, `file:///` and 8.3 home paths; lower: `p@ss@host`, Cookie, hf_/npm_/SendGrid/AKIA, `--password abc`; `add_lesson` did not redact itself; text was shortened before redaction; a session cut by the 3-proposal cap lost its other lessons. One correction batch fixed all of them; each probe is a regression test (41 passed). Real sessions after the fix: 186 digests, 0 leaks. Verifier scratch removed.
