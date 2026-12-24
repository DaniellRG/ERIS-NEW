"""The evaluation harness turns the learning log into labeled examples and rates."""
import subprocess
import sys
import time
from pathlib import Path

import pytest

from core import learning_eval, learning_log

DAY = 86_400.0
T0 = time.mktime((2026, 12, 1, 12, 0, 0, 0, 0, -1))  # noon, local time


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(learning_log, "LOG_DIR", tmp_path / "learning")
    monkeypatch.setattr(learning_log, "_enabled_cache", (float("inf"), True))
    learning_log.reset()
    return learning_log


def _week(log):
    """Three days of synthetic turns: one cut reply, one repeat, one unanswered line."""
    ids = []
    ids.append(log.decision("cascade", user_text="contame del clima", reply_text="Hoy..." * 40,
                            now=T0))
    log.signal("barge_in", channel="cascade", value=3.1, now=T0 + 5)
    ids.append(log.decision("cascade", user_text="qué hora es", reply_text="Las doce.",
                            now=T0 + 600))
    ids.append(log.decision("pc_text", user_text="abrí la calculadora", reply_text="Listo.",
                            now=T0 + DAY))
    log.signal("tool_error", channel="pc_text", detail="open_app", now=T0 + DAY + 1)
    ids.append(log.decision("pc_text", user_text="abrí la calculadora", reply_text="Ahora sí.",
                            now=T0 + DAY + 30))
    log.signal("tool_ok", channel="pc_text", detail="open_app", now=T0 + DAY + 31)
    ids.append(log.decision("presence", kind="spontaneous", reply_text="¿Un mate?",
                            now=T0 + 2 * DAY))
    log.signal("small_talk_unanswered", channel="presence", now=T0 + 2 * DAY + 400)
    ids.append(log.decision("presence", kind="spontaneous", reply_text="¿Cómo va?",
                            now=T0 + 2 * DAY + 4000))
    log.signal("small_talk_answered", channel="presence", now=T0 + 2 * DAY + 4010)
    return ids


def test_each_decision_becomes_one_example_with_its_signals_and_label(log):
    ids = _week(log)
    examples = learning_eval.examples(log.read_events())
    assert [e["id"] for e in examples] == ids
    by_id = {e["id"]: e for e in examples}
    assert by_id[ids[0]]["signals"] == ["barge_in"] and by_id[ids[0]]["friction"] is True
    assert by_id[ids[1]]["signals"] == [] and by_id[ids[1]]["friction"] is False
    assert by_id[ids[2]]["signals"] == ["tool_error", "repeat"]
    assert by_id[ids[2]]["friction"] is True
    assert by_id[ids[4]]["friction"] is True  # unanswered small talk
    assert by_id[ids[5]]["friction"] is False
    assert by_id[ids[0]]["day"] == "2026-12-01"


def test_signals_without_a_known_decision_are_left_out(log):
    log.signal("permission_denied", detail="shell_session", now=T0)
    assert learning_eval.examples(log.read_events()) == []


def test_daily_counts_list_decisions_and_each_signal(log):
    _week(log)
    counts = learning_eval.daily_counts(log.read_events())
    assert counts["2026-12-01"] == {"decisions": 2, "barge_in": 1}
    assert counts["2026-12-02"] == {"decisions": 2, "tool_error": 1, "repeat": 1, "tool_ok": 1}
    assert counts["2026-12-03"]["small_talk_unanswered"] == 1


def test_rates_are_per_opportunity_not_absolute_counts(log):
    _week(log)
    rates = learning_eval.rates(log.read_events())
    assert rates["cut_per_spoken_reply"] == {"count": 1, "opportunities": 2, "rate": 0.5}
    assert rates["repeat_per_reply"] == {"count": 1, "opportunities": 4, "rate": 0.25}
    assert rates["unanswered_per_spontaneous_line"]["rate"] == 0.5
    assert rates["tool_error_per_tool_run"]["rate"] == 0.5


def test_a_rate_with_no_opportunity_is_none(log):
    rates = learning_eval.rates([])
    assert rates["cut_per_spoken_reply"] == {"count": 0, "opportunities": 0, "rate": None}


def test_held_out_days_are_whole_days_never_mixed(log):
    _week(log)
    examples = learning_eval.examples(log.read_events())
    train, test = learning_eval.split_by_day(examples, holdout_days=1)
    assert {e["day"] for e in test} == {"2026-12-03"}
    assert {e["day"] for e in train} == {"2026-12-01", "2026-12-02"}
    assert len(train) + len(test) == len(examples)


def test_the_report_script_prints_counts_and_rates(log, tmp_path):
    _week(log)
    script = Path(__file__).resolve().parent.parent / "scripts" / "learning_report.py"
    out = subprocess.run([sys.executable, str(script), "--dir", str(log.LOG_DIR)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    assert "decisions: 6" in out.stdout
    assert "cut_per_spoken_reply: 1/2 (50%)" in out.stdout
    assert "2026-12-02" in out.stdout


def test_the_report_script_says_when_there_is_no_log(tmp_path):
    script = Path(__file__).resolve().parent.parent / "scripts" / "learning_report.py"
    out = subprocess.run([sys.executable, str(script), "--dir", str(tmp_path / "none")],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0
    assert "No learning events yet" in out.stdout
