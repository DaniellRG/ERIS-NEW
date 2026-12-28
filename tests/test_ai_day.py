"""'¿Qué hicieron las IA hoy?': read from what they leave, only that day, without secrets."""
import json
from datetime import datetime, timezone

import pytest

from core import ai_day

DAY = "2026-12-28"


def _utc(hour, day=DAY):
    """A local hour as the transcripts write it."""
    at = datetime.fromisoformat(f"{day}T{hour:02d}:00:00").astimezone(timezone.utc)
    return at.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _ask(text, hour=10, day=DAY, **extra):
    return {"type": "user", "timestamp": _utc(hour, day), "cwd": "C:\\Work\\tienda", "uuid": f"{text}{hour}{day}",
            "message": {"content": [{"type": "text", "text": text}]}, **extra}


def _use(n, name, args, hour=10, day=DAY, **extra):
    return {"type": "assistant", "timestamp": _utc(hour, day), "cwd": "C:\\Work\\tienda", "uuid": f"u{n}{day}",
            "message": {"content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": args}]}, **extra}


def _result(n, text, error=False, hour=10, day=DAY):
    return {"type": "user", "timestamp": _utc(hour, day), "cwd": "C:\\Work\\tienda", "uuid": f"r{n}{day}",
            "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": text, "is_error": error}]}}


def _says(text, hour=11, day=DAY, **extra):
    return {"type": "assistant", "timestamp": _utc(hour, day), "cwd": "C:\\Work\\tienda", "uuid": f"s{text}",
            "message": {"content": [{"type": "text", "text": text}]}, **extra}


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n", encoding="utf-8")


@pytest.fixture
def home(tmp_path):
    _write(tmp_path / ".claude/projects/c--Work-tienda/a.jsonl", [
        _ask("pedido viejo", day="2026-12-27"), _use(0, "Edit", {"file_path": "C:/Work/tienda/viejo.py"}, day="2026-12-27"),
        "{half a line",
        _ask("arreglá el carrito"),
        _use(1, "Edit", {"file_path": "C:/Work/tienda/cart.py"}), _result(1, "ok"),
        _use(2, "Write", {"file_path": "C:/Work/tienda/cart.py"}), _result(2, "ok"),
        _use(3, "Bash", {"command": "pytest -q"}), _result(3, "Exit code 1\nfailed", error=True),
        _use(4, "Bash", {"command": "git commit -m 'fix cart'"}), _result(4, "done"),
        _ask("resumen de lo anterior", isCompactSummary=True), _ask("aviso", isMeta=True),
        _ask("terminó una tarea", origin={"kind": "task-notification"}),
        _says("El carrito ya suma bien.")])
    return tmp_path


def _day(home, day=DAY, **kw):
    return ai_day.read(day, home=home, **kw)


def test_a_day_of_claude_is_told_by_project(home):
    [work] = _day(home)
    assert (work["who"], work["project"]) == ("Claude Code", "tienda")
    assert work["asked"] == ["arreglá el carrito"] and work["files"] == ["cart.py"]
    assert (work["commands"], work["failed"], work["commits"]) == (2, 1, 1)
    assert work["last"] == "El carrito ya suma bien."


def test_another_day_is_only_that_day(home):
    [work] = _day(home, "2026-12-27")
    assert work["asked"] == ["pedido viejo"] and work["files"] == ["viejo.py"] and work["last"] == ""
    assert _day(home, "2026-12-01") == []


def test_helpers_add_their_work_but_not_their_orders(home):
    _write(home / ".claude/projects/c--Work-tienda/a/subagents/b.jsonl", [
        _ask("orden de la otra IA", isSidechain=True), _use(9, "Edit", {"file_path": "C:/Work/tienda/pay.py"}, isSidechain=True),
        _says("listo jefe", hour=12, isSidechain=True)])
    [work] = _day(home)
    assert work["asked"] == ["arreglá el carrito"] and sorted(work["files"]) == ["cart.py", "pay.py"]
    assert work["last"] == "El carrito ya suma bien."


