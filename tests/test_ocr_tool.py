"""Reading the text of pictures and of the screen on Windows (S22 of odd/tasks/eris-bar.md)."""
import io

import pytest
from PIL import Image

from actions import ocr_tool as ot
from core import screen_text


def picture(size=(200, 100), color="white") -> bytes:
    kept = io.BytesIO()
    Image.new("RGB", size, color).save(kept, "PNG")
    return kept.getvalue()


@pytest.fixture
def windows(monkeypatch):
    read = []
    monkeypatch.setattr(screen_text, "WINDOWS", True)
    monkeypatch.setattr(screen_text, "read", lambda data: read.append(data) or "Hola a todos")
    monkeypatch.setattr(ot, "_tess", lambda *a: pytest.fail("tesseract on Windows"))
    return read


def test_mark_opens_the_veil_and_keeps_the_text_from_the_model(windows, monkeypatch):
    from core import gui_thread
    from gui.widgets import text_grab
    done = []
    monkeypatch.setattr(text_grab, "start", lambda: done.append("start") or True)
    monkeypatch.setattr(gui_thread, "run_on_gui", lambda fn, timeout=5.0: fn())
    said = ot.ocr_tool({"action": "mark"})
    assert done == ["start"] and "marcar" in said and "portapapeles" in said and "Error" not in said
    assert windows == []


def test_mark_says_when_it_cannot(windows, monkeypatch):
    from core import gui_thread
    from gui.widgets import text_grab
    monkeypatch.setattr(text_grab, "start", lambda: False)
    monkeypatch.setattr(gui_thread, "run_on_gui", lambda fn, timeout=5.0: fn())
    assert ot.ocr_tool({"action": "mark"}).startswith("Error")

    def nobody(fn, timeout=5.0):
        raise RuntimeError("No Qt application running")
    monkeypatch.setattr(gui_thread, "run_on_gui", nobody)
    assert "ventanas" in ot.ocr_tool({"action": "mark"})


def test_mark_is_only_for_windows(monkeypatch):
    monkeypatch.setattr(screen_text, "WINDOWS", False)
    assert "Windows" in ot.ocr_tool({"action": "mark"})


def test_a_picture_is_read_by_windows(windows, tmp_path):
    file = tmp_path / "a.png"
    file.write_bytes(picture())
    assert ot.ocr_tool({"action": "file", "path": str(file)}) == "Hola a todos"
    assert windows == [file.read_bytes()]
    assert "path" in ot.ocr_tool({"action": "file", "path": str(tmp_path / "no.png")})


def test_the_screen_and_a_part_of_it_are_read(windows, monkeypatch):
    from core import pc_console
    monkeypatch.setattr(pc_console, "screenshot", lambda vm=None: (picture((200, 100)), 200, 100))
    assert ot.ocr_tool({}) == "Hola a todos"
    ot.ocr_tool({"action": "region", "x": 20, "y": 10, "w": 50, "h": 30})
    assert [Image.open(io.BytesIO(p)).size for p in windows] == [(200, 100), (50, 30)]
    assert ot.ocr_tool({"action": "region", "x": 500, "y": 10}).startswith("Error")


def test_what_cannot_be_read_is_said(windows, tmp_path, monkeypatch):
    file = tmp_path / "a.png"
    file.write_bytes(b"not a picture")

    def refuse(data):
        raise screen_text.CannotRead("Windows no pudo leer la imagen.")
    monkeypatch.setattr(screen_text, "read", refuse)
    assert ot.ocr_tool({"action": "file", "path": str(file)}) == "Error: Windows no pudo leer la imagen."
    monkeypatch.setattr(screen_text, "read", lambda data: "")
    assert "sin texto" in ot.ocr_tool({"action": "file", "path": str(file)})


def test_a_pdf_goes_to_the_tool_that_reads_them(windows, tmp_path):
    assert "study_mode" in ot.ocr_tool({"action": "pdf", "path": "x.pdf"})


def test_linux_keeps_reading_with_tesseract(monkeypatch, tmp_path):
    monkeypatch.setattr(screen_text, "WINDOWS", False)
    monkeypatch.setattr(ot, "_tess", lambda path, lang, psm: f"{lang} {psm}")
    file = tmp_path / "a.png"
    file.write_bytes(picture())
    assert ot.ocr_tool({"action": "file", "path": str(file), "lang": "es"}) == "spa 3"


def test_the_owner_s_words_find_it():
    from core.tool_declarations import TOOL_DECLARATIONS
    said = next(d for d in TOOL_DECLARATIONS if d["name"] == "ocr_tool")
    words = said["description"].lower()
    assert "mark" in said["parameters"]["properties"]["action"]["description"]
    assert "copi" in words and "imagen" in words and "video" in words and "pantalla" in words


def test_marking_is_not_asked_about():
    from core.permission_gate import PermissionGate
    asks, _, _ = PermissionGate().assess_risk("ocr_tool", {"action": "mark"})
    assert asks is False


def test_the_reader_of_study_mode_keeps_the_accents():
    """PowerShell writes with the old letters of the console, and they were read as UTF-8: "reuni\ufffdn"."""
    from actions.ocr_reader import WIN_OCR_BATCH
    assert WIN_OCR_BATCH.index("OutputEncoding") < WIN_OCR_BATCH.index("Write-Output")


def test_the_reader_of_study_mode_starts_with_the_language_of_the_pc():
    from actions.ocr_reader import WIN_OCR_BATCH
    line = next(row for row in WIN_OCR_BATCH.splitlines() if row.startswith("$langs ="))
    assert "Sort-Object" in line and "Get-UICulture" in line
