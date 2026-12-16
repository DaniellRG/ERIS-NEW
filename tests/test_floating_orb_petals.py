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

    def __init__(self, parent=None, floating=False, radius=0):
        super().__init__(parent)
        self.floating = floating
        self.radius = radius
        self.wheel = None
        self.paused = None
        self._state = "IDLE"

    def set_state(self, state):
        self._state = state

    def set_audio_level(self, level):
        pass

    def set_emotional_color(self, hex_color, strength=0.5, emotion=""):
        pass

    def set_wheel(self, open_, hover=None):
        self.wheel = (open_, hover)

    def set_paused(self, paused):
        self.paused = paused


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
    assert spheres[0].radius == orb.orb_diameter() // 2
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


# the particle page draws the petals of both orbs ----------------------------------

def test_the_page_draws_the_small_orbs_petals(orb):
    sphere = orb.findChildren(_FakeSphere)[0]
    orb.toggle_petals()
    assert sphere.wheel == (True, None)
    orb._set_progress(1.0)
    orb.mouseMoveEvent(_Move(_petal_point(orb, "files")))
    assert sphere.wheel == (True, "files")
    orb.toggle_petals()
    assert sphere.wheel == (False, None)


class _Move:
    def __init__(self, point):
        self._p = point

    def buttons(self):
        from PyQt6.QtCore import Qt
        return Qt.MouseButton.NoButton

    def position(self):
        return self._p


def test_hit_areas_match_the_petals_the_page_draws():
    import re
    from pathlib import Path

    page = (Path(ui.__file__).parent / "assets" / "sphere.html").read_text(encoding="utf-8-sig")
    span, r_in, r_out = re.search(r"SEG_SPAN=Math\.PI\*([0-9.]+),R_IN=([0-9.]+),R_OUT=([0-9.]+)", page).groups()
    assert float(span) * 360 == pytest.approx(ui.FloatingOrb._SPAN)
    assert float(r_in) == ui.FloatingOrb._R_IN and float(r_out) == ui.FloatingOrb._R_OUT
    for action in ("chat", "mute", "files", "terminal"):
        assert f"action:'{action}'" in page


def test_a_petal_of_the_big_orb_reaches_its_window():
    from gui.widgets.orb import _OrbBridge

    class _Orb:
        wheel_callback = None

    o = _Orb()
    got = []
    o.wheel_callback = got.append
    _OrbBridge(o).wheel_action("mute")
    assert got == ["mute"]


# one orb at a time ------------------------------------------------------------------

class _SmallOrb:
    def __init__(self):
        self.shown = None

    def show_float(self):
        self.shown = True

    def hide_float(self):
        self.shown = False


class _BigOrb:
    paused = None

    def set_paused(self, paused):
        self.paused = paused


class _Win:
    def __init__(self, visible, minimized):
        self._float_orb = _SmallOrb()
        self._orb = _BigOrb()
        self._vrm_avatar = None
        self._v, self._m = visible, minimized

    def isVisible(self):
        return self._v

    def isMinimized(self):
        return self._m


@pytest.mark.parametrize("visible,minimized,small_shown", [
    (True, False, False),   # big window open: small orb hidden
    (True, True, True),     # minimized (Esc or the button): small orb shows
    (False, False, True),   # hidden to the tray: small orb shows
])
def test_only_one_orb_shows_at_a_time(visible, minimized, small_shown):
    w = _Win(visible, minimized)
    ui.MainWindow._sync_small_orb(w)
    assert w._float_orb.shown is small_shown
    assert w._orb.paused is small_shown  # the big sphere stops drawing while unseen


def test_the_small_orb_stops_drawing_while_hidden(orb):
    sphere = orb.findChildren(_FakeSphere)[0]
    orb.show_float()
    assert sphere.paused is False
    orb.hide_float()
    assert sphere.paused is True


def test_the_small_orb_timer_stops_when_nothing_moves(orb):
    orb._anim.start()
    orb._tick()
    assert not orb._anim.isActive()
