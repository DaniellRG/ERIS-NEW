"""Telegram channel: owner only, pairing, same brain, token never shown
(odd/tasks/eris-telegram.md S1-S3, S7)."""
from __future__ import annotations

import json

import pytest

import core.telegram_channel as tc

OWNER = (111, 111)
TOKEN = "123456789:AAH-abcdefghijklmnopqrstuvwxyz_0123"


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(tc, "_STATE_PATH", tmp_path / "telegram_state.json")
    monkeypatch.setattr(tc, "_KEYS_PATH", tmp_path / "api_keys.json")
    monkeypatch.setattr(tc, "_CHANNEL", None)
    return tmp_path


class FakeAPI:
    token = TOKEN

    def __init__(self, updates=None, fail=None):
        self.calls = []
        self.updates = list(updates or [])
        self.fail = fail

    def call(self, method, files=None, http_timeout=40, **params):
        self.calls.append((method, params))
        if files:
            self.uploads = getattr(self, "uploads", []) + [(method, params, files)]
        if self.fail and method == self.fail[0]:
            raise tc.TelegramError(self.fail[1])
        if method == "getUpdates":
            return self.updates.pop(0) if self.updates else []
        if method == "sendMessage":
            return {"message_id": len(self.calls)}
        return {"ok": True}

    def sent(self):
        return [p for m, p in self.calls if m == "sendMessage"]

    def download(self, file_id, timeout=60):
        self.calls.append(("download", {"file_id": file_id}))
        return b"OggS-fake-voice"

    def voices(self):
        return [(p, f) for m, p, f in getattr(self, "uploads", [])]


def _msg(text, sender=111, chat=111, kind="private", uid=1):
    return {"update_id": uid, "message": {"text": text, "from": {"id": sender, "first_name": "Dani"},
                                          "chat": {"id": chat, "type": kind}}}


def _channel(api=None, brain=None):
    brain = brain or (lambda text: f"eco: {text}")
    return tc.TelegramChannel(api or FakeAPI(), brain=brain, who=OWNER, log=lambda *_: None)


# ── S1: only the owner reaches ERIS ─────────────────────────────────────────

@pytest.mark.parametrize("update", [
    _msg("hola", sender=999, chat=999),                 # a stranger in private
    _msg("hola", sender=111, chat=-5, kind="group"),    # the owner, but in a group
    _msg("hola", sender=999, chat=111),                 # someone else in the owner's chat id
    _msg("hola", sender=111, chat=222),                 # the owner id, another chat
])
def test_anyone_but_the_owner_is_ignored_and_never_reaches_the_brain(update):
    seen = []
    ch = _channel(brain=lambda t: seen.append(t) or "x")
    assert ch.handle_update(update) == "ignored"
    assert ch._inbox.empty() and seen == [] and ch.api.calls == []


def test_without_pairing_nobody_is_the_owner():
    assert tc.is_owner(_msg("hola")["message"]) is False


def test_the_owner_is_answered_by_the_brain_in_the_owner_chat():
    api = FakeAPI()
    ch = _channel(api)
    assert ch.handle_update(_msg("abrí la calculadora")) == "queued"
    kind, payload = ch._inbox.get_nowait()
    ch.process(kind, payload)
    assert api.sent() == [{"chat_id": 111, "text": "eco: abrí la calculadora"}]


def test_a_brain_failure_is_answered_without_the_token():
    api = FakeAPI()
    ch = _channel(api, brain=lambda t: (_ for _ in ()).throw(RuntimeError(f"bot{TOKEN}/x failed")))
    ch.process("text", "hola")
    assert TOKEN not in api.sent()[0]["text"] and "<token>" in api.sent()[0]["text"]


def test_start_answers_without_the_brain():
    seen = []
    ch = _channel(brain=lambda t: seen.append(t) or "x")
    assert ch.handle_update(_msg("/start")) == "command"
    assert seen == [] and ch.api.sent()


# ── the token never shows ────────────────────────────────────────────────────

class _Boom:
    def post(self, url, **kw):
        raise ConnectionError(f"failed to reach {url}")


def test_api_errors_never_contain_the_token():
    api = tc.BotAPI(TOKEN, session=_Boom())
    with pytest.raises(tc.TelegramError) as err:
        api.call("getMe")
    assert TOKEN not in str(err.value) and "<token>" in str(err.value)


def test_redact_hides_token_shapes_even_without_the_value():
    assert TOKEN not in tc.redact(f"https://api.telegram.org/bot{TOKEN}/getMe")


