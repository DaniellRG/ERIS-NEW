"""The tool that handles any program (actions/use_program.py, eris-programs S1, S7, S8)."""
import pytest

from actions import use_program as tool
from core import program_memory as memory
from core import program_pilot as pilot
from core import program_ui as ui


class FakeWindow:
    title = "OBS 31.0"

    def __init__(self, hwnd):
        self.hwnd, self.shown = hwnd, False

    def show(self):
        self.shown = True


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A PC with OBS open and everything else closed."""
    state = {"open": {"obs": 20}, "opened": [], "work": [], "eyes": [], "front": []}
    monkeypatch.setattr(memory, "DIR", tmp_path / "programs")
    monkeypatch.setattr(tool, "_on_windows", lambda: True)
    monkeypatch.setattr(tool, "_START_WAIT", 0.0)
    monkeypatch.setattr(tool, "_busy_elsewhere", lambda: False)
    monkeypatch.setattr(ui, "find_window", lambda name: state["open"].get(name.lower().split()[0], 0))
    monkeypatch.setattr(ui, "Window", FakeWindow)
    from core import background_input
    monkeypatch.setattr(background_input, "bring_to_front", lambda h, wait=1.0: state["front"].append(h) or True)

    def open_app(params, player=None):
        name = params["app_name"].lower().split()[0]
        state["opened"].append(name)
        if name == "photoshop":
            return "No encontré 'Photoshop' instalado en esta PC. Parecidos instalados: Paint."
        state["open"][name] = 77
        return f"Abrí {name}. Ventana: {name}."
    from actions import open_app as apps
    monkeypatch.setattr(apps, "open_app", open_app)

    def work(window, program, goal):
        state["work"].append((window.hwnd, program, goal))
        return state.get("outcome") or pilot.Outcome(True, "se ve Detener grabación", [
            {"do": "press", "name": "Iniciar grabación", "role": "Button"}])
    monkeypatch.setattr(pilot, "work", work)
    from actions import computer_use as cu
    monkeypatch.setattr(cu, "computer_use", lambda p, player=None: state["eyes"].append(p) or "Listo en 2 pasos: se ve el mapa")
    return state


def test_it_does_the_job_in_the_open_program_and_says_the_proof(pc):
    said = tool.use_program({"action": "do", "program": "OBS", "goal": "empezá a grabar"})
    assert pc["work"] == [(20, "OBS", "empezá a grabar")] and not pc["opened"] and pc["front"] == [20]
    assert said.startswith("Listo en OBS") and "Detener grabación" in said and "Iniciar grabación" in said


def test_a_closed_program_is_opened_first(pc):
    tool.use_program({"program": "VLC", "goal": "poné pausa"})
    assert pc["opened"] == ["vlc"] and pc["work"][0][0] == 77


def test_a_program_that_is_not_installed_is_said(pc):
    said = tool.use_program({"program": "Photoshop", "goal": "abrí una foto"})
    assert "No encontré 'Photoshop'" in said and "Paint" in said and not pc["work"]


def test_a_failure_reads_as_a_failure(pc):
    from core.tool_dispatcher import _result_status
    pc["outcome"] = pilot.Outcome(False, "no aparece el botón", [])
    said = tool.use_program({"program": "OBS", "goal": "empezá a grabar"})
    assert "no aparece el botón" in said and _result_status(said) == "error"


def test_a_drawn_program_is_handled_by_looking_at_the_screen(pc):
    pc["outcome"] = pilot.Outcome(False, "no muestra sus controles", [], blind=True)
    said = tool.use_program({"program": "OBS", "goal": "abrí el mapa"})
    assert pc["eyes"] == [{"goal": "En el programa OBS: abrí el mapa", "target": "pc"}] and "se ve el mapa" in said


def test_he_is_not_disturbed_while_he_plays(pc, monkeypatch):
    monkeypatch.setattr(tool, "_busy_elsewhere", lambda: True)
    tool.use_program({"program": "OBS", "goal": "empezá a grabar"})
    assert pc["front"] == [] and pc["work"]


def test_what_is_missing_is_asked_for(pc):
    assert "goal" in tool.use_program({"action": "do", "program": "OBS"})
    assert "program" in tool.use_program({"action": "do", "goal": "grabá"})


def test_only_one_program_at_a_time(pc):
    with tool._LOCK:
        assert "todavía" in tool.use_program({"program": "OBS", "goal": "grabá"})
    assert not pc["work"]


def test_guides_are_told_listed_and_forgotten(pc):
    assert "no sé" in tool.use_program({"action": "guide", "program": "OBS"}).lower()
    memory.save({"name": "OBS", "about": "grabar la pantalla", "how": [{"tarea": "grabar", "pasos": "Iniciar"}]})
    assert "grabar la pantalla" in tool.use_program({"action": "guide", "program": "obs"})
    assert "OBS" in tool.use_program({"action": "list"})
    assert "Olvidé" in tool.use_program({"action": "forget", "program": "OBS"})
    assert not memory.everything()


def test_learning_goes_through_the_program(pc, monkeypatch):
    monkeypatch.setattr(pilot, "study", lambda window, program: {
        "name": program, "about": "grabar", "menus": {"Archivo": ["Salir"]}, "how": [{"tarea": "grabar", "pasos": "x"}]})
    said = tool.use_program({"action": "learn", "program": "OBS"})
    assert "grabar" in said and "Archivo" in said


def test_it_says_when_this_is_not_windows(monkeypatch):
    monkeypatch.setattr(tool, "_on_windows", lambda: False)
    assert "Windows" in tool.use_program({"program": "OBS", "goal": "grabá"})


# ── the gate ──

@pytest.mark.parametrize("params, risk", [
    ({"action": "do", "program": "OBS", "goal": "empezá a grabar"}, "medium"),
    ({"program": "Tienda", "goal": "comprá el juego"}, "high"),
    ({"program": "Explorador", "goal": "borrá las fotos"}, "high"),
    ({"action": "guide", "program": "OBS"}, "safe"), ({"action": "list"}, "safe"),
    ({"action": "learn", "program": "OBS"}, "medium"), ({"action": "forget", "program": "OBS"}, "safe")])
def test_the_gate_judges_what_she_will_do_there(params, risk):
    from core.permission_gate import PermissionGate
    assert PermissionGate().assess_risk("use_program", params)[1] == risk


def test_she_knows_she_can_handle_programs():
    """Asked about ClipForge Studio she said that she cannot click on the PC."""
    from pathlib import Path

    from core.turn_guard import _LADDER
    rules = next((Path(tool.__file__).parent.parent / "core" / "prompts").glob("10-*")).read_text(encoding="utf-8")
    assert "use_program" in rules and "nunca digas que no podés hacer clic" in rules and "use_program" in _LADDER[0]


def test_it_is_always_offered_and_has_time_to_finish():
    from core.gemini_text_chat import _CORE_TOOLS
    from core.tool_dispatcher import LONG_TOOL_TIMEOUT, _tool_limit
    assert "use_program" in _CORE_TOOLS and _tool_limit("use_program") == LONG_TOOL_TIMEOUT
