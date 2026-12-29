"""What Eris's bar shows and does, without its window (core/bar_desk.py)."""
import json
import threading
import time
from datetime import datetime

import pytest

from core import bar_desk as bd
from core.now_playing import Track

SONG = Track("Nightcall", "Kavinsky", "Spotify", True, 10, 200, "spotify", "music")
VIDEO = Track("Un tutorial", "", "Chrome", True, 10, 900, "chrome", "video")


@pytest.fixture
def playing(monkeypatch):
    from core import music_watch
    now = []
    monkeypatch.setattr(music_watch, "tracks", lambda: list(now))
    monkeypatch.setattr(music_watch, "is_music", lambda t: t.kind == "music")
    monkeypatch.setattr(bd, "_last", "")
    return now


def paused(track):
    from dataclasses import replace
    return replace(track, playing=False)


def test_a_song_comes_before_a_video_and_what_he_paused_stays_to_go_on(playing):
    assert bd.track() is None
    playing[:] = [VIDEO, SONG]
    assert bd.track() is SONG
    playing[:] = [paused(VIDEO), paused(SONG)]
    assert bd.track().title == "Nightcall"
    playing[:] = [VIDEO, paused(SONG)]
    assert bd.track() is VIDEO
    playing[:] = [paused(SONG), paused(VIDEO)]  # he has just paused the video: the button must be there to go on
    assert bd.track().title == "Un tutorial"


def test_a_button_of_the_bar_answers_with_what_is_true_after_it(playing, monkeypatch):
    from core import music_watch, now_playing, pc_music
    did = []
    monkeypatch.setattr(pc_music, "press", lambda name, source: did.append((name, source)) or "No pude.")
    monkeypatch.setattr(now_playing, "seek", lambda seconds, source: did.append((seconds, source)) or source == "chrome")
    monkeypatch.setattr(music_watch, "refresh", lambda: did.append("looked"))
    assert bd.press("pause", "chrome") == "No pude." and did == [("pause", "chrome"), "looked"]
    assert bd.seek(90, "chrome") == "" and "no me dejó" in bd.seek(90, "raro") and did[-1] == "looked"


def test_the_little_player_stays_away_while_the_bar_shows_the_music(monkeypatch):
    from core import music_watch
    shown = []

    class Card:
        def show(self, track, picture): shown.append(track.title)
        def hide(self): shown.append("hidden")
    monkeypatch.setattr(music_watch.now_playing, "look", lambda: [SONG])
    monkeypatch.setattr(music_watch.now_playing, "cover", lambda source: b"x")
    monkeypatch.setattr(music_watch, "_full_screen", lambda: False)
    monkeypatch.setattr(music_watch, "_config", lambda: {"floating_visual": "bar"})
    watch = music_watch.MusicWatch(Card())
    watch.tick()
    assert shown == []
    monkeypatch.setattr(music_watch, "_config", lambda: {"floating_visual": "orb"})
    watch.tick()
    assert shown == ["Nightcall"]


def weather(code="116"):
    return json.dumps({"current_condition": [{"temp_C": "22", "weatherCode": code, "lang_es": [{"value": "parcialmente nublado "}]}],
                       "weather": [{"maxtempC": "26", "mintempC": "15"}],
                       "nearest_area": [{"areaName": [{"value": "Quito"}]}]}).encode()


@pytest.mark.parametrize("code,sky", [("113", "sun"), ("116", "cloud_sun"), ("122", "cloud"), ("296", "rain"), ("389", "storm"),
                                      ("338", "snow"), ("248", "fog")])
def test_the_weather_is_read_with_its_picture(code, sky):
    found = bd.read_weather(weather(code))
    assert found == {"now": 22, "high": 26, "low": 15, "words": "Parcialmente nublado", "sky": sky, "city": "Quito"}
    assert bd.read_weather(b'{"data":' + weather(code) + b"}", "Mi ciudad")["city"] == "Mi ciudad"


