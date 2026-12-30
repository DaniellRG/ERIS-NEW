"""The words of the song (core/lyrics.py). The site is never asked here."""
import pytest

from core import lyrics


@pytest.mark.parametrize("title,artist,names", [
    ("Kavinsky - Nightcall (Official Video)", "KavinskyVEVO", ("Nightcall", "Kavinsky")),
    ("Nightcall", "Kavinsky", ("Nightcall", "Kavinsky")),
    ("De Música Ligera [Letra] | HD", "Soda Stereo - Topic", ("De Música Ligera", "Soda Stereo")),
    ("Stay (feat. Alguien)", "X", ("Stay (feat. Alguien)", "X"))])
def test_a_video_title_becomes_a_song(title, artist, names):
    assert lyrics.names(title, artist) == names


def test_the_timed_words_of_the_right_version_and_only_once(monkeypatch):
    asked = []

    def site(path, **what):
        asked.append(what)
        return [{"duration": 400, "syncedLyrics": "[00:01.00] en vivo"},
                {"duration": 201, "syncedLyrics": "[00:12.50] dos\n[00:10.00][01:00.00] uno\n[00:20.00]", "plainLyrics": "uno\n\ndos"}]
    monkeypatch.setattr(lyrics, "_get", site)
    monkeypatch.setattr(lyrics, "_kept", {})
    found = lyrics.find("Tema", "Alguien", 200)
    assert found["timed"] == [(10.0, "uno"), (12.5, "dos"), (20.0, ""), (60.0, "uno")] and found["plain"] == ["uno", "dos"]
    assert lyrics.find("tema", "alguien", 200) is found and asked == [{"track_name": "Tema", "artist_name": "Alguien"}]
    assert [lyrics.line_at(found["timed"], s) for s in (0, 10, 13, 99)] == [-1, 0, 1, 3]


def test_a_song_nobody_wrote_down(monkeypatch):
    monkeypatch.setattr(lyrics, "_kept", {})
    assert lyrics.find("Nada", "Nadie") == {"timed": [], "plain": []}
