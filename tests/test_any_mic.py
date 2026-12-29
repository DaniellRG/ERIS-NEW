"""She hears the owner whatever audio program is running (odd/tasks/eris-any-mic.md)."""
from __future__ import annotations

import io
import json
import sys
import threading
import time

import numpy as np
import pytest

from core import mic_process as mp
from core import mic_source, owner_mic

DEVICES = [(0, "Asignador de sonido Microsoft - Input"), (1, "SteelSeries Sonar - Microphone "),
           (2, "Micrófono (YU8)"), (3, "Micrófono (AB13X USB Audio)"), (4, "Micrófono (Steam Streaming Micr")]


# which microphone ------------------------------------------------------------

def test_the_microphone_he_chose_comes_first_even_when_windows_uses_the_equalizer():
    assert mp.ordered(DEVICES, "Micrófono (YU8)", default=1)[0][0] == 2


def test_a_real_microphone_is_used_when_the_chosen_one_is_gone():
    left = [d for d in DEVICES if d[0] != 2]
    assert mp.ordered(left, "Micrófono (YU8)", default=1)[0][0] == 3


def test_an_equalizer_saved_as_the_microphone_is_not_a_choice():
    assert mp.ordered(DEVICES, "SteelSeries Sonar - Microphone", default=3)[0][0] == 3


def test_the_equalizer_is_the_last_resort():
    order = [i for i, _ in mp.ordered(DEVICES[:2], "", default=1)]
    assert order == [1, 0]


@pytest.mark.parametrize("name,virtual", [
    ("SteelSeries Sonar - Microphone", True), ("FxSound Speakers", True), ("CABLE Output (VB-Audio)", True),
    ("Voicemeeter Out B1", True), ("", True),
    ("Micrófono (YU8)", False), ("Micrófono (SteelSeries Arctis 7)", False), ("Headset Mic (Realtek)", False)])
def test_what_an_equalizer_looks_like(name, virtual):
    assert mp.is_virtual(name) is virtual


def test_a_native_rate_becomes_16k():
    assert len(mp.to_16k(np.zeros(960, np.int16), 48000)) == 320


def test_how_loud_he_speaks_right_now():
    now = [10.0]
    source = mic_source.MicSource(lambda pcm: None, clock=lambda: now[0])
    assert source.level() == 0

    def hear(rms):
        source._heard_at = now[0]
        for _ in range(5):
            source._kept.append((now[0], _block(rms).tobytes()))
        return source.level()
    assert hear(60) == 0  # a quiet room
    assert 0.4 < hear(1500) < hear(6000) <= 1
    now[0] += 2  # the microphone stopped sending
    assert source.level() == 0


# a dead microphone -----------------------------------------------------------

def _block(rms):
    return (np.where(np.arange(320) % 2, 1, -1) * rms).astype(np.int16)


def _levels(**rms):
    levels = mp.Levels()
    for _ in range(50):
        for index, value in rms.items():
            levels.add(int(index[1:]), _block(value))
    return levels


def test_it_moves_to_the_microphone_he_is_speaking_into():
    assert _levels(m2=0, m3=900).better(2, [3]) == 3


def test_a_click_is_not_a_voice():
    levels = _levels(m2=0)
    for _ in range(mp.VOICE_BLOCKS - 1):
        levels.add(2, _block(900))
    assert not levels.voice(2)
    levels.add(2, _block(900))
    assert levels.voice(2)


def test_a_working_microphone_is_kept():
    assert _levels(m2=600, m3=900).better(2, [3]) is None
    assert _levels(m2=100, m3=300).better(2, [3]) is None  # it does hear him, only lower


def test_silence_everywhere_changes_nothing():
    assert _levels(m2=0, m3=20).better(2, [3]) is None


def test_how_long_a_microphone_has_been_quiet():
    now = [0.0]
    levels = mp.Levels(clock=lambda: now[0])
    levels.add(2, _block(500))
    now[0] = 16.0
    levels.add(2, _block(0))
    assert levels.quiet_for(2) == 16.0


