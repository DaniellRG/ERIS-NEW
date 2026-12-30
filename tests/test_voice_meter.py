"""The levels of her voice, at the moment they are heard."""
import numpy as np
import pytest

from core import voice_meter as vm

RATE = 24000


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    vm.hush()
    monkeypatch.setattr(vm, "_peak", 0.0)  # how loud another test was
    yield
    vm.hush()


def tone(seconds, loud):
    t = np.arange(int(RATE * seconds)) / RATE
    return (np.sin(t * 440 * 2 * np.pi) * loud).astype(np.int16).tobytes()


def test_a_long_piece_moves_the_bars_along_its_whole_length():
    vm.voice(tone(1, 12000) + tone(1, 0) + tone(1, 12000), RATE, now=100.0)
    assert vm.level(100.5) > 0.9
    assert vm.level(101.5) == 0
    assert vm.level(102.5) > 0.9
    assert vm.level(104.0) == 0


def test_the_speaker_delay_and_the_queue_are_respected():
    vm.voice(tone(1, 9000), RATE, delay=0.5, now=10.0)
    assert vm.level(10.2) == 0 and vm.level(10.8) > 0.5
    vm.voice(tone(1, 9000), RATE, delay=0.5, now=10.1)  # queued behind the first
    assert vm.level(12.2) > 0.5 and vm.level(12.8) == 0


def test_a_softer_word_is_a_lower_bar():
    vm.voice(tone(0.5, 12000) + tone(0.5, 4000), RATE, now=0.0)
    assert 0.1 < vm.level(0.8) < vm.level(0.2)


def test_an_interruption_drops_what_was_still_to_be_heard():
    vm.voice(tone(5, 9000), RATE, now=0.0)
    vm.hush()
    assert vm.level(1.0) == 0
    vm.voice(tone(1, 9000), RATE, now=2.0)
    assert vm.level(2.5) > 0.5


def test_a_level_from_elsewhere_counts_only_without_a_timeline():
    vm.nudge(0.7, now=5.0)
    assert vm.level(5.05) == pytest.approx(0.7)
    vm.voice(tone(2, 0), RATE, now=6.0)
    vm.nudge(0.9, now=7.0)
    assert vm.level(7.0) == 0


@pytest.mark.parametrize("pcm", [b"", b"\x01"])
def test_an_empty_piece_is_nothing(pcm):
    vm.voice(pcm, RATE, now=1.0)
    assert vm.level(1.0) == 0
