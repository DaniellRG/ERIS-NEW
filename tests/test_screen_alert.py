"""'Avisame cuando…': ERIS watches the screen until a condition holds, then tells the owner."""
import threading
import time

import pytest

from core import screen_alert as sa


class Screen:
    """A fake screen: each grab returns the current frame (thumb, jpeg)."""

    def __init__(self, frame="downloading"):
        self.frame = frame
        self.grabs = 0

    def __call__(self):
        self.grabs += 1
        shade = 0 if self.frame == "downloading" else 255
        thumb = bytes([shade]) * (sa.THUMB[0] * sa.THUMB[1])
        return thumb, f"jpeg-of-{self.frame}"


class Judge:
    """A fake vision model: the condition holds once the frame says so."""

    def __init__(self, met_on="done", fail=False):
        self.met_on, self.fail = met_on, fail
        self.asked = []

    def __call__(self, condition, jpeg):
        self.asked.append(jpeg)
        if self.fail:
            return None, "Ollama no responde"
        return jpeg.endswith(self.met_on), f"veo {jpeg}"


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(sa, "MIN_INTERVAL", 0.01)
    monkeypatch.setattr(sa, "CONFIRM_DELAY", 0.01)
    monkeypatch.setattr(sa, "FORCE_CHECK_S", 3600)
    told = []
    monkeypatch.setattr(sa, "_notify", lambda text: told.append(text))
    yield told
    sa.cancel("all")


