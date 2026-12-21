# ERIS answers fast and sensibly in Discord calls

Objective: in a Discord call ERIS always has a brain to answer with, ignores transcription noise, answers short and starts speaking sooner, and knows what Discord lets her do.
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Runner: `.venv/Scripts/python.exe -m pytest`

## Specs

- S1 Never "No hay backend de lenguaje disponible" (L1: "dice que no hay baken de lenguaje disponible"). The text chat walks the Gemini `chat` model chain (`model_for_conversation` first, then `core.model_config.chain("chat")`) when a model answers 429/404, skipping that model for 1 h / 24 h, before leaving Gemini. A Discord brain that still gets no answer asks the local Ollama model (`local_vision_model`, default `qwen3-vl:4b-instruct`) with a short prompt; if that fails too, a call stays silent and a chat gets a short natural line, never the error text.
- S2 Noise is not a question (L1: "comienza a inventar cosas alucinar responder aveces incuerencia"). Without her name, a phrase under 3 words, or one with non-Latin letters (Whisper writes Cyrillic on noise), is not answered and does not cut her. With her name it is answered as before.
- S3 Short spoken answers (L1: "aveces no habla fluida"). The call prompt asks for one or two short sentences unless asked for a joke or story, and says a voice transcript can be wrong: a phrase that makes no sense gets a short "¿qué?" style line, never a riddle about the words. A spoken reply is cut at a sentence end after about 350 characters.
- S4 She starts speaking sooner (L1: "necesito que responda al instante"). The first spoken piece of a reply is its first sentence, cut to about 70 characters, so the voice starts while the rest is made.
- S5 Music parsing: "¿Puedes reproducir películas o algo así por el estilo?" is not a song (películas/pelis/series); "quitá/sacá la música|el video|todo" stops the music while it plays.
- S6 Streams (L1: "me gustaria que Eris pueda ver transmisiones"): Discord does not send video or screen shares to bots, so she cannot watch a stream; both Discord prompts say so and she never pretends to watch one. She can see images posted in the chat.
- S7 Investigate `CryptoError decoding packet data` (128 in one call, 17:39-18:09): audio lost before Whisper. Assumption: DAVE decryption fails for some packets; investigation only until a cause is found.

## Tasks

- [x] T1 S1 Gemini chain walk in `core/gemini_text_chat.py`; Discord brain local fallback and silent failure. Route: inline. Risk: item 3 (text chat failover is shared by the desktop) -> differential check + tests of the old order.
- [x] T2 S2-S4 noise filter, call prompt, short replies, quick first piece (`core/discord_ear.py`, `core/discord_bot.py`). Route: inline.
- [x] T3 S5-S6 music parsing, Discord limits in the prompts. Route: inline.
- [x] T4 S7 CryptoError investigation. Route: inline, read-only. No change (L4).
- [ ] T5 Live check in a call (owner).

## Log

- L1 (2026-12-21) "Eris se demora en responder, Eris aveces no habla fluida, me gustaria que Eris pueda ver transmisiones, que responda instante, dice que no hay baken de lenguaje disponible , comienza a inventar cosas alucinar responder aveces incuerencia necesito que responda al instante Eris en las conversaciones, que sepa manejar concer a las personas aprender entern coexistir saber utilizar discord miras el registro de conversaciones"
- L2 Evidence, eris.log session 17:35:59 (call 17:39-18:09): 285 transcripts, 76 answers, 71 cuts. Hearing median 1.2 s (p90 3.8 s), brain median 1.3 s: the brain is not the slow part. Spoken time per answer up to 29.8 s. Gemini `gemini-3.1-flash-lite` (the only Gemini model the text chat tries) answered 429 at 18:05; OpenRouter paid model 402, free models 429; Groq/xKiro have no key; Ollama disabled (`ollama_model` llama3.2 not pulled; only `qwen3-vl:4b-instruct` is) -> 5 spoken "No hay backend de lenguaje disponible." She answered fragments in the talk window ("Caimucho", "el", "T-t-t-t...", Cyrillic "SerЕНtes,чille") with long riddles; Soul: "No te hablando contigo de lo que estoy hablando conmigo". 128 CryptoError packets. "¿Puedes reproducir películas o algo así?" played a YouTube video; "Eris, quita todo" got "¡Listo, ya quedó en silencio!" without stopping anything.
- L3 T1-T3: RED 21 (gemini chain 6 incl. the 2 old tests needing `_MODEL_COOLDOWN`, ear noise/voice_parts 9, bot fallback/prompts/stuck 5, music 3) -> GREEN; full suite 2475 passed, 1 skipped. Risk item 3 (shared text-chat failover): old behaviour pinned by `test_other_errors_keep_the_old_behaviour`, `test_a_quota_error_gives_up_in_seconds...`, `test_chat_moves_to_openrouter...`. Live probe of `_local_answer` with qwen3-vl:4b-instruct: 16.2 s cold, 3.0 s warm, sensible Spanish answers.
- L4 T4: `CryptoError decoding packet data` is logged by voice_recv `reader.callback` when the transport (xchacha20 RTP) decryption fails, before DAVE; 128 packets x 20 ms = ~2.6 s lost in 30 min, in short bursts. Not the cause of the bad transcripts (cross-talk + Whisper `base`). Possible lever, not done: `cascade_stt_model` small (better words, ~2-3x slower hearing).
