"""She says when Claude Code or Codex finishes a job or needs the owner (core/ai_notice.py)."""
import json

import pytest

from core import ai_notice


class World:
    """A fake home folder, a clock and what she said."""

    def __init__(self, home):
        self.home, self.now, self.said, self.cfg = home, 1_000_000.0, [], {}
        self.dead = set()
        self.watcher = ai_notice.AiNoticeWatcher(
            home=home, clock=lambda: self.now, alive=lambda pid, _start: pid not in self.dead,
            tell=self.said.append, config=lambda: self.cfg)

    def claude(self, status, pid=10, session="s1", cwd=r"C:\work\Tienda", **extra):
        folder = self.home / ".claude" / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{pid}.json").write_text(json.dumps({
            "pid": pid, "sessionId": session, "cwd": cwd, "kind": "interactive",
            "status": status, "statusUpdatedAt": int(self.now * 1000), **extra}), encoding="utf-8")

    def transcript(self, text, session="s1"):
        folder = self.home / ".claude" / "projects" / "x"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{session}.jsonl").write_text(json.dumps(
            {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}) + "\n",
            encoding="utf-8")

    def codex(self, *events, name="rollout-a", source="cli", cwd="C:\\work\\Juego", originator="codex-tui"):
        folder = self.home / ".codex" / "sessions" / "2026" / "12" / "27"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.jsonl"
        rows = [] if path.exists() else [{"type": "session_meta", "payload": {
            "cwd": cwd, "source": source, "originator": originator}}]
        rows += [{"type": "event_msg", "payload": e} for e in events]
        with path.open("a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in rows)
        return path

    def after(self, seconds):
        self.now += seconds
        self.watcher.tick()


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def _finish(world, seconds=600):
    world.claude("busy")
    world.watcher.tick()
    world.now += seconds
    world.claude("idle")
    world.after(6)


def test_a_finished_job_is_said_once_with_the_project(world):
    _finish(world)
    world.after(60)
    assert len(world.said) == 1
    assert "Claude Code" in world.said[0] and "Tienda" in world.said[0]
    assert "10 minutos" in world.said[0]


def test_a_short_answer_is_not_announced(world):
    _finish(world, seconds=20)
    assert world.said == []


def test_the_shortest_job_can_be_changed(world):
    world.cfg = {"ai_notice_min_seconds": 10}
    _finish(world, seconds=20)
    assert len(world.said) == 1


def test_a_pause_between_two_steps_is_not_the_end(world):
    world.claude("busy")
    world.watcher.tick()
    world.now += 300
    world.claude("idle")
    world.after(2)
    world.claude("busy")
    world.after(30)
    assert world.said == []
    world.claude("idle")
    world.after(6)
    assert len(world.said) == 1


def test_a_job_he_stopped_himself_is_not_announced(world):
    world.transcript("[Request interrupted by user]")
    _finish(world)
    assert world.said == []


@pytest.mark.parametrize("why, words", [
    ("permission prompt", "permiso"), ("input needed", "pregunta"), ("something new", "necesita"), (None, "necesita")])
def test_waiting_for_him_is_said_once(world, why, words):
    world.claude("busy")
    world.watcher.tick()
    world.claude("waiting", **({"waitingFor": why} if why else {}))
    world.after(2)
    assert world.said == []  # he may be answering right now
    world.after(5)
    world.after(60)
    assert len(world.said) == 1 and words in world.said[0] and "Tienda" in world.said[0]


def test_each_new_wait_is_said_again(world):
    world.claude("busy")
    world.watcher.tick()
    for _ in range(2):
        world.now += 10
        world.claude("waiting", waitingFor="permission prompt")
        world.after(6)
        world.claude("busy")
        world.after(6)
    assert len(world.said) == 2


def test_what_was_there_when_she_starts_is_not_announced(world):
    world.claude("waiting", waitingFor="permission prompt")
    world.claude("idle", pid=11, session="s2")
    world.codex({"type": "task_complete", "duration_ms": 900_000})
    world.watcher.tick()
    world.after(60)
    assert world.said == []


def test_a_session_whose_program_closed_is_ignored(world):
    world.claude("busy")
    world.watcher.tick()
    world.now += 600
    world.claude("idle")
    world.dead.add(10)
    world.after(6)
    assert world.said == [] and world.watcher.now_working() == []


def test_broken_or_changed_files_never_break_her(world):
    folder = world.home / ".claude" / "sessions"
    folder.mkdir(parents=True)
    (folder / "1.json").write_text("{half", encoding="utf-8")
    (folder / "2.json").write_text("[]", encoding="utf-8")
    (folder / "3.json").write_text('{"pid": 3}', encoding="utf-8")
    (folder / "4.key").write_text("never read", encoding="utf-8")
    path = world.codex({"type": "task_started"})
    world.watcher.tick()
    with path.open("a", encoding="utf-8") as fh:
        fh.write("not json\n[1]\n")
    world.after(5)
    assert world.said == []


def test_codex_finishing_is_said_once(world):
    world.codex({"type": "task_started"})
    world.watcher.tick()
    world.codex({"type": "task_complete", "duration_ms": 180_000})
    world.after(5)
    world.after(5)
    assert len(world.said) == 1
    assert "Codex" in world.said[0] and "Juego" in world.said[0] and "3 minutos" in world.said[0]


def test_a_codex_session_born_after_her_start_is_followed(world):
    world.watcher.tick()
    world.codex({"type": "task_started"}, {"type": "task_complete", "duration_ms": 180_000})
    world.after(5)
    assert len(world.said) == 1


def test_a_line_still_being_written_waits_for_its_end(world):
    path = world.codex({"type": "task_started"})
    world.watcher.tick()
    row = json.dumps({"type": "event_msg", "payload": {"type": "task_complete", "duration_ms": 90_000}})
    with path.open("a", encoding="utf-8") as fh:
        fh.write(row[:30])
    world.after(5)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(row[30:] + "\n")
    world.after(5)
    assert len(world.said) == 1


def test_codex_jobs_that_are_not_his_are_silent(world):
    world.watcher.tick()
    done = {"type": "task_complete", "duration_ms": 180_000}
    world.codex(done, name="sub", source={"subagent": {"x": 1}})
    world.codex(done, name="script", source="exec", originator="codex_exec")
    world.codex({"type": "task_complete", "duration_ms": 5_000}, name="short")
    world.codex({"type": "turn_aborted"}, name="stopped")
    world.after(5)
    assert world.said == []


def test_a_question_from_codex_is_said(world):
    path = world.codex({"type": "task_started"})
    world.watcher.tick()
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"type": "response_item", "payload": {
            "type": "function_call", "name": "request_user_input"}}) + "\n")
    world.after(5)
    assert len(world.said) == 1 and "pregunta" in world.said[0]