def test_save_token_keeps_other_keys_and_writes_no_bom(files):
    (files / "api_keys.json").write_text(json.dumps({"gemini_api_key": "g"}), encoding="utf-8")
    tc.save_token(TOKEN)
    raw = (files / "api_keys.json").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    data = json.loads(raw.decode("utf-8"))
    assert data == {"gemini_api_key": "g", "telegram_bot_token": TOKEN}
    assert tc.get_token() == TOKEN


# ── S2: pairing ──────────────────────────────────────────────────────────────

def test_pairing_takes_only_the_exact_code_in_a_private_chat():
    api = FakeAPI(updates=[[
        _msg("/start 000000", sender=5, chat=5, uid=1),                     # wrong code
        _msg("/start 123456", sender=6, chat=-9, kind="group", uid=2),      # right code, group
        _msg("/start 123456", sender=111, chat=111, uid=3),                 # the owner
    ]])
    st = tc.pair(api, "123456")
    assert st["owner_user_id"] == 111 and st["owner_chat_id"] == 111
    assert next(p for m, p in api.calls if m == "getUpdates")["timeout"] == 20
    assert tc.owner() == (111, 111)
    assert api.sent()[-1]["chat_id"] == 111


def test_pairing_gives_up_at_the_deadline():
    ticks = iter([0, 1, 400])
    assert tc.pair(FakeAPI(), "123456", deadline_s=300, clock=lambda: next(ticks)) is None
    assert tc.owner() is None


def test_new_codes_are_eight_digits():
    assert all(len(c) == 8 and c.isdigit() for c in (tc.new_code() for _ in range(20)))


# ── polling ──────────────────────────────────────────────────────────────────

def test_poll_once_advances_and_saves_the_offset():
    api = FakeAPI(updates=[[_msg("hola", uid=41), _msg("chau", uid=42)]])
    ch = _channel(api)
    assert ch.poll_once(None) == 43
    assert tc.load_state()["offset"] == 43
    assert ch._inbox.qsize() == 2
    params = next(p for m, p in api.calls if m == "getUpdates")
    assert params["allowed_updates"] == ["message", "callback_query"]
    assert params["timeout"] == tc._POLL_TIMEOUT  # Telegram's long-poll wait, not the HTTP timeout


def test_another_reader_of_the_bot_stops_the_loop():
    api = FakeAPI(fail=("getUpdates", "getUpdates: 409 Conflict: terminated by other getUpdates"))
    ch = _channel(api)
    ch._poll_loop()
    assert ch._stop.is_set()


def test_split_text_keeps_every_word_under_the_limit():
    text = " ".join(f"palabra{i}" for i in range(2000))
    parts = tc.split_text(text, limit=500)
    assert all(len(p) <= 500 for p in parts)
    assert " ".join(parts).split() == text.split()


# ── the dispatcher host never binds the desktop dialog ───────────────────────

def test_remote_host_is_not_global_and_fails_closed_without_an_asker():
    host = tc.RemoteHost()
    assert host.gate_global is False and host.ask("¿borrar?") is False
    assert tc.RemoteHost(ask=lambda q: True).ask("¿?") is True
    assert tc.RemoteHost(ask=lambda q: 1 / 0).ask("¿?") is False


# ── the tool ─────────────────────────────────────────────────────────────────

def test_tool_status_says_how_to_pair():
    import actions.telegram_bot as tb
    out = tb.telegram_bot({"action": "status"})
    assert "detenido" in out and "telegram_pair.py" in out


def test_tool_start_refuses_without_pairing():
    assert "telegram_pair.py" in tc.start()


def test_tool_does_not_steal_the_channel_updates():
    import actions.telegram_bot as tb
    assert "robaría" in tb.telegram_bot({"action": "read_messages"})


def test_tool_message_goes_to_the_owner_by_default(monkeypatch):
    import actions.telegram_bot as tb
    tc.save_state(owner_user_id=111, owner_chat_id=111)
    tc.save_token(TOKEN)
    api = FakeAPI()
    monkeypatch.setattr(tc, "BotAPI", lambda token: api)
    assert tb.telegram_bot({"action": "send_message", "text": "terminé la tarea"}) == "Mensaje enviado a tu Telegram."
    assert api.sent() == [{"chat_id": 111, "text": "terminé la tarea"}]



# ── S4/S5: voice notes ───────────────────────────────────────────────────────

