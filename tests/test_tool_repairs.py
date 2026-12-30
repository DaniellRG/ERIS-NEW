"""Tools that failed with the very arguments their declaration promises."""

from pathlib import Path

import pytest

from core.tool_registry import get_tool


@pytest.fixture
def charts(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    from actions import data_viz

    monkeypatch.setattr(data_viz, "_OUTPUT_DIR", tmp_path)
    return data_viz.data_viz, tmp_path


@pytest.mark.parametrize("kind", ["bar", "line", "pie", "histogram"])
def test_a_chart_takes_its_lists_as_comma_separated_text(charts, kind):
    draw, folder = charts
    answer = draw({"action": kind, "labels": "enero, febrero, marzo", "values": "10, 20.5, 15"})
    assert len(list(folder.glob("*.png"))) == 1, answer


def test_a_scatter_takes_text_too(charts):
    draw, folder = charts
    answer = draw({"action": "scatter", "x": "1,2,3", "y": "4,5,6"})
    assert len(list(folder.glob("*.png"))) == 1, answer


def test_real_lists_still_work(charts):
    draw, folder = charts
    draw({"action": "bar", "labels": ["a", "b"], "values": [1, 2]})
    assert len(list(folder.glob("*.png"))) == 1


def test_values_that_are_not_numbers_are_explained(charts):
    draw, folder = charts
    answer = draw({"action": "bar", "labels": "a,b", "values": "uno,dos"})
    assert "número" in answer
    assert not list(folder.iterdir())


@pytest.mark.parametrize("rows", ["Ana,30\nLuis,25", '[["Ana", 30], ["Luis", 25]]', [["Ana", 30], ["Luis", 25]]])
def test_a_table_takes_csv_or_json_rows(charts, rows):
    answer = charts[0]({"action": "table", "headers": "nombre, edad", "rows": rows})
    assert "Ana" in answer and "25" in answer and "nombre" in answer


def test_an_interactive_chart_without_plotly_is_drawn_as_a_picture(charts, monkeypatch):
    import sys

    draw, folder = charts
    monkeypatch.setitem(sys.modules, "plotly", None)
    monkeypatch.setitem(sys.modules, "plotly.graph_objects", None)
    answer = draw({"action": "interactive", "chart_type": "line", "labels": "a,b", "values": "1,2"})
    assert len(list(folder.glob("*.png"))) == 1, answer


class _BusyGoogle:
    def __init__(self, **kwargs):
        pass

    def translate(self, text):
        raise RuntimeError("too many requests")


@pytest.fixture
def busy_google(monkeypatch):
    from actions import translator

    asked = []
    monkeypatch.setattr(translator, "GoogleTranslator", _BusyGoogle)
    monkeypatch.setattr(translator, "_ollama_translate", lambda *a: None)

    def model(prompt, **kwargs):
        asked.append(prompt)
        return "good morning"

    monkeypatch.setattr("core.model_router.quick_chat", model)
    return translator.translator, asked


def test_a_busy_translator_asks_a_model(busy_google):
    translate, asked = busy_google
    assert translate({"action": "translate", "text": "buenos días", "target": "en"}) == "good morning"
    assert "buenos días" in asked[0]


def test_a_batch_does_not_come_back_empty(busy_google):
    translate, _ = busy_google
    answer = translate({"action": "batch", "texts": ["buenos días"], "target": "en"})
    assert "good morning" in answer and "(empty)" not in answer


def test_a_batch_takes_text_with_one_phrase_per_line(busy_google):
    translate, asked = busy_google
    translate({"action": "batch", "texts": "hola\nchau", "target": "en"})
    assert len(asked) == 2


def test_when_nothing_translates_it_says_so(busy_google, monkeypatch):
    monkeypatch.setattr("core.model_router.quick_chat", lambda *a, **k: "")
    translate, _ = busy_google
    assert "Translation error" in translate({"action": "translate", "text": "hola", "target": "en"})
    assert "could not be translated" in translate({"action": "batch", "texts": ["hola"], "target": "en"})


def test_call_mode_runs_the_asked_action(monkeypatch):
    from actions import call_mode

    monkeypatch.setattr(call_mode, "_detect_running_calls", lambda: ["discord"])
    tool = get_tool("call_mode")
    assert "discord" in tool({"action": "status"})
    assert "getting coffee" in tool({"action": "cover", "excuse": "getting coffee"})


def test_file_system_copies_and_moves_with_the_declared_names(tmp_path):
    (tmp_path / "a.txt").write_text("hola", encoding="utf-8")
    tool = get_tool("file_system")
    tool({"action": "copy", "path": str(tmp_path / "a.txt"), "destination": str(tmp_path / "b.txt")})
    tool({"action": "move", "path": str(tmp_path / "b.txt"), "destination": str(tmp_path / "c.txt")})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.txt", "c.txt"]


def test_file_system_keeps_its_old_names(tmp_path):
    (tmp_path / "a.txt").write_text("hola", encoding="utf-8")
    get_tool("file_system")({"action": "copy", "src": str(tmp_path / "a.txt"), "dst": str(tmp_path / "b.txt")})
    assert (tmp_path / "b.txt").exists()


def test_file_system_says_what_is_missing(tmp_path):
    assert "destination" in get_tool("file_system")({"action": "move", "path": str(tmp_path)})
    assert "no existe" in get_tool("file_system")({"action": "delete", "path": str(tmp_path / "x")})
    assert "path" in get_tool("file_system")({"action": "delete"})
    assert tmp_path.exists()


def test_an_organizer_rule_keeps_what_to_do_with_the_file(monkeypatch):
    from actions import file_organizer

    saved = []
    monkeypatch.setattr(file_organizer, "_load_rules", lambda: [])
    monkeypatch.setattr(file_organizer, "_save_rules", saved.extend)
    file_organizer.tool_file_organizer(
        {"action": "add_rule", "pattern": "*.pdf", "destination": "PDF", "move_action": "copy"}
    )
    file_organizer.tool_file_organizer({"action": "add_rule", "pattern": "*.png", "destination": "Fotos"})
    assert [r["action"] for r in saved] == ["copy", "move"]


def test_a_python_project_is_created_where_he_asked(tmp_path):
    answer = get_tool("project_builder")({"project_type": "python", "project_name": "notas", "output_dir": str(tmp_path)})
    folder = tmp_path / "notas"
    assert (folder / "main.py").is_file() and (folder / "tests" / "test_main.py").is_file()
    assert str(folder) in answer


def test_a_project_never_overwrites_a_folder(tmp_path):
    (tmp_path / "notas").mkdir()
    (tmp_path / "notas" / "main.py").write_text("mío", encoding="utf-8")
    answer = get_tool("project_builder")({"project_name": "notas", "output_dir": str(tmp_path)})
    assert "ya existe" in answer
    assert (tmp_path / "notas" / "main.py").read_text(encoding="utf-8") == "mío"


@pytest.mark.parametrize("name", ["../fuera", "a/b", "", "C:\\x"])
def test_a_project_name_cannot_leave_its_folder(tmp_path, name):
    get_tool("project_builder")({"project_name": name, "output_dir": str(tmp_path / "en")})
    assert not list(tmp_path.rglob("main.py"))


def test_another_kind_of_project_points_to_agent_loop(tmp_path):
    answer = get_tool("project_builder")({"project_type": "react", "project_name": "web", "output_dir": str(tmp_path)})
    assert "agent_loop" in answer and not list(tmp_path.iterdir())


def test_ping_uses_this_systems_flag(monkeypatch):
    import os

    from tools import network_manager

    ran = []

    class Done:
        stdout = "ok"

    monkeypatch.setattr(network_manager.subprocess, "run", lambda argv, **k: ran.append(argv) or Done())
    get_tool("network_manager")({"action": "ping", "host": "8.8.8.8"})
    assert ran[0][:2] == ["ping", "-n" if os.name == "nt" else "-c"]


def test_a_missing_network_program_is_explained(monkeypatch):
    from tools import network_manager

    def gone(*args, **kwargs):
        raise FileNotFoundError("ip")

    monkeypatch.setattr(network_manager.subprocess, "run", gone)
    assert "network_monitor" in get_tool("network_manager")({"action": "list_interfaces"})


def test_a_host_that_looks_like_an_option_is_refused(monkeypatch):
    from tools import network_manager

    monkeypatch.setattr(network_manager.subprocess, "run", lambda *a, **k: pytest.fail("ran"))
    assert "host" in get_tool("network_manager")({"action": "ping", "host": "-t"}).lower()


def test_repository_root_is_never_the_default_project_folder():
    from actions import project_builder

    assert Path(project_builder.__file__).resolve().parents[1] != project_builder._folder({})


@pytest.mark.parametrize("asked", [{"query": "gato"}, {"key": "gato"}])
def test_a_memory_search_uses_the_query(monkeypatch, asked):
    memory = {"notes": {"mascota": {"value": "un gato negro"}, "auto": {"value": "rojo"}}}
    monkeypatch.setattr("memory.memory_manager.load_memory", lambda: memory)
    answer = get_tool("memory_system")({"action": "search", **asked})
    assert "mascota" in answer and "auto" not in answer


def test_an_empty_memory_search_does_not_list_everything(monkeypatch):
    monkeypatch.setattr("memory.memory_manager.load_memory", lambda: {"notes": {"auto": {"value": "rojo"}}})
    assert "query" in get_tool("memory_system")({"action": "search"})
