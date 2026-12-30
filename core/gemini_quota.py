"""Which Gemini models are out of quota, and for how long.

The free plan has two limits for each model: per minute (250,000 input tokens; one of
ERIS's requests weighs tens of thousands) and per day. The 429 answer says which one:
``quotaId`` holds PerMinute or PerDay, and ``retryDelay`` when to ask again. She used to
rest a model an hour for either, so five requests in a minute left her answering "No hay
backend de lenguaje disponible" while Gemini was ready again after 55 s.

The limit belongs to the model, not to who asks: the chat, the short requests, the eyes
and the agent all look here.
"""
from __future__ import annotations

import re
import time

DAY_REST = 3600.0      # the day's quota is spent: look again every hour
MINUTE_REST = 60.0
UNKNOWN_REST = 300.0   # a 429 that does not say which limit it was

_until: dict[str, float] = {}  # model -> when it may be asked again


def rest_seconds(error: object) -> float:
    """How long a model that answered 429 rests, from the text of its error."""
    text = str(error or "")
    if re.search(r"PerDay|per day", text):  # it also names a delay of seconds: not true
        return DAY_REST
    delay = re.search(r"retryDelay\W+(\d+(?:\.\d+)?)s|[Rr]etry in (\d+(?:\.\d+)?)\s*s", text)
    if delay:
        return min(float(delay.group(1) or delay.group(2)) + 1, DAY_REST)
    return MINUTE_REST if re.search(r"PerMinute|per minute", text) else UNKNOWN_REST


def spent(model: str, error: object = "") -> float:
    """``model`` answered 429: every part of ERIS skips it meanwhile. The seconds it rests."""
    rest = rest_seconds(error)
    _until[model] = max(_until.get(model, 0.0), time.time() + rest)
    return rest


def until(model: str) -> float:
    return _until.get(model, 0.0)


def resting(model: str) -> bool:
    return until(model) > time.time()


def wait(seconds: float) -> bool:
    """Wait for a limit to pass. False: he said "pará" meanwhile."""
    from core import work_stop
    while seconds > 0:
        if work_stop.requested():
            return False
        time.sleep(min(1.0, seconds))
        seconds -= 1.0
    return True
