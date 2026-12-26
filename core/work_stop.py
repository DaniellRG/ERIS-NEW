"""The owner's "pará" while ERIS works.

Long work (driving the mouse, trying a request again) checks ``requested()``
between steps. A new turn of the owner clears it (``core.turn_guard``).
"""
import threading

_stop = threading.Event()


def request() -> None:
    _stop.set()


def clear() -> None:
    _stop.clear()


def requested() -> bool:
    return _stop.is_set()
