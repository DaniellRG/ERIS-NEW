"""What plays on this PC, from the system itself (core/now_playing.py, eris-pc-music S2, S4)."""
import pytest

from core import now_playing as np


def _s(title, source="308046B0AF4A39CB", state="playing", **kw):
    return {"title": title, "artist": "", "source": source, "state": state, "position": 0.0, "length": 0.0, **kw}


@pytest.fixture
def system(monkeypatch):
    """The media sessions of a fake PC; ``did`` is what was asked of them."""
    pc = {"sessions": [], "did": []}
    monkeypatch.setattr(np, "_sessions", lambda: pc["sessions"])
    monkeypatch.setattr(np, "_command", lambda name, source: pc["did"].append((name, source)) or True)
    return pc


def test_what_sounds_comes_first_and_an_empty_session_is_nothing(system):
    system["sessions"] = [_s("", "Microsoft.XboxGamingOverlay_8wekyb3d8bbwe!App", "paused"),
                          _s("Un proyecto", "msedgewebview2.exe", "paused"), _s("Gasolina", artist="Daddy Yankee")]
    assert [t.title for t in np.look()] == ["Gasolina", "Un proyecto"]
    now = np.current()
    assert (now.title, now.artist, now.app, now.playing) == ("Gasolina", "Daddy Yankee", "Firefox", True)


def test_nothing_sounds_when_everything_is_paused(system):
    system["sessions"] = [_s("Gasolina", state="paused")]
    assert np.current() is None and np.look()[0].playing is False


@pytest.mark.parametrize("source, name", [
    ("Spotify.exe", "Spotify"), ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify"), ("MSEdge", "Edge"),
    ("Chrome", "Chrome"), ("MSEdge.chromeprofile.Default", "Edge"), ("308046B0AF4A39CB", "Firefox"), ("vlc.exe", "VLC"), ("msedgewebview2.exe", ""),
    ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", "Reproductor multimedia"), ("AIMP", "AIMP")])
def test_the_program_has_the_name_he_knows(source, name):
    assert np.app_name(source) == name


def test_an_order_goes_to_what_sounds_or_to_what_was_paused_last(system):
    system["sessions"] = [_s("A", "Chrome", "paused"), _s("B", "Spotify.exe")]
    assert np.command("pause") and system["did"] == [("pause", "Spotify.exe")]
    system["sessions"] = [_s("A", "Chrome", "paused")]
    assert np.command("play") and system["did"][-1] == ("play", "Chrome")
    system["sessions"] = []
    assert np.command("play") is False


def test_a_system_that_does_not_answer_is_nothing_known(monkeypatch):
    def broken():
        raise OSError("no")
    monkeypatch.setattr(np, "_sessions", broken)
    assert np.look() == [] and np.current() is None and np.command("pause") is False


def test_linux_reads_playerctl(monkeypatch):
    out = ("firefox\tPlaying\tGasolina\tDaddy Yankee\t62000000\t192000000\n"
           "spotify\tPaused\tOtra\tAlguien\t0\t0\nraro\n")
    ran = []
    monkeypatch.setattr(np, "_playerctl", lambda *args: ran.append(args) or out)
    found = np._linux_sessions()
    assert [(s["title"], s["state"], s["position"], s["length"]) for s in found] == [
        ("Gasolina", "playing", 62.0, 192.0), ("Otra", "paused", 0.0, 0.0)]
    assert np._linux_command("next", "firefox") and ran[-1] == ("-p", "firefox", "next")


@pytest.mark.parametrize("source, kind, music", [
    ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "music", True), ("AIMP", "music", True),
    ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", "video", False),  # a film in the media player
    ("308046B0AF4A39CB", "music", False), ("Chrome", "music", False), ("msedgewebview2.exe", "music", False),
    ("MSEdge._crx_abc", "music", False), ("vlc.exe", "", False)])
def test_a_browser_calls_everything_music_so_it_never_counts(system, source, kind, music):
    system["sessions"] = [_s("Algo", source, kind=kind)]
    assert np.plays_music(np.look()[0]) is music


def test_what_the_program_lets_do_is_known(system):
    system["sessions"] = [_s("Un video", can=("play", "pause")), _s("Sin decir", "AIMP")]
    assert [t.can for t in np.look()] == [("play", "pause"), ("play", "pause", "next", "previous", "seek")]


def test_linux_moves_with_playerctl(monkeypatch):
    asked = []
    monkeypatch.setattr(np.os, "name", "posix")
    monkeypatch.setattr(np, "_playerctl", lambda *a: asked.append(a) or "")
    assert np.seek(90, "vlc") and asked == [("-p", "vlc", "position", "90.0")]


def test_a_system_that_does_not_move_it_is_a_no(monkeypatch):
    monkeypatch.setattr(np, "_seek", lambda *a: 1 / 0)
    assert np.seek(5, "x") is False
