# The music of the PC: she knows what plays, and puts songs on for real

Objective: "poné música" ends with music that sounds, and she always knows what plays on this PC (idea of Capri desktop: mini player, swaying to the music).
Branch: `feature/eris-architecture-consolidation` · Delivery: ask-on-risk, push only with the owner's yes · Tests: `pytest tests/test_now_playing.py tests/test_pc_music.py tests/test_music_card.py` + live runs.

## Specs

- S1. "tambien sigue colocandole las cosas que tenga capri": Capri shows the song that plays on a little player and sways to it.
- S2. She knows what plays from the system itself (Windows media sessions, MPRIS on Linux): title, artist, program, playing or paused.
- S3. "poné X": a song file of the PC, or the real video of the song in his browser. "Suena" only when the system confirms it; otherwise she says what happened. What was playing before is paused first.
- S4. Pause, go on, next, previous and stop act on what plays, and the answer is the state after it.
- S5. `youtube_video` and `play_direct` follow the same rule (they answered "Reproduciendo" after opening a search page).
- S6. A small card (cover, title, artist, progress, previous/pause/next) for the music she puts on and for music programs; never for any video he watches.
- S7. The owner's PC chats know what plays without a tool; she puts her headphones on while music plays and she is at ease.

## Tasks

- [x] T1 [S2] `core/now_playing.py` — inline
- [x] T2 [S3, S4, S5] `core/pc_music.py`, `music_player`, `youtube_video`, `play_direct`, `spotify_control`, declarations, prompt — inline
- [x] T3 [S6] `core/music_watch.py`, `gui/widgets/music_card.py` — inline
- [x] T4 [S7] turn note and body (`core/turn_notes.py`, `core/body_mind.py`) — inline
- [ ] T5 [S1-S7] live runs, docs — inline

## Log

- L1 (2026-12-27) user: "si dale reinica y continua, he estado utilizando a Eris y me para diciendo no hay baken de lenguaje disponible no se por que dice eso?  otra cosa quiero que le coloques la skin, el plugin de los videos que te mande para que pueda controlar los programas sepa manejarlos busca el repositorio, tambien sigue colocandole las cosas que tenga capri"
- L2 Evidence: in his talk of 2026-12-27 22:23 he asked for music, she said it was playing and it was not. `music_player` opened YouTube's search page; `youtube_video` answered "Reproduciendo" after opening a page; "pausa" pressed a media key blindly; her instructions sent songs to `spotify_control`, which has no keys here. Windows' media sessions answer in 10 ms with the title, the channel, the state and the cover (checked with Firefox and ClipForge Studio).
- L3 (2026-12-28) Read from the real YouTube page he had open (nothing touched): about 40 buttons are called "Reproducir" (every list has one); the video's own is "Reproducir (k)" / "Pausa (k)". The first version pressed the first one.
- L4 Browsers tell Windows that everything they play is music (Firefox and WebView2 checked), so the card counts only music programs and what she put on. One session of his PC answers "device not ready": it is skipped.
- L5 Found on the way and closed: `play_direct`, `music_player action=play` with a path and `youtube_video` with a link opened whatever they were given, so a program or a script could be run without the permission gate. Only sound, video and http(s) links now.
- L6 Checks: 3951 passed, 1 skipped (whole suite); a look costs 9-10 ms on his PC; the card was drawn to a picture and looked at.
