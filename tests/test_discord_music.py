"""ERIS plays music in Discord calls (odd/tasks/eris-discord-music.md S1-S6)."""
from __future__ import annotations

import asyncio
import json

import numpy as np
import pytest

from core import discord_music as dm

# S1/S3: what she understands -------------------------------------------------


@pytest.mark.parametrize("text,expected", [
    ("Eris, poné Bad Bunny", ("play", "bad bunny")),
    ("che eris poneme la canción de Rick Astley never gonna give you up",
     ("play", "rick astley never gonna give you up")),
    ("Eris reproducí música de Soda Stereo", ("play", "soda stereo")),
    ("eris tocá despacito", ("play", "despacito")),
    ("Eris pausa", ("pause", None)),
    ("eris poné pausa", ("pause", None)),
    ("Eris seguí con la música", ("resume", None)),
    ("eris sacá la pausa", ("resume", None)),
    ("Eris siguiente", ("skip", None)),
    ("eris pasá a la otra", ("skip", None)),
    ("Eris pará la música", ("stop", None)),
    ("eris stop", ("stop", None)),
    ("Eris volumen 30", ("volume", 30)),
    ("eris poné el volumen en 80", ("volume", 80)),
    ("Eris subí el volumen", ("volume", "+")),
    ("eris más bajo", ("volume", "-")),
    ("Eris qué canción es", ("now", None)),
    ("eris qué está sonando", ("now", None)),
    ("Eris qué sigue", ("queue", None)),
])
def test_music_phrases(text, expected):
    assert dm.music_command(text) == expected


def test_a_link_keeps_its_exact_letters():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert dm.music_command(f"Eris poné {url}") == ("play", url)
    assert dm.music_command(f"eris {url}") == ("play", url)
    sp = "https://open.spotify.com/intl-es/playlist/37i9dQZF1DXcBWIGoYBM5M?si=AbC"
    assert dm.music_command(f"eris poné esta {sp}") == ("play", sp)


@pytest.mark.parametrize("text", [
    "eris poneme un chiste",
    "eris qué pasa",
    "para que sepas eris",
    "eris contame algo",
    "eris ponete las pilas",
    "",
])
def test_everyday_phrases_are_not_music(text):
    assert dm.music_command(text) is None


def test_play_without_a_song_is_left_to_her_brain():
    assert dm.music_command("Eris poné música") is None


# S2/S6: where songs come from ------------------------------------------------

