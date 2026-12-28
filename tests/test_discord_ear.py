"""ERIS listens in Discord calls (odd/tasks/eris-discord.md S4, T3)."""
from __future__ import annotations

import asyncio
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


def test_a_spoken_leave_command_runs_it_instead_of_the_brain():
    said, done = [], []
    w = ear.Listener(transcribe=lambda pcm: "Eris salite de la llamada",
                     brain=lambda t: "no", say=said.append, humans=lambda: 1,
                     log=lambda *_: None, command=done.append)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert done == ["leave"] and said == []


def test_the_reply_and_skipped_phrases_are_logged():
    logs = []
    w = ear.Listener(transcribe=lambda pcm: "eris hola", brain=lambda t: "buenas",
                     say=lambda t: None, humans=lambda: 2, log=logs.append)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert any("respondo" in line and "buenas" in line for line in logs)


async def _never(pcm):
    await asyncio.sleep(3600)


def test_a_line_whose_playback_never_finishes_does_not_block_the_next():
    import core.discord_voice as dv
    played, logs = [], []

    async def play(pcm):
        played.append(pcm)
        if len(played) == 1:
            await asyncio.sleep(3600)

    async def run():
        sp = dv.Speaker(synth=lambda t: b"\x00" * 3840, play=play, log=logs.append,
                        play_timeout=lambda pcm: 0.05)
        sp.start()
        sp.say("uno")
        sp.say("dos")
        await asyncio.wait_for(sp.drain(), 2)
        await sp.close()

    asyncio.run(run())
    assert len(played) == 2 and any("tard" in line for line in logs)


def test_a_long_reply_is_spoken_sentence_by_sentence():
    said = []
    reply = ("Primera frase bastante larga para que se note el corte. " * 3
             + "Segunda frase que viene despues. Tercera y ultima.")
    w = ear.Listener(transcribe=lambda pcm: "eris hola", brain=lambda t: reply,
                     say=said.append, humans=lambda: 1, log=lambda *_: None)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert len(said) > 1 and " ".join(said) == " ".join(reply.split())


def test_the_next_line_is_made_while_the_current_one_plays():
    import core.discord_voice as dv
    events = []

    def synth(text):
        events.append(f"synth {text}")
        return b"\x00" * 3840

    async def play(pcm):
        events.append("play start")
        await asyncio.sleep(0.05)
        events.append("play end")

    async def run():
        sp = dv.Speaker(synth=synth, play=play, log=lambda *_: None)
        sp.start()
        sp.say("uno")
        sp.say("dos")
        await asyncio.wait_for(sp.drain(), 2)
        await sp.close()

    asyncio.run(run())
    assert events.index("synth dos") < events.index("play end")
    assert events.count("play start") == 2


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


def test_an_active_session_decrypts_even_when_ready_is_false():
    # Seen live with davey 0.2.1: status=active, both users in the group, ready=False.
    s = Session(ready=False)
    assert ear.dave_decrypt(_vc(s), NS(ssrc=5), b"opus") == b"plain:opus"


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


def test_a_call_key_change_is_signalled_to_the_dave_session():
    import asyncio
    calls = []

    class Ses:
        def prepare_transition(self, tid, version):
            calls.append(("prepare", tid, version))

        def execute_transition(self, tid):
            calls.append(("execute", tid))
            return True

    async def original(self, tid):
        calls.append(("discord.py", tid, self.dave_pending_transitions.pop(tid, None)))

    state = NS(dave_session=Ses(), dave_pending_transitions={7: 1})
    asyncio.run(ear.signal_transition(original)(state, 7))
    assert calls == [("prepare", 7, 1), ("execute", 7), ("discord.py", 7, 1)]


def test_a_transition_without_a_session_only_runs_discord_py():
    import asyncio
    calls = []

    async def original(self, tid):
        calls.append(tid)
    asyncio.run(ear.signal_transition(original)(NS(dave_session=None, dave_pending_transitions={}), 3))
    assert calls == [3]