def test_the_weather_is_asked_rarely_and_a_failure_waits_too(monkeypatch):
    now, asked, answers = [0.0], [], [OSError("no net"), weather(), weather("113")]

    def ask(city):
        asked.append(city)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(bd, "_ask_weather", ask)
    monkeypatch.setattr(bd, "config", lambda: {"openweather_city": "Quito"})
    desk = bd.Desk(lambda facts: None, clock=lambda: now[0])
    assert desk._safe(desk._sky_now) is None and desk._safe(desk._sky_now) is None and asked == ["Quito"]
    now[0] = bd.WEATHER_AGAIN + 1
    assert desk._sky_now()["sky"] == "cloud_sun"
    now[0] += bd.WEATHER_FOR - 1
    assert desk._sky_now()["sky"] == "cloud_sun" and len(asked) == 2
    now[0] += 2
    assert desk._sky_now()["sky"] == "sun"


def test_the_next_reminder_is_the_soonest_that_did_not_pass(monkeypatch):
    from core import reminder_engine
    now = datetime(2026, 12, 28, 19, 0)
    monkeypatch.setattr(reminder_engine, "active", lambda: [
        {"text": "gimnasio", "trigger_at": "2026-12-30T08:00:00"}, {"text": "la ropa", "trigger_at": "2026-12-28T21:30:00"},
        {"text": "vieja", "trigger_at": "2026-12-27T21:30:00"}, {"text": "rota"}])
    assert bd.next_reminder(now) == {"text": "la ropa", "when": "Hoy 21:30", "more": 1}
    monkeypatch.setattr(reminder_engine, "active", lambda: [])
    assert bd.next_reminder(now) is None


@pytest.mark.parametrize("at,said", [((2026, 12, 29, 8, 5), "Mañana 08:05"), ((2026, 12, 31, 9, 0), "Jueves 09:00"),
                                     ((2027, 1, 20, 9, 0), "20/01 09:00")])
def test_a_day_is_said_the_way_people_say_it(at, said):
    assert bd.when_said(datetime(*at), datetime(2026, 12, 28, 19, 0)) == said


@pytest.fixture
def his_tasks(monkeypatch, tmp_path):
    from actions import task_manager
    monkeypatch.setattr(task_manager, "_TASKS_FILE", tmp_path / "tasks.json")
    return task_manager


def test_his_tasks_are_the_ones_eris_keeps(his_tasks):
    his_tasks.task_manager({"action": "add", "title": "Llamar al taller"})  # what she does when he tells her
    bd.add_task("  Comprar   pan ")
    bd.add_task("   ")
    first, second = bd.tasks()
    assert [first["title"], second["title"]] == ["Llamar al taller", "Comprar pan"]
    bd.mark_task(first["id"], True)
    assert [(t["title"], t["done"]) for t in bd.tasks()] == [("Comprar pan", False), ("Llamar al taller", True)]
    bd.mark_task(first["id"], False)
    assert not any(t["done"] for t in bd.tasks())
    bd.mark_task(second["id"], True)
    bd.clear_done()
    assert [t["title"] for t in bd.tasks()] == ["Llamar al taller"]


def test_a_damaged_task_list_is_kept_aside_not_written_over(his_tasks, tmp_path):
    (tmp_path / "tasks.json").write_text('[{"id": "t-1", "tit', encoding="utf-8")
    bd.add_task("Nueva")
    assert [t["title"] for t in bd.tasks()] == ["Nueva"]
    assert "t-1" in (tmp_path / "tasks.broken").read_text(encoding="utf-8")


def test_the_focus_round_says_what_is_left(monkeypatch):
    from core import focus_mode
    now = datetime(2026, 12, 28, 19, 0).timestamp()
    monkeypatch.setattr(focus_mode, "rounds_since", lambda day: [{"finished": True}, {"finished": False}] if day == "2026-12-28" else [])
    monkeypatch.setattr(focus_mode, "current", lambda: None)
    assert bd.focus(now) == {"on": False, "done": 1}
    monkeypatch.setattr(focus_mode, "current", lambda: {"topic": "tesis", "work": 25, "rest": 5, "rounds": 4, "round": 2, "phase": "work",
                                                        "began": now - 600, "until": now + 900})
    found = bd.focus(now)
    assert (found["on"], found["left"], found["whole"], found["round"], found["topic"]) == (True, 900, 1500, 2, "tesis")