def _voice(sender=111, chat=111, uid=1):
    return {"update_id": uid, "message": {"voice": {"file_id": "F1", "duration": 3},
                                          "from": {"id": sender}, "chat": {"id": chat, "type": "private"}}}


def _voice_channel(api, transcript="abrí la calculadora", speaker=None, brain=None):
    seen = {}

    def transcriber(path):
        seen["path"] = path
        seen["bytes"] = open(path, "rb").read()
        return transcript
    ch = tc.TelegramChannel(api, brain=brain or (lambda text: f"eco: {text}"), who=OWNER,
                            log=lambda *_: None, transcriber=transcriber,
                            speaker=speaker or (lambda text: b"OggS" + text.encode()))
    return ch, seen


def test_a_voice_note_from_the_owner_is_queued():
    ch, _ = _voice_channel(FakeAPI())
    assert ch.handle_update(_voice()) == "queued"
    assert ch._inbox.get_nowait() == ("voice", "F1")


def test_a_strangers_voice_note_is_never_downloaded():
    api = FakeAPI()
    ch, seen = _voice_channel(api)
    assert ch.handle_update(_voice(sender=999, chat=999)) == "ignored"
    assert api.calls == [] and seen == {}


def test_a_voice_note_is_transcribed_and_answered_only_in_voice(tmp_path):
    import os
    api = FakeAPI()
    ch, seen = _voice_channel(api)
    ch.process("voice", "F1")
    assert seen["bytes"] == b"OggS-fake-voice"
    assert not os.path.exists(seen["path"])  # the downloaded note is deleted
    assert api.sent() == []  # the voice note is the whole answer
    method, params, files = api.uploads[-1]
    assert method == "sendVoice" and params["chat_id"] == 111
    assert files["voice"][1] == b"OggS" + "eco: abrí la calculadora".encode()


def test_a_text_message_is_answered_without_voice():
    api = FakeAPI()
    ch, _ = _voice_channel(api)
    ch.process("text", "hola")
    assert not getattr(api, "uploads", [])


def test_an_empty_transcript_asks_to_repeat_and_skips_the_brain():
    api = FakeAPI()
    seen = []
    ch, _ = _voice_channel(api, transcript="  ", brain=lambda t: seen.append(t) or "x")
    ch.process("voice", "F1")
    assert seen == [] and "repet" in api.sent()[-1]["text"]


def test_a_voice_that_cannot_be_made_still_leaves_the_text_answer():
    api = FakeAPI()
    ch, _ = _voice_channel(api, speaker=lambda text: (_ for _ in ()).throw(RuntimeError("tts down")))
    ch.process("voice", "F1")
    assert api.sent()[-1]["text"] == "eco: abrí la calculadora"  # falls back to text
    assert not getattr(api, "uploads", [])


def test_pcm_becomes_a_telegram_voice_file():
    silence = b"\x00\x00" * 24000  # one second at 24 kHz
    ogg = tc.pcm_to_ogg(silence)
    assert ogg[:4] == b"OggS" and b"OpusHead" in ogg[:200]



# ── S6: permission asked on the phone ────────────────────────────────────────

import threading  # noqa: E402
import time  # noqa: E402


def _click(ch, api, verb="ok", sender=111, chat=111, wait=2.0):
    """Wait for the buttons, then press one as ``sender``; returns what happened."""
    end = time.time() + wait
    while time.time() < end:
        asks = [p for m, p in api.calls if m == "sendMessage" and "reply_markup" in p]
        if asks:
            data = asks[-1]["reply_markup"]["inline_keyboard"][0][0 if verb == "ok" else 1]["callback_data"]
            return ch.handle_update({"update_id": 9, "callback_query": {
                "id": "cq1", "data": data, "from": {"id": sender},
                "message": {"message_id": 1, "chat": {"id": chat, "type": "private"}}}})
        time.sleep(0.01)
    raise AssertionError("no buttons were sent")


def _ask_in_background(ch, question="[RIESGO MEDIO] Escribir un archivo\n\nTool: write\n¿Ejecutar?"):
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("answer", ch.ask_owner(question)))
    th.start()
    return th, box


@pytest.mark.parametrize("verb,expected", [("ok", True), ("no", False)])
def test_the_owner_answers_with_the_buttons(verb, expected):
    api = FakeAPI()
    ch = _channel(api)
    th, box = _ask_in_background(ch)
    assert _click(ch, api, verb) == ("approved" if expected else "denied")
    th.join(2)
    assert box["answer"] is expected
    ask = next(p for m, p in api.calls if m == "sendMessage" and "reply_markup" in p)
    assert ask["chat_id"] == 111 and "Escribir un archivo" in ask["text"]
    assert any(m == "editMessageText" for m, _ in api.calls)  # the buttons go away