# the process that reads it ---------------------------------------------------

class _Proc:
    def __init__(self, audio, notes=(), hold=None):
        self.stdout = io.BytesIO(audio) if hold is None else _Held(audio, hold)
        self.stderr = io.BytesIO(b"".join(json.dumps(n).encode() + b"\n" for n in notes))
        self.killed = False
        self._hold = hold

    def poll(self):
        return 0 if self.killed else None

    def kill(self):
        self.killed = True
        if self._hold is not None:
            self._hold.set()

    def wait(self, timeout=None):
        return 0


class _Held(io.BytesIO):
    """Sends its audio and then blocks until the process is killed."""

    def __init__(self, audio, hold):
        super().__init__(audio)
        self._hold = hold

    def read(self, n=-1):
        data = super().read(n)
        if not data:
            self._hold.wait(5)
        return data


def _wait(ready, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not ready():
        time.sleep(0.01)
    return ready()


def test_where_he_was_recognised_comes_first():
    assert mp.ordered(DEVICES, "SteelSeries Sonar", default=2, home="Micrófono (AB13X USB Audio)")[0][0] == 3
    assert mp.ordered(DEVICES, "Micrófono (YU8)", home="Micrófono (AB13X USB Audio)")[0][0] == 3
    assert mp.ordered(DEVICES, "", default=2, home="Micrófono (que ya no está)")[0][0] == 2


def test_it_comes_back_as_soon_as_he_speaks_into_his_own_again():
    """12:08, 2026-12-28: a noise took her to a microphone he does not use, whose own noises kept her there."""
    assert _levels(m2=900, m3=900).move(3, 2, [2]) == 2
    assert _levels(m2=0, m3=900).move(3, 2, [2]) is None
    assert _levels(m2=0, m3=900).move(2, 2, [3]) == 3     # the way out stays open: he may have changed headset


def test_a_real_microphone_he_chose_is_never_left():
    """The owner's microphone goes fully silent between phrases, and their headphones have one too."""
    assert mp.is_chosen("Micrófono (YU8)", "Micrófono (YU8)")
    assert not mp.is_chosen("Micrófono (AB13X USB Audio)", "Micrófono (YU8)")
    assert not mp.is_chosen("SteelSeries Sonar - Microphone", "SteelSeries Sonar - Microphone ")
    assert not mp.is_chosen("Micrófono (YU8)", "")


def test_the_levels_can_be_read_while_sound_arrives():
    levels, stop, wrong = _levels(m2=900), threading.Event(), []

    def arrive():
        while not stop.is_set():
            levels.add(2, _block(900))
    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    worker = threading.Thread(target=arrive)
    worker.start()
    try:
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            try:
                levels.voice(2), levels.loud(2)
            except RuntimeError as exc:
                wrong.append(exc)
                break
    finally:
        stop.set()
        worker.join()
        sys.setswitchinterval(before)
    assert not wrong


def test_the_microphone_that_heard_him_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "HOME_FILE", tmp_path / "owner_mic.json")
    source = mic_source.MicSource(lambda b: None, saved=lambda: "Sonar", log=lambda line: None)
    source.name = "Micrófono (YU8)"
    source.heard_owner()
    assert mp.home("Sonar") == "Micrófono (YU8)"
    assert mp.home("Micrófono (AB13X USB Audio)") == ""     # he chose another one in Settings since
    source.name = "SteelSeries Sonar - Microphone"
    source.heard_owner()
    assert mp.home("Sonar") == "Micrófono (YU8)"            # an equalizer's is never his


def test_a_damaged_note_is_no_note(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "HOME_FILE", tmp_path / "owner_mic.json")
    for text in ("", "[1]", '{"name": 3}'):
        mp.HOME_FILE.write_text(text, encoding="utf-8")
        assert mp.home("") == ""


