"""'Probá tu configuración': each part is really tried and what fails is said plainly."""
import time

import numpy as np
import pytest

from core import self_check as sc


class Mic:
    name = "Mic (YU8)"

    def __init__(self, level):
        self.level = level

    def clip(self, start, end):
        return b"" if self.level is None else np.full(1600, self.level, dtype=np.int16).tobytes()


@pytest.mark.parametrize("level,state,words", [
    (None, sc.FAIL, "no me manda sonido"), (0, sc.FAIL, "silencio total"),
    (200, sc.WARN, "bajito"), (6000, sc.OK, "te escucho por «Mic (YU8)»")])
def test_microphone_is_judged_by_what_it_sends(monkeypatch, level, state, words):
    monkeypatch.setattr("core.mic_source.active", lambda: Mic(level))
    result, = sc.microphone()
    assert result.state == state and words in result.text


def test_microphone_that_nobody_opened_fails_on_windows(monkeypatch):
    monkeypatch.setattr("core.mic_source.active", lambda: None)
    result, = sc.microphone()
    assert result.state == (sc.FAIL if sc.os.name == "nt" else sc.WARN)


def _voice(monkeypatch, *, ready=False, alive=False, woke=False, gaming=False, pcm=b"\x01\x00" * 2400):
    monkeypatch.setattr(sc, "_config", lambda: {"tts_backend": "qwen_clone"})
    monkeypatch.setattr("core.game_mode.active", lambda: gaming)
    from core import voice_clone_client as v
    monkeypatch.setattr(v, "is_ready", lambda *a: ready)
    monkeypatch.setattr(v, "_server_alive", lambda: alive)
    monkeypatch.setattr(v, "wake", lambda: woke)
    monkeypatch.setattr(v, "synthesize_pcm", lambda text: pcm)
    monkeypatch.setattr(sc, "_say", lambda text, backend: b"\x01\x00" * 2400)
    monkeypatch.setattr("core.speech_text.transcribe", lambda pcm, rescue=True: "hola soy eris y estoy probando mi voz")


@pytest.mark.parametrize("how,state,words", [
    ({"ready": True}, sc.OK, "mi voz anda"), ({"alive": True}, sc.WARN, "cargando"),
    ({"woke": True}, sc.OK, "descansando"), ({"gaming": True}, sc.OK, "jugando"),
    ({}, sc.FAIL, "apagada"), ({"ready": True, "pcm": b""}, sc.FAIL, "no dijo nada")])
def test_her_voice_in_every_state(monkeypatch, how, state, words):
    _voice(monkeypatch, **how)
    voice, ear = sc.voice_and_ear()
    assert voice.state == state and words in voice.text
    assert ear.state == sc.OK


def test_ear_that_writes_something_else_fails_and_says_what_it_heard(monkeypatch):
    _voice(monkeypatch, ready=True)
    monkeypatch.setattr("core.speech_text.transcribe", lambda pcm, rescue=True: "it's a car")
    ear = sc.voice_and_ear()[1]
    assert ear.state == sc.FAIL and "it's a car" in ear.text


def test_no_voice_at_all_is_said_and_the_ear_is_not_blamed(monkeypatch):
    _voice(monkeypatch)
    monkeypatch.setattr(sc, "_say", lambda text, backend: b"")
    states = {r.part: r.state for r in sc.voice_and_ear()}
    assert states == {"Voz": sc.FAIL, "Voz de repuesto": sc.FAIL, "Oído": sc.WARN}


@pytest.mark.parametrize("up,state,words", [
    ({"www.google.com", "1.1.1.1"}, sc.OK, "hay conexión"), ({"1.1.1.1"}, sc.FAIL, "nombres"),
    (set(), sc.FAIL, "no hay conexión")])
def test_internet(monkeypatch, up, state, words):
    monkeypatch.setattr(sc, "_reaches", lambda host: host in up)
    result, = sc.internet()
    assert result.state == state and words in result.text


def test_brain_answers_or_says_why_not(monkeypatch):
    monkeypatch.setattr("core.model_router.quick_chat", lambda *a, **k: "lista")
    assert sc.brain()[0].state == sc.OK

    def nobody(*a, **k):
        raise RuntimeError("all failed")
    monkeypatch.setattr("core.model_router.quick_chat", nobody)
    monkeypatch.setattr("core.model_router.gemini_ok", lambda: False)
    result, = sc.brain()
    assert result.state == sc.FAIL and "límite gratis" in result.text


def test_channels_only_talk_about_what_he_set_up(monkeypatch):
    monkeypatch.setattr("core.discord_bot.get_token", lambda: "")
    monkeypatch.setattr("core.telegram_channel.get_token", lambda: "x")
    monkeypatch.setattr("core.telegram_channel.running", lambda: False)
    result, = sc.channels()
    assert (result.part, result.state) == ("Telegram", sc.FAIL)


def test_a_broken_or_hung_check_is_a_result_and_nothing_waits_for_it():
    def broken():
        raise ValueError("x")
    began = time.monotonic()
    results = sc.run({"Bien": lambda: [sc.Result("Bien", sc.OK, "anda.")], "Rota": broken,
                      "Colgada": lambda: time.sleep(5), "Nada": lambda: []}, limit_s=0.3)
    assert time.monotonic() - began < 2
    assert {r.part: r.state for r in results} == {"Bien": sc.OK, "Rota": sc.FAIL, "Colgada": sc.FAIL}


def test_report_says_the_failures_first():
    text = sc.report([sc.Result("Disco", sc.OK, "bien."), sc.Result("Cuerpo", sc.WARN, "cerrado."),
                      sc.Result("Internet", sc.FAIL, "no hay.", "mirá el cable.")])
    assert text.splitlines()[0] == "Probé todo: 1 cosa no anda."
    assert [l.split("]")[0] for l in text.splitlines()[1:]] == ["[FALLA", "[OJO", "[BIEN"]
    assert "Arreglo: mirá el cable." in text
    assert sc.report([sc.Result("Disco", sc.OK, "bien.")]).startswith("Probé todo y anda bien.")


def test_the_tool_runs_it(monkeypatch):
    from actions.diagnostico import diagnostico
    monkeypatch.setattr(sc, "run", lambda: [sc.Result("Disco", sc.OK, "bien.")])
    assert "Probé todo y anda bien." in diagnostico({"action": "probar"})
