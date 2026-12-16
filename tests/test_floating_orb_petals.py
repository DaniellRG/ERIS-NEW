"""The small always-on-top orb: drag, petals around it, click-through outside."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QWidget

import ui
from gui.widgets import floating


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class _FakeSphere(QWidget):
    """Stands in for the Chromium particle sphere, which tests never start."""

    def __init__(self, parent=None, floating=False):
        super().__init__(parent)
        self.floating = floating
        self._state = "IDLE"

    def set_state(self, state):
        self._state = state

    def set_audio_level(self, level):
        pass

    def set_emotional_color(self, hex_color, strength=0.5, emotion=""):
        pass


@pytest.fixture
def orb(app, monkeypatch):
    monkeypatch.setattr(floating, "WebGLOrb", _FakeSphere)
    o = ui.FloatingOrb()
    yield o
    o.close()


def _petal_point(o, name):
    o._set_progress(1.0)
    for x in range(o.width()):
        for y in range(o.height()):
            if o.petal_at(QPoint(x, y)) == name:
                return QPoint(x, y)
    raise AssertionError(f"no point for {name}")


def test_the_orb_is_erises_usual_particle_sphere(orb):
    spheres = orb.findChildren(_FakeSphere)
    assert len(spheres) == 1
    assert spheres[0].floating is True
    assert spheres[0].width() == orb.orb_diameter()
    orb.set_state("THINKING")
    assert spheres[0]._state == "THINKING"


def test_without_chromium_it_falls_back_to_the_painted_orb(app, monkeypatch):
    from gui.widgets.orb import ParticleOrb

    def broken(*a, **k):
        raise RuntimeError("no web engine")

    monkeypatch.setattr(floating, "WebGLOrb", broken)
    o = ui.FloatingOrb()
    try:
        assert len(o.findChildren(ParticleOrb)) == 1
    finally:
        o.close()


def test_petals_are_hidden_until_the_orb_is_clicked(orb):
    assert orb.expanded is False
    assert orb.petal_at(QPoint(orb.width() // 2, 5)) is None
    orb.toggle_petals()
    assert orb.expanded is True
    orb.toggle_petals()
    assert orb.expanded is False


@pytest.mark.parametrize("name", ["chat", "mute", "files", "terminal"])
def test_each_petal_runs_its_action(orb, name):
    seen = []
    orb.petal_callback = seen.append
    orb.toggle_petals()
    orb.activate_at(_petal_point(orb, name))
    assert seen == [name]


def test_the_center_of_the_orb_is_not_a_petal(orb):
    orb._set_progress(1.0)
    assert orb.petal_at(QPoint(orb.width() // 2, orb.height() // 2)) is None
    assert orb.on_orb(QPoint(orb.width() // 2, orb.height() // 2)) is True


def test_outside_the_orb_clicks_pass_through_when_folded(orb):
    orb._set_progress(0.0)
    orb._update_mask()
    region = orb.mask()
    assert region.contains(QPoint(orb.width() // 2, orb.height() // 2))
    assert not region.contains(QPoint(2, 2))


def test_unfolded_petals_can_be_clicked(orb):
    point = _petal_point(orb, "chat")
    orb._update_mask()
    assert orb.mask().contains(point)


def test_leaving_with_the_mouse_folds_the_petals(orb):
    orb.toggle_petals()
    orb._on_leave_timeout()
    assert orb.expanded is False


def test_a_double_click_opens_the_main_window(orb):
    opened = []
    orb.show_main_callback = lambda: opened.append(True)
    orb.open_main()
    assert opened == [True]


def test_the_mute_petal_shows_the_muted_state(orb):
    orb.set_state("MUTED")
    assert orb.petal_icon("mute") != ui.FloatingOrb.PETALS["mute"]
    orb.set_state("IDLE")
    assert orb.petal_icon("mute") == ui.FloatingOrb.PETALS["mute"]


# what each petal does in the main window ---------------------------------------

class _FakeWindow:
    def __init__(self):
        self.done = []
        self._muted = False
        self.on_mute_command = lambda muted: self.done.append(("mute_cmd", muted))

    def _wheel_chat(self):
        self.done.append("chat")

    def _wheel_files(self):
        self.done.append("files")

    def _wheel_terminal(self):
        self.done.append("terminal")

    def set_state(self, state):
        self.done.append(("state", state))

    def show(self):
        self.done.append("SHOWN")


@pytest.mark.parametrize("name", ["chat", "files", "terminal"])
def test_petals_open_the_floating_tools(name):
    w = _FakeWindow()
    ui.MainWindow.handle_orb_petal(w, name)
    assert w.done == [name]


def test_the_mute_petal_mutes_without_opening_the_main_window():
    w = _FakeWindow()
    ui.MainWindow.handle_orb_petal(w, "mute")
    assert w._muted is True
    assert ("mute_cmd", True) in w.done and ("state", "MUTED") in w.done
    assert "SHOWN" not in w.done
