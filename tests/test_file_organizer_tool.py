"""file_organizer previews by default, never overwrites and can undo."""
from __future__ import annotations

import pytest

from actions import file_organizer as fo
from core.tool_registry import get_tool


@pytest.fixture
def folder(monkeypatch, tmp_path):
    monkeypatch.setattr(fo, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(fo, "RULES_PATH", tmp_path / "data" / "rules.json")
    monkeypatch.setattr(fo, "HISTORY_PATH", tmp_path / "data" / "history.json")
    folder = tmp_path / "Descargas"
    folder.mkdir()
    (folder / "foto.jpg").write_text("nueva")
    return folder


@pytest.mark.parametrize("extra", [{}, {"dry_run": True}])
def test_a_preview_moves_nothing(folder, extra):
    out = get_tool("file_organizer")({"action": "organize", "directory": str(folder), **extra})
    assert "VISTA PREVIA" in out and "foto.jpg" in out
    assert (folder / "foto.jpg").exists()
    assert not (folder / "Pictures").exists()


def test_a_file_with_the_same_name_is_kept_and_undo_brings_it_back(folder):
    (folder / "Pictures").mkdir()
    (folder / "Pictures" / "foto.jpg").write_text("vieja")
    tool = get_tool("file_organizer")
    tool({"action": "organize", "directory": str(folder), "dry_run": False})
    assert (folder / "Pictures" / "foto.jpg").read_text() == "vieja"
    assert (folder / "Pictures" / "foto_1.jpg").read_text() == "nueva"
    tool({"action": "undo"})
    assert (folder / "foto.jpg").read_text() == "nueva"