def _embed(entity):
    data = {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}}
    return ('<html><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(data) + "</script></html>")


def test_a_spotify_track_becomes_a_youtube_search():
    pages = []

    def fetch(url):
        pages.append(url)
        return _embed({"type": "track", "name": "Never Gonna Give You Up",
                       "artists": [{"name": "Rick Astley"}]})
    tracks = dm.resolve("https://open.spotify.com/intl-es/track/4cOdK2wGLETKBW3PvgPWqT?si=x",
                        fetch=fetch, ytdl=None)
    assert pages == ["https://open.spotify.com/embed/track/4cOdK2wGLETKBW3PvgPWqT"]
    assert [(t.title, t.query) for t in tracks] == [
        ("Never Gonna Give You Up - Rick Astley", "ytsearch1:Rick Astley - Never Gonna Give You Up")]


def test_a_spotify_playlist_adds_at_most_50_songs():
    entity = {"type": "playlist", "trackList": [
        {"title": f"Song {i}", "subtitle": "Artist\xa0A,\xa0B"} for i in range(80)]}
    tracks = dm.resolve("https://open.spotify.com/playlist/abc", fetch=lambda u: _embed(entity),
                        ytdl=None)
    assert len(tracks) == dm.MAX_PLAYLIST == 50
    assert tracks[0].query == "ytsearch1:Artist A, B - Song 0"


def test_a_search_uses_youtube(monkeypatch):
    asked = []

    def ytdl(query, flat):
        asked.append((query, flat))
        return {"entries": [{"title": "Despacito", "url": "https://www.youtube.com/watch?v=k"}]}
    tracks = dm.resolve("despacito", fetch=None, ytdl=ytdl)
    assert asked == [("ytsearch1:despacito", True)]
    assert [(t.title, t.query) for t in tracks] == [("Despacito", "https://www.youtube.com/watch?v=k")]


def test_a_youtube_playlist_is_capped():
    def ytdl(query, flat):
        return {"entries": [{"title": f"t{i}", "id": f"id{i}"} for i in range(70)]}
    tracks = dm.resolve("https://www.youtube.com/playlist?list=PL1", fetch=None, ytdl=ytdl)
    assert len(tracks) == 50 and tracks[1].query == "https://www.youtube.com/watch?v=id1"


def test_other_links_are_refused_before_any_download():
    with pytest.raises(dm.MusicError, match="YouTube o Spotify"):
        dm.resolve("http://192.168.0.1/admin", fetch=None, ytdl=None)


def test_ffmpeg_gets_the_stream_as_one_argument(monkeypatch):
    made = {}

    class FakeAudio:
        def __init__(self, source, **kw):
            made.update(source=source, **kw)
    monkeypatch.setattr(dm, "stream_url", lambda q: "https://x.googlevideo.com/a b;rm -rf")
    dm.open_source(dm.Track("t", "q"), audio_cls=FakeAudio)
    assert made["source"] == "https://x.googlevideo.com/a b;rm -rf"
    assert "-reconnect 1" in made["before_options"] and made["options"] == "-vn"
    assert made["executable"].lower().endswith((".exe", "ffmpeg")) or "ffmpeg" in made["executable"]


# S5: the mixer ---------------------------------------------------------------

def _pcm(value, frames=1):
    return np.full(dm.FRAME // 2 * frames, value, dtype=np.int16).tobytes()


class Source:
    def __init__(self, frames, value=1000):
        self.left = frames
        self.value = value
        self.cleaned = False

    def read(self):
        if self.left <= 0:
            return b""
        self.left -= 1
        return _pcm(self.value)

    def cleanup(self):
        self.cleaned = True


def _level(frame):
    return int(np.frombuffer(frame, dtype=np.int16)[0])


def test_music_plays_at_its_volume_and_ends_once():
    ended = []
    mix = dm.Mixer(on_music_end=lambda: ended.append(1))
    mix.volume = 50
    src = Source(2)
    mix.set_music(src)
    assert _level(mix.read()) == 500
    assert _level(mix.read()) == 500
    assert mix.read() == b"" and ended == [1] and src.cleaned
    assert not mix.has_content()


def test_her_voice_lowers_the_music_and_says_when_done():
    done = []
    mix = dm.Mixer()
    mix.volume = 100
    mix.set_music(Source(5))
    mix.say(_pcm(2000, frames=2), lambda: done.append(1))
    first = _level(mix.read())
    assert first == 2000 + int(1000 * dm.DUCK)
    mix.read()
    assert done == [1]
    assert _level(mix.read()) == 1000  # music back to full


def test_a_paused_song_is_silent_but_kept():
    mix = dm.Mixer()
    src = Source(5)
    mix.set_music(src)
    mix.paused = True
    assert mix.read() == b""
    assert mix.has_content() is False and src.left == 5
    mix.paused = False
    assert mix.has_content() and _level(mix.read()) != 0


def test_mixing_never_overflows():
    mix = dm.Mixer()
    mix.volume = 100
    mix.set_music(Source(1, value=30000))
    mix.say(_pcm(30000), lambda: None)
    assert _level(mix.read()) == 32767


# S1/S3: the player -----------------------------------------------------------

class FakeMixer:
    def __init__(self):
        self.music = None
        self.paused = False
        self.volume = dm.DEFAULT_VOLUME

    def set_music(self, source):
        self.music = source


def _player(found=None, fail=()):
    started = []

    def resolve(query):
        if query in (found or {}):
            return found[query]
        return [dm.Track(query.title(), f"ytsearch1:{query}")]

    def open_source(track):
        if track.title in fail:
            raise RuntimeError("blocked video")
        started.append(track.title)
        return f"src:{track.title}"
    mixer = FakeMixer()
    kicks = []
    player = dm.MusicPlayer(mixer, kick=lambda: kicks.append(1), resolve=resolve,
                            open_source=open_source, log=lambda *a: None)
    return player, mixer, started


def run(coro):
    return asyncio.run(coro)


def test_play_starts_then_queues():
    player, mixer, started = _player()

    async def go():
        assert await player.handle(("play", "despacito")) == "Pongo Despacito."
        assert await player.handle(("play", "bad bunny")) == \
            "Agregué Bad Bunny a la cola (va en el puesto 1)."
        assert player.busy and mixer.music == "src:Despacito"
        assert await player.handle(("now", None)) == "Está sonando Despacito."
        assert await player.handle(("queue", None)) == "Sigue: 1. Bad Bunny."
        assert await player.handle(("skip", None)) == "Paso a la siguiente: Bad Bunny."
        assert mixer.music == "src:Bad Bunny"
        assert await player.handle(("skip", None)) == \
            "No hay más canciones en la cola, corto la música."
        assert not player.busy and mixer.music is None
    run(go())
    assert started == ["Despacito", "Bad Bunny"]


def test_when_a_song_ends_the_next_one_starts():
    player, mixer, started = _player()

    async def go():
        await player.handle(("play", "a"))
        await player.handle(("play", "b"))
        player.music_ended()
        await asyncio.sleep(0.05)
        assert mixer.music == "src:B"
        player.music_ended()
        await asyncio.sleep(0.05)
        assert not player.busy
    run(go())


def test_a_song_that_cannot_play_is_skipped():
    player, mixer, started = _player(fail=("A",))

    async def go():
        await player.handle(("play", "a"))
        return await player.handle(("play", "b"))
    assert "B" in run(go()) and started == ["B"]


def test_pause_resume_stop_and_volume():
    player, mixer, _ = _player()

    async def go():
        await player.handle(("play", "a"))
        assert await player.handle(("pause", None)) == "Pausada."
        assert mixer.paused
        assert await player.handle(("resume", None)) == "Sigue la música."
        assert not mixer.paused
        assert await player.handle(("volume", 30)) == "Volumen al 30%."
        assert await player.handle(("volume", "+")) == "Volumen al 45%."
        assert await player.handle(("volume", 400)) == "Volumen al 100%."
        assert await player.handle(("stop", None)) == "Listo, corté la música."
        assert mixer.music is None and not player.busy
    run(go())


def test_a_playlist_fills_the_queue_up_to_the_limit():
    many = [dm.Track(f"t{i}", f"q{i}") for i in range(50)]
    player, mixer, _ = _player(found={"list": many})

    async def go():
        assert await player.handle(("play", "list")) == "Agregué 50 canciones. Arranco con t0."
        for _ in range(2):
            await player.handle(("play", "list"))
        return len(player.queue)
    assert run(go()) == dm.MAX_QUEUE


def test_play_without_a_song_asks_and_unknown_songs_say_so():
    player, _, _ = _player(found={"zzz": []})

    async def go():
        assert await player.handle(("play", "")) == "¿Qué querés que ponga?"
        assert await player.handle(("play", "zzz")) == "No encontré esa canción."
    run(go())


# Races found by the verifier: starting a song takes seconds (yt-dlp) ---------

class SlowSource:
    def __init__(self, title):
        self.title = title
        self.cleaned = False

    def cleanup(self):
        self.cleaned = True


def _slow_player(delay=0.2):
    import time
    opened = []

    def open_source(track):
        time.sleep(delay)
        src = SlowSource(track.title)
        opened.append(src)
        return src
    mixer = dm.Mixer()
    player = dm.MusicPlayer(mixer, kick=lambda: None,
                            resolve=lambda q: [dm.Track(q, q)], open_source=open_source,
                            log=lambda *a: None)
    return player, mixer, opened


def test_stop_while_a_song_is_starting_keeps_it_from_playing_and_cleans_it():
    player, mixer, opened = _slow_player()

    async def go():
        task = asyncio.get_running_loop().create_task(player.handle(("play", "a")))
        await asyncio.sleep(0.05)
        assert await player.handle(("stop", None)) == "Listo, corté la música."
        assert await task == "Cancelé esa canción."
    run(go())
    assert player.now is None and not player.busy
    assert not mixer.has_content() and [s.cleaned for s in opened] == [True]


def test_a_song_ending_during_a_skip_starts_only_one_song():
    player, mixer, opened = _slow_player()

    async def go():
        for q in ("a", "b", "c", "d"):
            player.queue.append(dm.Track(q, q))
        await player._start_next()  # a plays
        skip = asyncio.get_running_loop().create_task(player.handle(("skip", None)))
        await asyncio.sleep(0.05)
        player.music_ended()  # a ends while b is still opening
        await skip
        await asyncio.sleep(0.4)
    run(go())
    assert [s.title for s in opened] == ["a", "b"]
    assert player.now.title == "b" and [t.title for t in player.queue] == ["c", "d"]


# Review R4-001: ordinary requests in the owner's private chat are not music --

@pytest.mark.parametrize("text", [
    "me toca ir al medico, recordamelo",
    "pon una alarma a las 7",
    "poné un recordatorio para mañana",
    "creo que hoy toca lavar la ropa",
    "abrí el bloc de notas y pon hola",
])
def test_a_play_word_inside_another_request_is_not_music(text):
    assert dm.music_command(text) is None


@pytest.mark.parametrize("text,query", [
    ("Eris, ¿me podés poner Bad Bunny?", "bad bunny"),
    ("eris me pones despacito", "despacito"),
    ("dale eris, tocá algo de rock", "rock"),
])
def test_a_request_that_opens_with_the_play_word_is_music(text, query):
    assert dm.music_command(text) == ("play", query)


# Review advisories R1-001, R4-002, R4-003 ------------------------------------

def test_stop_while_a_song_is_being_looked_up_cancels_it():
    import time
    opened = []

    def resolve(q):
        time.sleep(0.2)
        return [dm.Track(q, q)]
    player = dm.MusicPlayer(dm.Mixer(), kick=lambda: None, resolve=resolve,
                            open_source=lambda t: opened.append(t) or SlowSource(t.title),
                            log=lambda *a: None)

    async def go():
        task = asyncio.get_running_loop().create_task(player.handle(("play", "a")))
        await asyncio.sleep(0.05)
        player.stop()
        return await task
    assert run(go()) == "Cancelé esa canción."
    assert opened == [] and not player.queue and not player.busy


def test_a_full_queue_and_too_many_searches_skip_the_lookup():
    import threading
    looked, gate = [], threading.Event()

    def resolve(q):
        looked.append(q)
        gate.wait(1)
        return [dm.Track(q, q)]
    player = dm.MusicPlayer(dm.Mixer(), kick=lambda: None, resolve=resolve,
                            open_source=lambda t: SlowSource(t.title), log=lambda *a: None)

    async def go():
        player.queue.extend(dm.Track(str(i), str(i)) for i in range(dm.MAX_QUEUE))
        assert await player.handle(("play", "x")) == f"La cola está llena ({dm.MAX_QUEUE} canciones)."
        player.queue.clear()
        player.now = dm.Track("now", "now")
        loop = asyncio.get_running_loop()
        busy = [loop.create_task(player.handle(("play", f"s{i}"))) for i in range(dm.MAX_LOOKUPS)]
        await asyncio.sleep(0.05)
        assert await player.handle(("play", "extra")) == "Esperá, todavía estoy buscando otras canciones."
        gate.set()
        await asyncio.gather(*busy)
    run(go())
    assert "x" not in looked and "extra" not in looked


def test_a_stalled_stream_times_out_instead_of_freezing_her_voice(monkeypatch):
    made = {}
    monkeypatch.setattr(dm, "stream_url", lambda q: "https://x")
    dm.open_source(dm.Track("t", "q"), audio_cls=lambda src, **kw: made.update(kw))
    assert "-rw_timeout 15000000" in made["before_options"]


# The owner's friends say "colocá"; the brain starts music with a tag ----------

@pytest.mark.parametrize("text,query", [
    ("Eris colocá algo de Bad Bunny", "bad bunny"),
    ("eris colocame despacito", "despacito"),
    ("Eris metele Soda Stereo", "soda stereo"),
])
def test_other_ways_to_ask_for_a_song(text, query):
    assert dm.music_command(text) == ("play", query)


@pytest.mark.parametrize("text", [
    "Eris, poné una cualquiera",
    "eris colocá la que quieras",
    "eris poné algo",
])
def test_any_song_is_left_to_her_brain_to_choose(text):
    assert dm.music_command(text) is None


@pytest.mark.parametrize("reply,expected", [
    ("[MUSICA: Bad Bunny - Tití Me Preguntó] ¡Ahí va!",
     (("play", "Bad Bunny - Tití Me Preguntó"), "¡Ahí va!")),
    ("Dale. [música: pausa]", (("pause", None), "Dale.")),
    ("[MUSICA: siguiente]", (("skip", None), "")),
    ("[MUSICA: volumen 30] Listo", (("volume", 30), "Listo")),
    ("Hola, ¿qué tal?", (None, "Hola, ¿qué tal?")),
    ("[MUSICA: ] nada", (None, "nada")),
])
def test_her_brain_starts_music_with_a_tag(reply, expected):
    assert dm.split_music_tag(reply) == expected


# The queue in a real call (L10): pause, more songs, "reproducí la cola" ------

@pytest.mark.parametrize("text", [
    "Eris reproduce la música que está en cola",
    "eris poné la cola",
    "eris dale play",
    "Eris seguí con la cola",
])
def test_asking_to_play_the_queue_resumes(text):
    assert dm.music_command(text) == ("resume", None)


@pytest.mark.parametrize("text", ["Eris qué hay en la cola", "eris qué sigue en la cola"])
def test_asking_what_is_queued_still_lists_it(text):
    assert dm.music_command(text) == ("queue", None)


def test_several_songs_in_one_request_go_in_order():
    assert dm.music_command("Eris poné Tití Me Preguntó y después Chambea, luego Monaco") == \
        ("play", "titi me pregunto|chambea|monaco")


def test_a_song_asked_for_while_paused_brings_the_music_back():
    player, mixer, _ = _player()

    async def go():
        await player.handle(("play", "a"))
        await player.handle(("pause", None))
        reply = await player.handle(("play", "b"))
        return reply
    reply = run(go())
    assert not mixer.paused
    assert reply == "Agregué B a la cola (va en el puesto 1) y sigo con la música."


def test_resume_with_nothing_playing_starts_the_queue():
    player, mixer, started = _player()

    async def go():
        player.queue.append(dm.Track("Q", "q"))
        return await player.handle(("resume", None))
    assert run(go()) == "Pongo Q." and started == ["Q"]


def test_several_songs_are_queued_one_after_another():
    player, mixer, started = _player()

    async def go():
        return await player.handle(("play", "a|b|c"))
    assert run(go()) == "Pongo A. Después vienen: B, C."
    assert started == ["A"] and [t.title for t in player.queue] == ["B", "C"]


def test_the_state_her_brain_sees():
    player, mixer, _ = _player()
    assert player.state() == ""

    async def go():
        await player.handle(("play", "a|b"))
        await player.handle(("pause", None))
    run(go())
    assert player.state() == "[MÚSICA EN LA LLAMADA: suena A (en pausa); en cola: 1. B]"


def test_several_tags_in_one_reply_queue_every_song():
    cmds, text = dm.split_music_tags("Van dos: [MUSICA: Bad Bunny - Monaco] [MUSICA: Karol G - TQG]")
    assert cmds == [("play", "Bad Bunny - Monaco|Karol G - TQG")] and text == "Van dos:"
    cmds, _ = dm.split_music_tags("[MUSICA: seguir] [MUSICA: volumen 40]")
    assert cmds == [("resume", None), ("volume", 40)]


def test_a_title_that_starts_with_despues_is_one_song():
    assert dm.music_command("Eris poné Después de ti") == ("play", "despues de ti")


# odd/tasks/eris-discord-talk.md S1-S2 ----------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Coloca Eris, Coloca el TT de Ryan Castro.", ("play", "tt de ryan castro")),
    ("Eris, Colócate cualquier canción de Rayancastro, pero ya, ya, pilas.",
     ("play", "rayancastro")),
    ("Eris colocate", None),  # no song: her brain picks one
    ("eris poné poné bad bunny", ("play", "bad bunny")),
    ("Eris poné Despacito ya", ("play", "despacito")),
    ("Eris poné algo de Feid rapido porfa", ("play", "feid")),
    ("Eris poné música ya", None),
    ("pon Ya Me Enteré", ("play", "ya me entere")),  # "ya" inside the title stays
])
def test_her_name_and_a_repeated_play_word_are_not_part_of_the_song(text, expected):
    assert dm.music_command(text) == expected


