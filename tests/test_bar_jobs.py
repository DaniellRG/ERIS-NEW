"""What is being worked on now and how to stop it (core/bar_jobs.py)."""
import asyncio
import threading
import time

import pytest

from core import ai_notice, bar_jobs, flow_images, flow_site, gpt_codex, screen_clip, turn_guard, unattended_runner, work_stop


@pytest.fixture(autouse=True)
def nothing_runs(monkeypatch):
    monkeypatch.setattr(turn_guard, "_RUNNING", [])
    monkeypatch.setattr(gpt_codex, "_job", None)
    monkeypatch.setattr(flow_images, "_job", None)
    monkeypatch.setattr(screen_clip, "_current", None)
    monkeypatch.setattr(ai_notice, "_active", None)
    monkeypatch.setattr(unattended_runner, "_thread", None)
    work_stop.clear()
    yield
    turn_guard._WORK.set(None)  # the turns these tests leave open are not of the next ones
    work_stop.clear()
    flow_site.stopping.clear()


def turn(request="dibujame una casa", seconds=30.0, doing="draw_picture"):
    work, token = turn_guard.begin(request)
    work.started -= seconds
    work.doing = doing
    return token


def test_with_nothing_running_the_list_is_empty():
    assert bar_jobs.now() == [] and "ningún trabajo" in bar_jobs.said()


def test_a_long_request_is_shown_with_what_she_does_and_goes_away_when_it_ends():
    token = turn()
    [job] = bar_jobs.now()
    assert (job["who"], job["what"], job["stop"]) == ("Eris", "dibujando: dibujame una casa", True)
    assert 29 < time.time() - job["since"] < 32
    turn_guard.end(token)
    assert bar_jobs.now() == []


def test_a_quick_answer_and_one_without_tools_are_no_jobs():
    turn(seconds=1)
    turn(seconds=60, doing="")
    assert bar_jobs.now() == []


def test_stopping_her_reaches_the_running_turn():
    turn()
    assert "pare" in bar_jobs.stop("eris") and work_stop.requested()


def test_a_stopped_turn_uses_no_more_tools():
    from core.gemini_text_chat import GeminiTextChat
    chat, ran = GeminiTextChat.__new__(GeminiTextChat), []

    async def run(name, args):
        ran.append((name, turn_guard.current().doing))
        return "ok"
    chat._run_tool = run

    async def go():
        work, token = turn_guard.begin("abrí todo")
        try:
            await chat._execute_tool("web_search", {})
            assert work.doing == ""
            work_stop.request()
            return await chat._execute_tool("open_app", {})
        finally:
            turn_guard.end(token)
    said = asyncio.run(go())
    assert ran == [("web_search", "web_search")] and "pidió parar" in said


def test_gpt_is_shown_and_can_be_stopped(monkeypatch):
    done = threading.Event()
    thread = threading.Thread(target=done.wait, args=(5,), daemon=True)
    thread.start()
    monkeypatch.setattr(gpt_codex, "_job", {"goal": "una página", "began": time.time() - 200, "thread": thread, "stop": done})
    [job] = bar_jobs.now()
    assert job["who"] == "GPT" and bar_jobs.lasted(job["since"]) == "3 min"
    assert "Paré a GPT" in bar_jobs.stop("gpt")


def test_the_other_ais_are_told_but_never_offered_to_stop(monkeypatch):
    class Watcher:
        def sessions(self):
            return [{"who": "Claude Code", "project": "Tienda", "why": "", "seconds": 600},
                    {"who": "Codex", "project": "Juego", "why": "necesita tu permiso", "seconds": 5}]
    monkeypatch.setattr(ai_notice, "_active", Watcher())
    first, second = bar_jobs.now()
    assert (first["what"], first["stop"], second["what"]) == ("Tienda", False, "necesita tu permiso en Juego")
    assert "ya había terminado" in bar_jobs.stop("ai")


def test_a_recording_is_a_job(monkeypatch):
    monkeypatch.setattr(screen_clip, "status", lambda: {"recording": True, "seconds": 65, "max_minutes": 10})
    monkeypatch.setattr(screen_clip, "toggle", lambda: "Guardé el clip")
    [job] = bar_jobs.now()
    assert job["who"] == "Grabación" and bar_jobs.stop("clip") == "Guardé el clip"


def test_what_she_does_alone_is_shown(monkeypatch):
    monkeypatch.setattr(unattended_runner, "is_running", lambda: True)
    monkeypatch.setattr(unattended_runner, "list_tasks", lambda: [{"goal": "ordenar", "state": "running"}, {"goal": "otra", "state": "queued"}])
    [job] = bar_jobs.now()
    assert job["what"] == "ordenar" and not job["stop"]


def test_one_part_that_fails_does_not_hide_the_others(monkeypatch):
    monkeypatch.setattr(gpt_codex, "busy", lambda: 1 / 0)
    monkeypatch.setattr(gpt_codex, "_job", {})
    turn()
    assert len(bar_jobs.now()) == 1


@pytest.mark.parametrize("seconds,words", [(20, "recién"), (190, "3 min"), (7500, "2 h 05")])
def test_how_long_it_has_been_at_it(seconds, words):
    assert bar_jobs.lasted(1000.0, 1000.0 + seconds) == words


# ── stopping an image ──

@pytest.fixture
def slow_flow(monkeypatch, tmp_path):
    import contextlib
    told, asked, inside = [], [], threading.Event()

    class Site:
        def generate(self, prompt, aspect="1:1"):
            asked.append(prompt)
            inside.set()
            while True:  # as Flow's own loop: it looks at each turn
                flow_site._go_on()
                time.sleep(0.01)

    @contextlib.contextmanager
    def session():
        yield Site()
    monkeypatch.setattr(flow_images, "_session", session)
    monkeypatch.setattr(flow_images, "_notify", told.append)
    monkeypatch.setattr(flow_images, "_open", told.append)
    monkeypatch.setattr(flow_images, "_preview_dir", lambda: tmp_path)
    monkeypatch.setattr(flow_images, "_fallback", lambda *a: told.append("pollinations"))
    return told, asked, inside


def test_an_image_is_stopped_at_once_without_trying_another_way(slow_flow):
    told, asked, inside = slow_flow
    flow_images.start("un gato", "a cat")
    assert inside.wait(5)
    [job] = bar_jobs.now()
    assert (job["key"], job["what"]) == ("image", "un gato")
    assert bar_jobs.stop("image") == "Paré la imagen."
    assert told == [] and len(asked) == 1 and not flow_images.status()["busy"]
    assert not flow_site.stopping.is_set()  # the next one is made


def test_stopping_with_no_image_says_so():
    assert "ninguna imagen" in flow_images.cancel()