@pytest.mark.parametrize("verdict, told", [(True, 1), (False, 0), (None, 0)])
def test_only_his_voice_marks_the_microphone(verdict, told, monkeypatch):
    from core.cascade_voice import CascadeVoice
    marks = []
    monkeypatch.setattr(mic_source, "_ACTIVE", type("S", (), {"heard_owner": lambda self: marks.append(1)})())
    voice = CascadeVoice.__new__(CascadeVoice)
    voice._is_owner = lambda audio: verdict
    assert voice._other_voice(b"") is (verdict is False)
    assert len(marks) == told


def test_when_the_devices_change_a_new_process_takes_over():
    block = b"\x01\x00" * mp.BLOCK
    procs = [_Proc(block, [{"mic": "SteelSeries Sonar", "real": False}]),
             _Proc(block * 2, [{"mic": "Micrófono (YU8)", "real": True}], hold=threading.Event())]
    started, heard, lines = [], [], []

    def spawn(saved):
        started.append(saved)
        return procs[len(started) - 1]
    source = mic_source.MicSource(heard.append, saved=lambda: "YU8", spawn=spawn, log=lines.append, waits=(0, 0))
    source.start()
    try:
        assert _wait(lambda: len(heard) == 3)
        assert started == ["YU8", "YU8"]
        assert _wait(lambda: any("Micrófono (YU8)" in line for line in lines))
        assert mic_source.active() is source
        assert source.clip(0, time.monotonic()) == block * 3
    finally:
        source.stop()
    assert mic_source.active() is None
    assert procs[1].killed


def test_a_silent_process_and_a_new_choice_in_settings_restart_it():
    now, chosen = [100.0], ["YU8"]
    source = mic_source.MicSource(lambda b: None, saved=lambda: chosen[0], log=lambda s: None, clock=lambda: now[0])
    source._proc, source._wanted, source._heard_at = _Proc(b""), "YU8", 100.0
    source.check()
    assert not source._proc.killed
    now[0] = 111.0
    source.check()
    assert source._proc.killed
    source._proc = _Proc(b"")
    chosen[0] = "AB13X"
    source.check()
    assert source._proc.killed


# Discord ---------------------------------------------------------------------

