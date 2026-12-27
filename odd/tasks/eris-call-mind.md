# ERIS understands, obeys and learns in Discord calls

Branch `feature/eris-architecture-consolidation`. Delivery: work-unit commits; push only when the owner says so.
Tests: `.venv/Scripts/python.exe -m pytest tests/test_call_orders.py tests/test_call_mind.py tests/test_discord_*.py`.

## Specs

- S1 Orders are carried out the first time: "uno le esta habloando que borre toda la cola pero no lo hace". Clear the queue, cancel everything, drop this song, "esa no es", again, now, next, remove one.
- S2 She never says she did something with the music that did not happen.
- S3 "se queda enstanncada en lo mismo": while music plays she does not answer people singing; "cállate" / "silencio" keeps her quiet until someone names her or gives an order.
- S4 "uno le tienen que estar repitiendo simpre": a request cut in pieces ("Eris." "Coloca." "<song>", or "<song>" "de <artist>") is one request.
- S5 "quiero que sepa quienn esta enn las llamada sepa identificar quien le esta hablando".
- S6 "quiero que ella aprende simpre aprenda de todo lo que uno habla ... aprenda evolucione las conversaciones las palabras, ella exprese los mismo mame gallo, osea lo que uno diga lo aplique".
- S7 She stays fast through a long call (no quota spent on lyrics).
- S8 "mira lo que encontre": look at the Discord repositories the owner sent.

## Tasks

- [x] T1 (S1, S2) `core/call_orders.py`, player verbs, brain tags, claim check. Inline.
- [x] T2 (S3, S4, S7) who and when she answers in `core/discord_ear.py`. Inline.
- [x] T3 (S5, S6) `core/call_mind.py`: who is there, what was just said, words, facts, songs. Inline.
- [x] T4 (S1-S7) suite, tool sync, docs, restart, check against the real log. Inline.

## Log

- L1 2026-12-27, the owner, verbatim: "mira lo que esta pasando registra la llamada quiero que s este simpre pendiente lo que uno le pida mira loq ue sicede uno le esta habloando que borre toda la cola pero no lo hace uno le pide otra cosa pero se queda enstanncada en lo mismo, uno le tienen que estar repitiendo simpre hasta que lo hace varias veces mira todo el registro de conversacion, tambienn quiero que sepa quienn esta enn las llamada sepa identificar quien le esta hablando, quiero que tambien pueda innterpretar quiero que ella aprende simpre aprenda de todo lo que uno habla, quiero que ella simpre evolucione aprenda simpre pueda interpretar pueda hacer las cosas que uno le pida, mira todo el registro de llamada para que veas lo que pasa y asi soluciones los problemas mira revisa los problemas quiero que aprenda evolucione las conversaciones las palabras, ella exprese los mismo mame gallo, osea lo que uno diga lo aplique etc mira todo soluciona las coas" + links to otnc/discord-mcp-cli, martusha89/discord-claude-full-mcp, DevRohit06/discli and v-3/discordmcp.
- L2 Causes read in `eris.log` of that call (15:04-16:19):
  - "borra toda la cola" matched the word "cola" and only recited the queue; no order to clear it existed.
  - "Deja de reproducirla, cancélala" was answered "¡Listo, ya quedó en silencio!" with no action (no tag), and the same for "agrega ahora ...".
  - Regexes matched inside sentences between friends; "pon la canción la que te está pidiendo" searched those words.
  - Every sung line inside the 20 s window got a reply, and each reply opened the window again: about 40 replies to lyrics.
  - Those replies spent the daily quota of the fast model at 15:41: median answer 1.2 s before, 3 to 8 s after.
  - "neblina de Anuel AA" became "Niv Al - Anuel AA": the artist alone passed the sounds-alike check.
  - A phrase the music took was not kept as music talk, so the correction that followed was refused.
  - Noise written as English went a second time through Whisper (2 to 13 s) while everyone waited.
- L3 Replay of the 644 phrases of that call through the new listener: 20 questions to the brain where there were 96 replies; "borra toda la cola", "Cancela todo.", "deja de reproducirla, cancélala" and "narcóticos" + "de Bryant Myers" are carried out the first time.
- L4 The first study of the call kept orders and lyrics as slang, and a nickname that was a misheard name. The prompt was narrowed, a nickname must be heard twice, and a rule that would make her refuse requests is not a lesson.
- L5 Live check with her real brain (4 turns, 0.8-1.3 s): she named who was speaking, played what another person had asked for, and removed a song from the queue with its tag.
- L6 S8: the repositories (Discord MCP/CLI servers) let an outside agent send messages and manage a server; ERIS has her own bot with voice, music and permissions, so nothing was installed. `@djsk/discord-mcp`, in the pasted configuration, is another package than the ones recommended and would receive the bot's token.
- L7 Restarted on 2026-12-27 16:40 with 2d283832: Discord active, new hearing on, cascade voice on, no traceback in the session log. Not checked yet: a real call with this code.
