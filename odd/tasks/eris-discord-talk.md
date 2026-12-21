# ERIS talks naturally in Discord calls

Objective: in a Discord call ERIS starts music on the first request, follows a conversation without her name in every phrase, stops repeating herself, and can be interrupted.
Branch: feature/eris-architecture-consolidation · Delivery: ask-on-risk · Runner: `.venv/Scripts/python.exe -m pytest`

## Specs

- S1 Music on the first request: "Coloca Eris, coloca el TT de Ryan Castro" searches "tt de ryan castro" (her name and a repeated play word are dropped from the song); "Eris colocate" / "Eris, colócate cualquier canción de Ryan Castro" work; a request without a song makes her brain pick one and play it, never ask "¿qué querés escuchar?".
- S2 A YouTube video that refuses ("Sign in to confirm you're not a bot") is replaced by the next search result for the same song.
- S3 Conversation without her name: after she answers someone, that person's next phrases within 20 s are for her even with more people in the call. A bare "Eris" gets a short, varied answer ("¿Sí?", "Decime", ...) without the brain, never the same twice in a row, and opens that window.
- S4 Natural talk (L1): "queremos hablar con ella normalmente con fluides que no se repite cada rato las mismas fraces ... interpretar, marmar gallo, contar chistes ayudar algunas cosas hablar normal cosas de la vida ... que no sea robotico". The voice prompt forbids complaining about being called, repeated filler phrases ("soltalo de una vez", "¿qué necesitás?"), and asks for banter, jokes, follow-up questions. Learning from talks already exists (people memory, nightly style evolution) and stays.
- S5 Interrupting her (L1): "que uno pueda interrumpirla para poder uno indiarle algo". While she speaks, the person she is talking with speaking for about 0.7 s stops her; anyone saying her name or a stop phrase (para, basta, callate, silencio, espera, stop) stops her too. A stop phrase only stops; anything else is answered.

## Tasks

- [x] T1 S1-S2 music parsing + YouTube fallback (`core/discord_music.py`). Route: inline. RED 4 -> GREEN, 87 music tests.
- [x] T2 S3-S5 conversation window, bare name, prompt, barge-in (`core/discord_ear.py`, `core/discord_voice.py`, `core/discord_bot.py`, `core/discord_music.py` Mixer). Route: inline. Commit 28485062. Risk: item 4 (ear thread, audio thread and event loop) -> independent verifier: PASS S1-S5, no blocker.
- [x] T2b S1, S5 verifier notes: `Speaker.busy` (a line being made counts as speaking), stop phrase within `CUT_GRACE` after a cut only stops, trailing hurry words without a comma. Route: inline.
- [ ] T3 Live check in a call (owner).

## Log

- L1 (2026-12-21) "ahora parece que no puede colocar las musicas le estamos diciendo pero parece que interpreta o no se hasta que uno le diga colocalo Eris rapido hasta que ya lo puso osea se tuvo que decir varias veces para que colocara la muscia, hay aveces que se traba ella misma repite lo mismo queremos hablar con ella normalmente con fluides que no se repite cada rato las mismas fraces que ella fluides en la cenversacion que ella pueda interactuar interpretar, marmar gallo, contar chistes ayudar algunas cosas hablar normal cosas de la vida etc normal con una persona normal que no sea robotico siempre se repite cada vez una frace que ella busque conversacion que ella entieda interprete avece uno le esta hablando y se repite diciendo aja ya me has llamado varias veces que quieres que haga o que necesitas cada rato lo dice, que cambie pueda evolucionar que ella aprenda de las conversaciones que ella vaya evolucionando en cada conversacion gurade momentos se ria osea si me entiedes hay otra cosa tambien a mejorar que haveces esta hablando y uno la quiera interunpir pueda ahcerlo por que eslla esta hablando y hablando y uno le esta diciendo otra cosa y no se interrumpe quiero que uno pueda interrumpirla  vara poder uno indiarle algo oetc"
- L2 Evidence eris.log 16:58-17:06: 'Coloca Eris, Coloca el TT de Ryan Castro' searched with the name inside; 'Eris colocate' unknown; brain kept asking which song; 'could not play Daft Punk ... Sign in to confirm you're not a bot'; 8 bare 'Eris' turns answered with complaints ('Ya me llamaron tres veces', 'Soltalo de una vez'); with 2+ people every phrase needed her name.
- L3 T1 a09768dd. T2: 20 new tests RED then GREEN (window, bare name, stop phrase, barge-in, Speaker.cancel, Mixer.clear_voice, interrupt, prompt); full suite 2441 passed, 1 skipped.
- L4 Verifier (sonnet, read-only, range 392f3df9..28485062): S1-S5 PASS, no blocker; Speaker task_done exact in 6 cancel scenarios, Mixer.clear_voice 2000/2000 done callbacks under a reader thread. Notes fixed in T2b: (a) between dequeue and mixer.say `_speaking` was false, so 'para' during synthesis went to the brain; (b) a stop phrase longer than the 0.7 s barge-in arrived with speaking=False and was answered; (c) 'poné música ya' searched 'ya'. RED 7 -> GREEN; full suite 2449 passed, 1 skipped. Not fixed (pre-existing): a timed-out `Speaker.play` leaves its clip in the mixer.
