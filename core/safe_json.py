"""JSON files that hold what people told her: never half written, never written over when unread.

A PC that goes off in the middle of a plain write leaves half a file; read as "nothing
yet", the next save wrote over the rest of it. Here a write replaces the file in one
step, a file that cannot be understood is kept aside as ``<name>.broken``, and one that
somebody else holds (OneDrive, an antivirus) is waited for and then raises OSError.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

_WAITS = (0.05, 0.2, 0.5)


def _patiently(do):
    for wait in _WAITS:
        try:
            return do()
        except PermissionError:
            time.sleep(wait)
    return do()


def load(path, kind=dict):
    """What the file holds, or an empty `kind` when there is no file or it was damaged."""
    path = Path(path)
    try:
        data = json.loads(_patiently(lambda: path.read_text(encoding="utf-8-sig")))
        if isinstance(data, kind):
            return data
    except FileNotFoundError:
        return kind()
    except ValueError:
        pass
    aside = path.with_suffix(".broken")
    if aside.exists():
        aside = path.with_suffix(f".{time.time_ns()}.broken")
    os.replace(path, aside)
    print(f"[ERIS] {path.name} could not be read: kept as {aside.name}")
    return kind()


def save(path, data, indent: int = 1) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
    _patiently(lambda: os.replace(tmp, path))
