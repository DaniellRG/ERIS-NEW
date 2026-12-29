"""What the bar keeps: notes, files at hand, copied things and the month (core/bar_keep.py)."""
from datetime import date, datetime

import pytest

from actions import calendar_manager, task_manager
from core import bar_keep as keep, reminder_engine


def test_notes_are_one_sheet_that_grows_by_lines():
    assert keep.notes() == ""
    keep.write_notes("Pan\n")
    keep.add_note("  Leche ")
    keep.add_note("   ")
    assert keep.notes() == "Pan\nLeche"


def test_the_shelf_keeps_paths_newest_first_and_forgets_what_is_gone(tmp_path):
    one, two = tmp_path / "uno.txt", tmp_path / "dos.pdf"
    one.write_text("hola"), two.write_bytes(b"x" * 2048)
    assert keep.add_files([str(one), str(tmp_path / "no.txt")]) == 1
    keep.add_files([str(two), str(tmp_path)])
    keep.add_files([str(one)])  # again: it only moves to the front
    assert [f["name"] for f in keep.files()] == ["uno.txt", "dos.pdf", tmp_path.name]
    assert keep.files()[2]["folder"] and keep.size_said(keep.files()[1]["size"]) == "2 KB"
    two.unlink()
    assert len(keep.files()) == 2
    keep.drop_file(str(one))
    assert [f["name"] for f in keep.files()] == [tmp_path.name] and one.exists()  # only the path leaves
    keep.clear_files()
    assert keep.files() == []


def test_a_file_goes_to_the_phone_only_when_it_can(monkeypatch, tmp_path):
    from core import telegram_channel
    sent = []
    monkeypatch.setattr(telegram_channel, "send_file", lambda path: sent.append(path) or "Mandé")
    file = tmp_path / "a.txt"
    assert "No encuentro" in keep.to_phone(str(file)) and "carpeta" in keep.to_phone(str(tmp_path))
    file.write_text("x")
    assert keep.to_phone(str(file)) == "Mandé" and sent == [str(file)]
    monkeypatch.setattr(keep, "PHONE_MAX", 0)
    assert "49 MB" in keep.to_phone(str(file)) and len(sent) == 1


def test_telegram_sends_the_file_to_the_owner_alone(monkeypatch, tmp_path):
    from core import telegram_channel as tc
    calls = []

    class Api:
        def __init__(self, token): pass
        def call(self, method, files=None, http_timeout=0, **params):
            calls.append((method, files["document"][0], files["document"][1].read(), params))
    monkeypatch.setattr(tc, "BotAPI", Api)
    monkeypatch.setattr(tc, "_CHANNEL", None)
    monkeypatch.setattr(tc, "get_token", lambda: "t")
    monkeypatch.setattr(tc, "owner", lambda: None)
    file = tmp_path / "a.txt"
    file.write_text("hola")
    assert "vinculado" in tc.send_file(file) and not calls
    monkeypatch.setattr(tc, "owner", lambda: (1, 77))
    assert "Mandé a.txt" in tc.send_file(file)
    assert calls == [("sendDocument", "a.txt", b"hola", {"chat_id": 77})]


@pytest.mark.parametrize("text,kind", [("#7a1fa2", "color"), ("https://eris.dev/a?b=1", "link"), ("def f(x):\n    return x", "code"),
                                       ("Comprar pan; y leche", "text"), ("mirá https://a.com", "text"), ("const a = 1;", "code")])
def test_what_is_copied_gets_its_kind(text, kind):
    assert keep.kind_of(text) == kind


def test_copied_things_come_newest_first_once_each_and_without_keys():
    clips = keep.clips()
    for text in ("uno", "dos", "uno"):
        assert clips.add_text(text)
    assert [i["text"] for i in clips.items()] == ["uno", "dos"]
    assert not clips.add_text("sk-" + "proj-" + "a1B2c3D4e5F6g7H8" * 3) and not clips.add_text("  \n")
    assert clips.add_picture(b"png") and not clips.add_picture(b"png")
    assert [i["kind"] for i in clips.items()] == ["image", "text", "text"]
    assert [i["text"] for i in clips.items(words="DO")] == ["dos"] and len(clips.items("image")) == 1