def test_a_failing_session_signal_does_not_break_the_call():
    import asyncio
    calls = []

    class Ses:
        def prepare_transition(self, tid, version):
            raise ValueError("bad")

        def execute_transition(self, tid):
            raise ValueError("bad")

    async def original(self, tid):
        calls.append(tid)
    asyncio.run(ear.signal_transition(original)(NS(dave_session=Ses(), dave_pending_transitions={4: 1}), 4))
    assert calls == [4]


def _mls(op, tid):
    import struct
    return struct.pack(">H", 1) + bytes([op]) + struct.pack(">H", tid) + b"payload"


@pytest.mark.parametrize("op", [29, 30])  # announce commit, welcome
def test_an_immediate_mls_transition_switches_the_session_keys(op):
    import asyncio
    calls = []

    class Ses:
        def prepare_transition(self, tid, version):
            calls.append(("prepare", tid, version))

        def execute_transition(self, tid):
            calls.append(("execute", tid))

    async def original(self, msg):
        calls.append("discord.py")
    ws = NS(_connection=NS(dave_session=Ses(), dave_protocol_version=1))
    asyncio.run(ear.signal_immediate(original)(ws, _mls(op, 0)))
    assert calls == ["discord.py", ("prepare", 0, 1), ("execute", 0)]


def test_a_delayed_mls_transition_waits_for_its_execute_message():
    import asyncio
    calls = []

    class Ses:
        def prepare_transition(self, tid, version):
            calls.append("prepare")

        def execute_transition(self, tid):
            calls.append("execute")

    async def original(self, msg):
        calls.append("discord.py")
    ws = NS(_connection=NS(dave_session=Ses(), dave_protocol_version=1))
    asyncio.run(ear.signal_immediate(original)(ws, _mls(30, 5)))
    asyncio.run(ear.signal_immediate(original)(ws, _mls(25, 0)))  # other opcode
    assert calls == ["discord.py", "discord.py"]


# Whisper often writes her name wrong in a noisy call --------------------------

@pytest.mark.parametrize("text", [
    "Eres, Eres, Hola, hola, hola, hola.",
    "Eres!",
    "Bueno, Eres, este digo.",
    "¡Eri, me cuides!",
    "Aeris, poné algo",
    "Heris, ¿me escuchás?",
])
def test_she_hears_her_name_even_when_whisper_misspells_it(text):
    assert ear.should_answer(text, 3) is True


@pytest.mark.parametrize("text", [
    "eres muy bueno jugando",
    "vos eres el que dijo eso",
    "la Erika vino ayer",
])
def test_the_word_eres_in_a_sentence_is_not_her_name(text):
    assert ear.should_answer(text, 3) is False


def test_whisper_is_told_her_name(monkeypatch):
    seen = {}

    class Model:
        def transcribe(self, audio, **kw):
            seen.update(kw)
            return [], None
    monkeypatch.setitem(ear._WHISPER, "model", Model())
    ear.whisper_transcribe(b"\x00\x00" * 1600)
    assert seen.get("hotwords") == "Eris"


def test_a_spoken_music_request_goes_to_the_music_instead_of_the_brain():
    said, asked = [], []

    def music(text):
        asked.append(text)
        return True
    w = ear.Listener(transcribe=lambda pcm: "Eris poné Bad Bunny", brain=lambda t: "no",
                     say=said.append, humans=lambda: 3, log=lambda *_: None, music=music)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert asked == ["Eris poné Bad Bunny"] and said == []


def test_a_phrase_the_music_does_not_take_reaches_the_brain():
    said = []
    w = ear.Listener(transcribe=lambda pcm: "Eris contame algo", brain=lambda t: "dale",
                     say=said.append, humans=lambda: 3, log=lambda *_: None,
                     music=lambda text: False)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert said == ["dale"]


def test_when_her_brain_asks_for_music_it_plays_and_the_tag_is_not_spoken():
    said, ran, kept = [], [], []
    w = ear.Listener(transcribe=lambda pcm: "Eris colocá una cualquiera",
                     brain=lambda t: "[MUSICA: Shakira - Hips Don't Lie] ¡Ahí va una!",
                     say=said.append, humans=lambda: 3, log=lambda *_: None,
                     music=lambda text: False, music_do=ran.append,
                     remember=lambda *a: kept.append(a[3]))
    w.handle(7, "Juan", b"\x00" * 3200)
    assert ran == [("play", "Shakira - Hips Don't Lie")]
    assert said == ["¡Ahí va una!"] and kept == ["¡Ahí va una!"]