def test_a_video_youtube_refuses_is_replaced_by_the_next_result(monkeypatch):
    tried = []

    def stream(query):
        tried.append(query)
        if query == "https://www.youtube.com/watch?v=bad":
            raise RuntimeError("Sign in to confirm you're not a bot")
        return "https://audio/" + query[-3:]
    monkeypatch.setattr(dm, "stream_url", stream)
    monkeypatch.setattr(dm, "_ytdl", lambda q, flat: {"entries": [
        {"title": "One More Time", "url": "https://www.youtube.com/watch?v=bad"},
        {"title": "One More Time (Audio)", "url": "https://www.youtube.com/watch?v=ok1"}]})
    made = {}
    dm.open_source(dm.Track("Daft Punk - One More Time", "https://www.youtube.com/watch?v=bad"),
                   audio_cls=lambda src, **kw: made.update(src=src))
    assert made["src"] == "https://audio/ok1"
    assert tried == ["https://www.youtube.com/watch?v=bad", "https://www.youtube.com/watch?v=ok1"]


def test_when_no_result_plays_the_first_error_is_kept(monkeypatch):
    def stream(query):
        raise RuntimeError("Sign in to confirm you're not a bot")
    monkeypatch.setattr(dm, "stream_url", stream)
    monkeypatch.setattr(dm, "_ytdl", lambda q, flat: {"entries": []})
    with pytest.raises(RuntimeError, match="not a bot"):
        dm.open_source(dm.Track("x", "https://www.youtube.com/watch?v=bad"),
                       audio_cls=lambda src, **kw: None)


