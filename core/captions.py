"""What she is saying, a phrase at a time, for the closed bar.

The voice gives sound, not the moment of each word, so the place in the text is counted: how long
she has really sounded, by how many letters a second she says. That pace is corrected with every
reply she finishes, because each voice has its own.
"""
from __future__ import annotations

import re

PACE = 15.5               # letters a second of sound, before any reply was measured
_SLOWEST, _FASTEST = 8.0, 28.0
_pace, _measured = PACE, False
_JOINS = {"y", "e", "o", "u", "a", "de", "del", "al", "la", "el", "los", "las", "lo", "un", "una", "que", "en", "con", "por", "para", "se", "te",
          "me", "mi", "tu", "su", "si", "no", "ni", "como", "the", "of", "to", "and"}  # they lean on the word that follows


def phrases(text: str, fits) -> list:
    """The text in pieces that fit in one line, cut after a comma or a full stop when there is one."""
    pieces = []
    for sentence in re.findall(r"[^.!?…\n]+[.!?…]*[\"»)]*|[.!?…]+", " ".join(text.split())):
        line = ""
        for word in sentence.split():
            longer = f"{line} {word}".strip()
            if line and not fits(longer):
                cut = max(line.rfind(mark) for mark in (", ", "; ", ": "))
                if cut >= len(line) // 2:  # the rest of the line begins the next one
                    pieces.append(line[:cut + 1])
                    longer = f"{line[cut + 2:]} {word}"
                else:
                    kept, moved = line.split(), []
                    while len(kept) > 1 and kept[-1].lower() in _JOINS and len(moved) < 2:
                        moved.insert(0, kept.pop())
                    pieces.append(" ".join(kept))
                    longer = " ".join([*moved, word])
            line = longer
        if line:
            pieces.append(line)
    joined = []
    for piece in pieces:  # "Dale." alone would only flash
        if joined and (len(joined[-1]) < 12 or len(piece) < 12) and fits(f"{joined[-1]} {piece}"):
            joined[-1] += f" {piece}"
        else:
            joined.append(piece)
    return joined


class Captions:
    """One reply while it is heard."""

    def __init__(self, text: str, fits):
        self.pieces = phrases(text, fits)
        self._ends, total = [], 0
        for piece in self.pieces:
            total += len(piece) + 1
            self._ends.append(total)
        self.sounded = 0.0

    def go_on(self, seconds: float) -> None:
        """She sounded for this long; the silences between her words do not count."""
        self.sounded += seconds

    def now(self) -> str:
        if not self.pieces:
            return ""
        letters = self.sounded * _pace
        return next((piece for piece, end in zip(self.pieces, self._ends) if letters < end), self.pieces[-1])

    def over(self) -> bool:
        return not self.pieces or self.sounded * _pace >= self._ends[-1]

    def finish(self) -> None:
        """She stopped. When it was the end of the text, and not an interruption, her pace is known better."""
        global _pace, _measured
        if self.pieces and self.sounded > 2 and self._ends[-1] > 40:
            measured = self._ends[-1] / self.sounded
            if _SLOWEST <= measured <= _FASTEST and measured < _pace * 1.5:  # far too fast: she was cut
                _pace, _measured = (_pace + measured) / 2 if _measured else measured, True
