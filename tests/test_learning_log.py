"""The learning log records each reply in the owner's chats and what happened after it."""
import json

import pytest

from core import learning_log


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(learning_log, "LOG_DIR", tmp_path / "learning")
    monkeypatch.setattr(learning_log, "_enabled_cache", (0.0, True))
    monkeypatch.setattr(learning_log, "_config", lambda: {})
    learning_log.reset()
    yield learning_log
    learning_log.reset()


def _events(log):
    path = log.LOG_DIR / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_reply_is_recorded_with_its_context_and_probability(log):
    did = log.decision("pc_text", user_text="qué hora es", reply_text="Son las tres.",
                       context={"provider": "gemini", "model": "gemini-x", "latency_ms": 812},
                       now=1_000_000.0)
    assert did
    [event] = _events(log)
    assert event["type"] == "decision"
    assert event["id"] == did
    assert event["channel"] == "pc_text"
    assert event["kind"] == "reply"
    assert event["probability"] == 1.0
    assert event["user_text"] == "qué hora es"
    assert event["reply_chars"] == len("Son las tres.")
    assert event["context"]["provider"] == "gemini"
    assert event["context"]["latency_ms"] == 812
    assert "hour" in event["context"] and "weekday" in event["context"]
    assert event["ts"] == 1_000_000.0


def test_secrets_are_hidden_before_anything_is_written(log):
    key = "AI" "zaSyA1234567890abcdefghijklmnopqrstuv"
    log.decision("telegram", user_text=f"mi clave es {key}", reply_text=f"Guardé {key}")
    raw = (log.LOG_DIR / "events.jsonl").read_text(encoding="utf-8")
    assert key not in raw


def test_channels_that_are_not_the_owner_are_never_recorded(log):
    assert log.decision("discord_server", user_text="hola", reply_text="hola") is None
    assert log.decision("discord_call", user_text="hola", reply_text="hola") is None
    assert not (log.LOG_DIR / "events.jsonl").exists()


def test_a_signal_is_linked_to_the_decision_it_judges(log):
    did = log.decision("cascade", user_text="contame algo", reply_text="Había una vez...")
    assert log.signal("barge_in", decision_id=did, detail="dijo para") is True
    events = _events(log)
    assert events[-1]["type"] == "signal"
    assert events[-1]["kind"] == "barge_in"
    assert events[-1]["decision_id"] == did


def test_a_signal_without_an_id_goes_to_the_last_reply_of_that_channel(log):
    first = log.decision("cascade", user_text="uno", reply_text="a")
    log.decision("pc_text", user_text="dos", reply_text="b")
    log.signal("stop_phrase", channel="cascade")
    assert _events(log)[-1]["decision_id"] == first


def test_an_unknown_signal_kind_is_refused(log):
    log.decision("pc_text", user_text="x", reply_text="y")
    assert log.signal("me_gusto", channel="pc_text") is False
    assert all(e["type"] == "decision" for e in _events(log))


def test_asking_the_same_thing_again_soon_marks_the_last_reply(log):
    first = log.decision("pc_text", user_text="abrí la calculadora por favor",
                         reply_text="Listo.", now=100.0)
    log.decision("pc_text", user_text="abrí la calculadora", reply_text="Ahora sí.", now=130.0)
    repeats = [e for e in _events(log) if e.get("kind") == "repeat"]
    assert len(repeats) == 1
    assert repeats[0]["decision_id"] == first


def test_asking_again_much_later_is_not_a_repeat(log):
    log.decision("pc_text", user_text="abrí la calculadora", reply_text="Listo.", now=100.0)
    log.decision("pc_text", user_text="abrí la calculadora", reply_text="Listo.", now=100.0 + 3600)
    assert not [e for e in _events(log) if e.get("kind") == "repeat"]


def test_a_correction_marks_the_last_reply(log):
    first = log.decision("telegram", user_text="cuál es la capital de Australia",
                         reply_text="Sídney.", now=100.0)
    log.decision("telegram", user_text="no, te equivocaste, es Canberra",
                 reply_text="Tenés razón.", now=140.0)
    corrections = [e for e in _events(log) if e.get("kind") == "correction"]
    assert [c["decision_id"] for c in corrections] == [first]


def test_a_plain_no_answer_is_not_a_correction(log):
    log.decision("pc_text", user_text="querés que lo guarde?", reply_text="¿Lo guardo?", now=1.0)
    log.decision("pc_text", user_text="no gracias", reply_text="Dale.", now=5.0)
    assert not [e for e in _events(log) if e.get("kind") == "correction"]


def test_turned_off_it_writes_nothing(log, monkeypatch):
    monkeypatch.setattr(log, "_config", lambda: {"learning_log_enabled": False})
    monkeypatch.setattr(log, "_enabled_cache", (0.0, True))
    assert log.decision("pc_text", user_text="hola", reply_text="hola") is None
    assert log.signal("tool_ok", channel="pc_text") is False
    assert not (log.LOG_DIR / "events.jsonl").exists()


def test_a_full_log_is_rotated_so_it_never_grows_without_bound(log, monkeypatch):
    monkeypatch.setattr(log, "MAX_BYTES", 400)
    for i in range(20):
        log.decision("pc_text", user_text=f"pregunta {i}", reply_text="respuesta " * 5)
    assert (log.LOG_DIR / "events.jsonl").stat().st_size <= 400 + 600
    assert (log.LOG_DIR / "events.1.jsonl").exists()
    assert not (log.LOG_DIR / "events.2.jsonl").exists()


def test_a_write_failure_never_reaches_the_caller(log, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(log, "_append", boom)
    assert log.decision("pc_text", user_text="hola", reply_text="hola") is None
    assert log.signal("tool_error", channel="pc_text") is False


def test_long_texts_are_shortened(log):
    log.decision("pc_text", user_text="a" * 5000, reply_text="b" * 5000)
    [event] = _events(log)
    assert len(event["user_text"]) <= log.TEXT_LIMIT
    assert len(event["reply_text"]) <= log.TEXT_LIMIT
    assert event["reply_chars"] == 5000


def test_read_events_reads_the_rotated_file_first_and_skips_broken_lines(log):
    log.LOG_DIR.mkdir(parents=True)
    (log.LOG_DIR / "events.1.jsonl").write_text('{"type": "decision", "id": "old"}\n', encoding="utf-8")
    (log.LOG_DIR / "events.jsonl").write_text('not json\n{"type": "decision", "id": "new"}\n',
                                              encoding="utf-8")
    assert [e["id"] for e in log.read_events()] == ["old", "new"]
