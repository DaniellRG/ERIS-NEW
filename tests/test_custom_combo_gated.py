"""Auto-generated combo tools ask the permission gate (odd/tasks/eris-health-fixes.md, S2)."""
import importlib.util
from pathlib import Path

import pytest

import core.agent_architecture as aa

BASE = Path(__file__).resolve().parent.parent
COMBOS = sorted(p for p in (BASE / "actions" / "custom").glob("*.py")
                if "Auto-fábrica ERIS" in p.read_text(encoding="utf-8"))


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"combo_{path.stem}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_there_are_generated_combos():
    assert COMBOS


@pytest.mark.parametrize("path", COMBOS, ids=lambda p: p.stem)
def test_combo_steps_go_through_the_gate(path, monkeypatch):
    ran, asked = [], []
    monkeypatch.setattr(aa, "_permission_denied",
                        lambda name, args: asked.append(name) or f"[PERMISO DENEGADO] {name}: no")
    import core.tool_registry as reg
    monkeypatch.setattr(reg, "get_tool", lambda name: (lambda p=None, player=None: ran.append(name)))
    mod = _load(path)
    out = getattr(mod, f"run_{path.stem}")({})
    assert ran == [], "a step ran without the gate"
    assert asked and all(s["estado"] == "denied" for s in out["pasos"])


def test_template_generates_gated_steps():
    src = (BASE / "core" / "auto_fabrica.py").read_text(encoding="utf-8")
    assert "_run_tool" in src and "get_tool as _gt" not in src and "player)" not in src