def test_turned_off_says_nothing_and_does_not_pile_up(world):
    world.cfg = {"ai_notice_enabled": False}
    _finish(world)
    world.cfg = {}
    world.after(60)
    assert world.said == []


def test_the_home_folder_is_not_named(world):
    world.claude("busy", cwd=str(world.home))
    world.watcher.tick()
    world.now += 600
    world.claude("idle", cwd=str(world.home))
    world.after(6)
    assert len(world.said) == 1 and world.home.name not in world.said[0]


def test_who_is_working_now(world):
    world.claude("busy")
    world.claude("waiting", pid=11, session="s2", cwd="C:\\work\\Web", waitingFor="input needed")
    world.claude("idle", pid=12, session="s3", cwd="C:\\work\\Quieto")
    world.codex({"type": "task_started"})
    world.watcher.tick()
    world.now += 120
    lines = "\n".join(world.watcher.now_working())
    assert "Tienda" in lines and "2 minutos" in lines
    assert "Web" in lines and "pregunta" in lines
    assert "Juego" in lines and "Quieto" not in lines


# --- the tool ------------------------------------------------------------------------------

@pytest.fixture
def saved(monkeypatch):
    store = {}
    monkeypatch.setattr("memory.config_manager.load_api_keys", lambda: dict(store))
    monkeypatch.setattr("memory.config_manager.save_api_keys", lambda d: store.update(d))
    monkeypatch.setattr(ai_notice, "_config", lambda: dict(store))
    return store


def test_he_turns_it_off_and_on_by_asking(saved):
    from actions.ai_notice import ai_notice as tool
    assert "no te aviso" in tool({"action": "off"}).lower()
    assert saved["ai_notice_enabled"] is False
    assert "aviso" in tool({"action": "on", "min_seconds": 30}).lower()
    assert saved["ai_notice_enabled"] is True and saved["ai_notice_min_seconds"] == 30


def test_status_tells_what_they_do(saved, world, monkeypatch):
    from actions.ai_notice import ai_notice as tool
    monkeypatch.setattr(ai_notice, "_active", world.watcher)
    assert "ninguna" in tool({"action": "status"}).lower()
    world.claude("busy")
    assert "Tienda" in tool({"action": "status"})
    assert world.said == []


def test_an_unknown_action_says_so(saved):
    from actions.ai_notice import ai_notice as tool
    assert "on" in tool({"action": "approve"}) and saved == {}
