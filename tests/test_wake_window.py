"""How long he may go on talking to her without saying her name (core/runtime/cascade.py, wake_gate.py).

On 2026-12-27 he answered 10 s after she finished and was ignored: the 45 s were counted from his
own last words, and her thinking and speaking had used them up.
"""
from types import SimpleNamespace

import pytest

from core.runtime import cascade, wake_gate
from core.runtime.cascade import CascadeMixin
from core.runtime.helpers import _WAKE_CONVO_TIMEOUT as WINDOW
from core.runtime.speech import SpeechMixin
from core.runtime.wake_gate import WakeGateMixin


class Host(CascadeMixin, SpeechMixin, WakeGateMixin):
    def __init__(self):
        self._wake_mode, self._wake_gate_open = True, False
        self._wake_last_activity = self._speech_ended_ts = self._wake_convo_started = 0.0
        self._is_speaking = self._turn_busy = False
        self._loop = self.out_queue = None
        self._wake_buffer, self._wake_buffer_bytes = [], 0
        self.states, self.said = [], []
        self.ui = SimpleNamespace(set_state=self.states.append, write_log=lambda text: None, muted=False,
                                  express_emotion=lambda text: None)
        self._cascade_voice_obj = SimpleNamespace(heard_seconds=0.0, announce=lambda text: self.said.append(text) or True)
        self._knows_his_voice = True

    def speaks(self, clock, seconds):
        clock.now += seconds
        self._speech_ended_ts = clock.now


@pytest.fixture
def clock(monkeypatch):
    fake = SimpleNamespace(now=10_000.0)
    fake.time = lambda: fake.now
    monkeypatch.setattr(cascade, "time", fake)
    monkeypatch.setattr(wake_gate, "time", fake)
    return fake


@pytest.fixture
def eris(clock):
    host = Host()
    assert host._cascade_accept("Eris, buscame dos repositorios") == "Eris, buscame dos repositorios"
    return host


def test_the_time_to_go_on_counts_from_the_end_of_her_answer(eris, clock):
    clock.now += 9          # she thinks
    eris.speaks(clock, 42)  # and speaks: 51 s after his words
    clock.now += 10
    assert eris._cascade_accept("abre el navegador y muéstramelos") == "abre el navegador y muéstramelos"


def test_long_after_her_answer_she_needs_her_name_again(eris, clock):
    eris.speaks(clock, 20)
    clock.now += WINDOW + 5
    assert eris._cascade_accept("pasame la sal") is None and eris._wake_gate_open is False
    assert eris._cascade_accept("Eris, ¿seguís ahí?")


@pytest.mark.parametrize("doing", ["_is_speaking", "_turn_busy"])
def test_he_can_cut_a_long_answer_or_a_long_job_without_her_name(eris, clock, doing):
    setattr(eris, doing, True)
    clock.now += 180
    assert eris._cascade_accept("no, eso no, el otro") == "no, eso no, el otro"


def test_a_long_phrase_counts_from_when_he_started_it(eris, clock):
    eris.speaks(clock, 5)
    clock.now += WINDOW + 8
    eris._cascade_voice_obj.heard_seconds = 12.0
    assert eris._cascade_accept("bueno, entonces hacé lo que te dije antes")


def test_he_can_answer_her_question_without_her_name(eris, clock):
    eris._close_wake_gate()
    eris._announce("¿Cómo va eso, seguís con el juego?")
    eris.speaks(clock, 4)
    clock.now += 6
    assert eris._cascade_accept("sí, ya casi lo termino") == "sí, ya casi lo termino"


@pytest.mark.parametrize("line, knows, wait", [
    ("Terminó la otra IA.", True, 6),                 # a notice asks nothing: he may be talking to somebody else
    ("¿Cómo va eso?", False, 6),                      # any voice of the room would do
    ("¿Cómo va eso?", True, 60)])
def test_a_line_of_hers_does_not_always_open_the_talk(eris, clock, line, knows, wait):
    eris._close_wake_gate()
    eris._knows_his_voice = knows
    eris._announce(line)
    eris.speaks(clock, 4)
    clock.now += wait
    assert eris._cascade_accept("mirá lo que hizo este") is None


def test_when_he_ends_the_talk_it_ends(eris, clock):
    eris._announce("¿Querés que siga?")
    assert eris._cascade_accept("voy a hablar con mis amigos")
    eris.speaks(clock, 3)
    assert eris._cascade_accept("che, ¿jugamos?") is None


def test_the_orb_shows_when_she_no_longer_listens(eris, clock):
    eris.speaks(clock, 5)
    clock.now += WINDOW - 5
    eris._wake_idle_check()
    assert eris._wake_gate_open
    eris._turn_busy, clock.now = True, clock.now + 300
    eris._wake_idle_check()
    assert eris._wake_gate_open  # she works for him
    eris._turn_busy = False
    eris._wake_idle_check()
    assert not eris._wake_gate_open and eris.states[-1] == "IDLE"


def test_nothing_changes_with_the_name_turned_off(eris, clock):
    eris._wake_mode, clock.now = False, clock.now + 9999
    eris._wake_idle_check()
    assert eris._wake_gate_open and eris._cascade_accept("cualquier cosa") == "cualquier cosa"


@pytest.mark.parametrize("text", [
    "Eris, ¿qué hora es?", "abre el navegador, Eris", "Eres, abre Discord", "Oye Iris, poné música", "eh, Heris, vení",
    "¿Me escuchas?", "Hola, ¿estás ahí?", "¡Despierta!"])
def test_calling_her_opens_the_talk(clock, text):
    assert Host()._cascade_accept(text) == text


@pytest.mark.parametrize("text", [
    "¿Quieres jugar otra?", "eso está interesante", "cuando eras chico", "hay muchas mujeres ahí", "me faltan los deberes",
    "pasame la sal", "¿entendiste lo que te dije?", "tú eres un manco", "prendé el aire", "me escuchas y después me contás",
    "los poderes del personaje", "en Buenos Aires"])
def test_words_of_every_day_are_not_her_name(clock, text):
    """He talks with his friends in a call: she used to join in for any of these."""
    assert Host()._cascade_accept(text) is None


def test_the_voice_tells_how_long_he_spoke():
    from core.cascade_voice import SAMPLE_RATE, CascadeVoice
    seen = []
    voice = CascadeVoice(transcribe=lambda audio: "Eris, hola", respond=lambda text: "", speak=lambda text: None,
                         accept=lambda text: seen.append(voice.heard_seconds) or None)
    voice.handle(b"\0\0" * SAMPLE_RATE * 3)
    assert seen == [3.0]
