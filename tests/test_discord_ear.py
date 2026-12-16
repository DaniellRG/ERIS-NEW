"""ERIS listens in Discord calls (odd/tasks/eris-discord.md S4, T3)."""
from __future__ import annotations

import queue
from types import SimpleNamespace as NS

import numpy as np
import pytest

import core.discord_ear as ear


def _tone(ms, amp=8000, rate=48000):
    t = np.arange(int(rate * ms / 1000)) / rate
    mono = (np.sin(2 * np.pi * 220 * t) * amp).astype(np.int16)
    return np.repeat(mono, 2).tobytes()  # stereo


def _silence(ms, rate=48000):
    return b"\x00\x00" * 2 * int(rate * ms / 1000)


def _frames(pcm, frame=3840):
    return [pcm[i:i + frame] for i in range(0, len(pcm), frame)]


# audio format ---------------------------------------------------------------

def test_discord_audio_becomes_16k_mono():
    out = ear.to_whisper_pcm(_tone(60))
    assert len(out) == 2 * 16000 * 60 // 1000


def test_odd_byte_counts_do_not_crash():
    assert isinstance(ear.to_whisper_pcm(b"\x01\x02\x03"), bytes)


# cutting speech into turns, per person --------------------------------------

def test_each_person_gets_their_own_utterances():
    e = ear.Ear()
    got = []
    for f in _frames(_tone(600) + _silence(900)):
        got += e.feed(1, "Juan", f)
    for f in _frames(_silence(300)):
        got += e.feed(2, "Ana", f)
    assert [(uid, name) for uid, name, _ in got] == [(1, "Juan")]
    assert len(got[0][2]) > 2 * 16000 * 0.5  # most of the 600 ms of speech


def test_silence_alone_is_never_an_utterance():
    e = ear.Ear()
    assert sum((e.feed(1, "Juan", f) for f in _frames(_silence(2000))), []) == []


# when she answers -----------------------------------------------------------

@pytest.mark.parametrize("text,humans,expected", [
    ("Eris, ¿qué hora es?", 3, True),
    ("che, ¿y vos qué opinás eris?", 2, True),
    ("pasame la sal", 3, False),
    ("pasame la sal", 1, True),  # alone with her: every phrase is for her
    ("Gracias.", 1, False),  # what Whisper invents on noise
    ("", 1, False),
])
def test_when_she_answers(text, humans, expected):
    assert ear.should_answer(text, humans) is expected


# the listening worker -------------------------------------------------------

def test_a_heard_phrase_goes_to_the_brain_and_is_spoken():
    said, asked = [], []
    w = ear.Listener(transcribe=lambda pcm: "Eris contame un chiste",
                     brain=lambda turn: asked.append(turn) or "Ahí va uno",
                     say=said.append, humans=lambda: 3, log=lambda *_: None)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert asked == ["(por voz) Juan: Eris contame un chiste"]
    assert said == ["Ahí va uno"]


def test_a_phrase_not_for_her_is_ignored():
    said = []
    w = ear.Listener(transcribe=lambda pcm: "pasame la sal",
                     brain=lambda turn: "x", say=said.append, humans=lambda: 3, log=lambda *_: None)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert said == []


def test_a_brain_failure_is_spoken_as_a_short_apology():
    said = []

    def brain(turn):
        raise RuntimeError("down")
    w = ear.Listener(transcribe=lambda pcm: "eris hola", brain=brain, say=said.append,
                     humans=lambda: 2, log=lambda *_: None)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert said and "repet" in said[0].lower()


def test_the_listener_works_through_its_queue():
    said = []
    w = ear.Listener(transcribe=lambda pcm: "eris hola", brain=lambda t: "hola",
                     say=said.append, humans=lambda: 2, log=lambda *_: None)
    w.start()
    w.submit(7, "Juan", b"\x00" * 3200)
    w.stop(wait=True)
    assert said == ["hola"]


# DAVE: end-to-end encrypted frames ------------------------------------------

class Session:
    def __init__(self, ready=True, fail=None):
        self.ready = ready
        self.fail = fail
        self.calls = []

    def decrypt(self, user_id, media, frame):
        self.calls.append((user_id, frame))
        if self.fail:
            raise RuntimeError(self.fail)
        return b"plain:" + frame


def _vc(session, version=1, ssrc_map=None):
    conn = NS(dave_session=session, dave_protocol_version=version)
    return NS(_connection=conn, _get_id_from_ssrc=lambda s: ({5: 42} if ssrc_map is None else ssrc_map).get(s))


def test_an_encrypted_frame_is_decrypted_for_its_speaker():
    s = Session()
    assert ear.dave_decrypt(_vc(s), NS(ssrc=5), b"opus") == b"plain:opus"
    assert s.calls == [(42, b"opus")]


def test_without_dave_the_frame_passes_unchanged():
    assert ear.dave_decrypt(_vc(None), NS(ssrc=5), b"opus") == b"opus"
    assert ear.dave_decrypt(_vc(Session(), version=0), NS(ssrc=5), b"opus") == b"opus"
    assert ear.dave_decrypt(_vc(Session(ready=False)), NS(ssrc=5), b"opus") == b"opus"


def test_an_unknown_speaker_or_a_bad_frame_becomes_silence():
    assert ear.dave_decrypt(_vc(Session(), ssrc_map={}), NS(ssrc=5), b"opus") == ear.OPUS_SILENCE
    assert ear.dave_decrypt(_vc(Session(fail="bad tag")), NS(ssrc=5), b"opus") == ear.OPUS_SILENCE


def test_an_unencrypted_frame_inside_a_dave_call_passes():
    assert ear.dave_decrypt(_vc(Session(fail="UnencryptedWhenPassthroughDisabled")),
                            NS(ssrc=5), b"opus") == b"opus"


def test_the_reader_patch_wraps_transport_then_dave(monkeypatch):
    s = Session()
    reader = NS(voice_client=_vc(s), decryptor=NS(decrypt_rtp=lambda packet: b"opus"))
    ear.attach_dave(reader)
    assert reader.decryptor.decrypt_rtp(NS(ssrc=5, padding=False)) == b"plain:opus"


def test_a_frame_opus_cannot_decode_becomes_silence_instead_of_killing_the_listener():
    from discord.opus import OpusError

    class Corrupted(OpusError):
        def __init__(self):
            Exception.__init__(self, "corrupted stream")  # no libopus needed

    def decode(self, packet):
        raise Corrupted()
    guarded = ear.guard_decode(decode)
    packet = NS(sequence=1)
    out_packet, pcm = guarded(None, packet)
    assert out_packet is packet and pcm == b"\x00" * 3840


def test_decrypt_outcomes_are_counted():
    ear.STATS.clear()
    ear.dave_decrypt(_vc(Session()), NS(ssrc=5), b"opus")
    ear.dave_decrypt(_vc(Session(fail="bad")), NS(ssrc=5), b"opus")
    assert ear.STATS["ok"] == 1 and ear.STATS["fail"] == 1
