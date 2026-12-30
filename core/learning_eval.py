"""Judge the learning log: labeled examples, daily counts and rates per opportunity.

This is the evaluator the learning models are measured with (phase 0 of
odd/tasks/eris-neural-brain.md). It only reads the log. Rates are counted per
opportunity (cuts per spoken reply, not cuts per day), so speaking less never
looks like an improvement by itself; held-out data is always whole days.
"""
from __future__ import annotations

import time
from typing import Iterable, Optional

# signals that say a decision went badly for the owner
FRICTION = frozenset({"barge_in", "stop_phrase", "repeat", "correction",
                      "small_talk_unanswered"})


def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(float(ts)))


def examples(events: Iterable[dict]) -> list:
    """One example per decision, in log order, with the signals linked to it."""
    decisions, order, late = {}, [], []
    for event in events:
        if event.get("type") == "decision" and event.get("id"):
            example = dict(event)
            example["signals"] = []
            example["day"] = _day(event.get("ts", 0))
            decisions[event["id"]] = example
            order.append(event["id"])
        elif event.get("type") == "signal":
            late.append(event)
    for sig in late:  # a tool signal is written before its turn's decision
        target = decisions.get(sig.get("decision_id"))
        if target is not None:
            target["signals"].append(sig.get("kind"))
    out = []
    for did in order:
        example = decisions[did]
        example["friction"] = any(kind in FRICTION for kind in example["signals"])
        out.append(example)
    return out


def daily_counts(events: Iterable[dict]) -> dict:
    """{day: {"decisions": n, <signal kind>: n}}, each event counted on its own day."""
    counts: dict = {}
    for event in events:
        day = counts.setdefault(_day(event.get("ts", 0)), {})
        key = "decisions" if event.get("type") == "decision" else event.get("kind")
        if key:
            day[key] = day.get(key, 0) + 1
    return counts


def _rate(count: int, opportunities: int) -> dict:
    return {"count": count, "opportunities": opportunities,
            "rate": (count / opportunities) if opportunities else None}


def rates(events: Iterable[dict]) -> dict:
    """Each friction rate over the decisions that could have caused it."""
    spoken = replies = spontaneous = 0
    signals: dict = {}
    for event in events:
        if event.get("type") == "decision":
            if event.get("kind") == "spontaneous":
                spontaneous += 1
            elif event.get("kind") == "reply":
                replies += 1
                spoken += event.get("channel") == "cascade"
        elif event.get("type") == "signal":
            signals[event.get("kind")] = signals.get(event.get("kind"), 0) + 1
    get = signals.get
    return {
        "cut_per_spoken_reply": _rate(get("barge_in", 0) + get("stop_phrase", 0), spoken),
        "repeat_per_reply": _rate(get("repeat", 0), replies),
        "correction_per_reply": _rate(get("correction", 0), replies),
        "unanswered_per_spontaneous_line": _rate(get("small_talk_unanswered", 0), spontaneous),
        "tool_error_per_tool_run": _rate(get("tool_error", 0),
                                         get("tool_ok", 0) + get("tool_error", 0)),
        "denied_per_permission_asked": _rate(
            get("permission_denied", 0),
            get("permission_approved", 0) + get("permission_denied", 0)),
    }


def split_by_day(items: list, holdout_days: int = 2) -> tuple:
    """(train, test): the last ``holdout_days`` calendar days are held out whole."""
    days = sorted({e["day"] for e in items})
    held = set(days[-holdout_days:]) if holdout_days > 0 else set()
    train = [e for e in items if e["day"] not in held]
    test = [e for e in items if e["day"] in held]
    return train, test


def report(events: Iterable[dict], days: Optional[int] = None) -> str:
    """Plain text summary: totals, rates and the last ``days`` days."""
    events = list(events)
    if not events:
        return "No learning events yet."
    total = sum(1 for e in events if e.get("type") == "decision")
    lines = [f"decisions: {total}", f"signals: {len(events) - total}", "", "rates:"]
    for name, value in rates(events).items():
        if value["opportunities"]:
            lines.append(f"  {name}: {value['count']}/{value['opportunities']} "
                         f"({value['rate']:.0%})")
        else:
            lines.append(f"  {name}: no opportunity yet")
    lines += ["", "per day:"]
    per_day = sorted(daily_counts(events).items())
    for day, counts in per_day[-days:] if days else per_day:
        lines.append(f"  {day}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return "\n".join(lines)
