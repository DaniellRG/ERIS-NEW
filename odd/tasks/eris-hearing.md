# ERIS understands what the owner says

Objective: the words she answers are the words he said, on the PC and in Discord calls.
Branch: `feature/eris-architecture-consolidation`. Tests: `python -m pytest tests/test_speech_text.py`.

## Specs
- S1: she understands a spoken request ("le dije que que reproducirá tal musica, me coloco fue otra cosa"; "me responde con otra cosa sin sentido como si no me entendiera").
- S2: "le hablaba que lo quietara y parece que no me entendía": pause and stop work by voice while music plays.
- S3 (assumption): "Eris, entrá al Discord" said on the PC joins the call instead of opening the app.
- S4: "Eris le estamos hablando y no nos escucha": a hung model never leaves her silent for a minute in a call.
- S5: she puts on no music nobody asked for.

## Tasks
- [x] T1 (S1, S2) inline: one shared speech-to-text, `core/speech_text.py` (Parakeet, Whisper as backup)
- [x] T2 (S1, S2) inline: misheard song titles corrected before searching; "posa" is a pause
- [x] T3 (S1) inline: `[TE HABLA POR VOZ]` turn note: read by sound, ask to repeat, never invent a topic
- [x] T4 (S3) inline: `discord_bot.desktop_call`
- [x] T6 (S4) inline: `patience` per model on spoken turns; an empty reply tries the next Gemini model
- [x] T7 (S5) inline: `Listener._music_talk`; artists removed from the hints
- [ ] T5 the owner's own voice and microphone confirm it

## Log
- L1 (2026-12-27, owner): "oye ahorita conecte a Eris al discord en la llamada le dije que que reproducirá tal musica, me coloco fue otra cosa le hablaba que lo quietara y parece que no me entendía, le seguia hablando, pero ella hablaba de otra cosa algo que no le pedía,  y no se que le pasaba le insistia pero ella hablaba de otra cosa como si no me entendiera"
- L2 (2026-12-27, owner): "mira ahora la saque del discord ahora estoy hablando con ella le dije otra cosa y me responde con otra cosa sin sentido como si no me entendiera"
- L3 cause: Whisper `base` wrote other words ("títima pregunto de baponi", "posa", "Eres") and the brain answered those.
- L4 measurement: synthetic Latin American voices (es-CO/PE/VE/MX, 30% faster, room echo and noise), words wrong and median time per phrase on the Ryzen 7 5700G.

| Ear | Noise 20 dB below, 14 phrases | Same noise, 14 other phrases | Noise 8 dB below | Time |
|---|---|---|---|---|
| Whisper base (before) | 34% | 44% | 64% | 0.5-0.9 s |
| Whisper small | 30% | - | 54% | 1.7-2.1 s |
| Whisper large-v3-turbo | - | - | 43% | 7.9 s |
| Parakeet with hints (now) | 11% | 7% | 29% | 0.2 s |

  The first set names artists that are in the hint list; the second mostly does not. Not measured with the owner's real voice.
- L5 (2026-12-27, owner, screenshot of the call): "Eris le estamos hablando y no nos escucha mira si quieres as la prueba"
- L6 cause: she heard "Alô Eris?" at 14:54:13, but gemini-flash-latest hung for 59 s and the call has one worker. At 14:55:18 an empty Gemini reply cost 30 s more in other providers. Of 158 call replies in the log: median 1.3 s, 12 over 8 s, longest 70.7 s. She also played "Dua Lipa - Houdini" unasked, and "Bad Bunny content" was written where it probably was not said.
- L7 without artists in the hints the synthetic sets give 14% / 7% / 36% of the words wrong (before 11% / 7% / 29%); titles are corrected later by `song_as_meant`.