def test_one_part_that_fails_does_not_empty_the_bar(monkeypatch):
    def broken():
        raise OSError("busy")
    monkeypatch.setattr(bd, "track", broken)
    monkeypatch.setattr(bd, "tasks", broken)
    monkeypatch.setattr(bd, "focus", lambda: {"on": False, "done": 3})
    monkeypatch.setattr(bd, "next_reminder", lambda: None)
    monkeypatch.setattr(bd, "_full_screen", lambda: False)
    desk = bd.Desk(lambda facts: None)
    assert "tasks" not in desk.facts()  # closed: only what the pill shows
    desk.open = True
    found = desk.facts()
    assert found["track"] is None and found["tasks"] == [] and found["focus"]["done"] == 3 and found["weather"] is None


def test_the_desk_tells_until_it_is_stopped_and_starts_again(monkeypatch):
    monkeypatch.setattr(bd.Desk, "facts", lambda self: {"n": 1})
    told = threading.Event()
    desk = bd.Desk(lambda facts: told.set())
    for _ in range(2):
        told.clear()
        desk.start()
        assert told.wait(3)
        desk.stop()
        desk._thread.join(3)
        assert not desk._thread.is_alive()


def test_an_order_that_fails_does_not_reach_the_window(capsys):
    desk = bd.Desk(lambda facts: None)

    def order():
        raise OSError("no")
    desk.do(order)
    end = time.time() + 3
    while not desk._wake.is_set() and time.time() < end:
        time.sleep(0.01)
    assert "[BARRA] order: OSError" in capsys.readouterr().out


# ── the pages of the open bar ──

def test_each_page_brings_only_its_own_things(monkeypatch):
    asked = []
    for name in ("volume", "programs", "brightness", "load", "apps"):
        monkeypatch.setattr(bd.bar_pc, name, lambda name=name: asked.append(name) or [])
    monkeypatch.setattr(bd.bar_pc, "in_use", lambda what: [])
    desk = bd.Desk(lambda facts: None)
    assert "files" not in desk.facts()
    desk.open = True
    for page, own in (("home", []), ("controls", ["volume", "programs", "brightness", "load"]), ("apps", ["apps"]), ("clipboard", [])):
        desk.page, asked[:] = page, []
        assert "tasks" in desk.facts() and asked == own
    desk.page, asked[:] = "controls", []
    desk.facts()
    assert "brightness" not in asked  # the screen is slow: once every ten seconds


def test_a_slider_that_is_dragged_only_sends_the_last_value():
    import threading
    desk, free, told = bd.Desk(lambda facts: None), threading.Event(), []

    def volume(level):
        told.append(level)
        free.wait(2)
    desk.do_last(volume, 1)
    end = time.time() + 2
    while not told and time.time() < end:
        time.sleep(0.005)
    for level in (2, 3, 4):
        desk.do_last(volume, level)
    free.set()
    while desk._last and time.time() < end:
        time.sleep(0.005)
    assert told == [1, 4]


def test_the_words_are_asked_once_for_each_song(monkeypatch, playing):
    from core import lyrics
    asked = []
    monkeypatch.setattr(lyrics, "find", lambda title, artist, length: asked.append(title) or {"timed": [], "plain": [title]})
    desk = bd.Desk(lambda facts: None)
    monkeypatch.setattr(desk, "do", lambda work, *args: work(*args))
    song = type("T", (), {"title": "Uno", "artist": "X", "length": 200})()
    monkeypatch.setattr(bd, "track", lambda: song)
    assert [desk._lyrics()["plain"], desk._lyrics()["plain"]] == [["Uno"], ["Uno"]] and asked == ["Uno"]
    song.title = "Dos"
    assert desk._lyrics()["plain"] == ["Dos"]
    monkeypatch.setattr(bd, "track", lambda: None)
    assert desk._lyrics() is None


def test_pictures_of_programs_come_by_handfuls(monkeypatch):
    monkeypatch.setattr(bd.bar_pc, "app_picture", lambda app: f"dibujo {app}")
    desk = bd.Desk(lambda facts: None)
    desk.wanted = [str(n) for n in range(15)]
    assert len(desk._app_pictures()) == 12 and desk._wake.is_set()
    assert desk._app_pictures()["14"] == "dibujo 14"