def test_her_voice_brain_sees_what_music_is_playing():
    seen = []
    w = ear.Listener(transcribe=lambda pcm: "Eris qué suena", brain=lambda t: seen.append(t) or "ok",
                     say=lambda s: None, humans=lambda: 3, log=lambda *_: None,
                     music=lambda text: False,
                     music_state=lambda: "[MÚSICA EN LA LLAMADA: suena A (en pausa)]")
    w.handle(7, "Juan", b"\x00" * 3200)
    assert seen and seen[0].startswith("[MÚSICA EN LA LLAMADA: suena A (en pausa)]")


def test_every_song_her_brain_tags_is_queued():
    ran = []
    w = ear.Listener(transcribe=lambda pcm: "Eris poné dos de reggaeton",
                     brain=lambda t: "[MUSICA: A - 1] [MUSICA: B - 2] Van dos.",
                     say=lambda s: None, humans=lambda: 3, log=lambda *_: None,
                     music=lambda text: False, music_do=ran.append)
    w.handle(7, "Juan", b"\x00" * 3200)
    assert ran == [("play", "A - 1|B - 2")]


def _brain_plays(phrases, reply="[MUSICA: Dua Lipa - Houdini]"):
    said, ran, phrases = [], [], list(phrases)
    w = ear.Listener(transcribe=lambda pcm: phrases.pop(0), brain=lambda t: reply,
                     say=said.append, humans=lambda: 3, log=lambda *_: None,
                     music=lambda text: False, music_do=ran.append)
    while phrases:
        w.handle(7, "Juan", b"\x00" * 3200)
    return ran, said


def test_music_nobody_asked_for_is_not_played():
    ran, said = _brain_plays(["Eris, ¿qué te pareció el avatar que le hice?"])
    assert ran == []
    assert said  # and she does not stay silent


@pytest.mark.parametrize("phrases", [
    ["Eris, colocatiti me preguntó de Bad Bunny"], ["Eris, ponme algo de Feid"],
    ["Eris, reproduce la de Karol G"], ["Eris, pon música", "Eris, la de Shakira"],
])
def test_music_asked_in_other_words_still_plays(phrases):
    ran, _ = _brain_plays(phrases)
    assert ("play", "Dua Lipa - Houdini") in ran


# odd/tasks/eris-discord-talk.md S3-S5 -----------------------------------------

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _talk(texts, humans=3, speaking=False, brain=None):
    said, asked, cut = [], [], []
    clock = Clock()
    it = iter(texts)
    w = ear.Listener(transcribe=lambda pcm: next(it),
                     brain=brain or (lambda t: asked.append(t) or "dale"),
                     say=said.append, humans=lambda: humans, log=lambda *_: None,
                     music=lambda text: False, speaking=lambda: speaking,
                     interrupt=lambda: cut.append(1), clock=clock)
    return w, said, asked, cut, clock


def test_after_she_answers_the_same_person_goes_on_without_her_name():
    w, said, asked, _, clock = _talk(["Eris contame un chiste", "y otro más", "y otro", "jaja"])
    w.handle(7, "Juan", b"")
    w.handle(7, "Juan", b"")
    assert len(asked) == 2
    w.handle(8, "Pedro", b"")  # someone else still needs her name
    assert len(asked) == 2
    clock.now += ear.TALK_WINDOW + 1
    w.handle(7, "Juan", b"")
    assert len(asked) == 2


def test_her_bare_name_gets_a_short_varied_answer_without_the_brain():
    w, said, asked, _, _ = _talk(["Eris.", "Eris", "Eris, Eris"])
    for _ in range(3):
        w.handle(7, "Juan", b"")
    assert asked == [] and len(said) == 3
    assert all(s in ear.ACKS for s in said)
    assert said[0] != said[1] and said[1] != said[2]


