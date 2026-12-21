# ERIS on Discord
Objective: ERIS joins the owner's Discord server "soul": writes in text channels, joins voice calls, listens and speaks with her voice, greets and says goodbye, leaves when the call empties, with a playful personality.
Branch: feature/eris-app-control · Delivery: ask-on-risk · Tests: `QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe -m pytest tests -q -p no:cacheprovider --ignore=tests/test_ide_full.py`

## Specs
- S1 Setup: the owner creates the bot in the Discord Developer Portal; `scripts/discord_setup.py` reads the token hidden, checks it, saves `discord_bot_token` (no BOM), prints the invite link, and pairs the owner (who DMs the bot a one-time code). The token never appears in chat, logs or errors.
- S2 Where she lives: only servers whose Discord owner is the paired owner (the user's "soul": "hay un servidor que se llama soul que yo soy su creador"). Any other server or DM from a stranger is ignored.
- S3 Text: "que peuda escibir en discor" — she answers when mentioned, named ("Eris") or replied to, with the desktop brain and a Discord personality: "pueda contar shistes blomear sacarsmo, mamar gallo, osea tenga una personalidad chebre". Assumption: in Discord she runs NO tools for anyone (conversation only), because other people in the server could otherwise drive the owner's PC.
- S4 Voice: "pueda entrar a una llamada de discor pueda hablar … pueda escuchar pueda hablar en llamadas". She joins a voice channel when the owner asks or when the owner joins one, speaks with her voice (same TTS as desktop), listens to each person (faster-whisper) and answers when addressed or in a natural pause.
- S5 Social: "si la gente se descocta o se sale de la llama interprete y se salga por si sola se despida, o salude noraml como un ser humano". She greets people who join, says goodbye to people who leave, and leaves (saying goodbye) when nobody else is in the call.
- S6 Personality and learning: "quiero mejorar la personalidad de Eris que pueda aprender desarrolar su habla … que vaya evolucionando este aprendiento simpre". She remembers people in the server (names, jokes, topics) and her style evolves from conversations.

## Tasks
- T1 S1-S3 Setup script, owner pairing, guild allowlist, text replies with personality (no tools). Route: inline. — done 294d5518 (23 tests; RED not observed separately: new module)
- T2 S4-S5 Voice join/leave/greet/speak. Route: inline. — done eba87397 (22 tests; real TTS -> 48k stereo checked); live test pending the owner's bot
- T3 S4 Voice listening (DAVE-encrypted receive) + turn taking. Route: inline. — built 88c64a0a (19 tests; own DAVE wrapper over discord-ext-voice-recv 0.5.2a179); live test pending
- T4 S6 Per-person memory and evolving style. Route: inline. — memory done ab91b9c8 (eris-foundations T11c); evolving style in eris-foundations T11d
- T5 Independent security verification + live test in "soul". — pending

## Log
- L1 2026-12-15 User (original request, Discord part): "otra cosa que tambien quiero que pueda entrar a una llamada de discor pueda hablar pueda sugerir pueda contar shistes blomear sacarsmo, mamar gallo, osea tenga una personalidad chebre que peuda escibir en discor pueda mandar audio cosas etc entrar al discor pueda escuchar pueda hablar en llamadas que si la gente se descocta o se sale de la llama interprete y se salga por si sola se despida, o salude noraml como un ser humano … hay un servidor que se llama soul que yo soy su creador … OSEA yo quiero mejorar la personalidad de Eris que pueda aprender desarrolar su habla comunicarce de una manera genial expresarce de una manera como si fuera un ser humano que vaya evolucionando este aprendiento simpre eris este aprendiendo siempre"
- L2 2026-12-15 User: "bueno por mietras ves haciendo ahora en el de Discord"
- L3 Research: discord.py 2.7.1 (voice extra pulls davey) sends DAVE-encrypted voice. Receive: discord-ext-voice-recv 0.5.2a179 cannot decrypt DAVE; community fix voice-recv-dave decrypts per frame with discord.py's dave_session (third-party, unverified: read for the approach, do not install). Sources: https://github.com/Rapptz/discord.py/pull/10300, https://github.com/omarthailand2231/voice-recv-dave, https://github.com/kzndotsh/awesome-discordpy/pull/72
- L4 2026-12-15 T1+T2 committed, suite 1705 passed. Waiting for the owner to create the bot (Developer Portal, Message Content Intent) and run scripts/discord_setup.py before live tests and T3 (listening).
- L5 2026-12-15 User: "cuando le estoy hablando en Discor por audio en llamada no me contesta Eris en la llamada me contesta es Eris la principal … quiero que ella sepa que si entra ella a una llamda de discord solamente me conteste en discord … y ya cuando se salga pueda hablar normal desde la interfaz de Eris normalmente". Done 26744eb1: DesktopMute mutes the desktop voice while her own voice state is in a call and restores the owner's choice after. T3 listening built in 88c64a0a. Suite 1728 passed.
- L9 (2026-12-21) Per-person memory built as eris-foundations T11c (ab91b9c8); owner DM tools T11b (0d26bc71, verifier PASS); images T11a (8dc305c5). Evolving style continues as eris-foundations T11d.
