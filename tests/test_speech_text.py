"""ERIS writes down what the owner says (core/speech_text.py): better words, faster."""
import types

import numpy as np
import pytest

from core import speech_text as st


def _pcm(seconds=1.0, level=3000):
    t = np.arange(int(16000 * seconds)) / 16000
    return (np.sin(2 * np.pi * 200 * t) * level).astype(np.int16).tobytes()


class FakeRecognizer:
    def __init__(self, *texts):
        self.texts, self.lengths = list(texts), []

    def create_stream(self):
        return types.SimpleNamespace(accept_waveform=lambda rate, a: self.lengths.append(len(a)),
                                     result=types.SimpleNamespace(text=""))

    def decode_stream(self, stream):
        stream.result.text = self.texts.pop(0) if self.texts else ""


@pytest.fixture
def whisper(monkeypatch):
    calls = []
    monkeypatch.setattr(st, "_whisper", lambda pcm: calls.append(len(pcm)) or "de whisper")
    return calls


def _use(monkeypatch, recognizer):
    monkeypatch.setattr(st, "_recognizer", lambda: recognizer)


def test_the_new_ear_answers_and_whisper_is_not_asked(monkeypatch, whisper):
    _use(monkeypatch, FakeRecognizer(" Eris, pausa el video. "))
    assert st.transcribe(_pcm()) == "Eris, pausa el video."
    assert whisper == []


def test_whisper_answers_while_the_model_is_not_ready(monkeypatch, whisper):
    _use(monkeypatch, None)
    assert st.transcribe(_pcm()) == "de whisper"


def test_a_broken_recognizer_falls_back_to_whisper(monkeypatch, whisper):
    class Broken(FakeRecognizer):
        def decode_stream(self, stream):
            raise RuntimeError("onnx")
    _use(monkeypatch, Broken())
    assert st.transcribe(_pcm()) == "de whisper"


def test_a_phrase_taken_for_english_is_heard_again_in_spanish(monkeypatch, whisper):
    _use(monkeypatch, FakeRecognizer("It's queued."))
    assert st.transcribe(_pcm()) == "de whisper"


@pytest.mark.parametrize("text", ["Привет как дела", "Aids, how's have you day?", "It's P"])
def test_foreign(text):
    assert st.looks_foreign(text) is True


@pytest.mark.parametrize("text", ["", "Eris, pon The Weeknd", "Sí.", "Eris, ¿qué hora es?",
                                  "Pon Shape of You de Ed Sheeran", "Ok, dale", "no, no"])
def test_not_foreign(text):
    assert st.looks_foreign(text) is False


@pytest.mark.parametrize("heard, meant", [
    ("Elis, quita esa canción.", "Eris, quita esa canción."),
    ("Ellis abre el navegador", "Eris abre el navegador"),
    ("Edis, siguiente canción.", "Eris, siguiente canción."),
    ("Oye Iris, pon una de Feid", "Oye Eris, pon una de Feid"),
    ("Eres, ¿me escuchas?", "Eris, ¿me escuchas?"),
])
def test_her_name_misheard_at_the_start_is_her_name(heard, meant):
    assert st.fix_name(heard) == meant


@pytest.mark.parametrize("text", ["Eres muy buena jugando", "La vecina Elis vino ayer",
                                  "El video ya terminó", "Tú eres, creo, la mejor"])
def test_other_words_are_left_alone(text):
    assert st.fix_name(text) == text


def test_long_audio_goes_in_pieces_and_nothing_is_lost(monkeypatch, whisper):
    rec = FakeRecognizer("uno", "dos", "tres", "cuatro")
    _use(monkeypatch, rec)
    pcm = _pcm(70)
    said = st.transcribe(pcm)
    assert sum(rec.lengths) == len(pcm) // 2
    assert max(rec.lengths) <= st.PIECE_S * 16000
    assert said.split() == ["uno", "dos", "tres", "cuatro"][:len(rec.lengths)]


def test_whisper_can_be_chosen(monkeypatch):
    monkeypatch.setattr(st, "_config", lambda: {"stt_engine": "whisper"})
    monkeypatch.setattr(st, "_load", lambda: pytest.fail("must not load"))
    assert st.recognizer() is None


