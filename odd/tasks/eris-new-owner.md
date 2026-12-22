# ERIS for a new owner ("primer día")

Objective: a fresh install on a new PC starts clean, asks who the person is and what they need, and adapts to that person; the name "Eris" stays fixed. Branch `feature/eris-architecture-consolidation`; delivery `ask-on-risk`; runner `.venv/Scripts/python.exe -m pytest`.

## Specs

- **S1 — Fresh start, adapts to the new person.** L1: "quiero que cuando la lleguen a instalar una persona nueva en una pc nueva ella empieze limpiecita sin nada y ella se adapte a la vida de esa nueva persona de las cosas que hace, de las necesidades que tiene esa persona". Acceptance: with no stored owner name, ERIS has no hardcoded owner in what the model reads or in her runtime lines; the name she uses comes from what the person told her.
- **S2 — First-day questions on every OS.** On first start (no stored owner name) a dialog asks the person's name and what they do / what they need help with, on Windows and Linux. The answers are saved on that PC only: the name in long-term memory identity and the relationship memory, the answers as her first memories (vault `Recuerdos/`, which memory recall reads). OpenRouter stays optional (only Gemini is required, as the existing comment says).
- **S3 — "Eris" is fixed.** L2: "dejale el nombre fijo de Eris que no se pueda cambiar déjalo tal cual". No assistant-name setting is added; wake word, hotwords and prompt identity keep "Eris".
- **S4 — Nothing changes on the owner's PCs.** On this PC the stored name is Daniel, so every place that said Daniel still says Daniel. On the owner's Linux PC the first-day dialog asks once and he answers.
- **S5 — Linux gets the Discord packages.** L2/L3: "si dale arranca con las dos cosas" (first day + the missing Discord dependencies in `requirements-linux.txt`).

## Tasks

| ID | Specs | Route | Status | Commit |
|----|-------|-------|--------|--------|
| T0 | S5 | inline | done | ed4bb7e1 |
| T1 | S1, S4 | inline | done — `core/owner.py` (`owner_name`, `owner_label`, `owner_key`, `greet`, `fill`); RED observed | feat(owner) commit |
| T2 | S1, S3, S4 | inline | done — `@OWNER@` in sections 11/12/24 + the 10 mirrored `prompt.txt` lines; `_inject_owner` runs on every load (cache holds the token, so no cache key needed); RED observed | feat(owner) commit |
| T3 | S1, S4 | inline | done — runtime literals use the helper; declarations, `proactive_comms` (`notify_owner`) and the rutinas-diarias skill neutral; RED observed | feat(owner) commit |
| T4 | S2, S4 | inline | done — `core/first_day.py` + `gui/widgets/first_day_dialog.py`, `main.py` `_first_day` on both OSes; welcome RED observed, dialog tests written after the dialog (passed first run) | feat(owner) commit |
| T5 | S1-S4 | inline | done — AGENTS.md bullet | feat(owner) commit |

Resolved (L9): tracked files with the owner's personal content (`data/knowledge/crack/*`, `auditoria_disco.md`, `materia_*.md`, `mapa_de_la_casa.md`, `pentest_hallazgos.md`, `config/personality_traits.json`, `config/fuentes_aprendizaje.json`) still ship with a fresh clone. Untracking them is not done without his OK.

## Log

- L1 (2026-12-22): "si dale armalo, quiero que cuando la lleguen a instalar una persona nueva en una pc nueva ella empieze limpiecita sin nada y ella se adapte a la vida de esa nueva persona de las cosas que hace, de las necesidades que tiene esa persona, si me entiede pueda hacer todo lo que esa persona quiera que haga las cosas, se adapte unn entorno nuevo, una nueva vida para esas personas que la lleguen a instalar en sus pc"
- L2 (2026-12-22): "dejale el nombre fijo de Eris que no se pueda cambiar déjalo tal cual, aaa pero ahora pensandolo yo a Eris la quiero instalar en mi pc el de linux para tenerla aya tamibien te acurdas que yo iba a estar trabajandola tanto en esta pc como en la otra de linux y que cada cambio se pueda actualizar salga una ventanna flotatne que se actualice tanto como realice cambios en esta pc como en la otra pc de linux mi pregunta no afectara lo que vamos hacer?"
- L3 (2026-12-22): "si dale arranca con las dos cosas, y lo que hablamos anterior mente que si la persona quiera instalar a Eris en unna pc nueva que se adapte a una nueva vida con esa persona etc tambien es posible que es una instalacion limbia"
- L4: mapping found the name already asked on Windows only (`main.py` dialog → `memory/long_term.json` identity.name = Daniel here; `data/relationship.json` user_name empty); Linux `setup_wizard` asks only keys. Hardcoded "Daniel": 3 prompt sections (10 lines, mirrored in `prompt.txt`) and ~12 runtime strings. Memory, vault, data and config are already per-PC (gitignored).
- L5: T0 committed ed4bb7e1 (sync tests 84 passed).
- L6: on this PC `owner_name()` = Daniel, the loaded prompt holds "Daniel" 10 times and no `@OWNER@`; differential check: every prompt source equals the base commit once `@OWNER@` reads Daniel (only "SI DANIEL" becomes "SI Daniel"). 15 new tests in `tests/test_new_owner.py`. Tracked knowledge docs about the owner (`LIBRO_CONOCIMIENTO_MAESTRO.md` "Para Daniel" notes, `asistente_opencode.md`, `manual_opencode_completo.md`, skill `build-install-eris`) left for the owner's decision; "Creador: Daniel" in `eris_self_knowledge.md` is a fact and stays.
- L7: Engram mirror pending (mem_save refused: several active sessions match the project).
- L8: native review lineage `review-8568c453ab573de8` (lenses readability, reliability; owner granted). One finding: `_first_day` dropped the QApplication reference, so the dialog could have no live app. Fixed in aeab65d5 (keep `app`); targeted validation approved, acknowledged. Full suite before it: 2601 passed, 1 skipped; validate_tools 557 == 557. Risk: none (requested change; prompt sources equal the base once `@OWNER@` reads Daniel). Nothing pushed.
- L9 (2026-12-22): "sacalos de GitHub y subilo todo". The owner's crack files, audits, course notes (`materia_*`, `LIBRO_CONOCIMIENTO_MAESTRO.md`), house map, pentest notes and captures are untracked (`git rm --cached`, local copies kept) and ignored in the per-PC section of `.gitignore`; `tests/test_sync_paths.py` pins them (RED 9 failed, then 93 passed with test_code_sync). They remain in the public Git history; removing them from history needs a rewrite and force push (owner decision).
