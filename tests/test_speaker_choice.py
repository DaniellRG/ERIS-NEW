"""Her voice comes out where the owner is listening (Windows)."""
import pytest

from core import audio_config as ac

MAPPER, HEADSET, FX, YU8 = 1, 2, 3, 4


@pytest.fixture
def pc(monkeypatch):
    """A PC with a headset, FxSound and a USB speaker; the saved choice and the running programs vary."""
    state = {"cfg": {}, "fx_open": False, "saved": [],
             "live": ["Headset (AB13X)", "FxSound Speakers (FxSound Audio", "Speakers (YU8)"]}
    devices = [{"name": "Mic", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0}] + [
        {"name": n, "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2}
        for n in ("Sound Mapper - Output", *state["live"])] + [
        {"name": "Headset (AB13X)", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2}]
    monkeypatch.setattr(ac, "_WINDOWS", True)
    monkeypatch.setattr(ac, "_cached_devices", lambda: devices)
    monkeypatch.setattr(ac, "_can_open_out", lambda idx: True)
    monkeypatch.setattr(ac, "_live_outputs", lambda: state["live"])
    monkeypatch.setattr(ac, "_mme_api", lambda: 0)
    monkeypatch.setattr(ac, "_fxsound_open", lambda: state["fx_open"])
    monkeypatch.setattr("memory.config_manager.load_api_keys", lambda: dict(state["cfg"]))
    monkeypatch.setattr("memory.config_manager.save_api_keys", state["saved"].append)
    return state


def test_fxsound_closed_makes_no_sound_so_she_follows_windows(pc):
    pc["cfg"] = {"speaker_device": FX, "speaker_device_name": "FxSound Speakers (FxSound Audio"}
    assert ac.resolve_speaker() == MAPPER
    assert pc["saved"] == []  # his choice stays for when FxSound is open again


def test_fxsound_open_is_used(pc):
    pc["cfg"] = {"speaker_device": FX, "speaker_device_name": "FxSound Speakers (FxSound Audio"}
    pc["fx_open"] = True
    assert ac.resolve_speaker() == FX


def test_the_saved_name_wins_over_a_number_that_moved(pc):
    pc["cfg"] = {"speaker_device": HEADSET, "speaker_device_name": "Speakers (YU8)"}
    assert ac.resolve_speaker() == YU8


def test_an_unplugged_speaker_falls_back_to_windows(pc):
    pc["cfg"] = {"speaker_device": YU8, "speaker_device_name": "Old headset"}
    assert ac.resolve_speaker() == MAPPER
    assert pc["saved"] == []


def test_something_plugged_after_the_start_falls_back_to_windows(pc):
    """The numbers she knows are from her start: opening one now could reach another device."""
    pc["cfg"] = {"speaker_device": YU8, "speaker_device_name": "Speakers (YU8)"}
    pc["live"] = ["New headset", *pc["live"]]
    assert ac.resolve_speaker() == MAPPER


def test_no_choice_follows_windows(pc):
    assert ac.resolve_speaker() == MAPPER


def test_a_number_without_a_name_still_works(pc):
    pc["cfg"] = {"speaker_device": str(YU8)}
    assert ac.resolve_speaker() == YU8


def test_linux_keeps_its_own_way(pc, monkeypatch):
    monkeypatch.setattr(ac, "_WINDOWS", False)
    pc["cfg"] = {"speaker_device": YU8, "speaker_device_name": "Speakers (YU8)"}
    assert ac.resolve_speaker() == YU8