def test_only_what_is_pinned_outlives_her_and_the_limits():
    clips = keep.clips()
    clips.add_text("fijo")
    clips.pin(clips.items()[0]["id"])
    for n in range(60):
        clips.add_text(f"cosa {n}")
    assert len(clips.items()) == clips.KEEP + 1 and clips.items("pinned")[0]["text"] == "fijo"
    assert [i["text"] for i in keep.Clips().items()] == ["fijo"]
    clips.clear()
    assert [i["text"] for i in clips.items()] == ["fijo"]
    clips.drop(clips.items()[0]["id"])
    assert keep.Clips().items() == []


@pytest.mark.parametrize("said,parts", [
    ("15:00 dentista", ("dentista", "15:00")), ("dentista a las 15", ("dentista", "15:00")), ("cena a las 9.30", ("cena", "09:30")),
    ("20hs fútbol", ("fútbol", "20:00")), ("Cumple de Ana", ("Cumple de Ana", "")), ("comprar 2 kilos", ("comprar 2 kilos", "")),
    ("pagar 3.50", ("pagar 3.50", "")), ("99:99 nada", ("99:99 nada", ""))])
def test_the_hour_is_found_wherever_it_is_written(said, parts):
    assert keep.split_hour(said) == parts


@pytest.fixture
def month(monkeypatch, tmp_path):
    monkeypatch.setattr(calendar_manager, "_CALENDAR_FILE", tmp_path / "cal.json")
    monkeypatch.setattr(calendar_manager, "_REMINDERS_FILE", tmp_path / "cal.json")
    monkeypatch.setattr(task_manager, "_TASKS_FILE", tmp_path / "tasks.json")
    told = []
    monkeypatch.setattr(reminder_engine, "active", lambda: [{"id": 4, "text": "Dentista", "trigger_at": "2026-12-30T15:00:00"}])
    monkeypatch.setattr(reminder_engine, "add", lambda text, when: told.append((text, when)) or "Listo")
    monkeypatch.setattr(reminder_engine, "change", lambda ident, what: told.append((ident, what)))
    return told


def test_the_month_joins_reminders_events_and_tasks(month):
    now = datetime(2026, 12, 28, 12, 0)
    keep.add_to_day("2026-12-30", "Cumple de Ana", now)
    keep.add_to_day("2026-12-28", "9:00 llamé al taller", now)  # an hour that passed is only written down
    assert keep.add_to_day("2026-12-31", "21:00 cena", now) == "Listo" and month == [("cena", "2026-12-31 21:00")]
    assert keep.add_to_day("2026-12-31", "   ", now) == ""
    task_manager.task_manager({"action": "add", "title": "Entregar", "deadline": "2026-12-31"})
    calendar_manager.calendar_add({"title": "Viaje", "datetime": "2027-02-01 10:00"})
    found = keep.agenda(date(2026, 12, 1), date(2026, 12, 31))
    assert [(e["source"], e["day"][-2:], e["hour"], e["title"]) for e in found] == [
        ("event", "28", "09:00", "llamé al taller"), ("event", "30", "", "Cumple de Ana"), ("reminder", "30", "15:00", "Dentista"),
        ("task", "31", "", "Entregar")]
    for entry in found:
        keep.drop_from_day(entry["source"], entry["id"])
    assert month[-1] == (4, "remove") and [e["source"] for e in keep.agenda(date(2026, 12, 1), date(2026, 12, 31))] == ["reminder"]


def test_her_list_of_events_does_not_break_with_the_ones_of_the_bar(month):
    keep.add_to_day("2030-01-02", "Cumple de Ana")
    assert calendar_manager.calendar_list() == "No tenés eventos agendados." and "Cumple" in calendar_manager.calendar_manager({"action": "list"})


def test_a_damaged_calendar_is_kept_aside_not_written_over(month, tmp_path):
    (tmp_path / "cal.json").write_text('[{"id": "a"', encoding="utf-8")
    keep.add_to_day("2030-01-02", "Cumple")
    assert (tmp_path / "cal.broken").exists() and len(calendar_manager._load_events()) == 1


def test_a_month_is_six_weeks_from_a_monday():
    days = keep.month_days(2026, 12)
    assert len(days) == 42 and days[0] == date(2026, 11, 30) and days[1] == date(2026, 12, 1)
