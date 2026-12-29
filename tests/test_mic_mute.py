"""The microphone silenced for the whole PC (core/mic_mute.py). The real ones are never touched."""
import pytest

from core import mic_mute as mm


class End:
    def __init__(self, muted=0):
        self.muted = muted

    def GetMute(self):  # noqa: N802
        return self.muted

    def SetMute(self, muted, _):  # noqa: N802
        self.muted = muted


@pytest.fixture
def mics(monkeypatch, tmp_path):
    found = {"yu8": End(), "sonar": End()}
    monkeypatch.setattr(mm, "KEPT", tmp_path / "mic.json")
    monkeypatch.setattr(mm, "WINDOWS", True)
    monkeypatch.setattr(mm, "_mics", lambda: list(found.items()))
    return found


def test_silenced_nobody_hears_and_it_says_that_eris_does_not_either(mics):
    assert mm.look() == {"muted": False}
    assert "Eris tampoco" in mm.toggle()
    assert mm.look() == {"muted": True} and all(end.muted for end in mics.values())
    assert mm.toggle() == mm.OPEN and not any(end.muted for end in mics.values())


def test_what_he_had_silenced_himself_is_not_opened_when_the_rest_is_given_back(mics):
    mics["sonar"].muted = 1
    mm.silence(True)
    mm.silence(False)
    assert (mics["yu8"].muted, mics["sonar"].muted) == (0, 1)


def test_asked_to_be_heard_with_everything_silenced_from_windows_it_opens_them(mics):
    for end in mics.values():
        end.muted = 1
    assert mm.look() == {"muted": True}
    assert mm.toggle() == mm.OPEN and mm.look() == {"muted": False}


def test_a_microphone_plugged_in_while_he_is_silenced_does_not_hear_him(mics):
    mm.silence(True)
    mics["camera"] = End()
    assert mm.look() == {"muted": True} and mics["camera"].muted
    mm.silence(False)
    assert not mics["camera"].muted


def test_one_he_opens_from_windows_stays_open_and_is_shown_as_open(mics):
    mm.silence(True)
    mics["yu8"].muted = 0
    assert mm.look() == {"muted": False} and mm.look() == {"muted": False}
    assert not mics["yu8"].muted
    mm.silence(True)
    assert mics["yu8"].muted
    mm.silence(False)
    assert not any(end.muted for end in mics.values())


def test_all_opened_from_windows_ends_it(mics):
    mm.silence(True)
    for end in mics.values():
        end.muted = 0
    assert mm.look() == {"muted": False}
    mics["new"] = End()
    assert mm.look() == {"muted": False} and not mics["new"].muted


def test_one_unplugged_while_silenced_is_given_back_when_it_returns(mics):
    mm.silence(True)
    away = mics.pop("yu8")
    mm.silence(False)
    assert away.muted
    mics["yu8"] = away
    assert mm.look() == {"muted": False} and not away.muted
    mics["new"] = End()
    assert mm.look() == {"muted": False} and not mics["new"].muted


def test_when_eris_closes_it_goes_back_to_how_it_was(mics):
    mics["sonar"].muted = 1
    mm.silence(True)
    mm.release()
    assert (mics["yu8"].muted, mics["sonar"].muted) == (0, 1)


def test_closing_without_having_silenced_anything_touches_nothing(mics):
    for end in mics.values():
        end.muted = 1
    mm.release()
    assert all(end.muted for end in mics.values())


def test_after_a_bad_end_she_still_knows_it_was_silenced(mics):
    mm.silence(True)  # and she is gone without closing
    assert mm.look() == {"muted": True}
    assert mm.toggle() == mm.OPEN


def test_a_pc_without_microphone_says_so(mics):
    mics.clear()
    assert mm.look() is None and mm.toggle() == mm.NONE


def test_on_linux_there_is_no_button(mics, monkeypatch):
    monkeypatch.setattr(mm, "WINDOWS", False)
    assert mm.look() is None and not any(end.muted for end in mics.values())
