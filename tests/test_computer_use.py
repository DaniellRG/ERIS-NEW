"""computer_use: see -> act -> verify loop in a lab VM, with a fake console and a fake model."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.computer_use as cu  # noqa: E402
from core import screen_grounding as sg  # noqa: E402


class World:
    def __init__(self, actions, verdicts=None):
        self.actions = list(actions)
        self.verdicts = list(verdicts or [])
        self.calls = []
        self.histories = []
        self.refined = []


@pytest.fixture
def world(monkeypatch, tmp_path):
    def build(actions, verdicts=None, protected="internet", running=True, refine_error=False):
        w = World(actions, verdicts)
        monkeypatch.setattr(cu, "_LOG_PATH", tmp_path / "computer_use.json")
        monkeypatch.setattr(cu, "_sleep", lambda s: None)
        monkeypatch.setattr(cu, "_vm_running", lambda vm: running)
        monkeypatch.setattr(cu, "lab_network", lambda vm: protected)
        monkeypatch.setattr(cu.vc, "screenshot", lambda vm: (b"png", 1000, 500))
        for name in ("click", "drag", "scroll", "type_text", "press", "move"):
            monkeypatch.setattr(cu.vc, name, lambda *a, _n=name, **k: w.calls.append((_n, a, k)))

        def next_action(goal, png, wd, ht, history, lessons=None):
            w.histories.append(list(history))
            item = w.actions.pop(0)
            if isinstance(item, Exception):
                raise item
            return dict({"thought": "", "expect": "", "point": None, "point2": None, "path": [], "text": "",
                         "keys": "", "scroll": 0}, **item)

        monkeypatch.setattr(cu.sg, "next_action", next_action)

        def refine(hint, png, wd, ht, point):
            if refine_error:
                raise sg.GroundingError("x")
            w.refined.append(point)
            return (point[0] + 1, point[1] + 1)

        monkeypatch.setattr(cu.sg, "refine_point", refine)
        monkeypatch.setattr(cu.sg, "verify", lambda e, b, a: w.verdicts.pop(0) if w.verdicts else (True, "ok"))
        w.finals = []

        def achieved(goal, png, history=None):
            item = w.finals.pop(0) if w.finals else (True, "se ve")
            if isinstance(item, Exception):
                raise item
            return item

        monkeypatch.setattr(cu.sg, "achieved", achieved)
        return w
    return build


def log(tmp_path):
    return json.loads((tmp_path / "computer_use.json").read_text(encoding="utf-8"))


def test_requires_a_goal():
    assert cu.computer_use({}).startswith("Error")


def test_unprotected_vm_is_refused_and_nothing_is_driven(world):
    w = world([{"action": "done"}], protected=None)
    out = cu.computer_use({"goal": "abrir inicio", "vm": "windows"})
    assert "protegida" in out and not w.calls and w.actions


def test_vm_that_is_not_running_is_refused(world):
    w = world([{"action": "done"}], running=False)
    assert "encendida" in cu.computer_use({"goal": "g", "vm": "windows"})
    assert w.actions


def test_click_then_done(world, tmp_path):
    w = world([{"action": "click", "point": (10, 20), "expect": "menú", "thought": "abro inicio"},
               {"action": "done", "thought": "menú abierto"}])
    out = cu.computer_use({"goal": "abrir inicio", "vm": "windows", "refine": False})
    assert out.startswith("Listo en 1 paso") and "menú abierto" in out
    assert w.calls == [("click", (10, 20), {"button": "left", "double": False, "vm": "windows"})]


def test_refine_replaces_the_point_when_enabled(world):
    w = world([{"action": "click", "point": (10, 20)}, {"action": "done"}])
    cu.computer_use({"goal": "g", "vm": "windows"})
    assert w.refined == [(10, 20)]
    assert w.calls[0][1] == (11, 21)


def test_refine_failure_keeps_the_original_point(world):
    w = world([{"action": "click", "point": (10, 20)}, {"action": "done"}], refine_error=True)
    cu.computer_use({"goal": "g", "vm": "windows"})
    assert w.calls[0][1] == (10, 20)


@pytest.mark.parametrize("item,call", [
    ({"action": "double_click", "point": (1, 2)}, ("click", (1, 2), {"button": "left", "double": True, "vm": "kali"})),
    ({"action": "right_click", "point": (1, 2)}, ("click", (1, 2), {"button": "right", "double": False, "vm": "kali"})),
    ({"action": "move", "point": (1, 2)}, ("move", (1, 2), {"vm": "kali"})),
    ({"action": "drag", "point": (1, 2), "point2": (3, 4)}, ("drag", (1, 2, 3, 4), {"vm": "kali"})),
    ({"action": "scroll", "point": (1, 2), "scroll": -2}, ("scroll", (1, 2, -2), {"vm": "kali"})),
    ({"action": "type", "text": "hola"}, ("type_text", ("hola",), {"vm": "kali"})),
    ({"action": "key", "keys": "ctrl+s"}, ("press", ("ctrl+s",), {"vm": "kali"})),
])
def test_actions_are_performed_through_the_console(world, item, call):
    w = world([item, {"action": "done"}])
    cu.computer_use({"goal": "g", "vm": "kali", "refine": False})
    assert w.calls == [call]


def test_wait_does_nothing_but_counts_a_step(world):
    w = world([{"action": "wait"}, {"action": "done"}])
    assert cu.computer_use({"goal": "g", "vm": "windows"}).startswith("Listo en 1 paso")
    assert w.calls == []


def test_fail_stops_with_the_reason(world):
    w = world([{"action": "fail", "thought": "no existe el botón"}, {"action": "done"}])
    out = cu.computer_use({"goal": "g", "vm": "windows"})
    assert out.startswith("No lo logré") and "no existe el botón" in out
    assert len(w.actions) == 1


def test_step_budget_stops_the_loop(world):
    w = world([{"action": "wait"}] * 10)
    out = cu.computer_use({"goal": "g", "vm": "windows", "max_steps": 3})
    assert out.startswith("No lo logré") and "3 pasos" in out
    assert len(w.actions) == 7


def test_max_steps_is_capped_at_40(world):
    w = world([{"action": "wait"}] * 60)
    cu.computer_use({"goal": "g", "vm": "windows", "max_steps": 500})
    assert len(w.actions) == 20


def test_failed_verification_is_fed_back_to_the_next_step(world, tmp_path):
    w = world([{"action": "click", "point": (1, 2), "expect": "menú"}, {"action": "done"}],
              verdicts=[(False, "no se abrió nada")] * 2)
    cu.computer_use({"goal": "g", "vm": "windows", "refine": False})
    assert any("no se abrió nada" in line for line in w.histories[1])
    assert log(tmp_path)[-1]["steps"][0]["ok"] is False


def test_model_error_stops_without_acting(world):
    w = world([sg.GroundingError("no entendí")])
    out = cu.computer_use({"goal": "g", "vm": "windows"})
    assert out.startswith("No lo logré") and "no entendí" in out and not w.calls


def test_console_error_stops_the_run(world, monkeypatch):
    w = world([{"action": "click", "point": (1, 2)}, {"action": "done"}])
    monkeypatch.setattr(cu.vc, "click", lambda *a, **k: (_ for _ in ()).throw(cu.vc.VBoxConsoleError("sin COM")))
    out = cu.computer_use({"goal": "g", "vm": "windows", "refine": False})
    assert out.startswith("No lo logré") and "sin COM" in out


def test_run_is_recorded(world, tmp_path):
    world([{"action": "type", "text": "hola", "expect": "texto"}, {"action": "done", "thought": "listo"}])
    cu.computer_use({"goal": "escribir hola", "vm": "windows"})
    entry = log(tmp_path)[-1]
    assert entry["goal"] == "escribir hola" and entry["vm"] == "windows" and entry["outcome"].startswith("Listo")
    assert entry["steps"][0]["action"] == "type" and entry["steps"][0]["text"] == "hola"
    assert entry["steps"][0]["ok"] is True and "seconds" in entry


def test_log_keeps_last_200(world, tmp_path):
    (tmp_path / "computer_use.json").write_text(json.dumps([{"n": i} for i in range(200)]), encoding="utf-8")
    world([{"action": "done"}])
    cu.computer_use({"goal": "g", "vm": "windows"})
    data = log(tmp_path)
    assert len(data) == 200 and data[-1]["goal"] == "g" and data[0] == {"n": 1}


def test_unknown_vm(world):
    world([{"action": "done"}])
    assert "desconocida" in cu.computer_use({"goal": "g", "vm": "nope"})


def test_after_two_failed_steps_the_model_is_told_to_change_strategy(world):
    w = world([{"action": "type", "text": "Bloc de notas", "expect": "la app"},
               {"action": "click", "point": (241, 221), "expect": "se abre la app"},
               {"action": "done"}],
              verdicts=[(False, "solo resultados web")] * 2 + [(False, "se abrió la Store")] * 2)
    cu.computer_use({"goal": "abrir Notepad", "vm": "windows", "refine": False})
    assert not any("ALERTA" in line for line in w.histories[1])
    alert = [line for line in w.histories[2] if "ALERTA" in line]
    assert alert and "2" in alert[0] and "otra estrategia" in alert[0]
    assert "Bloc de notas" in alert[0] and "Store" in alert[0]


def test_keys_are_recorded(world, tmp_path):
    world([{"action": "key", "keys": "win+r", "expect": "Ejecutar"}, {"action": "done"}])
    cu.computer_use({"goal": "g", "vm": "windows", "refine": False})
    assert log(tmp_path)[-1]["steps"][0]["keys"] == "win+r"


def test_a_failed_check_looks_again_after_a_longer_wait(world, monkeypatch, tmp_path):
    waits = []
    w = world([{"action": "key", "keys": "enter", "expect": "Notepad abierto"}, {"action": "done"}],
              verdicts=[(False, "todavía no se ve"), (True, "Notepad abierto")])
    monkeypatch.setattr(cu, "_sleep", waits.append)
    cu.computer_use({"goal": "g", "vm": "windows"})
    step = log(tmp_path)[-1]["steps"][0]
    assert step["ok"] is True and step["why"] == "Notepad abierto"
    assert waits == [cu._SETTLE_SECONDS, cu._RECHECK_SECONDS] and not w.verdicts


def test_a_check_that_still_fails_after_looking_again_is_a_failure(world, tmp_path):
    w = world([{"action": "click", "point": (1, 2), "expect": "menú"}, {"action": "done"}],
              verdicts=[(False, "nada"), (False, "sigue sin abrirse")])
    cu.computer_use({"goal": "g", "vm": "windows", "refine": False})
    step = log(tmp_path)[-1]["steps"][0]
    assert step["ok"] is False and step["why"] == "sigue sin abrirse" and not w.verdicts


@pytest.fixture
def pc_world(world, monkeypatch):
    def build(actions, verdicts=None):
        w = world(actions, verdicts, running=False, protected=None)  # the VM checks must not matter
        monkeypatch.setattr(cu.pc, "screenshot", lambda vm=None: (b"pc", 1920, 1080))
        for name in ("click", "drag", "scroll", "type_text", "press", "move"):
            monkeypatch.setattr(cu.pc, name, lambda *a, _n=name, **k: w.calls.append(("pc_" + _n, a, k)))
        monkeypatch.setattr(cu, "_on_windows", lambda: True)
        return w
    return build


def test_target_pc_drives_the_real_screen_not_a_vm(pc_world, tmp_path):
    w = pc_world([{"action": "key", "keys": "win+r", "expect": "Ejecutar"}, {"action": "done"}])
    out = cu.computer_use({"goal": "abrir ejecutar", "target": "pc"})
    assert out.startswith("Listo")
    assert w.calls == [("pc_press", ("win+r",), {"vm": "pc"})]
    assert log(tmp_path)[-1]["vm"] == "pc"


def test_without_a_place_it_is_the_owners_pc(pc_world):
    w = pc_world([{"action": "key", "keys": "win+r", "expect": "Ejecutar"}, {"action": "done"}])
    assert cu.computer_use({"goal": "abrir ejecutar"}).startswith("Listo")
    assert w.calls == [("pc_press", ("win+r",), {"vm": "pc"})]


@pytest.mark.parametrize("params, there", [
    ({"goal": "abrir la calculadora"}, True), ({"goal": "g", "target": "pc"}, True),
    ({"goal": "g", "vm": "kali"}, False), ({"goal": "g", "target": "vm"}, False),
    ({"goal": "abrir la terminal en la máquina virtual"}, False), ({"goal": "abrir nmap en Kali"}, False),
])
def test_which_computer_a_job_is_for(params, there):
    from core.permission_gate import mouse_on_pc
    assert mouse_on_pc(params) is there


def test_a_corner_stops_the_run(pc_world, monkeypatch, tmp_path):
    w = pc_world([{"action": "key", "keys": "enter"}, {"action": "done"}])

    def stop(*a, **k):
        raise cu.pc.PCConsoleError("Paré: llevaste el mouse a una esquina.")

    monkeypatch.setattr(cu.pc, "press", stop)
    out = cu.computer_use({"goal": "g", "target": "pc"})
    assert "esquina" in out and w.actions == [{"action": "done"}]


def test_the_owner_using_the_mouse_pauses_the_run_and_it_goes_on(pc_world, monkeypatch):
    w = pc_world([{"action": "key", "keys": "enter"}, {"action": "key", "keys": "enter"}, {"action": "done"}])
    waits, tries = [], []

    def press(*a, **k):
        tries.append(a)
        if len(tries) == 1:
            raise cu.pc.OwnerMoved()

    monkeypatch.setattr(cu.pc, "press", press)
    monkeypatch.setattr(cu.pc, "wait_until_free", lambda: waits.append(1))
    assert cu.computer_use({"goal": "g", "target": "pc"}).startswith("Listo")
    assert waits == [1] and len(tries) == 2 and "mirá de nuevo" in w.histories[1][-1]


def test_his_interruptions_never_spend_her_steps(pc_world, monkeypatch):
    w = pc_world([{"action": "key", "keys": "enter"}] * 4 + [{"action": "done"}])
    tries = []

    def press(*a, **k):
        tries.append(a)
        if len(tries) <= 3:
            raise cu.pc.OwnerMoved()
    monkeypatch.setattr(cu.pc, "press", press)
    monkeypatch.setattr(cu.pc, "wait_until_free", lambda: None)
    assert cu.computer_use({"goal": "g", "target": "pc", "max_steps": 2}).startswith("Listo en 1 paso")
    assert len(tries) == 4 and w.actions == []


def test_after_a_pause_she_types_only_what_is_left(pc_world, monkeypatch):
    w = pc_world([{"action": "type", "text": "hola mundo"}, {"action": "done"}])

    def typing(text, **k):
        e = cu.pc.OwnerMoved()
        e.typed = 5
        raise e
    monkeypatch.setattr(cu.pc, "type_text", typing)
    monkeypatch.setattr(cu.pc, "wait_until_free", lambda: None)
    cu.computer_use({"goal": "g", "target": "pc"})
    assert "«hola »" in w.histories[1][-1] and "«mundo»" in w.histories[1][-1]


def test_her_window_comes_back_after_the_pause(pc_world, monkeypatch):
    pc_world([{"action": "key", "keys": "enter"}, {"action": "key", "keys": "enter"}, {"action": "done"}])
    front, back, tries = [77], [], []

    def press(*a, **k):
        tries.append(a)
        if len(tries) == 2:
            front[0] = 5  # he opened something else on top
            raise cu.pc.OwnerMoved()
    monkeypatch.setattr(cu.pc, "press", press)
    monkeypatch.setattr(cu.pc, "wait_until_free", lambda: None)
    monkeypatch.setattr(cu.background_input, "foreground_hwnd", lambda: front[0])
    monkeypatch.setattr(cu.background_input, "bring_to_front", lambda h, **k: back.append(h) or True)
    cu.computer_use({"goal": "g", "target": "pc"})
    assert back == [77]


def test_target_pc_needs_windows(pc_world, monkeypatch):
    w = pc_world([{"action": "done"}])
    monkeypatch.setattr(cu, "_on_windows", lambda: False)
    assert "Windows" in cu.computer_use({"goal": "g", "target": "pc"}) and w.actions


def test_an_unexpected_error_ends_the_run_and_is_recorded(pc_world, monkeypatch, tmp_path):
    pc_world([{"action": "done"}])

    def broken(vm=None):
        raise OSError("screen grab failed")

    monkeypatch.setattr(cu.pc, "screenshot", broken)
    out = cu.computer_use({"goal": "g", "target": "pc"})
    assert out.startswith("No lo logré") and "screen grab failed" in out
    assert log(tmp_path)[-1]["outcome"] == out


def test_lessons_are_passed_to_the_vision_model(world, monkeypatch):
    seen = {}
    w = world([{"action": "done"}])

    def next_action(goal, png, wd, ht, history, lessons=None):
        seen["lessons"] = lessons
        w.histories.append(list(history))
        item = w.actions.pop(0)
        return dict({"thought": "", "expect": "", "point": None, "point2": None, "text": "",
                     "keys": "", "scroll": 0}, **item)

    monkeypatch.setattr(cu.sg, "next_action", next_action)
    cu.computer_use({"goal": "g", "vm": "windows", "lessons": ["Win+R abre Ejecutar", "no uses la Store"]})
    assert seen["lessons"] == ["Win+R abre Ejecutar", "no uses la Store"]


def test_lessons_accept_a_json_string(world, monkeypatch):
    seen = {}
    w = world([{"action": "done"}])

    def next_action(goal, png, wd, ht, history, lessons=None):
        seen["lessons"] = lessons
        return {"action": "done", "thought": "", "expect": "", "point": None, "point2": None,
                "text": "", "keys": "", "scroll": 0}

    monkeypatch.setattr(cu.sg, "next_action", next_action)
    cu.computer_use({"goal": "g", "vm": "windows", "lessons": "[\"una leccion\"]"})
    assert seen["lessons"] == ["una leccion"]


# a "done" the screen does not show (odd/tasks/eris-real-agent.md S5) ----------

def test_done_is_not_believed_until_the_screen_shows_it(world):
    w = world([{"action": "done", "thought": "casa dibujada"}, {"action": "key", "keys": "enter"},
               {"action": "done", "thought": "ahora sí"}])
    w.finals = [(False, "el lienzo está vacío"), (True, "")]
    out = cu.computer_use({"goal": "dibujar una casa", "vm": "windows"})
    assert out.startswith("Listo en 1 paso") and "ahora sí" in out
    assert "el lienzo está vacío" in w.histories[1][-1]


def test_insisting_on_a_false_done_ends_as_a_failure(world):
    w = world([{"action": "done"}] * 5)
    w.finals = [(False, "el lienzo está vacío")] * 5
    out = cu.computer_use({"goal": "g", "vm": "windows"})
    assert out.startswith("No lo logré") and "el lienzo está vacío" in out and len(w.actions) == 2


def test_a_result_nobody_could_check_is_not_a_success(world):
    w = world([{"action": "done"}])
    w.finals = [sg.GroundingError("sin modelos")]
    assert cu.computer_use({"goal": "g", "vm": "windows"}).startswith("No lo logré: hice los pasos pero no pude comprobar")


def test_a_goal_a_screen_cannot_show_says_so(world):
    w = world([{"action": "done", "thought": "guardado"}])
    w.finals = [(None, "un archivo guardado")]
    out = cu.computer_use({"goal": "g", "vm": "windows"})
    assert out.startswith("Listo") and "comprobalo con otra herramienta" in out


def test_a_stroke_goes_through_the_console(world, monkeypatch):
    w = world([{"action": "stroke", "path": [(1, 2), (3, 4), (5, 6)]}, {"action": "done"}])
    monkeypatch.setattr(cu.vc, "stroke", lambda path, vm: w.calls.append(("stroke", path, vm)))
    cu.computer_use({"goal": "g", "vm": "windows"})
    assert w.calls == [("stroke", [(1, 2), (3, 4), (5, 6)], "windows")]
