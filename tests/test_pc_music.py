"""Music on the PC that really sounds (core/pc_music.py, eris-pc-music S3-S5)."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from core import now_playing, pc_music
from core.now_playing import Track

SONG = "Daddy Yankee - Gasolina (Official Video)"
LINK = "https://www.youtube.com/watch?v=CCF1_jI8Prk"


class Pc:
    """A PC whose browser starts the video it opens, unless ``blocked``."""

    def __init__(self):
        self.tracks, self.opened, self.did, self.blocked, self.pressed = [], [], [], False, []
        self.plays = Track("Gasolina", "Daddy Yankee", "Firefox", True, 1, 192, "F")

    def open(self, url):
        self.opened.append(url)
        self.tracks = [t for t in self.tracks if t.source != "F"] + [
            Track(self.plays.title, self.plays.artist, "Firefox", not self.blocked, 0, 192, "F")]

    def command(self, name, source=""):
        self.did.append((name, source))
        change = {"pause": False, "stop": False, "play": True}
        if name in change:
            self.tracks = [Track(t.title, t.artist, t.app, change[name] if t.source == source else t.playing, t.position,
                                 t.length, t.source) for t in self.tracks]
        elif name == "next":
            self.tracks = [Track("Otra", "Otro", "Firefox", True, 0, 100, "F")]
        return True


@pytest.fixture
def pc(monkeypatch):
    fake = Pc()
    monkeypatch.setattr(now_playing, "look", lambda: sorted(fake.tracks, key=lambda t: not t.playing))
    monkeypatch.setattr(now_playing, "available", lambda: True)
    monkeypatch.setattr(now_playing, "command", fake.command)
    monkeypatch.setattr(pc_music, "_open", fake.open)
    monkeypatch.setattr(pc_music, "_find", lambda query: (SONG, LINK))
    monkeypatch.setattr(pc_music, "_press_play", lambda: fake.pressed.append(1) or False)
    monkeypatch.setattr(pc_music, "_sleep", lambda s: None)
    monkeypatch.setattr(pc_music, "START_WAIT", 0.05)
    monkeypatch.setattr(pc_music, "CHANGE_WAIT", 0.05)
    return fake


def test_a_song_is_put_on_and_said_only_because_it_sounds(pc):
    said = pc_music.play("gasolina")
    assert pc.opened == [LINK] and said == "Suena «Gasolina» de Daddy Yankee en Firefox."


def test_a_browser_that_opens_it_stopped_gets_its_play_pressed(pc):
    pc.blocked = True
    said = pc_music.play("gasolina")
    assert ("play", "F") in pc.did and said.startswith("Suena «Gasolina»")


def test_what_does_not_sound_is_never_said_to_sound(pc, monkeypatch):
    from core.tool_dispatcher import _result_status
    pc.blocked = True
    monkeypatch.setattr(now_playing, "command", lambda name, source="": False)
    said = pc_music.play("gasolina")
    assert pc.pressed and "Suena" not in said and "no está sonando" in said and _result_status(said) == "error"


def test_what_was_playing_is_paused_first(pc):
    pc.tracks = [Track("Un video", "Alguien", "Chrome", True, 5, 60, "C")]
    pc_music.play("gasolina")
    assert pc.did[0] == ("pause", "C")


def test_another_video_that_goes_on_is_not_the_song(pc, monkeypatch):
    """He was watching something: that it sounds proves nothing."""
    pc.tracks = [Track("Un video", "Alguien", "Chrome", True, 5, 60, "C")]
    pc.blocked = True
    monkeypatch.setattr(now_playing, "command", lambda name, source="": False)
    assert "no está sonando" in pc_music.play("gasolina")


def test_a_song_that_is_not_found_is_said(pc, monkeypatch):
    monkeypatch.setattr(pc_music, "_find", lambda query: None)
    said = pc_music.play("asdfgh")
    assert "No encontré" in said and not pc.opened


def test_without_a_name_she_has_to_choose_one(pc):
    assert pc_music.play("").startswith("Error") and not pc.opened


def test_when_the_system_cannot_tell_she_does_not_claim_it(pc, monkeypatch):
    monkeypatch.setattr(now_playing, "available", lambda: False)
    monkeypatch.setattr(now_playing, "look", lambda: [])
    said = pc_music.play("gasolina")
    assert pc.opened == [LINK] and "no puedo comprobar" in said and "Suena" not in said


def test_what_plays_is_told_with_its_time(pc):
    assert pc_music.what() == "No suena nada en esta PC ahora."
    pc.tracks = [Track("Gasolina", "Daddy Yankee", "Firefox", True, 62, 192, "F")]
    assert pc_music.what() == "Suena «Gasolina» de Daddy Yankee en Firefox (1:02 de 3:12)."
    pc.tracks = [Track("Gasolina", "", "", False, 62, 0, "F")]
    assert pc_music.what() == "Ahora no suena nada. En pausa: «Gasolina»."


def test_pause_and_go_on_answer_with_the_state_after_them(pc):
    pc.tracks = [Track("Gasolina", "Daddy Yankee", "Firefox", True, 62, 192, "F")]
    assert pc_music.control("pause") == "Pausé «Gasolina» de Daddy Yankee en Firefox."
    assert pc_music.control("pause").startswith("Ya estaba en pausa")
    assert pc_music.control("play") == "Suena «Gasolina» de Daddy Yankee en Firefox."
    assert pc_music.control("next") == "Suena «Otra» de Otro en Firefox."


def test_an_order_that_changed_nothing_is_said(pc, monkeypatch):
    pc.tracks = [Track("Gasolina", "", "Firefox", True, 62, 192, "F")]
    monkeypatch.setattr(now_playing, "command", lambda name, source="": False)
    assert pc_music.control("previous") == "No pude pasar a la anterior: sigue «Gasolina» en Firefox."
    assert pc_music.control("pause") == "No pude pausarlo: sigue «Gasolina» en Firefox."
    pc.tracks = []
    assert pc_music.control("next") == "No hay nada sonando ni en pausa."


@pytest.mark.parametrize("wanted, title, artist, same", [
    (SONG, "Gasolina", "Daddy Yankee", True), ("Bad Bunny - Tití Me Preguntó (Video Oficial)", "Tití Me Preguntó", "Bad Bunny", True),
    (SONG, "Un streamer copia en directo", "BaityLive", False), ("Lofi", "lofi hip hop radio", "Lofi Girl", True)])
def test_the_song_is_known_by_its_words(wanted, title, artist, same):
    assert pc_music._is_it(wanted, Track(title, artist)) is same


class Page:
    """A YouTube page as Windows reads it: every list on it has its own "Reproducir"."""

    def __init__(self, *names):
        self.controls = [SimpleNamespace(role="Button", name=name) for name in names]
        self.pressed = []

    def settled(self):
        return self

    def press(self, control):
        self.pressed.append(control.name)


@pytest.mark.parametrize("names, pressed", [
    (("Reproducir", "Reproducir trailer de Zona cero", "Reproducir (k)"), ["Reproducir (k)"]), (("Play", "Play (k)"), ["Play (k)"]),
    (("Reproducir", "Pausa (k)", "Reproducir (k)"), []), (("Reproducir",), [])])
def test_only_the_button_of_the_video_is_pressed(monkeypatch, names, pressed):
    """The first "Reproducir" of the page belongs to a list: pressing it put on something else."""
    from core import program_ui
    page = Page(*names)
    monkeypatch.setattr(program_ui, "find_window", lambda name: 7)
    monkeypatch.setattr(program_ui, "Window", lambda hwnd: page)
    assert pc_music._press_play() is bool(pressed) and page.pressed == pressed


def test_a_browser_that_cannot_pass_to_the_next_tells_her_what_to_do(pc, monkeypatch):
    pc.tracks = [Track("Gasolina", "", "Firefox", True, 62, 192, "F")]
    monkeypatch.setattr(now_playing, "command", lambda name, source="": False)
    assert pc_music.control("next") == "No pude pasar a la siguiente: sigue «Gasolina» en Firefox. Poné vos otra que le guste con action=play."


# ── the tools ──

def test_the_music_tool_uses_it(pc, monkeypatch):
    from actions import music_player as tool
    monkeypatch.setattr(tool, "_find_media_files", lambda query="": [])
    assert tool.music_player({"action": "play", "query": "gasolina"}).startswith("Suena «Gasolina»")
    assert tool.music_player({"action": "now"}).startswith("Suena «Gasolina»")
    assert tool.music_player({"action": "pause"}).startswith("Pausé")
    assert tool.music_player({"action": "resume"}).startswith("Suena")


def test_a_song_of_the_pc_is_checked_too(pc, monkeypatch, tmp_path):
    from actions import music_player as tool
    song = tmp_path / "Mi tema - demo.mp3"
    song.write_bytes(b"x")
    monkeypatch.setattr(tool, "_find_media_files", lambda query="": [song])
    monkeypatch.setattr(tool, "_open_path", lambda path: pc.tracks.append(Track("Mi tema", "", "VLC", True, 0, 9, "V")))
    assert tool.music_player({"query": "mi tema"}) == "Suena «Mi tema» en VLC."
    pc.tracks = []
    monkeypatch.setattr(tool, "_open_path", lambda path: None)
    assert "no está sonando" in tool.music_player({"query": "mi tema"})


@pytest.mark.parametrize("params", [
    {"action": "play", "query": "gasolina"}, {"action": "play_direct", "query": "gasolina"},
    {"action": "search_and_play", "query": "gasolina"}, {"action": "play_url", "url": LINK}, {"action": "play_id", "video_id": "CCF1_jI8Prk"}])
def test_the_youtube_tool_never_claims_what_does_not_sound(pc, monkeypatch, params):
    from actions import youtube_video as yt
    monkeypatch.setattr(yt, "_log_history", lambda *a: None)
    monkeypatch.setattr(yt, "_track_open_tab", lambda *a: None)
    assert yt.youtube_video(params).startswith("Suena «Gasolina»") and pc.opened == [LINK]
    pc.tracks, pc.opened, pc.blocked = [], [], True
    monkeypatch.setattr(now_playing, "command", lambda name, source="": False)
    assert "no está sonando" in yt.youtube_video(params)


@pytest.mark.parametrize("params, opened", [
    ({"query": "gasolina"}, [LINK]), ({"action": "play", "video_id": "CCF1_jI8Prk"}, [LINK]), ({"action": "url", "url": LINK}, [LINK])])
def test_play_direct_puts_on_what_it_was_given(pc, monkeypatch, params, opened):
    from actions import play_direct as tool, youtube_video as yt
    monkeypatch.setattr(yt, "_log_history", lambda *a: None)
    assert tool.play_direct(params).startswith("Suena «Gasolina»") and pc.opened == opened


def test_play_direct_checks_a_file_too(pc, monkeypatch, tmp_path):
    from actions import music_player, play_direct as tool
    song = tmp_path / "Mi tema.mp3"
    song.write_bytes(b"x")
    monkeypatch.setattr(music_player, "_open_path", lambda path: pc.tracks.append(Track("Mi tema", "", "VLC", True, 0, 9, "V")))
    assert tool.play_direct({"action": "play", "file_path": str(song)}) == "Suena «Mi tema» en VLC."
    assert "No encontré el archivo" in tool.play_direct({"action": "file", "file_path": str(tmp_path / "otro.mp3")})
    assert tool.play_direct({}).startswith("Error")


def test_a_program_is_never_run_as_if_it_were_music(pc, monkeypatch, tmp_path):
    """Windows runs what it "opens": a program given as a song or as a link must not start."""
    from actions import music_player as tool, play_direct, youtube_video as yt
    ran = []
    monkeypatch.setattr(tool, "_open_path", lambda path: ran.append(path))
    monkeypatch.setattr(yt, "_log_history", lambda *a: None)
    program = tmp_path / "algo.bat"
    program.write_text("echo hola", encoding="utf-8")
    for said in (tool.music_player({"action": "play", "path": str(program)}), tool.music_player({"action": "play_file", "path": str(program)}),
                 play_direct.play_direct({"query": str(program)}), play_direct.play_direct({"url": str(program)}),
                 yt.youtube_video({"action": "play_url", "url": str(program)})):
        assert "No reconozco el formato" in said or said.startswith("Error")
    assert not ran and not pc.opened


def test_the_artist_is_not_lost(pc, monkeypatch):
    from actions import music_player as tool
    asked = []
    monkeypatch.setattr(tool, "_find_media_files", lambda query="": [])
    monkeypatch.setattr(pc_music, "_find", lambda query: asked.append(query) or (SONG, LINK))
    tool.music_player({"action": "play", "song": "Gasolina", "artist": "Daddy Yankee"})
    assert asked == ["Daddy Yankee Gasolina"]


def test_a_request_without_real_words_plays_no_file_at_random(monkeypatch, tmp_path):
    from actions import music_player as tool
    (tmp_path / "cualquiera.mp3").write_bytes(b"x")
    monkeypatch.setattr(tool, "_music_dirs", lambda: [tmp_path])
    assert tool._find_media_files("el video") == [] and len(tool._find_media_files("cualquiera")) == 1


@pytest.mark.parametrize("params, said", [
    ({"action": "play", "query": "gasolina"}, "Spotify no está conectado en esta PC, así que va por YouTube. Suena «Gasolina»"),
    ({"action": "pause"}, "Pausé «Un tema» en Spotify."), ({"action": "next"}, "Suena «Otra»"), ({"action": "status"}, "Suena «Un tema» en Spotify")])
def test_spotify_without_keys_uses_the_music_of_the_pc(pc, monkeypatch, params, said):
    from actions import spotify_control as tool
    monkeypatch.setattr(tool, "_get_spotify", lambda: None)
    pc.tracks = [Track("Un tema", "", "Spotify", True, 3, 0, "F")]
    assert tool.spotify_control(params).startswith(said)


@pytest.mark.parametrize("asked", ["coloca una música", "poné algo de Shakira", "¿qué canción está sonando?", "pausá la música", "pasá a la siguiente canción"])
def test_she_always_has_it_at_hand_and_her_instructions_name_it(asked):
    from pathlib import Path
    import core.gemini_text_chat as chat
    offered = chat._select_tools_for_intent(asked, 120)
    mine = next(d for d in offered if d["name"] == "music_player")
    assert "suena" in mine["description"] and "resume" in mine["parameters"]["properties"]["action"]["description"]
    rules = Path(chat.__file__).parent / "prompts" / "10-regla-de-ejecución-de-tools-crítico.md"
    assert "`music_player`" in rules.read_text(encoding="utf-8") and "`spotify_control`" not in rules.read_text(encoding="utf-8")


def test_her_answer_proves_a_one_step_request():
    from core.turn_guard import _PROVES_ITSELF
    assert {"music_player", "play_direct", "use_program"} <= _PROVES_ITSELF


# ── moving inside what sounds ──

@pytest.mark.parametrize("said, second", [
    ("+60", 160), ("-30", 70), ("-500", 0), ("5:00", 300), ("1:02:03", 3723), ("+1:30", 190), ("0", 0), ("inicio", 0),
    ("+2 minutos", 220), ("90", 90), ("+ 10 seg", 110), ("al fondo", None), ("", None), (None, None)])
def test_a_time_is_understood(said, second):
    assert pc_music._target(said, 100) == second


def _lets_move(pc, monkeypatch, moves=True):
    def seek(seconds, source):
        if moves:
            pc.tracks = [Track(t.title, t.artist, t.app, t.playing, seconds, t.length, t.source) for t in pc.tracks]
        return moves
    monkeypatch.setattr(now_playing, "seek", seek)
    pc.tracks = [Track("Gasolina", "", "Firefox", True, 62, 192, "F")]


def test_it_goes_forward_and_says_where_it_is(pc, monkeypatch):
    _lets_move(pc, monkeypatch)
    assert pc_music.seek("+60") == "Listo, «Gasolina» en Firefox está en 2:02 de 3:12."
    assert "0:00" in pc_music.seek("0")
    assert "dura 3:12" in pc_music.seek("9:00")


def test_a_program_that_does_not_move_is_said(pc, monkeypatch):
    _lets_move(pc, monkeypatch, moves=False)
    assert "no me dejó" in pc_music.seek("+60")


def test_moving_nothing(pc):
    assert "No hay nada sonando" in pc_music.seek("+60")


def test_the_music_tool_moves_it(pc, monkeypatch):
    from actions.music_player import music_player
    _lets_move(pc, monkeypatch)
    assert "1:32" in music_player({"action": "seek", "time": "+30"})
    assert music_player({"action": "seek"}).startswith("Error")



# ── the buttons of the bar ──

class Tab(Pc):
    """A browser that may ignore an order; ``obeys`` are the ones it takes."""

    def __init__(self, *obeys, can=("play", "pause", "seek"), playing=True):
        super().__init__()
        self.obeys = obeys
        self.tracks = [Track("Un documental", "Canal", "Firefox", playing, 300, 2700, "F", can=can)]

    def _now(self, **change):
        self.tracks = [replace(self.tracks[0], **change)]

    def command(self, name, source=""):
        self.did.append(name)
        if name in self.obeys:
            now = self.tracks[0]
            if name == "next":
                self._now(title="El que sigue", position=0)
            else:
                self._now(playing=not now.playing if name == "toggle" else name == "play")
        return True

    def seek(self, seconds, source):
        self.did.append(("seek", seconds))
        self._now(position=seconds)
        return True


@pytest.fixture
def tab(pc, monkeypatch):
    def open_(*obeys, **more):
        fake = Tab(*obeys, **more)
        monkeypatch.setattr(now_playing, "look", lambda: list(fake.tracks))
        monkeypatch.setattr(now_playing, "command", fake.command)
        monkeypatch.setattr(now_playing, "seek", fake.seek)
        monkeypatch.setattr(pc_music, "SOON", 0.02)
        monkeypatch.setattr(pc_music, "_press_page", lambda track, name: fake.pressed.append(name) or f"page {name}" in obeys)
        return fake
    return open_


def test_a_button_that_works_says_nothing(tab):
    video = tab("pause", "play")
    assert pc_music.press("pause", "F") == "" and video.tracks[0].playing is False
    assert pc_music.press("play", "F") == "" and video.tracks[0].playing is True
    assert video.did == ["pause", "play"] and not video.pressed


def test_an_order_the_program_ignores_is_tried_another_way(tab):
    video = tab("toggle")
    assert pc_music.press("pause", "F") == "" and video.did == ["pause", "toggle"] and not video.tracks[0].playing
    video = tab()
    said = pc_music.press("pause", "F")
    assert video.pressed == ["pause"] and "Firefox no me dejó pausarlo" in said


def test_what_is_already_so_is_not_ordered_again(tab):
    video = tab("pause", "toggle", playing=False)
    assert pc_music.press("pause", "F") == "" and video.did == []
    assert "ya no está" in pc_music.press("pause", "otro")


def test_the_next_video_is_ordered_or_pressed_on_its_page(tab, monkeypatch):
    monkeypatch.setattr(now_playing, "on_a_page", lambda track: True)
    video = tab("next", can=("play", "pause", "next", "previous", "seek"))
    assert pc_music.press("next", "F") == "" and video.did == ["next"]
    video = tab()
    said = pc_music.press("next", "F")
    assert video.pressed == ["next"] and video.did == [] and "pestaña" in said


def test_back_begins_a_video_again_when_there_is_no_other(tab):
    video = tab()
    assert pc_music.press("previous", "F") == "" and video.did == [("seek", 0.0)] and not video.pressed


@pytest.mark.parametrize("name, button", [
    ("pause", "Pausa (k)"), ("pause", "Pause (k)"), ("play", "Reproducir (k)"), ("next", "Siguiente (MAYÚS+n)"),
    ("next", "Next (SHIFT+n)"), ("next", "Siguiente vídeo"), ("previous", "Anterior (MAYÚS+p)")])
def test_the_buttons_of_the_page_are_known_by_their_words(name, button):
    assert pc_music._PAGE[name].search(pc_music._plain(button))
    assert not pc_music._PAGE[name].search(pc_music._plain("Reproducir todo"))
