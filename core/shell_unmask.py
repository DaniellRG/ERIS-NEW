"""Undo the usual ways of disguising a shell command from a pattern check.

The permission gate judges raw shell commands by pattern. A model that was
denied `sudo` once tried `s\\udo`, `'s' + 'udo'` and quotes inside the word:
the shell runs them exactly like the plain command. `unmask()` removes those
escapes so the gate can match the plain spelling too. It is a best-effort
check (a shell has endless spellings); it only ever adds a second text to
judge, never replaces the original.
"""
from __future__ import annotations

import re

_CONCAT = re.compile(r"""['"]\s*\+\s*['"]""")          # 's' + 'udo' (Python/JS concatenation)
_IFS = re.compile(r"\$\{?IFS\}?")                        # su${IFS}do -> word break
_EMPTY_EXPANSION = re.compile(r"\$(?:@|\*|''|\"\"|\(\))")  # su$@do, su$''do, su$()do
_ANSI_C_QUOTE = re.compile(r"\$(?=')")                    # s$'u'do (bash $'...' quoting)
_ESCAPED_CHAR = re.compile(r"\\(?=[A-Za-z0-9_-])")       # s\udo
_STRIP = str.maketrans("", "", "'\"^`")                  # quotes, cmd ^ and PowerShell ` escapes


def unmask(command: str) -> str:
    """The command with shell escapes and string tricks removed."""
    text = command or ""
    text = _CONCAT.sub("", text)
    text = _IFS.sub(" ", text)
    text = _EMPTY_EXPANSION.sub("", text)
    text = _ANSI_C_QUOTE.sub("", text)
    text = _ESCAPED_CHAR.sub("", text)
    return text.translate(_STRIP)


def variants(command: str) -> list[str]:
    """The command as written, plus its unmasked spelling when it differs."""
    text = command or ""
    plain = unmask(text)
    return [text] if plain == text else [text, plain]