def test_clearing_her_voice_keeps_the_music_and_releases_waiters():
    done = []
    mix = dm.Mixer()
    mix.set_music(Source(5))
    mix.say(_pcm(2000, frames=3), lambda: done.append(1))
    assert mix.speaking()
    mix.clear_voice()
    assert done == [1] and not mix.speaking() and mix.has_content()


# odd/tasks/eris-discord-live.md S5 ------------------------------------------

def test_asking_whether_she_plays_movies_is_not_a_song():
    assert dm.music_command("¿Puedes reproducir películas o algo así por el estilo?") is None
    assert dm.music_command("Eris poné una serie") is None


@pytest.mark.parametrize("text", ["Eris, quita todo", "Eris, quita el video!", "sacá la música"])
def test_taking_it_away_stops_the_music(text):
    assert dm.music_command(text) == ("stop", None)


# verifier probes (eris-discord-live L5) --------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("poné música para todo el mundo", ("play", "para todo el mundo")),
    ("Eris pará con todo eso", None),
    ("Eris, para el video", None),
    ("Eris quita eso de tu cabeza", None),
    ("poné Series de Tiempo", ("play", "series de tiempo")),
    ("poné la serie de Mozart", ("play", "serie de mozart")),
])
def test_stop_and_movie_words_do_not_swallow_other_phrases(text, expected):
    assert dm.music_command(text) == expected


