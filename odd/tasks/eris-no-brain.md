# ERIS never says "No hay backend de lenguaje disponible" again

Objective: a per-minute limit costs seconds, not an hour, and there is always a brain left on the PC.
Branch: `feature/eris-architecture-consolidation`. Delivery: ask before pushing. Runner: `.venv\Scripts\python.exe -m pytest`.

## Specs

- S1. "he estado utilizando a Eris y me para diciendo no hay baken de lenguaje disponible no se por que dice eso?" (2026-12-27): find why and fix it.
- S2. A Gemini model that answers 429 for its limit per minute rests what Google says (`retryDelay`), never an hour; the day's limit rests an hour. Every part of ERIS shares that, because the limit belongs to the model.
- S3. In the middle of a job she waits for the minute to pass instead of losing the work; at the start of a turn she waits only a few seconds.
- S4. One request weighs about a quarter less (its tools, about 40% less): tools that do not fit the request travel as a summary. No tool she used before stops being offered.
- S5. An OpenRouter model without credit, busy or empty is not asked again every turn.
- S6. Last resort in the owner's chats: the local model, with a few tools. Only when that fails too she says it, in words he understands.

## Tasks

- [x] T1 (S2, S3) `core/gemini_quota.py`, used by the chat, `model_router`, `agent_architecture` and `gemini_voice`. Inline.
- [x] T2 (S4) Light tool declarations. Inline.
- [x] T3 (S5) OpenRouter rests. Inline.
- [x] T4 (S6) Local last resort and plain words. Inline.

## Log

- L1 (2026-12-27, verbatim): "si dale reinica y continua, he estado utilizando a Eris y me para diciendo no hay baken de lenguaje disponible no se por que dice eso?" "otra cosa quiero que le coloques la skin, el plugin de los videos que te mande para que pueda controlar los programas sepa manejarlos busca el repositorio, tambien sigue colocandole las cosas que tenga capri"
- Evidence: three spoken turns in 25 minutes ended with that sentence (22:35, 22:43, 22:47). At 22:29-22:32 the three Gemini models answered 429 and rested one hour; at 22:50 two of them answered in 1 s. A single oversized request returned `GenerateContentInputTokensPerModelPerMinute-FreeTier`, 250000, `retryDelay: 55s`. One of her requests weighs 47,000-52,000 tokens (30,000-35,000 are 120 tool declarations, filled up in file order; 16,700 the system prompt), so five in a minute reach the limit. OpenRouter: no credit (402 every turn) and 50 free requests a day, whose models answered 429 or nothing.
- The local model (`qwen3-vl:4b-instruct`) chose the right tool in 5 of 5 requests in 1-2 s (14 s to load) next to the voice server.
- T1: `core/gemini_quota.py`; 16 tests (`tests/test_gemini_quota.py`). T2: `_in_short`, whole-word domains, 30 tools described in Spanish with his words; measured with Google's counter: 35,324 -> 20,237 tokens ("coloca una música en youtube"), 34,531 -> 24,537 ("abre el programa clipforge studio"); the 46 real turn/tool pairs of the learning log are all still offered (34 whole, 12 short). T3-T4: `core/local_chat.py`, `_OPENROUTER_REST`, `_last_resort`, `in_plain_words`; 19 tests (`tests/test_brain_fallback.py`).
- Tried for real with the cloud marked as spent and no real tool run: "Eris, abre Spotify" -> `open_app(Spotify)` in 17 s (the model had to load), "súbele el volumen a 60" -> `system_volume(60)` in 4 s.
