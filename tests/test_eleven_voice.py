"""Her voice from the owner's ElevenLabs account (odd/tasks/eris-elevenlabs-voice.md)."""
import base64
import json
import threading
import time
from datetime import datetime

import pytest
import requests

from core import eleven_voice as ev

KEY = "sk_" + "a1b2c3d4" * 6  # made up
VOICE = "Voz0Eris0Prueba00001"


class Answer:
    """What requests gives back, without a network."""

    def __init__(self, status=200, data=None, chunks=(), broken=None):
        self.status_code = status
        self._data = data
        self._chunks = chunks
        self._broken = broken
        self.closed = False

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data

    def iter_content(self, size):
        yield from self._chunks
        if self._broken:
            raise self._broken

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True


def refusal(status, code, legacy=None):
    return Answer(status, {"detail": {"type": "x", "code": code, "status": legacy or code,
                                      "message": f"something about {KEY}"}})


class Service:
    """The HTTP side of ElevenLabs: answers in order and keeps what it was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def request(self, method, url, **kw):
        self.asked.append((method, url, kw))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def told():
    return []


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path, told):
    monkeypatch.setattr(ev, "STATE", tmp_path / "eleven_voice.json")
    monkeypatch.setattr(ev, "_config", lambda: {
        "tts_backend": "elevenlabs", "elevenlabs_api_key": KEY, "elevenlabs_voice_id": VOICE,
        "elevenlabs_voice_name": "Eris", "elevenlabs_model": ev.LIGHT})
    monkeypatch.setattr(ev, "_net", {"until": 0.0, "lost": 0})
    monkeypatch.setattr(ev, "_model_rest", {})
    monkeypatch.setattr(ev, "_sleep", lambda s: None)
    monkeypatch.setattr(ev, "_aside", lambda fn: fn())
    monkeypatch.setattr(ev, "_tell", told.append)


def serve(monkeypatch, *answers):
    service = Service(*answers)
    monkeypatch.setattr(ev, "_http", service.request)
    return service


def said(text="Hola, ¿cómo estás?", **kw):
    return b"".join(ev.stream_pcm(text, **kw))


# ── saying it ────────────────────────────────────────────────────────────────

def test_the_text_goes_to_the_chosen_voice_and_comes_back_as_24_khz_sound(monkeypatch):
    service = serve(monkeypatch, Answer(chunks=[b"\x01\x00\x02\x00", b"\x03\x00"]))
    assert said("Hola,\n  Soul.") == b"\x01\x00\x02\x00\x03\x00"
    method, url, kw = service.asked[0]
    assert (method, url) == ("POST", f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}/stream")
    assert kw["params"] == {"output_format": "pcm_24000"}
    assert kw["headers"] == {"xi-api-key": KEY}
    assert kw["json"] == {"text": "Hola, Soul.", "model_id": ev.LIGHT, "language_code": "es"}
    assert kw["stream"] is True and kw["timeout"]


def test_the_key_is_never_carried_to_another_site(monkeypatch):
    service = serve(monkeypatch, Answer(302))
    with pytest.raises(ev.Unavailable):
        said()
    assert service.asked[0][2]["allow_redirects"] is False
    assert len(service.asked) == 1


def test_a_sound_cut_in_the_middle_of_a_sample_is_joined_again(monkeypatch):
    serve(monkeypatch, Answer(chunks=[b"\x01", b"\x00\x02", b"\x00\x03\x00\x04"]))
    chunks = list(ev.stream_pcm("Hola"))
    assert all(len(c) % 2 == 0 for c in chunks)
    assert b"".join(chunks) == b"\x01\x00\x02\x00\x03\x00"  # the last half sample is dropped


def test_a_refusal_is_known_before_a_word_is_promised(monkeypatch):
    serve(monkeypatch, refusal(401, "unauthorized", "invalid_api_key"))
    with pytest.raises(ev.Unavailable) as exc:
        ev.stream_pcm("Hola")  # not iterated yet
    assert exc.value.why == "key"


def test_no_sound_at_all_is_a_failure(monkeypatch):
    serve(monkeypatch, Answer(chunks=[]))
    with pytest.raises(ev.Unavailable) as exc:
        said()
    assert exc.value.why == "sound"


@pytest.mark.parametrize("key, voice, why", [
    (KEY, "../../v1/user", "voice"), (KEY + "\r\nHost: x", VOICE, "key"), ("mi clave ñandú", VOICE, "key"),
    ("", VOICE, "setup"), (KEY, "", "setup")])
@pytest.mark.parametrize("model", [ev.LIGHT, ev.TURBO])
def test_what_is_not_a_key_or_a_voice_is_never_sent(monkeypatch, key, voice, why, model):
    service = serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    monkeypatch.setattr(ev, "SOCKET", "ws://127.0.0.1:9")  # nobody listens: asking would say "network"
    with pytest.raises(ev.Unavailable) as exc:
        said(account=ev.Account(key, voice, model))
    assert exc.value.why == why and not service.asked


@pytest.mark.parametrize("text", ["", "  \n ", "...", "¡!", "😀"])
def test_nothing_to_say_costs_nothing(monkeypatch, text):
    service = serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    assert said(text) == b"" and not service.asked


# ── the expressive model, which only talks through a websocket ───────────────

@pytest.fixture
def dialogue(monkeypatch):
    """A real websocket server on this PC that answers as their reference says."""
    from websockets.sync.server import serve as ws_serve
    seen = {"messages": []}
    script = {"answers": []}

    def handler(ws):
        seen["path"] = ws.request.path
        seen["key"] = ws.request.headers.get("xi-api-key")
        for message in ws:
            message = json.loads(message)
            seen["messages"].append(message)
            if message.get("close_socket") or script.get("at_once"):
                for answer in script["answers"]:
                    ws.send(json.dumps(answer))
                return

    server = ws_serve(handler, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(ev, "SOCKET", f"ws://127.0.0.1:{server.socket.getsockname()[1]}")
    seen["script"] = script
    yield seen
    server.shutdown()


def turbo():
    return ev.Account(KEY, VOICE, ev.TURBO)


def audio(data):
    return {"audio": base64.b64encode(data).decode(), "alignment": None}


def test_the_expressive_model_speaks_through_the_dialogue_socket(dialogue):
    dialogue["script"]["answers"] = [audio(b"\x01\x00"), {"audio": None}, audio(b"\x02\x00"),
                                     {"is_final_audio_for_turn": True}, {"is_final": True}]
    assert said("Hola, Soul.", account=turbo()) == b"\x01\x00\x02\x00"
    path = dialogue["path"]
    assert path.startswith("/v1/text-to-dialogue/stream-input?")
    assert "model_id=eleven_v4_turbo" in path and "output_format=pcm_24000" in path and "language_code=es" in path
    assert dialogue["key"] == KEY and KEY not in path
    assert dialogue["messages"] == [
        {"voices": [VOICE]},
        {"inputs": [{"text": "Hola, Soul.", "voice_id": VOICE, "new_turn": False}]},
        {"close_socket": True}]


def test_a_wrong_key_on_the_socket_is_the_same_failure(dialogue):
    dialogue["script"].update(at_once=True, answers=[
        {"message": "Invalid API key", "error": "invalid_api_key", "code": 1008}])
    with pytest.raises(ev.Unavailable) as exc:
        said(account=turbo())
    assert exc.value.why == "key"


def test_when_the_model_refuses_the_plain_one_says_it_with_the_same_voice(dialogue, monkeypatch, told):
    dialogue["script"].update(at_once=True, answers=[
        {"message": "model is not available", "error": "model_not_supported", "code": 1008}])
    service = serve(monkeypatch, Answer(chunks=[b"\x05\x00"]))
    assert said(account=turbo()) == b"\x05\x00"
    assert VOICE in service.asked[0][1] and service.asked[0][2]["json"]["model_id"] == ev.LIGHT
    dialogue["messages"].clear()
    said(account=turbo())
    assert dialogue["messages"] == []  # the model that refused rests a while
    assert told == [] and ev.usable()


def test_where_no_websocket_gets_through_the_plain_model_says_it(monkeypatch):
    import http.server

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    web = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(ev, "SOCKET", f"ws://127.0.0.1:{web.server_port}")
        serve(monkeypatch, Answer(chunks=[b"\x05\x00"]))
        assert said(account=turbo()) == b"\x05\x00"
    finally:
        web.shutdown()


def test_a_normal_goodbye_after_the_sound_is_the_end(dialogue):
    dialogue["script"]["answers"] = [audio(b"\x01\x00")]  # no is_final, the socket just closes
    assert said(account=turbo()) == b"\x01\x00" and ev._net["lost"] == 0


def test_a_connection_that_dies_before_any_sound_is_the_network(dialogue):
    dialogue["script"]["answers"] = []  # closes without a word
    with pytest.raises(ev.Unavailable) as exc:
        said(account=turbo())
    assert exc.value.why == "network"


# ── what goes wrong, and what she does ───────────────────────────────────────

@pytest.mark.parametrize("answer, why", [
    (refusal(401, "unauthorized", "invalid_api_key"), "key"),
    (refusal(401, "unauthorized", "quota_exceeded"), "credits"),
    (refusal(402, "insufficient_credits"), "credits"),
    (refusal(401, "unauthorized", "missing_permissions"), "permission"),
    (refusal(403, "insufficient_permissions"), "permission"),
    (refusal(404, "voice_not_found"), "voice"),
    (refusal(403, "voice_access_denied"), "plan"),
    (refusal(403, "subscription_required"), "plan"),
    (refusal(401, "unauthorized", "detected_unusual_activity"), "blocked"),
    (refusal(403, "model_access_denied"), "model"),
    (Answer(401), "key"),
    (Answer(402), "credits"),
])
def test_a_cause_that_lasts_rests_the_service_and_is_told_once(monkeypatch, told, answer, why):
    service = serve(monkeypatch, answer)
    assert ev.usable()
    for _ in range(3):
        with pytest.raises(ev.Unavailable) as exc:
            said()
        assert exc.value.why == why
    assert len([a for a in service.asked if a[0] == "POST"]) == 1  # not asked again
    assert not ev.usable()
    assert len(told) == 1 and "ElevenLabs" in told[0]
    assert KEY not in told[0] and KEY not in str(exc.value)


def test_the_words_say_what_to_do():
    assert "clave" in ev.words("key") and "Configuración, Voz" in ev.words("key")
    assert "Texto a voz" in ev.words("permission")
    assert "crédito" in ev.words("credits")
    assert "Configuración, Voz" in ev.words("voice")
    assert "plan" in ev.words("plan")
    assert "VPN" in ev.words("blocked")
    for why in ("key", "permission", "credits", "voice", "plan", "blocked", "network", "busy", "model", "sound",
                "setup", "voices_hidden", "credits_hidden"):
        assert ev.words(why).strip().endswith(".")


def test_the_credits_are_waited_for_until_they_renew(monkeypatch, told):
    renews = int(datetime(2027, 1, 27, 12, 0).timestamp())
    def answer(method, url, **kw):
        if url.endswith("/v1/user/subscription"):
            return Answer(data={"character_count": 10000, "character_limit": 10000,
                                "next_character_count_reset_unix": renews})
        return refusal(401, "unauthorized", "quota_exceeded")
    monkeypatch.setattr(ev, "_http", answer)
    with pytest.raises(ev.Unavailable):
        said()
    assert "27 de enero" in told[0]


def test_a_rest_survives_a_restart_and_is_not_told_again(monkeypatch, told):
    service = serve(monkeypatch, refusal(402, "insufficient_credits"))
    with pytest.raises(ev.Unavailable):
        said()
    saved = json.loads(ev.STATE.read_text(encoding="utf-8"))
    assert KEY not in json.dumps(saved) and VOICE not in json.dumps(saved)
    asked = len(service.asked)
    assert not ev.usable()  # read from the file, as after a restart
    monkeypatch.setattr(ev, "_now", lambda: time.time() + ev.LONG_REST_S + 60)
    assert ev.usable()  # time to try again
    with pytest.raises(ev.Unavailable):
        said()
    assert len(service.asked) > asked and len(told) == 1


def test_a_new_key_is_tried_at_once(monkeypatch):
    serve(monkeypatch, refusal(401, "unauthorized", "invalid_api_key"))
    with pytest.raises(ev.Unavailable):
        said()
    assert not ev.usable()
    fresh = dict(ev._config(), elevenlabs_api_key=KEY + "9")
    monkeypatch.setattr(ev, "_config", lambda: fresh)
    assert ev.usable()


def test_when_it_works_again_the_next_failure_is_told_too(monkeypatch, told):
    serve(monkeypatch, refusal(402, "insufficient_credits"))
    with pytest.raises(ev.Unavailable):
        said()
    monkeypatch.setattr(ev, "_now", lambda: time.time() + ev.LONG_REST_S + 60)
    serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    assert said() == b"\x01\x00" and ev.usable()
    serve(monkeypatch, refusal(402, "insufficient_credits"))
    with pytest.raises(ev.Unavailable):
        said()
    assert len(told) == 2


def test_without_network_she_does_not_wait_for_it_on_every_sentence(monkeypatch, told):
    service = serve(monkeypatch, requests.ConnectionError(f"cannot reach with {KEY}"))
    for _ in range(3):
        with pytest.raises(ev.Unavailable) as exc:
            said()
        assert exc.value.why == "network" and KEY not in str(exc.value)
    assert len(service.asked) == 1
    assert ev.usable() and told == []  # a moment without network is not told nor loads another voice
    monkeypatch.setattr(ev, "_clock", lambda: time.monotonic() + ev.PAUSE_S + 1)
    serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    assert said() == b"\x01\x00"


def test_a_long_cut_lets_the_voice_of_this_pc_come_back(monkeypatch, told):
    now = [1000.0]
    monkeypatch.setattr(ev, "_clock", lambda: now[0])
    serve(monkeypatch, requests.ConnectTimeout("no answer"))
    with pytest.raises(ev.Unavailable):
        said()
    assert ev.usable()
    now[0] += ev.PAUSE_S + 1
    with pytest.raises(ev.Unavailable):
        said()
    assert not ev.usable() and told == []
    now[0] += ev.LONG_PAUSE_S + 1
    assert ev.usable()  # looked at again
    serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    assert said() == b"\x01\x00"
    serve(monkeypatch, requests.ConnectionError("cut"))
    with pytest.raises(ev.Unavailable):
        said()
    assert ev.usable()  # it worked in between: the count starts again


def test_a_busy_service_is_asked_once_more(monkeypatch, told):
    service = serve(monkeypatch, refusal(429, "concurrent_limit_exceeded"), Answer(chunks=[b"\x01\x00"]))
    assert said() == b"\x01\x00" and len(service.asked) == 2
    for answer in (refusal(429, "system_busy"), Answer(503)):
        monkeypatch.setattr(ev, "_net", {"until": 0.0, "lost": 0})
        service = serve(monkeypatch, answer)
        with pytest.raises(ev.Unavailable) as exc:
            said()
        assert exc.value.why == "busy" and len(service.asked) == 2
        assert ev.usable() and told == []


def test_a_text_it_refuses_does_not_stop_her_voice(monkeypatch, told):
    service = serve(monkeypatch, refusal(400, "invalid_text"))
    for _ in range(2):
        with pytest.raises(ev.Unavailable) as exc:
            said()
        assert exc.value.why == "sound"
    assert len(service.asked) == 2 and ev.usable() and told == []


def test_the_dear_model_that_refuses_a_text_leaves_it_to_the_plain_one(monkeypatch):
    service = serve(monkeypatch, refusal(422, "validation_error"), Answer(chunks=[b"\x01\x00"]),
                    Answer(chunks=[b"\x02\x00"]))
    best = ev.Account(KEY, VOICE, ev.BEST)
    assert said(account=best) == b"\x01\x00"
    assert [a[2]["json"]["model_id"] for a in service.asked] == [ev.BEST, ev.LIGHT]
    assert said(account=best) == b"\x02\x00"
    assert service.asked[2][2]["json"]["model_id"] == ev.BEST  # only that text


def test_a_sound_that_breaks_after_it_began_is_not_called_silence(monkeypatch):
    serve(monkeypatch, Answer(chunks=[b"\x01\x00"], broken=requests.ConnectionError("cut")))
    chunks = ev.stream_pcm("Hola")
    assert next(chunks) == b"\x01\x00"
    with pytest.raises(ev.Unavailable):
        next(chunks)


# ── the account: which voice, how many credits ───────────────────────────────

def test_it_is_the_chosen_voice_only_when_it_is_all_there(monkeypatch):
    whole = ev._config()
    assert ev.chosen()
    for change in ({"tts_backend": "qwen_clone"}, {"elevenlabs_api_key": " "}, {"elevenlabs_voice_id": ""}):
        monkeypatch.setattr(ev, "_config", lambda c=change: {**whole, **c})
        assert not ev.chosen() and not ev.usable()
    monkeypatch.setattr(ev, "_config", lambda: {**whole, "elevenlabs_model": "something-else"})
    assert ev.saved().model == ev.DEFAULT_MODEL


def test_the_default_model_is_the_expressive_one_that_costs_half():
    assert ev.DEFAULT_MODEL == ev.TURBO
    assert ev.credits_for("a" * 100, ev.TURBO) == 50
    assert ev.credits_for("a" * 100, ev.BEST) == 100
    assert ev.letters_for(ev.Credits(1000, 10000, 0), ev.TURBO) == 18000
    assert ev.letters_for(ev.Credits(1000, 10000, 0), ev.BEST) == 9000


def test_the_owner_s_voices_come_first_and_hers_is_found_by_its_name(monkeypatch):
    service = serve(
        monkeypatch,
        Answer(data={"voices": [{"voice_id": "p1", "name": "Aria", "category": "premade"},
                                {"voice_id": "lib", "name": "ERIS", "category": "professional", "is_owner": False}],
                     "has_more": True, "next_page_token": "two"}),
        Answer(data={"voices": [{"voice_id": "mine", "name": "Eris", "category": "generated", "is_owner": True},
                                {"name": "no id"}, "junk"],
                     "has_more": False}))
    voices = ev.voices(KEY)
    assert [v.id for v in voices] == ["mine", "p1", "lib"]
    assert voices[0].own and not voices[1].own
    assert ev.named(voices, "eris").id == "mine"
    assert ev.named(voices, "Nadie") is None
    assert service.asked[0][1] == "https://api.elevenlabs.io/v2/voices"
    assert service.asked[1][2]["params"]["next_page_token"] == "two"
    assert all(a[2]["allow_redirects"] is False for a in service.asked)


def test_the_credits_left(monkeypatch):
    serve(monkeypatch, Answer(data={"character_count": 880, "character_limit": 10000,
                                    "next_character_count_reset_unix": 1800000000}))
    credits = ev.credits(KEY)
    assert (credits.left, credits.total) == (9120, 10000)
    assert "9.120 de 10.000" in ev.credits_words(credits)
    assert "enero" in ev.credits_words(credits)


def test_a_key_that_cannot_see_the_credits_says_so(monkeypatch):
    serve(monkeypatch, refusal(401, "unauthorized", "missing_permissions"))
    with pytest.raises(ev.Unavailable) as exc:
        ev.credits(KEY)
    assert exc.value.why == "credits_hidden" and "Usuario" in ev.words(exc.value.why)
    with pytest.raises(ev.Unavailable) as exc:
        ev.voices(KEY)
    assert exc.value.why == "voices_hidden" and "Voces" in ev.words(exc.value.why)
    assert ev.usable()  # looking never rests her voice


def test_trying_a_voice_ignores_the_rest_and_ends_it_when_it_sounds(monkeypatch, told):
    serve(monkeypatch, refusal(402, "insufficient_credits"))
    with pytest.raises(ev.Unavailable):
        said()
    assert not ev.usable()
    serve(monkeypatch, Answer(chunks=[b"\x01\x00"]))
    assert ev.sample("Hola", ev.saved()) == b"\x01\x00"
    assert ev.usable()
    serve(monkeypatch, refusal(401, "unauthorized", "invalid_api_key"))
    with pytest.raises(ev.Unavailable):
        ev.sample("Hola", ev.Account("sk_other", VOICE, ev.LIGHT))
    assert ev.usable() and len(told) == 1  # a key on trial says nothing about the saved one
