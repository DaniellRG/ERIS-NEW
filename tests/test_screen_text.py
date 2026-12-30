"""The text of a picture, read on this PC (S22 of odd/tasks/eris-bar.md)."""
import base64
import io
import os

import pytest
from PIL import Image, ImageDraw, ImageFont

from core import screen_text as st


def line(x, y, text, tall=10, wide=6):
    """A line as Windows gives it: its words with their boxes."""
    words = []
    for word in text.split():
        words.append((word, x, y, len(word) * wide, tall))
        x += (len(word) + 1) * wide
    return words


# ── the order of what is read ──

def test_each_line_stays_a_line():
    assert st.arrange([line(0, 0, "Hola a todos"), line(0, 20, "nos vemos")]) == "Hola a todos\nnos vemos"


def test_the_cells_of_a_row_go_together_with_a_tab():
    found = [line(0, 0, "Producto"), line(0, 20, "Yerba"), line(0, 40, "Café"),
             line(300, 1, "Precio"), line(300, 19, "3.200"), line(300, 41, "8.900")]
    assert st.arrange(found) == "Producto\tPrecio\nYerba\t3.200\nCafé\t8.900"


def test_a_line_cut_in_two_is_one_again():
    assert st.arrange([line(0, 0, "def leer(ruta)"), line(98, 2, "-> dict:", tall=6)]) == "def leer(ruta) -> dict:"


def test_two_columns_of_prose_are_read_one_after_the_other():
    left = ["esta es la columna uno", "que sigue en la segunda", "y termina en la tercera"]
    right = ["la otra columna habla sola", "de una cosa muy distinta", "y termina también acá abajo"]
    found = [line(0, 20 * at, text) for at, text in enumerate(left)] + [line(260, 20 * at, text) for at, text in enumerate(right)]
    assert st.arrange(found) == "\n".join(left) + "\n\n" + "\n".join(right)


def test_a_wide_gap_is_an_empty_line():
    found = [line(0, y, text) for y, text in ((0, "uno"), (20, "dos"), (40, "tres"), (90, "cuatro"))]
    assert st.arrange(found) == "uno\ndos\ntres\n\ncuatro"


def test_nothing_is_nothing():
    assert st.arrange([]) == "" and st.arrange([[]]) == ""


@pytest.mark.parametrize("read, right", [
    ("eI perro y Ia casa deI vecino", "el perro y la casa del vecino"),
    ("iAtención! EI niño", "¡Atención! El niño"),
    ("Mi iPhone es nuevo!", "Mi iPhone es nuevo!"),
    ("myInt = EIO + IA", "myInt = EIO + IA"),
])
def test_the_letters_windows_mixes_up_in_spanish(read, right):
    assert st.tidy(read, "es-MX") == right
    assert st.tidy(read, "en-US") == read


# ── the picture ──

def picture(wide, tall) -> bytes:
    kept = io.BytesIO()
    Image.new("RGB", (wide, tall), "white").save(kept, "PNG")
    return kept.getvalue()


@pytest.mark.parametrize("size, made", [((300, 40), (600, 80)), ((3840, 2160), (3840, 2160)), ((12000, 50), (10000, 42))])
def test_small_letters_are_made_bigger_and_nothing_is_too_big(size, made):
    assert Image.open(io.BytesIO(st.prepared(picture(*size)))).size == made


class Shell:
    """PowerShell, made up."""

    def __init__(self, answer=b"", code=0):
        self.answer, self.returncode, self.got, self.killed = answer, code, None, False

    def communicate(self, sent=None, timeout=None):
        self.got = sent
        return self.answer, b""

    def poll(self): return None
    def kill(self): self.killed = True
    def wait(self, timeout=None): pass


def said(rows, tag="es-MX") -> bytes:
    text = "\n".join("\t".join(str(part) for part in row) for row in rows)
    return b"ready " + tag.encode() + b"\r\n" + base64.b64encode(text.encode("utf-8")) + b"\r\n"


def test_the_picture_goes_through_the_pipe_and_never_to_the_disk(monkeypatch):
    shell, asked = Shell(said([(0, 0, 0, 24, 10, "Ñandú"), (0, 30, 0, 24, 10, "azul"), (1, 0, 20, 24, 10, "dos")])), []
    monkeypatch.setattr(st, "WINDOWS", True)
    monkeypatch.setattr(st.subprocess, "Popen", lambda argv, **how: asked.append((argv, how)) or shell)
    assert st.Reader().read(picture(300, 40)) == "Ñandú azul\ndos"
    argv, how = asked[0]
    assert isinstance(argv, list) and not how.get("shell")
    assert Image.open(io.BytesIO(base64.b64decode(shell.got))).size == (600, 80)


def test_a_reader_that_is_not_needed_is_closed(monkeypatch):
    shell = Shell()
    monkeypatch.setattr(st, "WINDOWS", True)
    monkeypatch.setattr(st.subprocess, "Popen", lambda *a, **k: shell)
    reader = st.Reader()
    reader.close()
    reader.close()
    assert shell.killed


def test_a_windows_that_cannot_read_says_why(monkeypatch):
    monkeypatch.setattr(st, "WINDOWS", True)
    monkeypatch.setattr(st.subprocess, "Popen", lambda *a, **k: Shell(b"none\r\n"))
    with pytest.raises(st.CannotRead, match="idioma"):
        st.read(picture(10, 10))

    class Slow(Shell):
        def communicate(self, sent=None, timeout=None):
            raise st.subprocess.TimeoutExpired("powershell", timeout)
    slow = Slow()
    monkeypatch.setattr(st.subprocess, "Popen", lambda *a, **k: slow)
    with pytest.raises(st.CannotRead, match="tardó"):
        st.read(picture(10, 10))
    assert slow.killed


def test_only_windows_reads(monkeypatch):
    monkeypatch.setattr(st, "WINDOWS", False)
    assert not st.available()
    with pytest.raises(st.CannotRead):
        st.read(picture(10, 10))


@pytest.mark.skipif(os.name != "nt", reason="Windows reads it")
def test_a_real_picture_is_read():
    drawn = Image.new("RGB", (460, 60), "white")
    letters = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 16)
    ImageDraw.Draw(drawn).text((10, 6), "Copiar este texto 2026", font=letters, fill="black")
    ImageDraw.Draw(drawn).text((10, 32), "segunda parte", font=letters, fill="black")
    kept = io.BytesIO()
    drawn.save(kept, "PNG")
    try:
        found = st.read(kept.getvalue())
    except st.CannotRead as exc:  # a server without a language to read
        pytest.skip(str(exc))
    assert found == "Copiar este texto 2026\nsegunda parte"
