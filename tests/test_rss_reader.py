"""The feed list: the name the model writes is the one that is kept."""
from types import SimpleNamespace as NS

from actions import rss_reader as rss


def test_the_name_she_was_asked_for_is_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(rss, "_STORAGE", str(tmp_path / "feeds.json"))
    monkeypatch.setattr(rss, "feedparser", NS(parse=lambda url: NS(bozo=False, entries=[NS()], feed={"title": "El Diario"})))
    rss.rss_reader({"action": "add", "url": "https://example.com/rss", "name": "noticias"})
    assert list(rss._load()["feeds"]) == ["noticias"]
    rss.rss_reader({"action": "add", "url": "https://example.com/2", "feed_name": "viejo"})
    assert "viejo" in rss._load()["feeds"]
