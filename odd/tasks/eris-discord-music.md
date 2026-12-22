# ERIS plays music in Discord calls

Objective: ERIS plays and controls music in the owner's Discord calls (YouTube and Spotify links or a song name), by chat and by voice.
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Runner: `.venv/Scripts/python.exe -m pytest`

## Specs

- S1 Play music: "Eris, poné <canción>" (or a YouTube link or playlist) plays it in the call; while a song plays, a new request goes to the queue. User words (L1): "hay bot que uno puede utilizar para colcoar musica coger de youtube o de spotify ahora que Eris no pueda osea no tiene sentido Eris puede y tiene que hacerlo".
- S2 Spotify: a Spotify track, album or playlist link plays the same songs, found on YouTube by "artist - title" (Spotify itself cannot be streamed). No Spotify keys needed.
- S3 Control: pausa, seguí, siguiente, pará la música, volumen N / subí / bajá, qué suena, cola. Controls only act while there is music; otherwise the phrase goes to the normal chat.
- S4 Where: by chat in the owner's servers (when named, like today), by the owner's private chat, and by voice in the call (named, or alone with her). Only in the owner's servers. Anyone in those servers can control the music.
- S5 Her voice over the music: while she speaks the music is lowered, then comes back.
- S6 Safety: audio is streamed, never saved; ffmpeg runs as a fixed argv (no shell); a playlist adds at most 50 songs, the queue holds at most 100.
- S7 Call fix (L2): she did not answer in a call with 2 people because Whisper wrote her name "Eres", "Eri", "Epeis". Whisper is told her name (`hotwords="Eris"`) and the name check accepts the common misspellings ("eres" only when called out, followed by `,` `!` `?`).
- S8 (L8) She understands "colocá"/"metele"; a request in other words ("colocá una cualquiera", "usá Jockie y poné algo") makes her brain pick a song and start it with `[MUSICA: ...]`; she never claims music she did not start; she does not drive Jockie (bots cannot command bots).
- S9 (L10) The queue works in a call: a song asked for while paused resumes the music; "reproducí la música que está en cola" / "poné la cola" / "seguí con la cola" resume ("qué hay en la cola" still lists it); "poné A y después B, luego C" queues them in order; several `[MUSICA: ...]` tags queue every song; her brain sees `[MÚSICA EN LA LLAMADA: suena X (en pausa); en cola: ...]` so she never claims a song plays when it does not.

## Tasks

- [x] T1 S7 call fix: `core/discord_ear.py` hotwords + name regex, tests. Route: inline. Commits: 86794a8a, b26e5428 (review correction), next commit (advisories).
- [x] T2 S1-S6 `core/discord_music.py` (commands, Spotify, YouTube, Mixer, MusicPlayer) + wiring in `core/discord_bot.py` and `core/discord_ear.py`, tests, AGENTS.md. Route: inline (one unit, no writer reason). Commits: 86794a8a, b26e5428 (review correction), next commit (advisories). Risk: item 4 (audio thread, ear thread and event loop share the Mixer/player) -> independent verifier.
- [x] T4 S8 colocá + brain music tag. Route: inline. Commit: see git log (fix(discord): she understands colocá...).
- [x] T5 S9 queue in a real call. Route: inline. Commit: see git log (fix(discord): the queue keeps playing...).
- [ ] T3 Live check in a real call (owner).

## Log

- L1 (2026-12-21) "dime ella puede colocar musisca en dicord pueda controlar esa parte etc"
- L2 (2026-12-21) "le estasmos hablando pero coo que se demora en responder no me escucha no dice nada se queda estaticva que pasa / y ademas hay bot que uno puede utilizar para colcoar musica coger de youtube o de spotify ahora que Eris no pueda osea no tiene sentido Eris puede y tiene que hacerlo"
- L3 Evidence for S7: eris.log 15:28-15:31 shows every utterance transcribed, one answer only ("Eris, ¿me escuchas?"); the rest had "Eres"/"Eri" and 2 humans in the call, so `should_answer` stayed quiet. Fixed, 101 discord tests green, ERIS restarted 15:33.
- L4 Probes: yt-dlp 2026.12.12 `ytsearch1:` gives an opus stream URL in ~4 s; Spotify `open.spotify.com/embed/<kind>/<id>` `__NEXT_DATA__` gives the entity (track: name + artists; playlist: trackList title/subtitle, 50 items) without keys. `requirements-linux.txt` has no discord.py (follow-up).
- L5 T2 done: 43 music tests + 10 wiring tests RED then GREEN; full suite 2378 passed, 1 skipped. Live chain without Discord: Spotify track -> 'ytsearch1:Rick Astley - Never Gonna Give You Up' (0.3 s), ffmpeg stream read through Mixer, 250/250 frames, peak 13832 (4.3 s); Spotify playlist -> 50 songs. ERIS restarted 15:46, Discord up in Spoiler and Soul.
- L6 Verifier (independent, read-only, base d082f61d): S1-S7 PASS; 2 blockers in MusicPlayer: B1 stop/leave while a song was opening still played it and leaked its ffmpeg; B2 a song ending during a skip started two songs and dropped one. One correction batch: generation counter bumped by stop() + asyncio.Lock around starts + music_ended ignored while a start is in flight; probes became 2 regression tests. Recheck limited to the blockers (verifier's probe): B1 PASS, B2 PASS, no leak, threading probe 0 errors. Full suite 2380 passed, 1 skipped; validate_tools 557 == 557.
- L7 Native review (RDD on, assess escalated item 4, owner granted consent; lenses risk + resilience; lineage review-12f761437f970f90): R4-001 CRITICAL, a play word inside another request ('me toca ir al medico', 'pon una alarma') hijacked the owner's private chat; one bounded correction b26e5428 (play word must open the request, alarms/reminders never songs, 8 tests); targeted validator approved; acknowledged, authority burned. Advisories fixed in a separate commit: R4-002 stop during a lookup now cancels it, R4-003 ffmpeg -rw_timeout so a stalled stream cannot freeze her voice, R1-001 queue-full check before the lookup and at most 2 lookups per server. Live: 'despacito' 100/100 frames with -rw_timeout. Full suite 2391 passed, 1 skipped.
- L8 (2026-12-21) "nada sigue si colocar musica, [Image #1]  si quiere que utilice el bot de poner musica que ella entienda como funciona y que utilice el bot para ponner musica"
- L9 Evidence: eris.log 16:14-16:15: 'Eris Colocatech, ambéa de Bad Bunny. Utiliza Jokey Music', 'utiliza Yoshi Music y coloco una canción cualquiera', 'colocalo tú misma' -> no music command ('coloca' missing, play word not first), the brain answered 'Ahí te la pongo' without playing. Fix: verbs + brain tag; live brain probe returned '[MUSICA: Hans Zimmer - Time]' for 'colocá una canción cualquiera'.
- L10 (2026-12-21) "estamos haciendo prueba de colocar musica varias musicas en cola pero parece Eris no da para ponder muscia en cola barias musica en cola donde osea la primera musca tal la segunda musica tercer musisca etc poder agregarle a Eris una musca de cola y valla reproduciendo una por una si em entiedes"
- L11 Evidence: eris.log 16:33 CHAMBEA played; 16:34 'pausa la canción' paused it; 16:36 Tití queued behind the paused song (the queue only moves when a song ends); 16:39 'reproduce la música que está en cola' parsed as the queue question; the brain said 'ya la tiré al sistema' with no idea of the state. Fixed per S9.
