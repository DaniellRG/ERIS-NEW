"""The words of the song that plays, line by line, from lrclib.net (free, no account).

Only the name of the song and of who sings it are sent, and only while the music page of the bar
is open. Songs are kept in memory until she closes.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

_SITE = "https://lrclib.net/api/"
_kept: dict = {}
_EXTRA = re.compile(r"\s*[(\[][^)\]]*(official|oficial|video|audio|lyric|letra|visuali|remaster|\bhd\b|\b4k\b|\bmv\b)[^)\]]*[)\]]", re.I)
_TAIL = re.compile(r"\s*[|│].*$|\s+-\s+(official|video|audio|lyrics?|letra|remaster).*$", re.I)
_STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def _get(path: str, **asked):
    request = urllib.request.Request(_SITE + path + "?" + urllib.parse.urlencode(asked), headers={"User-Agent": "desktop-lyrics/1.0"})
    with urllib.request.urlopen(request, timeout=8) as answer:
        return json.loads(answer.read(2_000_000).decode("utf-8"))


def names(title: str, artist: str) -> tuple:
    """(song, who): a video page says 'Who - Song (Official Video)' and gives the channel as the artist."""
    song = _TAIL.sub("", _EXTRA.sub("", title)).strip()
    who = re.sub(r"(\s*-\s*Topic|VEVO|\s+Official)$", "", artist or "", flags=re.I).strip()
    left, dash, right = song.partition(" - ")
    if dash and right.strip():
        who, song = left.strip(), right.strip()
    return song, who


def read(text: str) -> list:
    """[(second, line)] of a timed text, in order."""
    lines = []
    for row in text.splitlines():
        words = _STAMP.sub("", row).strip()
        lines += [(int(m) * 60 + float(s), words) for m, s in _STAMP.findall(row)]
    return sorted(lines, key=lambda line: line[0])


def find(title: str, artist: str, length: float = 0) -> dict:
    """{"timed": [(second, line)], "plain": [line]}; both empty when nobody wrote them down."""
    song, who = names(title, artist)
    key = (song.lower(), who.lower())
    if key in _kept:
        return _kept[key]
    found = _get("search", track_name=song, artist_name=who) if who else _get("search", q=song)
    if not found and who:
        found = _get("search", q=f"{who} {song}")
    near = [f for f in found if not length or abs((f.get("duration") or 0) - length) <= 4]
    timed = next((f["syncedLyrics"] for f in near if f.get("syncedLyrics")), "")
    plain = next((f["plainLyrics"] for f in near + found if f.get("plainLyrics")), "")
    if len(_kept) > 60:
        _kept.clear()
    _kept[key] = {"timed": read(timed), "plain": [row.strip() for row in plain.splitlines() if row.strip()]}
    return _kept[key]


def line_at(timed: list, second: float) -> int:
    """Which line is sung at that moment; -1 before the first."""
    return sum(1 for at, _ in timed if at <= second + 0.25) - 1
