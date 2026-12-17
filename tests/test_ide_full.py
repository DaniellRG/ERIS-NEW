"""Isolated tests for actions.ide_integration file and editor operations."""
from __future__ import annotations

import json
from pathlib import Path

from actions import ide_integration as ide_mod
from actions.ide_integration import ide_integration


def test_ide_edit_find_replace(tmp_path: Path) -> None:
    target = tmp_path / "Sample.cs"
    target.write_text('class Sample {\n    nombre = "Daniel";\n}\n', encoding="utf-8")

    raw = ide_integration({
        "action": "edit",
        "file_path": str(target),
        "old_text": 'nombre = "Daniel";',
        "new_text": 'string nombre = "Daniel";',
    })
    data = json.loads(raw)

    assert data["success"] is True
    assert data["changes"] == 1
    assert 'string nombre = "Daniel";' in target.read_text(encoding="utf-8")
    assert Path(data["backup"]).exists()


def test_ide_edit_line(tmp_path: Path) -> None:
    target = tmp_path / "Sample.cs"
    target.write_text("line1\nif (valor = 10)\nline3\n", encoding="utf-8")

    raw = ide_integration({
        "action": "edit_line",
        "file_path": str(target),
        "line_number": 2,
        "new_content": "if (valor == 10)",
    })
    data = json.loads(raw)

    assert data["success"] is True
    assert data["old_line"] == "if (valor = 10)"
    assert data["new_line"] == "if (valor == 10)"
    assert target.read_text(encoding="utf-8").splitlines()[1] == "if (valor == 10)"


def test_ide_edit_lines_block(tmp_path: Path) -> None:
    target = tmp_path / "Sample.cs"
    target.write_text("a\nb\nc\nd\ne\n", encoding="utf-8")

    raw = ide_integration({
        "action": "edit_lines",
        "file_path": str(target),
        "start_line": 2,
        "end_line": 4,
        "new_code": "x\ny",
    })
    data = json.loads(raw)

    assert data["success"] is True
    assert data["old_lines"] == 3
    assert data["new_lines"] == 2
    assert target.read_text(encoding="utf-8") == "a\nx\ny\ne\n"


def test_ide_read_truncates_and_uses_mocked_reader(monkeypatch) -> None:
    monkeypatch.setattr(
        ide_mod,
        "read_code_from_editor",
        lambda: {"source": "mock", "language": "python", "code": "x" * 200},
    )

    raw = ide_integration({"action": "read", "max_chars": 50})
    data = json.loads(raw)

    assert data["source"] == "mock"
    assert data["truncated"] is True
    assert data["code"].startswith("x" * 50)
