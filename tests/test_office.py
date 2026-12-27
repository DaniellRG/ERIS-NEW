"""Any document becomes a PDF through LibreOffice; without it the old converters still answer."""
import subprocess
from pathlib import Path

import pytest

from actions import document_handler as dh
from core import office


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(dh, "_track_created", lambda *a: None)


def _word(path):
    import docx
    document = docx.Document()
    document.add_paragraph("Hola corazón")
    document.save(path)
    return path


def test_it_runs_the_program_and_moves_the_result(tmp_path, monkeypatch):
    seen = []

    def run(command, **kw):
        seen.append((command, kw))
        out = Path(command[command.index("--outdir") + 1])
        out.mkdir()
        (out / "carta.pdf").write_bytes(b"%PDF fake")
    monkeypatch.setattr(office, "program", lambda: "soffice")
    monkeypatch.setattr(subprocess, "run", run)
    said = dh._convert_to_pdf({"path": str(_word(tmp_path / "carta.docx")), "output": str(tmp_path / "x" / "final.pdf")})
    assert "Convertido a PDF" in said and (tmp_path / "x" / "final.pdf").read_bytes() == b"%PDF fake"
    command, options = seen[0]
    assert command[0] == "soffice" and command[-1].endswith("carta.docx") and "shell" not in options
    assert any(part.startswith("-env:UserInstallation=file:") for part in command)


@pytest.mark.parametrize("broken", ["missing", "timeout", "nothing"])
def test_without_libreoffice_the_text_is_still_converted(tmp_path, monkeypatch, broken):
    def run(*a, **k):
        if broken == "timeout":
            raise subprocess.TimeoutExpired("soffice", 1)
    monkeypatch.setattr(office, "program", lambda: None if broken == "missing" else "soffice")
    monkeypatch.setattr(subprocess, "run", run)
    dh._convert_to_pdf({"path": str(_word(tmp_path / "carta.docx"))})
    from pypdf import PdfReader
    assert "Hola corazón" in PdfReader(str(tmp_path / "carta.pdf")).pages[0].extract_text()


def test_a_kind_it_does_not_open_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(office, "program", lambda: "soffice")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("ran"))
    (tmp_path / "a.exe").write_bytes(b"1")
    assert office.to_pdf(tmp_path / "a.exe", tmp_path / "a.pdf") is False