def _wait(pred, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_she_tells_him_once_when_the_condition_holds_and_the_watch_ends(fast):
    screen, judge = Screen(), Judge()
    watch = sa.start("termine la descarga", interval=0.02, grab=screen, judge=judge)
    assert watch["status"] == "watching"
    time.sleep(0.1)
    assert fast == []
    screen.frame = "done"
    assert _wait(lambda: fast)
    time.sleep(0.1)
    assert len(fast) == 1
    assert "termine la descarga" in fast[0]
    assert sa.list_watches() == []


def test_an_unchanged_screen_is_not_sent_to_the_model_again(fast):
    screen, judge = Screen(), Judge()
    sa.start("termine la descarga", interval=0.02, grab=screen, judge=judge)
    assert _wait(lambda: screen.grabs >= 5)
    assert len(judge.asked) == 1  # only the first look


def test_a_yes_is_confirmed_by_a_second_look_before_telling_him(fast):
    screen = Screen("done")
    answers = iter([True, False, False, False, False, False, False, False])

    def flaky(condition, jpeg):
        return next(answers, False), "?"
    sa.start("aparezca el botón", interval=0.02, grab=screen, judge=flaky)
    time.sleep(0.2)
    assert fast == []  # one lucky yes is not enough


def test_she_gives_up_after_the_time_limit_and_says_so(fast, monkeypatch):
    monkeypatch.setattr(sa, "MINUTE", 0.05)  # one "minute" lasts 50 ms here
    sa.start("termine la descarga", interval=0.02, minutes=1, grab=Screen(), judge=Judge())
    assert _wait(lambda: fast)
    assert "dejé de mirar" in fast[0].lower()
    assert sa.list_watches() == []


def test_a_model_that_keeps_failing_stops_the_watch_and_she_says_why(fast):
    screen = Screen()
    sa.start("termine la descarga", interval=0.02, grab=screen, judge=Judge(fail=True))
    assert _wait(lambda: fast)
    assert "Ollama no responde" in fast[0]
    assert sa.list_watches() == []


def test_a_screenshot_failure_never_crashes_the_watch(fast):
    calls = []

    def broken():
        calls.append(1)
        raise OSError("no screen")
    sa.start("termine la descarga", interval=0.02, grab=broken, judge=Judge())
    assert _wait(lambda: fast)
    assert "pantalla" in fast[0]


def test_watches_can_be_listed_and_cancelled(fast):
    a = sa.start("termine la descarga", interval=5, grab=Screen(), judge=Judge())
    b = sa.start("se cierre el juego", interval=5, grab=Screen(), judge=Judge())
    ids = {w["id"] for w in sa.list_watches()}
    assert ids == {a["id"], b["id"]}
    assert sa.cancel(a["id"]) is True
    assert [w["id"] for w in sa.list_watches()] == [b["id"]]
    assert sa.cancel("nope") is False
    assert sa.cancel("all") is True
    assert sa.list_watches() == []
    assert fast == []  # cancelling is silent


def test_at_most_a_few_watches_run_at_once(fast, monkeypatch):
    monkeypatch.setattr(sa, "MAX_WATCHES", 2)
    sa.start("uno", interval=5, grab=Screen(), judge=Judge())
    sa.start("dos", interval=5, grab=Screen(), judge=Judge())
    third = sa.start("tres", interval=5, grab=Screen(), judge=Judge())
    assert third["status"] == "refused"
    assert len(sa.list_watches()) == 2


def test_limits_are_clamped(fast):
    w = sa.start("algo", interval=0.0001, minutes=10_000, grab=Screen(), judge=Judge())
    assert w["interval"] >= sa.MIN_INTERVAL
    assert w["minutes"] == sa.MAX_MINUTES


def test_an_empty_condition_is_refused(fast):
    assert sa.start("  ", grab=Screen(), judge=Judge())["status"] == "refused"


def test_the_vision_answer_is_parsed_from_json_or_plain_words():
    assert sa.parse_answer('{"cumple": true, "detalle": "la barra llegó al 100%"}') == (
        True, "la barra llegó al 100%")
    assert sa.parse_answer('```json\n{"cumple": false, "detalle": "va por 40%"}\n```') == (
        False, "va por 40%")
    assert sa.parse_answer("Sí, ya terminó.")[0] is None  # not JSON: no guess


def test_judge_screen_asks_the_local_model_and_never_gemini(monkeypatch):
    from core import local_vision
    seen = {}

    def ask(parts, json_mode=False):
        seen["parts"], seen["json"] = parts, json_mode
        return '{"cumple": true, "detalle": "terminó"}', None
    monkeypatch.setattr(local_vision, "ask", ask)
    assert sa.judge_screen("termine la descarga", "QUJD") == (True, "terminó")
    assert seen["json"] is True
    assert any("termine la descarga" in p.get("text", "") for p in seen["parts"])
    assert any(p.get("inline_data", {}).get("data") == "QUJD" for p in seen["parts"])


def test_the_tool_starts_lists_and_cancels(fast, monkeypatch):
    from actions import screen_alert as tool
    monkeypatch.setattr(sa, "grab_screen", Screen())
    monkeypatch.setattr(sa, "judge_screen", Judge())
    out = tool.screen_alert({"action": "start", "condition": "termine la descarga",
                             "interval_seconds": 30, "max_minutes": 20})
    assert "termine la descarga" in out and "30 s" in out and "20 min" in out
    listed = tool.screen_alert({"action": "list"})
    assert "termine la descarga" in listed
    wid = sa.list_watches()[0]["id"]
    assert "Dejé de mirar" in tool.screen_alert({"action": "cancel", "id": wid})
    assert "No estoy mirando" in tool.screen_alert({"action": "list"})
    assert "Decime qué" in tool.screen_alert({"action": "start", "condition": ""})


def test_the_tool_is_registered_declared_and_always_offered():
    from core import gemini_text_chat
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    assert "screen_alert" in get_all_tool_names()
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "screen_alert")
    assert "avisame cuando" in decl["description"].lower()
    assert "screen_alert" in gemini_text_chat._CORE_TOOLS


def test_notify_speaks_logs_and_texts_him_when_he_is_away(monkeypatch):
    said, texted = [], []
    sa.set_notifier(lambda text: said.append(text))
    from core import presence, telegram_channel
    monkeypatch.setattr(presence, "system_idle_seconds", lambda: 900.0)
    monkeypatch.setattr(telegram_channel, "notify", lambda text: texted.append(text) or "ok")
    try:
        sa._notify("¡Terminó la descarga!")
    finally:
        sa.set_notifier(None)
    assert said == ["¡Terminó la descarga!"]
    assert texted == ["¡Terminó la descarga!"]


def test_notify_does_not_text_him_while_he_is_at_the_pc(monkeypatch):
    texted = []
    sa.set_notifier(lambda text: None)
    from core import presence, telegram_channel
    monkeypatch.setattr(presence, "system_idle_seconds", lambda: 5.0)
    monkeypatch.setattr(telegram_channel, "notify", lambda text: texted.append(text) or "ok")
    try:
        sa._notify("¡Terminó!")
    finally:
        sa.set_notifier(None)
    assert texted == []
