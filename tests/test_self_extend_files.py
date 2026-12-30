"""Tools ERIS creates herself live in their own files, never spliced into the
core tool files (odd/tasks/eris-architecture-consolidation.md T6, S6)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import actions.self_extend as se
from core import change_guard
from core import tool_registry as tr

ROOT = Path(__file__).resolve().parent.parent
CORE_FILES = [ROOT / "core" / f for f in ("tool_registry.py", "tool_declarations.py", "action_imports.py")]


def _digest():
    return [hashlib.sha256(p.read_bytes()).hexdigest() for p in CORE_FILES]


@pytest.fixture(autouse=True)
def his_yes():
    """What these tests check happens after the owner approved the change (tests/test_own_code.py checks the yes)."""
    with change_guard.approved("test"):
        yield


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(se, "_CUSTOM_REGISTRY", tmp_path / "custom_registry.json")
    monkeypatch.setattr(se, "_CUSTOM_DECLS", tmp_path / "custom_tools.json")
    monkeypatch.setattr(se, "_STATE_FILE", tmp_path / "self_extend.json")
    monkeypatch.setattr(se, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(tr, "_cache", {})
    import core.tool_declarations as td
    monkeypatch.setattr(td, "TOOL_DECLARATIONS", [])
    (tmp_path / "custom_tools.json").write_text("[]", encoding="utf-8")
    return tmp_path


def _register(**extra):
    params = {"action": "register", "tool_name": "eco_prueba", "module": "actions.flow_recorder",
              "func": "flow_recorder", "description": "Repite lo que le dicen",
              "parameters_schema": {"texto": {"type": "STRING", "description": "Qué repetir"}}}
    params.update(extra)
    return se.self_extend(params)


def test_registering_writes_only_her_own_files(files):
    before = _digest()
    out = _register()
    assert out.startswith("✓")
    assert _digest() == before  # the three core files are untouched
    entry = json.loads((files / "custom_registry.json").read_text(encoding="utf-8"))
    assert entry == {"eco_prueba": {"module": "actions.flow_recorder", "func": "flow_recorder"}}
    decls = json.loads((files / "custom_tools.json").read_text(encoding="utf-8"))
    assert decls[0]["name"] == "eco_prueba"
    assert decls[0]["parameters"]["properties"]["texto"]["type"] == "STRING"


def test_a_registered_tool_works_at_once(files):
    _register()
    from actions.flow_recorder import flow_recorder
    assert tr.get_tool("eco_prueba") is flow_recorder


def test_registering_again_replaces_the_declaration(files):
    _register()
    _register(description="Otra descripción")
    decls = json.loads((files / "custom_tools.json").read_text(encoding="utf-8"))
    assert [d["description"] for d in decls] == ["Otra descripción"]


@pytest.mark.parametrize("extra, why", [
    ({"tool_name": "web_search"}, "ya es una herramienta"),
    ({"module": "os", "func": "system"}, "solo módulos de actions"),
    ({"tool_name": "no vale"}, "nombre"),
    ({"func": "no_existe"}, "no encontré"),
])
def test_unsafe_or_broken_registrations_are_refused(files, extra, why):
    out = _register(**extra)
    assert out.startswith("✗") and why in out
    assert not (files / "custom_registry.json").exists()


def test_revert_puts_her_files_back(files):
    _register()
    out = se.self_extend({"action": "revert", "tool_name": "eco_prueba"})
    assert out.startswith("Revertido")
    assert not (files / "custom_registry.json").exists()  # it did not exist before
    assert tr.get_tool("eco_prueba") is None
    assert json.loads((files / "custom_tools.json").read_text(encoding="utf-8")) == []


def test_startup_loads_the_tools_she_registered(tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "_cache", {})
    (tmp_path / "actions").mkdir()
    (tmp_path / "actions" / "custom_registry.json").write_text(json.dumps({
        "eco_arranque": {"module": "actions.flow_recorder", "func": "flow_recorder"},
        "web_search": {"module": "actions.flow_recorder", "func": "flow_recorder"},
        "malo": {"module": "os", "func": "system"}}), encoding="utf-8")
    tr.install_custom_tools(tmp_path)
    from actions.flow_recorder import flow_recorder
    assert tr.get_tool("eco_arranque") is flow_recorder
    assert tr.get_tool("web_search").__wrapped__ is not flow_recorder  # a core tool is never replaced
    assert "malo" not in tr._cache


def test_the_sync_check_covers_her_tools():
    from scripts.validate_tools import validate_custom
    core = {"web_search"}
    registry = {"eco": {"module": "actions.eco", "func": "eco"},
                "web_search": {"module": "actions.x", "func": "x"},
                "fuera": {"module": "os", "func": "system"},
                "sin_decl": {"module": "actions.y", "func": "y"}}
    decls = [{"name": "eco"}, {"name": "web_search"}, {"name": "fuera"}, {"name": "huerfana"}]
    errors, warnings = validate_custom(core, registry, decls, custom_modules={"lab_pulse"})
    text = "\n".join(errors)
    assert "web_search" in text and "fuera" in text and "sin_decl" in text
    assert "eco" not in text
    assert any("huerfana" in w for w in warnings)


def test_an_old_name_of_a_merged_tool_is_refused(files):
    out = _register(tool_name="search_info")
    assert out.startswith("✗") and "ya es una herramienta" in out


def test_the_sync_check_reports_a_broken_entry_instead_of_crashing():
    from scripts.validate_tools import validate_custom
    errors, _ = validate_custom(set(), {"roto": "actions.x"}, [{"name": "roto"}])
    assert any("roto" in e for e in errors)
