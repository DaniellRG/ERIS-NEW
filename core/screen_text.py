"""The text of a picture, read by Windows itself: nothing leaves this PC and the picture is never a file.

Windows' own reader (Windows.Media.Ocr) is asked through a small PowerShell that gets the picture by its
input. It takes about 0.35 s to be ready, so ``Reader`` can be started before the picture exists (while the
owner is marking the part of the screen he wants). It reads in the language of the PC: the first one Windows
offers is often English, which writes "reuni6n". ``arrange`` puts what it found in the order a person reads.
"""
from __future__ import annotations

import base64
import io
import os
import re
import statistics
import subprocess

WINDOWS = os.name == "nt"
LARGEST = 10000   # Windows takes no wider or taller picture
ENLARGED = 3000   # a side up to here is doubled: small letters are read much better
PATIENCE = 30     # seconds

_SCRIPT = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
$task=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Get-Done($op,$type){$t=$task.MakeGenericMethod($type).Invoke($null,@($op));$t.Wait();$t.Result}
$own=(Get-UICulture).TwoLetterISOLanguageName
$eye=$null
foreach($l in ([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages|Sort-Object{$_.LanguageTag -notlike "$own*"})){
  $eye=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($l);if($eye){break}}
if(-not $eye){[Console]::Out.WriteLine('none');exit}
[Console]::Out.WriteLine('ready '+$eye.RecognizerLanguage.LanguageTag)
$sent=[Console]::In.ReadLine()
if(-not $sent){exit}
$bytes=New-Object IO.MemoryStream(,[Convert]::FromBase64String($sent))
$file=Get-Done ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync([IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($bytes))) ([Windows.Graphics.Imaging.BitmapDecoder])
$picture=Get-Done ($file.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$found=Get-Done ($eye.RecognizeAsync($picture)) ([Windows.Media.Ocr.OcrResult])
$rows=New-Object Collections.Generic.List[string];$at=0
foreach($line in $found.Lines){foreach($w in $line.Words){$b=$w.BoundingRect
  $rows.Add((@($at,[int]$b.X,[int]$b.Y,[int]$b.Width,[int]$b.Height,$w.Text) -join "`t"))};$at++}
[Console]::Out.WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($rows -join "`n"))))
"""


class CannotRead(Exception):
    """Why it could not be read, in words for the owner."""


def available() -> bool:
    return WINDOWS


class Reader:
    """Reads one picture. Made early, it is ready when the picture arrives."""

    def __init__(self):
        if not WINDOWS:
            raise CannotRead("Leer el texto de la pantalla solo anda en Windows.")
        try:
            self._shell = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            raise CannotRead("No pude abrir el lector de Windows.") from exc

    def read(self, picture: bytes) -> str:
        """The text of a PNG or JPEG; "" when there is none."""
        shell, self._shell = self._shell, None
        try:
            out, _ = shell.communicate(base64.b64encode(prepared(picture)) + b"\n", timeout=PATIENCE)
        except subprocess.TimeoutExpired:
            _end(shell)
            raise CannotRead("Windows tardó demasiado en leerlo.") from None
        except BaseException:
            _end(shell)
            raise
        first, _, rest = out.decode("ascii", "replace").replace("\r", "").partition("\n")
        if first == "none":
            raise CannotRead("Windows no tiene ningún idioma para leer: se agrega en Configuración, Hora e idioma.")
        if not first.startswith("ready") or shell.returncode:
            raise CannotRead("Windows no pudo leer esa imagen.")
        lines: dict = {}
        for row in base64.b64decode(rest).decode("utf-8").split("\n"):
            if row:
                at, x, y, wide, tall, word = row.split("\t", 5)
                lines.setdefault(int(at), []).append((word, int(x), int(y), int(wide), int(tall)))
        return tidy(arrange(list(lines.values())), first[6:])

    def close(self) -> None:
        shell, self._shell = self._shell, None
        if shell is not None:
            _end(shell)


def _end(shell) -> None:
    try:
        shell.kill()
        shell.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def read(picture: bytes) -> str:
    return Reader().read(picture)


def prepared(picture: bytes) -> bytes:
    """The picture as Windows reads it best: small letters twice as big, and never over its limit."""
    from PIL import Image
    found = Image.open(io.BytesIO(picture))
    longest = max(found.size)
    by = 2 if longest <= ENLARGED else min(1, LARGEST / longest)
    if by != 1:
        found = found.convert("RGB").resize((max(1, round(found.width * by)), max(1, round(found.height * by))), Image.Resampling.LANCZOS)
    kept = io.BytesIO()
    found.save(kept, "PNG", compress_level=1)
    return kept.getvalue()


# ── the order a person reads ──

class _Piece:
    """What Windows calls a line; a row of a table comes in several."""

    def __init__(self, words: list):
        self.text = " ".join(w[0] for w in words)
        self.left, self.right = min(w[1] for w in words), max(w[1] + w[3] for w in words)
        self.top, self.bottom = min(w[2] for w in words), max(w[2] + w[4] for w in words)
        self.tall, self.words = self.bottom - self.top, len(words)

    def beside(self, other: _Piece) -> bool:
        shared = min(self.bottom, other.bottom) - max(self.top, other.top)
        return shared > min(self.tall, other.tall) / 2 and (self.left >= other.right or other.left >= self.right)


def arrange(lines: list) -> str:
    """Lines of (word, x, y, width, height) as text: a row in one line, its cells with a tab, columns of prose one after the other."""
    rows: list = []
    for piece in sorted((_Piece(words) for words in lines if words), key=lambda p: (p.top + p.bottom) / 2):
        if rows and all(piece.beside(other) for other in rows[-1]):
            rows[-1].append(piece)
        else:
            rows.append([piece])
    for row in rows:
        row.sort(key=lambda p: p.left)
    tops = [min(p.top for p in row) for row in rows]
    steps = [b - a for a, b in zip(tops, tops[1:])]
    usual = statistics.median(steps) if len(steps) > 1 else float("inf")
    said, at = [], 0
    while at < len(rows):
        if at and steps[at - 1] > usual * 1.6 and said[-1]:
            said.append("")
        end = _prose(rows, at)
        if end:
            said += [row[0].text for row in rows[at:end]] + [""] + [row[1].text for row in rows[at:end]]
            at = end
        else:
            said.append(_joined(rows[at]))
            at += 1
    return "\n".join(said)


def _joined(row: list) -> str:
    said = row[0].text
    for before, piece in zip(row, row[1:]):
        said += ("\t" if piece.left - before.right > 3 * max(before.tall, piece.tall) else " ") + piece.text
    return said


def _prose(rows: list, at: int) -> int:
    """Where two columns of prose that begin at this row end; 0 when they are not (a table has a word or two in each cell)."""
    end = at
    while end < len(rows) and len(rows[end]) == 2 and abs(rows[end][1].left - rows[at][1].left) <= rows[end][1].tall:
        end += 1
    many = end - at
    if many < 3 or any(sum(row[side].words for row in rows[at:end]) < 3.5 * many for side in (0, 1)):
        return 0
    return end


# ── the letters it mixes up ──

_WORDS = {"EI": "El", "eI": "el", "aI": "al", "deI": "del", "Ia": "la", "Ias": "las", "Io": "lo", "Ios": "los"}
_ALONE = re.compile(r"(?<![\w.])(" + "|".join(_WORDS) + r")(?![\w.(])")
_OPENING = re.compile(r"(?<!\w)i(?!Phone|Pad|Pod|Cloud|Mac|Tunes|Message|OS)(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñ][^\n!]*!)")


def tidy(text: str, language: str) -> str:
    """In Spanish: a capital i in place of an l in the shortest words, and in place of the ¡ that opens."""
    if not language.lower().startswith("es"):
        return text
    return _OPENING.sub("¡", _ALONE.sub(lambda m: _WORDS[m.group(1)], text))