def test_her_bare_name_opens_the_conversation():
    w, said, asked, _, _ = _talk(["Eris", "contame algo de la vida"])
    w.handle(7, "Juan", b"")
    w.handle(7, "Juan", b"")
    assert len(asked) == 1


def test_a_stop_phrase_while_she_speaks_only_stops_her():
    w, said, asked, cut, _ = _talk(["Eris callate"], speaking=True)
    w.handle(7, "Juan", b"")
    assert cut == [1] and asked == [] and said == []


def test_talking_to_her_while_she_speaks_cuts_her_and_is_answered():
    w, said, asked, cut, _ = _talk(["Eris, esperá, otra cosa: poné algo tranqui"], speaking=True)
    w.handle(7, "Juan", b"")
    assert cut == [1] and len(asked) == 1


def test_friends_talking_among_themselves_never_cut_her():
    w, said, asked, cut, _ = _talk(["che pasame la gaseosa"], speaking=True)
    w.handle(8, "Pedro", b"")
    assert cut == [] and asked == []


def _voiced(ms, level=3000):
    import numpy as np
    return np.full(int(48 * ms) * 2, level, dtype=np.int16).tobytes()


def test_barge_in_after_about_0_7_s_of_voice_from_her_partner():
    b = ear.BargeIn()
    frame = _voiced(20)
    hits = [b.feed(7, frame, speaking=True, partner=True) for _ in range(40)]
    assert hits.index(True) == ear.BargeIn.FRAMES - 1 and hits.count(True) == 1


def test_no_barge_in_from_others_silence_or_when_she_is_quiet():
    b = ear.BargeIn()
    assert not any(b.feed(8, _voiced(20), speaking=True, partner=False) for _ in range(60))
    assert not any(b.feed(7, _voiced(20), speaking=False, partner=True) for _ in range(60))
    assert not any(b.feed(7, _voiced(20, level=20), speaking=True, partner=True) for _ in range(60))


def test_a_short_burst_with_pauses_does_not_cut_her():
    b = ear.BargeIn()
    hits = []
    for _ in range(10):
        hits += [b.feed(7, _voiced(20), speaking=True, partner=True) for _ in range(10)]
        hits += [b.feed(7, _voiced(20, level=0), speaking=True, partner=True) for _ in range(25)]
    assert not any(hits)


def test_a_stop_phrase_right_after_a_voice_cut_only_stops_her():
    w, said, asked, cut, clock = _talk(["Eris contame algo", "basta ya callate"])
    w.handle(7, "Juan", b"")  # opens the talk window
    w.barged()  # her voice was cut by Juan talking over her
    w.handle(7, "Juan", b"")  # the transcript arrives after the cut
    assert len(asked) == 1 and cut == [1]


def test_a_stop_phrase_long_after_any_cut_goes_to_the_brain_as_before():
    w, said, asked, cut, clock = _talk(["Eris contame algo", "Eris para"])
    w.handle(7, "Juan", b"")
    w.barged()
    clock.now += ear.CUT_GRACE + 1
    w.handle(7, "Juan", b"")
    assert len(asked) == 2 and cut == []


# odd/tasks/eris-discord-live.md S2-S4 ---------------------------------------

@pytest.mark.parametrize("text,humans,window,expected", [
    ("Caimucho", 3, True, False),  # one word from her partner in a group: noise
    ("el", 1, False, False),  # alone with her, a lone word is still noise
    ("SerЕНtes, чille del elektro", 3, True, False),  # Whisper writes Cyrillic on noise
    ("sí dale", 1, False, True),  # alone with her, a short answer counts
    ("sí dale", 3, True, False),  # in a group it needs three words
    ("y otro más", 3, True, True),
    ("Eris hola", 3, False, True),  # her name always counts
    ("Eris", 3, False, True),
])
def test_noise_is_not_a_question(text, humans, window, expected):
    assert ear.should_answer(text, humans, window) is expected