def test_nobody_else_can_press_the_owners_buttons():
    api = FakeAPI()
    ch = _channel(api)
    ch.approval_timeout = 0.3
    th, box = _ask_in_background(ch)
    assert _click(ch, api, "ok", sender=999, chat=999) == "ignored"
    th.join(2)
    assert box["answer"] is False


def test_no_answer_in_time_is_a_no():
    api = FakeAPI()
    ch = _channel(api)
    ch.approval_timeout = 0.05
    assert ch.ask_owner("¿borrar?") is False
    assert not ch._pending


def test_a_button_works_only_once():
    api = FakeAPI()
    ch = _channel(api)
    th, box = _ask_in_background(ch)
    _click(ch, api, "ok")
    th.join(2)
    assert _click(ch, api, "ok") == "stale"


def test_if_the_buttons_cannot_be_sent_the_answer_is_no():
    ch = _channel(FakeAPI(fail=("sendMessage", "sendMessage: 400 bad")))
    assert ch.ask_owner("¿borrar?") is False


def test_the_gate_asks_the_owner_on_the_phone_and_not_the_desktop(monkeypatch):
    import core.permission_gate as pg
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"ask_user_enabled": True})
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    monkeypatch.setattr(pg, "_lab_vm_network", lambda params: None)
    gate = pg.PermissionGate()
    gate.set_ui_callback(lambda q: (_ for _ in ()).throw(AssertionError("desktop asked")))
    api = FakeAPI()
    ch = _channel(api)
    host = tc.RemoteHost(ask=ch.ask_owner)
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("r", gate.check("write", {"path": "x"}, ask=host.ask)))
    th.start()
    _click(ch, api, "ok")
    th.join(2)
    assert box["r"].allowed


def test_a_bad_button_does_not_spend_the_real_question():
    api = FakeAPI()
    ch = _channel(api)
    th, box = _ask_in_background(ch)
    end = time.time() + 2
    while not ch._pending and time.time() < end:
        time.sleep(0.01)
    token = next(iter(ch._pending))
    assert ch.handle_update({"update_id": 9, "callback_query": {
        "id": "cq0", "data": f"x:{token}", "from": {"id": 111},
        "message": {"message_id": 1, "chat": {"id": 111, "type": "private"}}}}) == "stale"
    assert _click(ch, api, "ok") == "approved"
    th.join(2)
    assert box["answer"] is True


def test_the_gate_asks_the_phone_even_when_the_desktop_session_is_trusted(monkeypatch):
    import core.permission_gate as pg
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"ask_user_enabled": True})
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    monkeypatch.setattr(pg, "_lab_vm_network", lambda params: None)
    gate = pg.PermissionGate()
    gate.trust_session("default")
    asked = []
    r = gate.check("write", {"path": "x"}, ask=lambda q: asked.append(q) or False)
    assert asked and not r.allowed
    assert gate.check("write", {"path": "x"}).allowed  # the desktop's own trust still works


def test_the_poll_thread_survives_an_unexpected_error(monkeypatch):
    ch = _channel()
    calls = []

    def boom(offset):
        calls.append(offset)
        if len(calls) == 1:
            raise ValueError("bad json")
        ch._stop.set()
        return offset

    monkeypatch.setattr(ch, "poll_once", boom)
    monkeypatch.setattr(ch._stop, "wait", lambda s=None: None)
    ch._poll_loop()
    assert len(calls) == 2


def test_the_old_bridge_stays_quiet_once_the_channel_is_paired(monkeypatch):
    import requests
    import core.telegram_bridge as tb
    tc.save_state(owner_user_id=111, owner_chat_id=111)
    monkeypatch.setattr(tb, "_read_cfg", lambda: {"telegram_enabled": True, "telegram_bot_token": TOKEN})
    polled = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: polled.append(a))
    br = tb.TelegramBridge(lambda t: None)
    monkeypatch.setattr(br._stop, "wait", lambda s=None: br._stop.set())
    br._loop()
    assert polled == []


def test_the_old_bridge_never_prints_the_token(monkeypatch, capsys):
    import requests
    import core.telegram_bridge as tb
    monkeypatch.setattr(tb, "_read_cfg", lambda: {"telegram_enabled": True, "telegram_bot_token": TOKEN})

    def fail(url, **k):
        raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    monkeypatch.setattr(requests, "get", fail)
    br = tb.TelegramBridge(lambda t: None)
    monkeypatch.setattr(br._stop, "wait", lambda s=None: br._stop.set())
    br._loop()
    out = capsys.readouterr().out
    assert "poll error" in out and TOKEN not in out