def test_a_copied_conversation_is_counted_once(home):
    source = home / ".claude/projects/c--Work-tienda/a.jsonl"
    source.with_name("copy.jsonl").write_bytes(source.read_bytes())
    assert _day(home)[0]["commands"] == 2


def test_a_folder_inside_is_the_same_project(home):
    path = home / ".claude/projects/c--Work-tienda/a.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**_use(7, "Edit", {"file_path": "C:/Work/tienda/api/x.py"}), "cwd": "C:\\Work\\tienda\\api"}) + "\n")
    [work] = _day(home)
    assert work["project"] == "tienda" and "x.py" in work["files"]


def test_codex_too(home):
    def item(payload, hour=9):
        return {"type": "response_item", "timestamp": _utc(hour), "payload": payload}
    rows = [{"type": "session_meta", "timestamp": _utc(9), "payload": {"cwd": "/work/juego"}},
            item({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hacé el menú"}]}),
            item({"type": "function_call", "name": "shell", "call_id": "1", "arguments": json.dumps({"cmd": "make"})}),
            item({"type": "function_call_output", "call_id": "1", "output": "Process exited with code 2"}),
            item({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Menú hecho."}]})]
    _write(home / ".codex/sessions/2026/12/28/r.jsonl", rows)
    rows[0]["payload"]["originator"] = "codex_exec"
    _write(home / ".codex/sessions/2026/12/28/robot.jsonl", rows)
    work = next(w for w in _day(home) if w["who"] == "Codex")
    assert (work["project"], work["asked"], work["commands"], work["failed"], work["last"]) == (
        "juego", ["hacé el menú"], 1, 1, "Menú hecho.")


def test_nothing_secret_leaves(home):
    key = "sk-" + "ant-" + "a1B2" * 10
    _write(home / ".claude/projects/c--Work-tienda/a.jsonl", [
        _ask(f"usá la clave {key} y escribile a ana@example.com"), _says(f"Guardé {key} en C:\\Users\\ana\\x")])
    said = ai_day.told(DAY, home=home)
    assert key not in said and "ana@example.com" not in said and "Users\\ana" not in said


def test_only_the_part_of_the_day_is_read_from_a_big_file(home, monkeypatch):
    path = home / ".claude/projects/c--Work-tienda/a.jsonl"
    old = [_ask(f"viejo {i} " + "x" * 400, day="2026-12-20") for i in range(3000)]
    _write(path, old + [_ask("lo de hoy")])
    with path.open("rb") as fh:
        start = ai_day._begin(fh, path.stat().st_size, _utc(0))
    assert start > path.stat().st_size * .9
    assert _day(home)[0]["asked"] == ["lo de hoy"]


def test_the_words(home):
    said = ai_day.told(DAY, home=home, now=datetime.fromisoformat(f"{DAY}T20:00:00"))
    for piece in ("Hoy", "Claude Code en «tienda»", "arreglá el carrito", "1 archivo", "1 commit", "2 comandos", "1 falló",
                  "El carrito ya suma bien."):
        assert piece in said
    assert "no encontré" in ai_day.told("2026-12-01", home=home).lower()


@pytest.mark.parametrize("asked, day", [("", DAY), ("hoy", DAY), ("ayer", "2026-12-27"), ("anteayer", "2026-12-26"),
                                        ("2026-12-20", "2026-12-20"), ("el mes pasado", "")])
def test_which_day(asked, day):
    assert ai_day.which(asked, now=datetime.fromisoformat(f"{DAY}T09:00:00")) == day


def test_the_tool(home, monkeypatch):
    from actions.ai_notice import ai_notice
    seen = []
    monkeypatch.setattr(ai_day, "told", lambda day: seen.append(day) or "Hoy...")
    assert ai_notice({"action": "day"}) == "Hoy..." and seen[0]
    assert "hoy, ayer" in ai_notice({"action": "day", "day": "algún día"})
