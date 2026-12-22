"""Pick a fixed line without bringing back one said recently.

Every place that says a line from a fixed list (small talk, Discord arrivals,
greetings, goodbyes, short answers to her name) uses `pick`, so a line only
comes back after at least half of the list was said.
"""
import random
import threading

_recent: dict = {}
_lock = threading.Lock()


def pick(key: str, options, rng=None) -> str:
    """A line from `options` that is not among the last len/2 said for `key`."""
    options = list(options)
    rng = rng or random
    keep = max(1, len(options) // 2)
    with _lock:
        last = _recent.setdefault(key, [])
        pool = [o for o in options if o not in last] or options
        line = rng.choice(pool)
        last.append(line)
        del last[:-keep]
    return line