@pytest.mark.parametrize("text", [
    "enviame un Audio Eris", "intenta de nuevo, si me puedas enviar un Audio",
    "mandame una nota de voz", "respondeme con tu voz", "háblame por audio",
])
def test_asking_for_an_audio_in_text_gets_a_voice_note(text):
    api = FakeAPI()
    ch, _ = _voice_channel(api)
    ch.process("text", text)
    assert api.sent() == []  # only the voice note, no repeated text
    method, params, files = api.uploads[-1]
    assert method == "sendVoice" and files["voice"][1] == b"OggS" + f"eco: {text}".encode()


@pytest.mark.parametrize("text", ["hola", "el audio del video estaba mal", "subí el volumen del audio"])
def test_ordinary_text_gets_no_voice_note(text):
    api = FakeAPI()
    ch, _ = _voice_channel(api)
    ch.process("text", text)
    assert not getattr(api, "uploads", [])


def test_a_requested_audio_that_fails_is_admitted_in_the_chat():
    api = FakeAPI()
    ch, _ = _voice_channel(api, speaker=lambda text: (_ for _ in ()).throw(RuntimeError("tts down")))
    ch.process("text", "mandame un audio")
    texts = [m["text"] for m in api.sent()]
    assert any("no pude" in t.lower() for t in texts)
    assert texts[-1] == "eco: mandame un audio"  # the answer still arrives, in writing


def test_the_brain_knows_it_must_not_fake_sending_audio():
    note = tc._ADDITION.lower()
    assert "nota de voz" in note and "herramienta" in note


# ── Photos: ERIS looks at what the owner sends ──────────────────────────────

def _photo(caption=None, sender=111, chat=111):
    msg = {"photo": [{"file_id": "small", "width": 90}, {"file_id": "big", "width": 1280}],
           "from": {"id": sender}, "chat": {"id": chat, "type": "private"}}
    if caption is not None:
        msg["caption"] = caption
    return {"update_id": 7, "message": msg}


def _photo_channel(api, see=None, brain=None):
    seen = {}

    def _see(image, mime, question):
        seen.update(image=image, mime=mime, question=question)
        return "Un menú en inglés: Fried chicken 10 USD."
    ch = tc.TelegramChannel(api, brain=brain or (lambda text: f"eco: {text}"), who=OWNER,
                            log=lambda *_: None, see=see or _see)
    return ch, seen


def test_a_photo_from_the_owner_is_queued_with_its_caption():
    ch, _ = _photo_channel(FakeAPI())
    assert ch.handle_update(_photo("traducime esto")) == "queued"
    assert ch._inbox.get_nowait() == ("photo", ("big", "traducime esto", "image/jpeg"))


def test_an_image_sent_as_a_file_is_queued_too():
    ch, _ = _photo_channel(FakeAPI())
    update = {"update_id": 8, "message": {
        "document": {"file_id": "doc", "mime_type": "image/png", "file_size": 2000},
        "from": {"id": 111}, "chat": {"id": 111, "type": "private"}}}
    assert ch.handle_update(update) == "queued"
    assert ch._inbox.get_nowait() == ("photo", ("doc", "", "image/png"))


def test_a_strangers_photo_is_never_downloaded():
    api = FakeAPI()
    ch, seen = _photo_channel(api)
    assert ch.handle_update(_photo(sender=999, chat=999)) == "ignored"
    assert api.calls == [] and seen == {}


def test_eris_looks_at_the_photo_and_answers_with_what_she_saw():
    api, told = FakeAPI(), []
    ch, seen = _photo_channel(api, brain=lambda text: told.append(text) or "Dice pollo frito, 10 dólares.")
    ch.process("photo", ("big", "traducime esto", "image/jpeg"))
    assert seen["image"] == b"OggS-fake-voice" and seen["mime"] == "image/jpeg"
    assert "traducime esto" in seen["question"]
    assert "Fried chicken" in told[0] and "traducime esto" in told[0]
    assert api.sent()[-1]["text"] == "Dice pollo frito, 10 dólares."
    assert not getattr(api, "uploads", [])