def test_its_look_is_kept_in_the_settings(monkeypatch):
    from memory import config_manager
    kept = {"otra": 1}
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: dict(kept))
    monkeypatch.setattr(config_manager, "save_api_keys", kept.update)
    bd.wear("verde")
    assert kept == {"otra": 1}
    bd.wear("glass")
    monkeypatch.setattr(bd, "config", lambda: kept)
    assert kept["otra"] == 1 and bd.style() == "glass"
    kept["bar_style"] = "nada"
    assert bd.style() == "black"


@pytest.fixture
def kept(monkeypatch):
    """The settings, in memory."""
    from memory import config_manager
    saved = {"otra": 1}
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: dict(saved))
    monkeypatch.setattr(config_manager, "save_api_keys", saved.update)
    monkeypatch.setattr(bd, "config", lambda: saved)
    return saved


def test_its_size_is_kept_in_the_settings(kept):
    assert bd.size() == "normal"
    bd.set_size("enorme")
    assert kept == {"otra": 1}
    bd.set_size("large")
    assert kept == {"otra": 1, "bar_size": "large"} and bd.size() == "large"
    kept["bar_size"] = ["large"]
    assert bd.size() == "normal"


def test_every_page_is_there_in_its_usual_order_until_the_owner_changes_it(kept):
    assert bd.order() == bd.shown() == list(bd.PAGES) and bd.hidden() == []


def test_the_pages_the_owner_chose_and_their_order_are_kept(kept):
    names = ["chat", *(p for p in bd.PAGES if p != "chat")]
    bd.keep_pages(names, ["apps", "files"])
    assert kept == {"otra": 1, "bar_pages": names, "bar_pages_off": ["files", "apps"]}
    assert bd.order() == names and bd.hidden() == ["files", "apps"]
    assert bd.shown() == [p for p in names if p not in ("apps", "files")]


def test_the_first_page_and_hers_can_move_but_never_be_hidden(kept):
    bd.keep_pages(["eris", "music", "home"], ["home", "eris", "music"])
    assert bd.hidden() == ["music"] and bd.shown()[0] == "eris" and "home" in bd.shown()
    kept["bar_pages_off"] = ["home", "eris"]
    assert bd.hidden() == []


def test_a_page_that_comes_with_an_update_takes_the_place_after_its_usual_neighbour(kept):
    kept["bar_pages"] = ["eris", "chat", "home", "music", "calendar", "files", "clipboard", "timer", "controls", "apps"]
    assert bd.order() == ["eris", "chat", "camera", "home", "music", "calendar", "files", "clipboard", "timer", "controls", "apps"]


@pytest.mark.parametrize("damaged", ["music", 7, {"music": 1}, [None, 3, ["music"], "nada"], None])
def test_pages_that_cannot_be_understood_are_the_usual_ones(kept, damaged):
    kept.update(bar_pages=damaged, bar_pages_off=damaged)
    assert bd.order() == list(bd.PAGES) and bd.hidden() == []


def test_a_page_named_twice_counts_once(kept):
    kept.update(bar_pages=["chat", "chat", *bd.PAGES], bar_pages_off=["apps", "apps"])
    assert bd.order()[:2] == ["chat", "home"] and len(bd.order()) == len(bd.PAGES) and bd.hidden() == ["apps"]


def test_a_page_goes_to_the_place_that_is_seen(kept):
    kept["bar_pages_off"] = ["music", "calendar"]
    bd.move_page("chat", 2)  # home, chat, files...
    assert bd.shown()[:3] == ["home", "chat", "files"]
    bd.move_page("home", 99)
    assert bd.shown()[-1] == "home" and bd.shown()[0] == "chat"
    bd.move_page("nada", 1)
    assert bd.shown()[0] == "chat"


def test_a_page_is_hidden_and_comes_back_to_its_place(kept):
    bd.show_page("music", False)
    bd.show_page("home", False)
    assert bd.hidden() == ["music"]
    bd.show_page("music", True)
    assert bd.shown() == list(bd.PAGES)
