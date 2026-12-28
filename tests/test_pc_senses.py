"""ERIS hears what plays on the PC and sees the screen (`actions/pc_senses.py`)."""
import base64

import numpy as np
import pytest

from actions import pc_senses


class FakeSD:
    """sounddevice with a fixed device list and a recording that returns `signal`."""

    def __init__(self, devices, signal=None):
        self._devices = devices
        self.signal = signal
        self.recorded = None

    def query_hostapis(self):
        return [{"name": "MME"}, {"name": "Windows WASAPI"}, {"name": "Windows WDM-KS"}]

    def query_devices(self, device=None):
        return self._devices if device is None else self._devices[device]

    def rec(self, frames, samplerate, channels, dtype, device):
        self.recorded = dict(frames=frames, samplerate=samplerate, channels=channels, device=device)
        return self.signal[:frames]

    def wait(self):
        pass


def _dev(name, api, inputs=2, rate=44100.0):
    return {"name": name, "hostapi": api, "max_input_channels": inputs, "default_samplerate": rate}


DEVICES = [
    _dev("Micrófono (Realtek)", 0),
    _dev("Mezcla estéreo (Realtek HD Audio Stereo input)", 2),
    _dev("Altavoces (Realtek)", 1, inputs=0),
]


@pytest.fixture
def cfg(monkeypatch):
    conf = {}
    monkeypatch.setattr(pc_senses, "_config", lambda: conf)
    return conf


def _music(seconds=2.0, rate=44100, amp=8000):
    t = np.arange(int(seconds * rate)) / rate
    wave = (amp * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
    return np.stack([wave, wave], axis=1)


def test_finds_the_stereo_mix(cfg):
    assert pc_senses.find_loopback(FakeSD(DEVICES)) == 1


def test_prefers_wasapi_when_two_apis_offer_it(cfg):
    devs = DEVICES + [_dev("Mezcla estéreo (Realtek)", 1)]
    assert pc_senses.find_loopback(FakeSD(devs)) == 3


def test_owner_can_pick_the_device(cfg):
    cfg["pc_audio_device"] = "Micrófono"
    assert pc_senses.find_loopback(FakeSD(DEVICES)) == 0
    cfg["pc_audio_device"] = 1
    assert pc_senses.find_loopback(FakeSD(DEVICES)) == 1


def test_no_loopback_device_is_none(cfg):
    assert pc_senses.find_loopback(FakeSD(DEVICES[:1] + DEVICES[2:])) is None


def test_record_gives_mono_16k(cfg):
    sd = FakeSD(DEVICES, _music(2.0))
    pcm = pc_senses.record(sd, 1, seconds=1.5)
    assert sd.recorded["device"] == 1 and sd.recorded["channels"] == 2
    assert abs(len(pcm) // 2 - 24000) <= 2          # 1.5 s at 16 kHz, int16
    assert pc_senses.loudness(pcm) > 1000


def test_listen_without_a_device_says_how_to_turn_it_on(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES[:1]))
    out = pc_senses.listen()
    assert "Mezcla estéreo" in out and "pc_audio_device" in out


def test_listen_to_silence_says_nothing_plays(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, np.zeros((441000, 2), np.int16)))
    monkeypatch.setattr(pc_senses, "_ask", lambda *a: pytest.fail("no model for silence"))
    assert pc_senses.listen(seconds=3) == "No suena nada en la PC ahora."


def test_listen_sends_the_audio_and_the_transcript(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, _music(12.0)))
    monkeypatch.setattr(pc_senses, "_transcribe", lambda pcm: "never gonna give you up")
    seen = {}

    def remote(parts):
        seen["parts"] = parts
        return "Suena Never Gonna Give You Up de Rick Astley.", None
    monkeypatch.setattr(pc_senses, "_remote", remote)
    out = pc_senses.listen(seconds=4, question="¿qué canción es?")
    assert "Rick Astley" in out
    text = seen["parts"][0]["text"]
    assert "never gonna give you up" in text and "¿qué canción es?" in text
    audio = [p for p in seen["parts"] if p.get("inline_data", {}).get("mime_type") == "audio/wav"]
    assert len(audio) == 1 and base64.b64decode(audio[0]["inline_data"]["data"])[:4] == b"RIFF"


def test_when_gemini_fails_the_local_model_gets_the_words(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, _music(12.0)))
    monkeypatch.setattr(pc_senses, "_transcribe", lambda pcm: "hola a todos bienvenidos al canal")
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: (None, "429"))
    seen = {}

    def local(parts):
        seen["parts"] = parts
        return "Es un video de un canal que saluda.", None
    monkeypatch.setattr(pc_senses, "_local", local)
    out = pc_senses.listen(seconds=4)
    assert "canal" in out
    assert not any("inline_data" in p for p in seen["parts"])
    assert "bienvenidos al canal" in seen["parts"][0]["text"]


def test_both_failing_says_why(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, _music(12.0)))
    monkeypatch.setattr(pc_senses, "_transcribe", lambda pcm: "")
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: (None, "cuota agotada"))
    monkeypatch.setattr(pc_senses, "_local", lambda parts: (None, "Ollama apagado"))
    out = pc_senses.listen(seconds=4)
    assert out.startswith("No pude entender lo que suena") and "cuota agotada" in out


def test_watch_adds_the_screen(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, _music(12.0)))
    monkeypatch.setattr(pc_senses, "_transcribe", lambda pcm: "")
    monkeypatch.setattr(pc_senses, "_screenshot_b64", lambda: base64.b64encode(b"\xff\xd8jpeg").decode())
    seen = {}
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: (seen.setdefault("parts", parts), None)[1] or ("Ves un partido.", None))
    out = pc_senses.watch(seconds=4)
    assert "partido" in out
    mimes = [p["inline_data"]["mime_type"] for p in seen["parts"] if "inline_data" in p]
    assert mimes == ["image/jpeg", "audio/wav"]


def test_watch_with_silence_still_looks_at_the_screen(cfg, monkeypatch):
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, np.zeros((441000, 2), np.int16)))
    monkeypatch.setattr(pc_senses, "_screenshot_b64", lambda: base64.b64encode(b"\xff\xd8jpeg").decode())
    seen = {}
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: (seen.setdefault("parts", parts), None)[1] or ("Un juego.", None))
    assert "juego" in pc_senses.watch(seconds=3)
    assert [p["inline_data"]["mime_type"] for p in seen["parts"] if "inline_data" in p] == ["image/jpeg"]


def test_seconds_are_clamped(cfg, monkeypatch):
    sd = FakeSD(DEVICES, np.zeros((44100 * 40, 2), np.int16))
    monkeypatch.setattr(pc_senses, "_sd", lambda: sd)
    pc_senses.listen(seconds=999)
    assert sd.recorded["frames"] == 44100 * pc_senses.MAX_SECONDS


def test_tool_actions_reach_the_senses(monkeypatch):
    from core import tool_wrappers
    monkeypatch.setattr(pc_senses, "listen", lambda seconds=None, question="": f"oí {seconds} {question}")
    monkeypatch.setattr(pc_senses, "watch", lambda seconds=None, question="": f"vi {seconds} {question}")
    assert tool_wrappers.live_reactions({"action": "listen", "seconds": 5, "question": "qué es"}) == "oí 5 qué es"
    assert tool_wrappers.live_reactions({"action": "watch_along"}) == "vi None "
    from core import game_buddy
    monkeypatch.setattr(game_buddy, "turn", lambda on: f"comentar: {on}")
    assert tool_wrappers.live_reactions({"action": "watch_along", "enable": False}) == "comentar: False"
