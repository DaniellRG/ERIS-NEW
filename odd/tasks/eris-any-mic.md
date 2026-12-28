# ERIS hears him through any audio program

Objective: she hears the owner on the PC and in Discord whatever equalizer (SteelSeries Sonar, FxSound, none) is running, and follows changes without a restart.
Branch: `feature/eris-architecture-consolidation`. Runner: `.venv/Scripts/python.exe -m pytest`.

## Specs

- S1 "yo quiero tanto la Eris normal como Eris de discord pueda saber puedan detectar em microfono bien no importa cual programa este utilizando no importa que programa utilice de ecualizador o cualquier otro programa".
- S2 "ella detecte cuando cambie de programa cuando utilice otro o cuando no estoy utilizando ninguno y de todas forma pueda detectar el audio normal pueda ecuchar normal pueda entender normal".
- S3 "le estoy hablando pero me dice que no me escucha bien o no se por que": she never says she did not hear when she did, and a song named in answer to her question is played.
- S4 Read the eleven videos he sent; for the companion app of `emma180516_` find the repository, "de donde saca la voz que tiene el celebro de donde utiliza", and propose what helps ERIS.

## Tasks

- [x] T1 (S1, S2) PC microphone in a helper process: the real microphone, never an equalizer's; follows device changes, a stalled stream and a dead microphone. Inline.
- [x] T2 (S1) Discord: what the owner says is read from his real microphone when it matches what Discord sent. Inline.
- [x] T3 (S1) The voice filter does not drop a phrase near the limit that names her. Inline.
- [x] T4 (S3) Song named after her question, "con la música X", "¿me escuchas?" answered at once, honest "no te entendí". Inline.
- [x] T5 (S4) Videos and repository. Inline, read-only.
- [ ] T6 suite, tool sync, docs, restart, live check. Inline.

## Log

- L1 (2026-12-27) Request, verbatim: "le estoy hablando pero me dice que no me escucha bien o no se por que yo ahora estoy utilizando el programa Steal series y aveces utilizo el programa [FxSound] y aveces no utilizo nada ninguno de los dos osea yo quiero tanto la Eris normal como Eris de discord pueda saber puedan detectar em microfono bien no importa cual programa este utilizando no importa que programa utilice de ecualizador o cualquier otro programa ella detecte cuando cambie de programa cuando utilice otro o cuando no estoy utilizando ninguno y de todas forma pueda detectar el audio normal pueda ecuchar normal pueda entender normal si me entiendes. arregla eso." Then eleven TikTok links, "quiero que la averigues la investigues ... repositorio en todas partes ... quiero saber de donde saca la voz que tiene el celebro de donde utiliza ... para que peudas mejorar a Eris o Agregarle cosas nuevas o mejorar apartados que esten debiles reforzar optimizar, organizar, enteder, todo".
- L2 Causes. PC: the microphone is opened once at start and never looked at again. The voice filter's limit is 0.35 and his own phrases score 0.25-0.75 (other voices sit around 0.0). Discord: "¿Cómo? No te escuché bien" was said at 16:53 after she had understood "Bad Omens": the guard against songs nobody asked for looked at the last two phrases only, and its fallback line was not true. With Sonar on, Discord sends Sonar's filtered microphone.
- L3 Measured on this PC with Sonar open, both microphones read at the same time: the real one peaked at 760-1249, Sonar's at 86-125 (about 9 times lower). Those were noises, no speech was compared.
- L4 A title written as it sounded is found by YouTube: "Bad Omens diging to love" and "bat omen dian to love" both give "Bad Omens - Dying To Love" first.
- L5 Suite: 3504 passed, 1 skipped, 0 failed; 563 == 563 tools. Restarted 17:19: `Escucho por: Micrófono (YU8)` with Sonar as Windows' default. Pending: his voice on the PC and in a real call, and an equalizer opened or closed while she runs (the restart of the helper was checked by killing it: sound back in about 0.6 s).
- L6 Videos and repository. Capri (`emmanuelquintana/capri-android`, PolyForm Noncommercial: ideas only, no code). Voice: recorded phrases plus Qwen3-TTS 0.6B on the device (the same model as ERIS), or Fish Audio / ElevenLabs with the user's key. Brain: free services without an account, or the user's Gemini or Groq key. Ears: a small offline model for the name, a second transcription for the rest, a boost for quiet microphones and a voiceprint. CLI-Anything (`HKUDS/CLI-Anything`, Apache-2.0): command-line wrappers so an agent can drive programs; not installed.
- L (2026-12-28, owner): "le estoy hablando a Eris pero no me escucha". Two real microphones: in two days the YU8 recognised the owner 37 times, the AB13X 0 of 1220 phrases. After 15 s of silence in the YU8 a noise moved her to the AB13X, whose noises kept her there. Fix: the microphone that recognised the owner is remembered, stays open and gets the turn back. Not proved yet with the owner's voice.
- L (2026-12-28, owner): "yo utilizo como microfono YU8 y como audifono AB13X". The YU8 gives digital silence between phrases, so it always looked dead. A real microphone chosen in Settings is now never left while connected; YU8 chosen there. Also fixed: the levels were read while sound arrived (`deque mutated during iteration`), which ended the helper once.
