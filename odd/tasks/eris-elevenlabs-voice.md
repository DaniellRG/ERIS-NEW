# ERIS — Her voice from ElevenLabs

**Objective:** ERIS speaks with the voice the owner made on elevenlabs.io, connected from Settings with one key.
**Branch:** feature/eris-architecture-consolidation · **Delivery:** local work-unit commits; the push is the owner's decision.
**Test runner:** `.venv\Scripts\python.exe -m pytest tests/test_eleven_voice.py tests/test_eleven_panel.py -q`, then the whole suite once.

## Specs

- **S1.** Owner: "oye tengo una voz en Elevenlanbs pero como se lo conecto a Eris […] la voz que cree se llama Eris". She says every reply with that voice: spoken and typed turns on the PC, the lines she starts herself, Telegram voice notes and Discord calls.
- **S2.** Connecting is pasting the key and a few clicks in Settings → Voz y audio: "Conectar" lists the voices of the account with the one named like her already picked, "Probar" says a phrase, "Guardar cambios" keeps it. No restart.
- **S3.** The key stays on this PC (`config/api_keys.json`), is never shown, logged or put in an error, and travels only to `api.elevenlabs.io` (no redirect is followed).
- **S4.** She is never mute: without credits, with a wrong key, a missing permission, a deleted voice or no network, the voice of this PC says that text (the cloned one, loaded when it is needed; Edge meanwhile). A cause that lasts is told to the owner once, in words, with what to do; it is tried again when the credits renew or when the key, voice or model changes.
- **S5.** Credits are scarce (free plan: 10,000 a month; she says about 4,200 letters a day). The default model costs half a credit per letter, replies go in short blocks so what an interruption leaves unsaid is not paid, and she can say how many are left.
- **S6.** While ElevenLabs speaks, the voice server of this PC (about 7 GB) is not loaded, and a full-screen game does not change her voice.
- **S7.** She changes voice when asked: "usá tu voz de ElevenLabs", "volvé a tu voz de antes".
- **S8.** `gemini`, `qwen_clone` and `edge` keep working as before.
- **S9.** The voice test button of Settings works on Windows (it called `pacat`, a Linux program).

Assumption: the voice made with Voice Design in December 2026 was designed for Eleven v4, so the default model is `eleven_v4_turbo` (documented only through the Text to Dialogue websocket), with `eleven_flash_v2_5` saying the text when that model refuses.

## Tasks

- [x] T1 — S1, S3-S5 — inline — `core/eleven_voice.py` with its tests.
- [x] T2 — S1, S4, S6-S8 — inline — every place that chooses her voice (cascade, typed turns, Live, game mode, idle, start, self check, tool).
- [x] T3 — S2, S3, S9 — inline — `gui/widgets/eleven_panel.py` in Settings, the voice test on Windows.
- [x] T4 — S1-S9 — inline — prompts, AGENTS.md, whole suite, commit.
- [x] T5 — S1, S2 — owner — the real voice: needs the owner's key pasted in Settings (never in a chat).

## Log

- **L1 (owner, 2026-12-28, verbatim):** "oye tengo una voz en Elevenlanbs pero como se lo conecto a Eris [Image #1] [Image #2] la voz que cree se llama Eris [Image #3]". The pictures show the API page, a key list with "NuevaclaveEris" (27 dic) and the voice "Eris", Spanish, Mexicano.
- **L2:** The ElevenLabs code was removed on 2026-12-03 at the owner's request (`eris-remove-voicebox-elevenlabs.md`), so nothing could take the key. This is a new module, not the old one.
- **L3 (official docs read on 2026-12-28):** `POST /v1/text-to-speech/{voice_id}/stream?output_format=pcm_24000` with the `xi-api-key` header; `eleven_v4_turbo` through `wss://api.elevenlabs.io/v1/text-to-dialogue/stream-input`; the key needs "Text to Speech", "Voices" (read) and, for the credits, "User" (read). Free plan: 10,000 credits a month, usable from the API with designed voices, not with Voice Library ones, for non-commercial use. v4, v3 and Multilingual v2 cost 1 credit per letter; Turbo, Flash and v3 Conversational 0.5.
- **L4 (real service, made-up key):** HTTP answers 401 with `code: "unauthorized"` and the precise cause in the older `status: "invalid_api_key"`, so both fields are read; the websocket opens in 0.28 s and answers `{"message", "error": "invalid_api_key", "code": 1008}`.
- **L5 (her own log, counts only):** 74 replies and 16,804 letters between 24 and 27 December, 6,970 on the busiest day: at half a credit per letter the free plan lasts about five days of use a month, at one credit about two and a half.
- **L6:** Using a sample of that voice as the reference of the local cloned voice would be free and unlimited, but ElevenLabs' use policy forbids using its output to develop or improve other AI models and does not say whether a reference counts, so it is not done.
- 2026-12-28: the owner connected the account; a real phrase gave its first sound in 0.69 s (2.6 s of sound in 3.3 s), not played aloud. How it sounds to the owner is still to be heard.