def test_a_photo_without_a_caption_still_gets_an_answer():
    api, told = FakeAPI(), []
    ch, _ = _photo_channel(api, brain=lambda text: told.append(text) or "Veo un menú.")
    ch.process("photo", ("big", "", "image/jpeg"))
    assert "Fried chicken" in told[0] and api.sent()[-1]["text"] == "Veo un menú."


def test_a_caption_asking_for_an_audio_gets_a_voice_note():
    api = FakeAPI()
    ch, _ = _photo_channel(api)
    ch.speaker = lambda text: b"OggS" + text.encode()
    ch.process("photo", ("big", "leémelo en un audio", "image/jpeg"))
    assert api.sent() == [] and api.uploads[-1][0] == "sendVoice"


def test_when_she_cannot_see_the_photo_she_says_so_and_skips_the_brain():
    api, told = FakeAPI(), []

    def blind(image, mime, question):
        raise RuntimeError("ningún modelo de visión respondió")
    ch, _ = _photo_channel(api, see=blind, brain=lambda text: told.append(text) or "x")
    ch.process("photo", ("big", "", "image/jpeg"))
    assert told == [] and "No pude ver la foto" in api.sent()[-1]["text"]


def test_an_unsupported_message_lists_photos_too():
    api = FakeAPI()
    ch, _ = _photo_channel(api)
    sticker = {"update_id": 9, "message": {"sticker": {"file_id": "s"},
                                           "from": {"id": 111}, "chat": {"id": 111, "type": "private"}}}
    assert ch.handle_update(sticker) == "unsupported"
    assert "fotos" in api.sent()[-1]["text"]


def test_the_vision_request_carries_the_image_and_never_puts_the_key_in_the_url(monkeypatch):
    import base64
    from actions import video_analyzer
    sent = {}

    def fake_vision(parts):
        sent["parts"] = parts
        return "Un gato.", None
    monkeypatch.setattr(video_analyzer, "_gemini_vision", fake_vision)
    assert tc.see_image(b"\x89PNG", "image/png", "qué es") == "Un gato."
    image = [p for p in sent["parts"] if "inline_data" in p][0]["inline_data"]
    assert image == {"mime_type": "image/png", "data": base64.b64encode(b"\x89PNG").decode()}
    assert "qué es" in sent["parts"][0]["text"]
    monkeypatch.setattr(video_analyzer, "_gemini_vision", lambda parts: (None, "sin cuota"))
    with pytest.raises(RuntimeError, match="sin cuota"):
        tc.see_image(b"x", "image/jpeg", "")


def test_the_brain_knows_a_photo_was_already_seen():
    note = tc._ADDITION.lower()
    assert "foto" in note and "captura" in note


# ── A reply survives a Telegram hiccup ──────────────────────────────────────

class FlakyAPI(FakeAPI):
    def __init__(self, failures):
        super().__init__()
        self.failures = list(failures)

    def call(self, method, files=None, http_timeout=40, **params):
        if method == "sendMessage" and self.failures:
            self.calls.append(("failed", params))
            raise self.failures.pop(0)
        return super().call(method, files=files, http_timeout=http_timeout, **params)


def _flaky_channel(api):
    ch = _channel(api)
    ch._sleep = lambda s: None
    return ch


def test_a_reply_is_sent_again_after_a_telegram_server_error():
    api = FlakyAPI([tc.TelegramError("sendMessage: 502 Bad Gateway", code=502),
                    tc.TelegramError("sendMessage: network down")])
    _flaky_channel(api).send("Veo un gatito blanco.")
    assert [p["text"] for p in api.sent()] == ["Veo un gatito blanco."]


def test_a_reply_is_not_retried_forever():
    api = FlakyAPI([tc.TelegramError("x: 502 Bad Gateway", code=502)] * 5)
    _flaky_channel(api).send("hola")
    assert api.sent() == [] and len([c for c in api.calls if c[0] == "failed"]) == 3


def test_a_refused_message_is_not_retried():
    api = FlakyAPI([tc.TelegramError("sendMessage: 400 Bad Request", code=400)])
    _flaky_channel(api).send("hola")
    assert len([c for c in api.calls if c[0] == "failed"]) == 1 and api.sent() == []


def test_the_bot_api_keeps_the_telegram_error_code():
    class Resp:
        def json(self):
            return {"ok": False, "error_code": 502, "description": "Bad Gateway"}

    class Session:
        def post(self, *a, **k):
            return Resp()
    api = tc.BotAPI(TOKEN, session=Session())
    with pytest.raises(tc.TelegramError) as err:
        api.call("sendMessage", chat_id=1, text="x")
    assert err.value.code == 502
