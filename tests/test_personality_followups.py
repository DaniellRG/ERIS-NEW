"""Advisories from the review of the personality change (lineage review-af66f1f8f95bf738)."""
import asyncio
import threading

import numpy as np

from actions import pc_senses
from core import rag_engine, turn_notes
from tests.test_pc_senses import DEVICES, FakeSD, _music
from tests.test_turn_notes import _Chat


def test_the_turn_note_is_built_off_the_event_loop(monkeypatch):
    """R3-001: recall and mood do disk and CPU work; the loop must stay free."""
    loop_thread = {}
    monkeypatch.setattr(turn_notes, "mood_line", lambda: loop_thread.setdefault("mood", threading.get_ident()) and "")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    chat = _Chat(["Una respuesta cualquiera y larga."])

    async def run():
        loop_thread["loop"] = threading.get_ident()
        return await chat.chat("hola")
    asyncio.run(run())
    assert loop_thread["mood"] != loop_thread["loop"]


def test_writing_the_prompt_back_inside_a_turn_never_keeps_the_note(monkeypatch):
    """R3-005: read-modify-write of `_system` during a turn."""
    monkeypatch.setattr(turn_notes, "mood_line", lambda: "[ÁNIMO AHORA] x")
    monkeypatch.setattr(turn_notes, "_recall", lambda text: "")
    chat = _Chat([])

    async def appending(text, on_token=None):
        chat._system = chat._system + "\n\nEXTRA"
        return "Una respuesta cualquiera y larga."
    chat._chat_gemini = appending
    asyncio.run(chat.chat("hola"))
    assert chat._system == "BASE\n\nEXTRA"


def test_tfidf_cache_survives_threads(monkeypatch):
    """R3-003: the cache is cleared and read from several threads at once."""
    import hashlib
    monkeypatch.setattr(rag_engine, "_sentence_model", lambda: None)
    monkeypatch.setattr(rag_engine, "_tfidf_cache", {})
    sets = [[{"name": f"n{k}{i}", "chunk": f"palabra{k} texto{i} distinto", "hash": hashlib.md5(f"{k}{i}".encode()).hexdigest()}
             for i in range(5)] for k in range(4)]
    errors = []

    def worker(notes):
        try:
            for _ in range(200):
                assert rag_engine._encoder(notes) is not None
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=worker, args=(s,)) for s in sets]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_odd_seconds_never_break_listening(monkeypatch):
    """R3-006: a bad `seconds` falls back to the default, 0 to the minimum."""
    sd = FakeSD(DEVICES, np.zeros((44100 * 40, 2), np.int16))
    monkeypatch.setattr(pc_senses, "_config", lambda: {})
    monkeypatch.setattr(pc_senses, "_sd", lambda: sd)
    assert pc_senses.listen(seconds="diez") == "No suena nada en la PC ahora."
    assert sd.recorded["frames"] == 44100 * pc_senses.DEFAULT_SECONDS
    pc_senses.listen(seconds=0)
    assert sd.recorded["frames"] == 44100 * 2


def test_no_words_and_no_screen_never_asks_the_local_model(monkeypatch):
    """R4-001: without audio the local model would only guess."""
    monkeypatch.setattr(pc_senses, "_config", lambda: {})
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES, _music(12.0)))
    monkeypatch.setattr(pc_senses, "_transcribe", lambda pcm: "")
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: (None, "cuota agotada"))
    monkeypatch.setattr(pc_senses, "_local", lambda parts: ("Suena una canción de rock.", None))
    out = pc_senses.listen(seconds=4)
    assert out.startswith("No pude entender lo que suena") and "cuota agotada" in out


def test_watch_tells_the_setup_hint_when_it_cannot_hear(monkeypatch):
    monkeypatch.setattr(pc_senses, "_config", lambda: {})
    monkeypatch.setattr(pc_senses, "_sd", lambda: FakeSD(DEVICES[:1]))
    monkeypatch.setattr(pc_senses, "_screenshot_b64", lambda: "aGk=")
    monkeypatch.setattr(pc_senses, "_remote", lambda parts: ("Se ve un escritorio.", None))
    out = pc_senses.watch(seconds=3)
    assert "escritorio" in out and "Mezcla estéreo" in out