# odd/tasks/eris-discord-live.md S8 ------------------------------------------

class _Frames:
    def __init__(self, src, frames, **kw):
        self.src, self.kw, self.frames = src, kw, list(frames)

    def read(self):
        return self.frames.pop(0) if self.frames else b""

    def cleanup(self):
        self.cleaned = True


def test_ffmpeg_gets_the_browser_name_youtube_gave_the_link_to(monkeypatch):
    monkeypatch.setattr(dm, "_extract", lambda q: {"url": "https://a/" + q[-1],
                                                   "http_headers": {"User-Agent": "Mozilla/5.0 (X) Chrome"}})
    made = []
    src = dm.open_source(dm.Track("One More Time", "q1"),
                         audio_cls=lambda s, **kw: made.append(_Frames(s, [b"x"], **kw)) or made[-1])
    assert "-user_agent 'Mozilla/5.0 (X) Chrome'" in made[0].kw["before_options"]
    assert src.read() == b"x"  # the frame used to check the stream is not lost


def test_a_stream_youtube_refuses_tries_the_next_result_and_never_plays_silence(monkeypatch):
    monkeypatch.setattr(dm, "_extract", lambda q: {"url": "https://a/" + q, "http_headers": {}})
    monkeypatch.setattr(dm, "_ytdl", lambda q, flat: {"entries": [
        {"title": "One More Time", "url": "bad"}, {"title": "One More Time (Audio)", "url": "ok"}]})
    opened = []

    def audio(src, **kw):
        opened.append(src)
        return _Frames(src, [] if src.endswith("bad") else [b"x"])
    src = dm.open_source(dm.Track("Daft Punk - One More Time", "bad"), audio_cls=audio)
    assert opened == ["https://a/bad", "https://a/ok"] and src.read() == b"x"


def test_when_no_result_gives_audio_it_is_an_error_not_a_silent_song(monkeypatch):
    monkeypatch.setattr(dm, "_extract", lambda q: {"url": "https://a/" + q, "http_headers": {}})
    monkeypatch.setattr(dm, "_ytdl", lambda q, flat: {"entries": []})
    with pytest.raises(dm.MusicError):
        dm.open_source(dm.Track("x", "bad"), audio_cls=lambda s, **kw: _Frames(s, []))
