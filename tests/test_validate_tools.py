"""scripts/validate_tools.py: CI gate for registry/declarations sync (S2)."""
import subprocess
import sys
from pathlib import Path

from scripts.validate_tools import validate

ROOT = Path(__file__).resolve().parent.parent


def _decl(name):
    return {"name": name, "description": "d", "parameters": {"type": "object", "properties": {}}}


def test_in_sync_has_no_errors():
    assert validate(["a", "b"], [_decl("a"), _decl("b")]) == []


def test_reports_tool_missing_from_declarations():
    errors = validate(["a", "b"], [_decl("a")])
    assert any("b" in e and "declarations" in e for e in errors)


def test_reports_declaration_missing_from_registry():
    errors = validate(["a"], [_decl("a"), _decl("ghost")])
    assert any("ghost" in e and "registry" in e for e in errors)


def test_reports_duplicate_declarations():
    errors = validate(["a"], [_decl("a"), _decl("a")])
    assert any("duplicate" in e.lower() and "a" in e for e in errors)


def test_reports_declaration_without_name():
    errors = validate(["a"], [_decl("a"), {"description": "no name"}])
    assert any("without a name" in e for e in errors)


def test_script_passes_on_current_repository():
    proc = subprocess.run([sys.executable, "scripts/validate_tools.py"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK" in proc.stdout