def _speech(seconds, seed=1, gain=3000):
    """Noise that rises and falls like syllables."""
    rng = np.random.default_rng(seed)
    n = int(16000 * seconds)
    syllables = np.repeat(rng.uniform(0.02, 1.0, n // 1600 + 1), 1600)[:n]
    return (rng.standard_normal(n) * syllables * gain).clip(-32000, 32000).astype(np.int16)


class _Room:
    def __init__(self, pcm):
        self.pcm = pcm

    def clip(self, start, end):
        return self.pcm.tobytes()


def test_what_he_says_is_read_from_the_real_microphone():
    real = np.concatenate([np.zeros(8000, np.int16), _speech(2.0), np.zeros(8000, np.int16)])
    sent = (real[8000 + 1600:8000 + 32000] * 0.1).astype(np.int16)  # Sonar: lower, the start eaten
    got = owner_mic.clean(sent.tobytes(), source=_Room(real), now=10.0)
    assert got != sent.tobytes()
    assert len(got) // 2 >= 32000  # the start is back
    assert np.abs(np.frombuffer(got, np.int16)).max() > 5 * np.abs(sent).max()


@pytest.mark.parametrize("room", [np.zeros(48000, np.int16), _speech(3.0, seed=9)])
def test_another_room_or_another_voice_keeps_what_discord_sent(room):
    sent = _speech(1.8).tobytes()
    assert owner_mic.clean(sent, source=_Room(room), now=10.0) is sent


def test_without_a_microphone_on_this_pc_nothing_changes():
    sent = _speech(1.0).tobytes()
    assert owner_mic.clean(sent) is sent


# the voice filter --------------------------------------------------------------

def _voice(text, near):
    from core.cascade_voice import CascadeVoice
    asked = []
    voice = CascadeVoice(transcribe=lambda a: text, respond=lambda t: asked.append(t) or "", speak=lambda t: None,
                         is_owner=lambda a: False, near_owner=lambda a: near)
    voice.handle(b"\x00\x00" * 16000)
    return asked


def test_a_phrase_near_the_limit_that_names_her_gets_through():
    assert _voice("Eris, qué hora es", near=True) == ["Eris, qué hora es"]


@pytest.mark.parametrize("text,near", [("qué hora es", True), ("Eris, qué hora es", False)])
def test_the_television_still_does_not(text, near):
    assert _voice(text, near) == []


# in a Discord call ---------------------------------------------------------------

def _listener(brain, humans=1):
    from core.discord_ear import Listener
    said, did, now = [], [], [100.0]
    lis = Listener(transcribe=lambda pcm: pcm.decode(), brain=brain, say=said.append, humans=lambda: humans,
                   log=lambda s: None, music=lambda text: False, music_do=did.append, clock=lambda: now[0])
    return lis, said, did, now


def _say(lis, text):
    lis.handle(1, "Soul", text.encode())


def test_a_song_named_after_her_question_is_played_as_he_said_it():
    replies = iter(["¿Cuál buscas?", "Ah, Bad Omens, ¿cuál?", "[MUSICA: Bad Omens - Dethrone]"])
    lis, said, did, now = _listener(lambda turn: next(replies))
    _say(lis, "Eris, quiero escuchar una canción")
    now[0] += 20
    _say(lis, "Se llama Bad Omen, la banda Bad Omen")
    now[0] += 20
    _say(lis, "Se llama que Bat Omen diging to love")
    assert did == [("play", "Bad Omens diging to love")]
    assert not any("escuch" in s for s in said)


def test_a_song_nobody_spoke_of_is_still_refused_and_the_answer_is_true():
    lis, said, did, now = _listener(lambda turn: "[MUSICA: Bad Omens - Dethrone]")
    _say(lis, "Eris, mañana tengo que trabajar temprano")
    assert did == [] and len(said) == 1 and "escuch" not in said[0]


@pytest.mark.parametrize("song,text,expected", [
    ("Bad Omens - Just Pretend", "pon otra de Bad Omens", "Bad Omens - Just Pretend"),
    ("Bad Omens - Just Pretend", "pon Bad Omens", "Bad Omens - Just Pretend"),
    ("Bad Omens - Just Pretend", "Bad Omens, just pretend", "Bad Omens - Just Pretend"),
    ("Duki - Goteo", "pon la que te guste", "Duki - Goteo"),
    ("Bad Omens - Dethrone", "se llama Bat Omen dying to love", "Bad Omens dying to love")])
def test_the_title_he_said_wins_over_one_she_knows(song, text, expected):
    from core.discord_ear import as_said
    assert as_said(song, text) == expected


@pytest.mark.parametrize("text", ["Eris, ¿me escuchas?", "Feris, ¿ me escuchas?", "Eris, ¿me oyes bien?", "¿Estás ahí, Eris?"])
def test_can_you_hear_me_is_answered_at_once(text):
    lis, said, did, now = _listener(lambda turn: pytest.fail("her brain is not needed"))
    _say(lis, text)
    assert len(said) == 1


@pytest.mark.parametrize("text", ["It's the", "Okay, so", "Yeah. Oh"])
def test_a_breath_is_not_a_phrase(text):
    lis, said, did, now = _listener(lambda turn: pytest.fail("noise"))
    _say(lis, text)
    assert said == []


def test_pon_heard_as_con():
    from core import call_orders
    assert call_orders.understand("Eris con la música Bat Omen Dian to Love.") == [("play", "bat omen dian to love")]
    assert call_orders.understand("estoy con la música de siempre") == []


@pytest.mark.parametrize("text,way", [("pon la música más duro", "+"), ("ponla más alta", "+"), ("ponla más bajito", "-"),
                                      ("pon la canción un poco más baja", "-")])
def test_louder_is_not_a_song(text, way):
    from core import call_orders
    assert call_orders.understand(text) == [("volume", way)]
