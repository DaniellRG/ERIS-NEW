"""Join Gemini Live output-transcription chunks into the text of a reply.

Gemini Live sends the transcript of its answer in small incremental chunks
("Claro, ¡me", "encanta", ...) without the spaces between them, and sometimes
repeats what it already sent. The reply text feeds the screen and the cloned
voice, so it needs every letter and a space between words and sentences.
"""
from __future__ import annotations

import re

_SIGNIFICANT = re.compile(r"[a-z0-9áéíóúüñ]", re.IGNORECASE)
_NO_SPACE_BEFORE = set(".,;:!?)]}…»%")
_NO_SPACE_AFTER = set("¿¡([{«")
# A repeated tail shorter than this is a coincidence ("me" + "encanta"), not a
# repeat of text already received.
_MIN_REPEAT = 12


def _norm(text: str) -> str:
    return "".join(_SIGNIFICANT.findall(text.lower()))


def _skip_significant(text: str, count: int) -> int:
    """Index in ``text`` just after its first ``count`` significant characters."""
    idx = seen = 0
    while idx < len(text) and seen < count:
        if _SIGNIFICANT.match(text[idx]):
            seen += 1
        idx += 1
    return idx


def _repeated_prefix(accum: str, chunk: str) -> int:
    """Significant characters at the head of ``chunk`` already in ``accum``."""
    na, nc = _norm(accum), _norm(chunk)
    if na and nc.startswith(na):
        return len(na)  # cumulative chunk: everything said so far, plus more
    for k in range(min(len(na), len(nc)), _MIN_REPEAT - 1, -1):
        if na.endswith(nc[:k]):
            return k
    return 0


def append_chunk(accum: str, chunk: str) -> tuple[str, str]:
    """Add one transcript chunk to the reply text.

    Returns the new reply text and the piece to show on screen (including the
    space it needed, if any). A chunk that only repeats known text adds "".
    """
    chunk = chunk.strip()
    if not chunk:
        return accum, ""
    if not accum:
        return chunk, chunk
    repeated = _repeated_prefix(accum, chunk)
    if repeated:
        chunk = chunk[_skip_significant(chunk, repeated):]
        # The punctuation after the repeated words is repeated too ("Eris.").
        last = max((m.end() for m in _SIGNIFICANT.finditer(accum)), default=0)
        tail = accum[last:].strip()
        if tail and chunk.lstrip().startswith(tail):
            chunk = chunk.lstrip()[len(tail):]
        chunk = chunk.strip()
    if not chunk:
        return accum, ""
    needs_space = (
        not accum[-1].isspace()
        and chunk[0] not in _NO_SPACE_BEFORE
        and accum[-1] not in _NO_SPACE_AFTER
    )
    piece = (" " + chunk) if needs_space else chunk
    return accum + piece, piece