def test_noise_while_she_speaks_does_not_cut_her():
    w, said, asked, cut, _ = _talk(["Eris contame algo", "el"], speaking=False)
    w.handle(7, "Juan", b"")
    w.speaking = lambda: True
    w.handle(7, "Juan", b"")
    assert cut == [] and len(asked) == 1


def test_a_long_spoken_reply_is_cut_at_a_sentence_end():
    reply = "Primera frase corta. " + "Otra frase que sigue y sigue un buen rato. " * 20
    parts = ear.voice_parts(reply)
    spoken = " ".join(parts)
    assert len(spoken) <= ear.SPOKEN_MAX + 60 and spoken.endswith(".")
    assert spoken.startswith("Primera frase corta.")


def test_the_first_spoken_piece_is_short_so_she_starts_sooner():
    reply = ("¡Ay, xRanDresx! ¿Ahora te dio por preguntar por mi edad, justo hoy que estoy "
             "tan inspirada? Pues mira, no mido mi vida en años como ustedes.")
    parts = ear.voice_parts(reply)
    assert len(parts[0]) <= ear.FIRST_PIECE and len(parts) > 1
    assert " ".join(parts) == " ".join(reply.split())


def test_a_short_reply_is_spoken_whole():
    assert ear.voice_parts("¿Qué onda, Juan?") == ["¿Qué onda, Juan?"]


# ── packets the library cannot open ───────────

def _reader(opened=None):
    got = []

    def decrypt(packet):
        if opened is not None:
            raise opened
        return b"opus"
    return NS(voice_client=_vc(Session()), decryptor=NS(decrypt_rtp=decrypt), callback=got.append), got


def test_connection_reports_are_not_taken_for_voice():
    """RTCP goes from 192 to 223 in the second byte; the library only knows 200-204, so it tried to
    open 205 and 206 (quality of the connection, no sound) as audio: hundreds of CryptoError lines."""
    ear.STATS.clear()
    reader, got = _reader()
    ear.attach_dave(reader)
    for kind in (205, 206, 207):
        reader.callback(bytes([0x81, kind]) + b"\x00" * 30)
    assert got == [] and ear.STATS["feedback"] == 3
    voice, known = bytes([0x90, 0x78]) + b"\x00" * 30, bytes([0x81, 201]) + b"\x00" * 30
    reader.callback(voice)
    reader.callback(known)
    reader.callback(b"\x01")
    assert got == [voice, known, b"\x01"]


def test_a_packet_mixed_by_the_server_keeps_its_sources_in_the_header():
    from discord.ext.voice_recv.rtp import RTPPacket
    raw = bytes([0x82, 0x78]) + b"\x00\x01" + b"\x00" * 4 + b"\x00\x00\x00\x05" + b"AAAABBBB" + b"voicenonc"
    seen = []
    reader, _ = _reader()
    reader.decryptor.decrypt_rtp = lambda p: seen.append(bytes(p.header)) or b"opus"
    ear.attach_dave(reader)
    reader.decryptor.decrypt_rtp(RTPPacket(raw))
    assert seen == [raw[:20]]


def test_a_packet_that_does_not_open_says_its_shape_once_and_never_its_content(capsys):
    import pytest
    ear.STATS.clear()
    reader, _ = _reader(ValueError("Decryption failed"))
    ear.attach_dave(reader)
    packet = NS(ssrc=5, padding=True, extended=True, cc=0, csrcs=(), marker=False, payload=120,
                header=bytearray(12), data=bytearray(b"secret voice"))
    for _ in range(3):
        with pytest.raises(ValueError):
            reader.decryptor.decrypt_rtp(packet)
    out = capsys.readouterr().out
    assert out.count("no pude abrir") == 1 and "120" in out and "secret" not in out
    assert ear.STATS["transport_fail"] == 3


def test_the_library_does_not_fill_the_log_with_each_one():
    import logging
    ear.install_dave()
    log = logging.getLogger("discord.ext.voice_recv.reader")
    record = log.makeRecord(log.name, logging.ERROR, "f", 1, "CryptoError decoding packet data", (), None)
    other = log.makeRecord(log.name, logging.ERROR, "f", 1, "Error unpacking packet", (), None)
    assert not log.filter(record) and log.filter(other)