def test_a_missing_model_is_fetched_in_the_background_once(monkeypatch, tmp_path):
    monkeypatch.setattr(st, "_config", lambda: {})
    monkeypatch.setattr(st, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(st, "_STATE", {"model": None, "fetching": False, "failed": False})
    started = []
    monkeypatch.setattr(st, "_fetch_in_background", lambda: started.append(1))
    assert st.recognizer() is None
    st._STATE["fetching"] = True
    assert st.recognizer() is None
    assert started == [1]


def test_the_desktop_voice_uses_it(monkeypatch):
    from core.runtime.cascade import CascadeMixin
    monkeypatch.setattr(st, "warm_up", lambda: None)
    monkeypatch.setattr(st, "transcribe", lambda pcm: "Eris, hola")
    assert CascadeMixin._cascade_transcriber(None)(_pcm()) == "Eris, hola"


def test_discord_uses_it_for_spanish_only(monkeypatch):
    from core import discord_ear as ear
    monkeypatch.setattr(st, "transcribe", lambda pcm: "Eris, hola")

    class Model:
        def transcribe(self, audio, **kw):
            return [types.SimpleNamespace(text="a song")], None
    monkeypatch.setitem(ear._WHISPER, "model", Model())
    assert ear.whisper_transcribe(_pcm()) == "Eris, hola"
    assert ear.whisper_transcribe(_pcm(), language=None) == "a song"


# ── what is done with the words ──────────────────────────────────────────────

from core import discord_bot as db  # noqa: E402
from core import discord_music as dm  # noqa: E402


def test_a_misheard_song_is_corrected_before_searching():
    asked = []

    def ask(prompt, **kw):
        asked.append(prompt)
        return "Tití Me Preguntó - Bad Bunny"
    assert dm.song_as_meant("titima pregunto de baponi", ask) == "Tití Me Preguntó - Bad Bunny"
    assert "titima pregunto de baponi" in asked[0]


@pytest.mark.parametrize("answer", ["", "a | b", "x" * 200, "No sé cuál es\nperdón"])
def test_a_useless_correction_keeps_what_was_heard(answer):
    assert dm.song_as_meant("luna de feid", lambda *a, **k: answer) == "luna de feid"


def test_a_failing_model_or_a_link_keeps_what_was_heard():
    def boom(*a, **k):
        raise RuntimeError("quota")
    assert dm.song_as_meant("luna de feid", boom) == "luna de feid"
    link = "https://youtu.be/abc"
    assert dm.song_as_meant(link, lambda *a, **k: pytest.fail("asked")) == link


def test_a_song_asked_in_the_call_is_corrected_and_a_chat_one_is_not(monkeypatch):
    import asyncio
    monkeypatch.setattr(dm, "song_as_meant", lambda q, songs=None: "Tití Me Preguntó - Bad Bunny")
    handled = []

    class Player:
        busy = False

        async def handle(self, command, asked=""):
            handled.append(command)

    async def go():
        vm = db.VoiceManager.__new__(db.VoiceManager)
        vm._players, vm.log, vm.songs = {}, lambda *a: None, None
        vm._player = lambda g: Player()
        guild, loop = types.SimpleNamespace(id=1), asyncio.get_running_loop()
        assert vm._voice_music(guild, "Eris, coloca titima pregunto de baponi", loop) is True
        assert vm._voice_music(guild, "", loop, ("play", "Luna - Feid")) is True  # her own choice
        await asyncio.sleep(0.2)
    asyncio.run(go())
    assert sorted(handled) == [("play", "Luna - Feid"), ("play", "Tití Me Preguntó - Bad Bunny")]


@pytest.mark.parametrize("text", ["posa", "Eris, posa", "posa el video", "pausa la música"])
def test_a_misheard_pause_is_a_pause(text):
    assert dm.music_command(text) == ("pause", None)


@pytest.mark.parametrize("text, verb", [
    ("Eris, entra al Discord", "join"), ("Eris entre al discord.", "join"),
    ("métete a la llamada", "join"), ("Eris, únete a la llamada de Discord por favor", "join"),
    ("Eris, salte de la llamada", "leave"), ("sal del discord", "leave"),
    ("Eris, abre Discord", None), ("entra al discord y mándale un mensaje a Juan", None),
    ("entra a la página del banco", None), ("¿te acuerdas de la llamada?", None),
])
def test_call_requests_on_the_pc(text, verb):
    assert db.call_request(text) == verb


def test_the_pc_voice_joins_the_call_instead_of_opening_the_app(monkeypatch):
    from core.runtime.cascade import CascadeMixin
    monkeypatch.setattr(db, "desktop_call", lambda text: "¡Voy para allá!")
    host = types.SimpleNamespace(_gemini_get_response=lambda t: pytest.fail("asked the brain"),
                                 _gemini_text_chat=types.SimpleNamespace(), _cascade_on_it=None)
    assert CascadeMixin._cascade_respond(host, "Eris, entra al Discord") == "¡Voy para allá!"


def test_without_the_bot_the_brain_answers(monkeypatch):
    monkeypatch.setattr(db, "_BOT", {"thread": None, "client": None, "loop": None})
    assert db.desktop_call("Eris, entra al Discord") is None


def test_a_spoken_turn_tells_her_the_words_may_be_wrong():
    from core import learning_log, turn_notes
    memory = turn_notes.ReplyMemory()
    assert "[TE HABLA POR VOZ]" not in turn_notes.build("hola", memory)
    with learning_log.channel("cascade"):
        assert "[TE HABLA POR VOZ]" in turn_notes.build("hola", memory)


@pytest.mark.parametrize("heard, answer, kept", [
    ("titima pregunto de baponi", "Tití Me Preguntó - Bad Bunny", False),
    ("con promenza di karol gi", "Provenza - Karol G", False),
    ("la pierna de rosamble", "La camisa negra - Juanes", True),
    ("con promenza di karol gi", "Si antes te hubiera conocido - Karol G", True),
])
def test_a_song_that_does_not_sound_like_it_is_not_taken(heard, answer, kept):
    assert dm.song_as_meant(heard, lambda *a, **k: answer) == (heard if kept else answer)
