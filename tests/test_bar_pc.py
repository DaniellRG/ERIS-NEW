"""The PC from the bar (core/bar_pc.py). Nothing here changes this PC."""
import pytest

from core import bar_pc as pc


@pytest.mark.parametrize("exe,name", [("chrome.exe", "Chrome"), (r"C:#Program Files#Discord#Discord.exe", "Discord"),
                                      ("pythonw.exe", "Eris"), ("miJuego.exe", "MiJuego")])
def test_a_program_is_named_as_people_call_it(exe, name):
    assert pc.program_name(exe) == name


def test_a_screen_that_takes_no_orders_is_not_asked_every_time(monkeypatch):
    from actions import screen_control
    asked = []

    def no(*_):
        asked.append(1)
        raise OSError
    monkeypatch.setattr(pc, "_light", {"way": None, "until": 0.0})
    for where, name in ((pc, "_ddc"), (screen_control, "_get_brightness"), (screen_control, "_get_brightness_linux")):
        monkeypatch.setattr(where, name, no)
    assert pc.brightness() is None
    tries = len(asked)
    assert pc.brightness() is None and len(asked) == tries
    pc.set_brightness(50)
    assert len(asked) == tries


def test_the_brightness_goes_the_way_that_answered(monkeypatch):
    told = []
    monkeypatch.setattr(pc, "WINDOWS", True)
    monkeypatch.setattr(pc, "_light", {"way": None, "until": 0.0})
    monkeypatch.setattr(pc, "_ddc", lambda level=None: 65 if level is None else told.append(level))
    assert pc.brightness() == 65
    pc.set_brightness(140)
    assert told == [100]


@pytest.fixture
def programs(monkeypatch):
    from actions import open_app
    every = [("Zoom", "z"), ("Bloc de notas", "n"), ("Uninstall Zoom", "u"), ("Steam", "s"), ("steam", "s2")]
    opened = []
    monkeypatch.setattr(pc, "WINDOWS", True)
    monkeypatch.setattr(open_app, "_start_apps", lambda: every)
    monkeypatch.setattr(open_app, "_launch_appid", opened.append)
    return opened


def test_favourites_come_first_then_what_he_opens(programs):
    assert [a["name"] for a in pc.apps()] == ["Bloc de notas", "Steam", "Zoom"]
    pc.launch("z")
    pc.favourite("s")
    assert programs == ["z"]
    assert [(a["name"], a["favourite"]) for a in pc.apps()] == [("Steam", True), ("Zoom", False), ("Bloc de notas", False)]
    pc.favourite("s")
    assert [a["name"] for a in pc.apps()][0] == "Zoom"


def test_how_loaded_the_pc_is():
    load = pc.load()
    assert all(0 <= load[part] <= 100 for part in ("cpu", "memory", "disk"))


def test_a_meter_that_cannot_be_read_is_silent(monkeypatch):
    monkeypatch.setattr(pc, "WINDOWS", False)
    assert pc.Meter().level() == 0.0 and pc.programs() == [] and pc.in_use("microphone") == []
