"""A fresh install learns its owner's name; nothing names the old owner."""
import json

import pytest

from actions import relationship
from core import owner, owner_facts
from memory import memory_manager


@pytest.fixture
def stores(tmp_path, monkeypatch):
    monkeypatch.setattr(relationship, "RELATIONSHIP_FILE", tmp_path / "relationship.json")
    monkeypatch.setattr(memory_manager, "MEMORY_PATH", tmp_path / "long_term.json")
    monkeypatch.setenv("ERIS_OBSIDIAN_VAULT", str(tmp_path / "vault"))
    monkeypatch.setattr(owner_facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(owner_facts, "_OLD", {"trato": owner_facts._Relationship()})
    return tmp_path


def _identity(tmp_path, name):
    (tmp_path / "long_term.json").write_text(
        json.dumps({"identity": {"name": {"value": name}}}), encoding="utf-8")


def test_a_fresh_install_has_no_owner_name(stores):
    assert owner.owner_name() == ""
    assert owner.owner_label() == "tu persona"


def test_the_name_given_at_first_start_is_used(stores):
    _identity(stores, "Daniel")
    assert owner.owner_name() == "Daniel"
    assert owner.owner_label() == "Daniel"


def test_the_relationship_name_wins_over_the_identity(stores):
    _identity(stores, "Daniel")
    relationship.set_user_name("Ana")
    assert owner.owner_name() == "Ana"


def test_greet_adds_the_name_only_when_known(stores):
    assert owner.greet("Buenos días") == "Buenos días"
    _identity(stores, "Ana")
    assert owner.greet("Buenos días") == "Buenos días, Ana"


def test_the_prompt_token_becomes_the_owner(stores):
    from core import prompt_loader
    text = "Si @OWNER@ programa, ayudalo."
    assert prompt_loader._inject_owner(text) == "Si tu persona programa, ayudalo."
    relationship.set_user_name("Ana")
    assert prompt_loader._inject_owner(text) == "Si Ana programa, ayudalo."


def test_the_loaded_prompt_names_nobody_on_a_fresh_install(stores):
    from core import prompt_loader
    text = prompt_loader.load_system_prompt()
    assert "@OWNER@" not in text
    assert "Daniel" not in text
    relationship.set_user_name("Ana")
    text = prompt_loader.load_system_prompt()
    assert "Ana" in text and "Daniel" not in text
    budget = prompt_loader.load_system_prompt_within(60000)
    assert "@OWNER@" not in budget and "Daniel" not in budget


def test_no_runtime_line_names_the_old_owner():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    files = ["core/local_brain.py", "core/essence.py", "core/intereses.py",
             "core/despedidas.py", "core/cerebro.py", "core/emotional_core.py",
             "core/relaciones.py", "core/runtime/helpers.py",
             "actions/rutinas_diarias.py", "actions/multi_user.py",
             "core/tool_declarations.py", "core/proactive_comms.py",
             "core/prompt.txt", "core/prompt_compact.txt"]
    files += [str(p.relative_to(root)) for p in (root / "core" / "prompts").glob("*.md")]
    hits = [f for f in files if "daniel" in (root / f).read_text(encoding="utf-8").lower()]
    assert hits == []


def test_runtime_lines_use_the_owner(stores, monkeypatch):
    from actions import rutinas_diarias
    from core import despedidas, essence, local_brain
    monkeypatch.setattr(essence, "_ESS_FILE", stores / "essence.json")
    monkeypatch.setattr(rutinas_diarias, "_vault_exists", lambda: False)
    monkeypatch.setattr(rutinas_diarias, "_vault_notes_today", lambda: [])
    monkeypatch.setattr(rutinas_diarias, "_task_list", lambda *a: [])
    assert "Buenos días. Son las" in rutinas_diarias._inbox()
    assert "vínculo con tu persona" in essence.inject_essence()
    relationship.set_user_name("Ana")
    assert "Buenos días, Ana. Son las" in rutinas_diarias._inbox()
    assert "vínculo con Ana" in essence.inject_essence()
    assert "de Ana." in local_brain.system_prompt()
    monkeypatch.setattr(despedidas, "_load", lambda: {"cierre": []})
    assert "Cuando Ana termine" in despedidas.inyect_despedidas()


def test_relations_default_to_the_owner(stores, monkeypatch):
    from core import relaciones
    seen = []
    monkeypatch.setattr(relaciones, "registrar_interaccion",
                        lambda nombre, *a, **k: seen.append(nombre) or "ok", raising=False)
    relationship.set_user_name("Ana")
    relaciones.relaciones_tool({"action": "registrar"})
    assert seen == ["Ana"]


def test_welcome_saves_the_name_and_first_memories(stores):
    from core import first_day
    assert first_day.needs_owner() is True
    first_day.welcome("  Ana  ", "Soy enfermera y estudio inglés. Quiero que me ayudes a practicar")
    memory_manager._flush_pending() if memory_manager._pending_memory is not None else None
    assert owner.owner_name() == "Ana"
    assert first_day.needs_owner() is False
    saved = json.loads((stores / "long_term.json").read_text(encoding="utf-8"))
    assert saved["identity"]["name"]["value"] == "Ana"
    known = [f.text for f in owner_facts.everything()]
    assert known == ["Se llama Ana", "El primer día contó: Soy enfermera y estudio inglés.", "El primer día contó: Quiero que me ayudes a practicar"]


def test_welcome_without_about_saves_only_the_name(stores):
    from core import first_day
    first_day.welcome("Ana", "")
    assert [f.text for f in owner_facts.everything()] == ["Se llama Ana"]


def test_welcome_refuses_an_empty_name(stores):
    from core import first_day
    with pytest.raises(ValueError):
        first_day.welcome("   ", "algo")
    assert owner.owner_name() == ""


@pytest.fixture
def qapp():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import ui  # noqa: F401  (QtWebEngine must be imported before QApplication)
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def quiet_boxes(monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    return shown


def test_the_first_day_dialog_saves_the_person(stores, qapp, quiet_boxes):
    from gui.widgets.first_day_dialog import FirstDayDialog
    dialog = FirstDayDialog()
    assert dialog.gemini_input is None
    dialog.name_input.setText("Ana")
    dialog.about_input.setPlainText("Soy enfermera")
    assert dialog.save() is True
    assert owner.owner_name() == "Ana" and quiet_boxes == []


def test_the_dialog_needs_a_name(stores, qapp, quiet_boxes):
    from gui.widgets.first_day_dialog import FirstDayDialog
    dialog = FirstDayDialog()
    assert dialog.save() is False
    assert quiet_boxes == ["Decime cómo te llamás para empezar."]
    assert owner.owner_name() == ""


def test_openrouter_is_optional_and_gemini_required(stores, qapp, quiet_boxes, monkeypatch):
    from memory import config_manager
    monkeypatch.setattr(config_manager, "CONFIG_DIR", stores / "config")
    monkeypatch.setattr(config_manager, "CONFIG_FILE", stores / "config" / "api_keys.json")
    from gui.widgets.first_day_dialog import FirstDayDialog
    dialog = FirstDayDialog(ask_keys=True)
    dialog.name_input.setText("Ana")
    assert dialog.save() is False
    assert quiet_boxes == ["La clave de Gemini es obligatoria."]
    dialog.gemini_input.setText("g-key")
    assert dialog.save() is True
    saved = json.loads((stores / "config" / "api_keys.json").read_text(encoding="utf-8"))
    assert saved == {"gemini_api_key": "g-key"}
    assert owner.owner_name() == "Ana"
