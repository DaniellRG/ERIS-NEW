"""ERIS asks GPT through the owner's ChatGPT account (Codex CLI). Codex is always a fake here."""
import json
import sys
import textwrap
import time
from pathlib import Path

import pytest

from core import gpt_codex

_FAKE = '''
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
args = sys.argv[1:]
if args[:2] == ["login", "status"]:
    print({login!r})
    sys.exit({login_code})
prompt = sys.stdin.buffer.read().decode("utf-8")
(here / "seen.json").write_text(json.dumps({{"args": args, "prompt": prompt, "cwd": os.getcwd(),
                                            "env": sorted(os.environ)}}), encoding="utf-8")
out = Path(args[args.index("-o") + 1])
def say(text):
    out.write_text(text, encoding="utf-8")
def event(**e):
    print(json.dumps(e), flush=True)
{body}
'''


@pytest.fixture
def codex(tmp_path, monkeypatch):
    """codex(body) installs a fake Codex; codex.seen() is what it was called with."""
    box = tmp_path / "codex"
    box.mkdir()

    def install(body="say('hola')", login="Logged in using ChatGPT", login_code=0):
        script = box / "codex.py"
        script.write_text(_FAKE.format(body=textwrap.dedent(body), login=login, login_code=login_code),
                          encoding="utf-8")
        monkeypatch.setattr(gpt_codex, "_command", lambda: [sys.executable, str(script)])
    install.seen = lambda: json.loads((box / "seen.json").read_text(encoding="utf-8"))
    install.box = box
    monkeypatch.setattr(gpt_codex, "BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(gpt_codex, "user_folder", lambda kind: tmp_path / kind)
    monkeypatch.setattr(gpt_codex, "_plan_seen", False)
    said = []
    monkeypatch.setattr(gpt_codex, "_notifier", said.append)
    install.said = said
    yield install
    gpt_codex._reset()


def _wait():
    end = time.time() + 20
    while gpt_codex.busy() and time.time() < end:
        time.sleep(0.05)
    assert not gpt_codex.busy()


def _tool(**p):
    from actions.ask_gpt import ask_gpt
    return ask_gpt(p)


def test_a_question_comes_back_with_gpts_answer(codex):
    codex("say('Son 42, según ñandú.')")
    answer = _tool(action="ask", question="¿Cuánto es 6 por 7?")
    assert "Son 42, según ñandú." in answer
    seen = codex.seen()
    assert "¿Cuánto es 6 por 7?" in seen["prompt"]  # through stdin, never as an argument
    assert not any("6 por 7" in a for a in seen["args"])


def test_a_question_cannot_write_and_never_uses_the_paid_key(codex, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("CODEX_API_KEY", "x")
    monkeypatch.setenv("SOME_TOKEN", "x")
    codex()
    _tool(action="ask", question="hola")
    seen = codex.seen()
    args = seen["args"]
    assert args[args.index("--sandbox") + 1] == "read-only"
    assert not any("bypass" in a or "full-access" in a for a in args)
    assert not {"OPENAI_API_KEY", "CODEX_API_KEY", "SOME_TOKEN"} & {e.upper() for e in seen["env"]}


def test_a_question_looks_on_the_internet_for_what_changes(codex):
    codex()
    _tool(action="ask", question="¿cuál es la última versión de Godot?")
    seen = codex.seen()
    assert 'web_search="live"' in seen["args"] and "search the web first" in seen["prompt"]


def test_a_key_in_the_question_does_not_travel(codex):
    codex()
    _tool(action="ask", question="qué es AIza" + "SyA1234567890abcdefghijklmnopqrstuv")
    assert "SyA1234567890" not in codex.seen()["prompt"]


def test_no_question_asks_for_one(codex):
    codex()
    assert "pregunt" in _tool(action="ask").lower()


@pytest.mark.parametrize("body, words", [
    ("event(type='turn.failed', error={'message': \"You've hit your usage limit. Try again in 2 hours.\"})\nsys.exit(1)",
     "límite"),
    ("print('401 Unauthorized', file=sys.stderr)\nsys.exit(1)", "codex login"),
    ("event(type='error', message='stream broke at C:/Users/someone/secret')\nsys.exit(1)", "No se pudo"),
    ("pass", "No se pudo"),
])
def test_a_failure_is_told_plainly(codex, body, words):
    codex(body)
    answer = _tool(action="ask", question="hola")
    assert answer.startswith("No se pudo") and words in answer
    assert "someone" not in answer


def test_not_signed_in_or_signed_in_with_a_paid_key_never_runs(codex):
    codex(login="Not logged in", login_code=1)
    assert "codex login" in _tool(action="ask", question="hola")
    codex(login="Logged in using an API key - sk-...")
    assert "codex login" in _tool(action="ask", question="hola")
    assert not (codex.box / "seen.json").exists()


def test_without_codex_she_says_how_to_get_it(codex, monkeypatch):
    monkeypatch.setattr(gpt_codex, "_command", lambda: [])
    assert "Codex" in _tool(action="ask", question="hola")
    assert "Codex" in _tool(action="work", goal="hacé algo")
    assert "Codex" in _tool(action="status")


def test_a_question_that_takes_too_long_is_stopped(codex, monkeypatch):
    monkeypatch.setattr(gpt_codex, "ASK_SECONDS", 1)
    codex("time.sleep(30)")
    start = time.time()
    assert "tardó" in _tool(action="ask", question="hola")
    assert time.time() - start < 10


def test_para_stops_a_question(codex, monkeypatch):
    from core import work_stop
    monkeypatch.setattr(work_stop, "requested", lambda: True)
    codex("time.sleep(30)")
    start = time.time()
    assert "par" in _tool(action="ask", question="hola").lower()
    assert time.time() - start < 10


def test_a_job_works_in_its_own_folder_and_tells_what_changed(codex, tmp_path):
    codex("Path('juego.py').write_text('x')\nsay('Hice el juego y lo probé.')")
    answer = _tool(action="work", goal="haceme un juego de la viborita")
    assert "aviso" in answer
    _wait()
    seen = codex.seen()
    folder = Path(seen["cwd"])
    assert folder.parent == tmp_path / "documents" / "GPT" and "viborita" in folder.name
    assert seen["args"][seen["args"].index("--sandbox") + 1] == "workspace-write"
    assert len(codex.said) == 1 and "juego.py" in codex.said[0] and "Hice el juego" in codex.said[0]
    status = _tool(action="status")
    assert "Hice el juego y lo probé." in status and str(folder) in status


def test_words_without_a_file_are_not_told_as_done(codex):
    codex("say('Ya creé todo.')")
    _tool(action="work", goal="haceme un juego")
    _wait()
    assert "no cambió ningún archivo" in codex.said[0]


def test_a_folder_of_the_owner_is_copied_before(codex, tmp_path):
    mine = tmp_path / "proyecto"
    (mine / "sub").mkdir(parents=True)
    (mine / "a.txt").write_text("viejo")
    (mine / "sub" / "b.txt").write_text("b")
    codex("Path('a.txt').write_text('nuevo texto')\nos.remove('sub/b.txt')\nsay('Listo.')")
    _tool(action="work", goal="arreglalo", folder=str(mine))
    _wait()
    copy = next((tmp_path / "backups").iterdir())
    assert (copy / "a.txt").read_text() == "viejo" and (copy / "sub" / "b.txt").read_text() == "b"
    assert "a.txt" in codex.said[0] and "borró" in codex.said[0]
    assert str(copy) in _tool(action="status")


def test_a_folder_too_big_to_copy_is_refused(codex, tmp_path, monkeypatch):
    monkeypatch.setattr(gpt_codex, "COPY_FILES", 2)
    mine = tmp_path / "grande"
    mine.mkdir()
    for i in range(3):
        (mine / f"{i}.txt").write_text("x")
    codex()
    assert "copia" in _tool(action="work", goal="algo", folder=str(mine))
    assert not gpt_codex.busy() and not (codex.box / "seen.json").exists()


@pytest.mark.parametrize("folder", [
    str(Path.home()), str(Path.home().parent), Path.home().anchor, str(Path(gpt_codex.__file__).parents[1]),
    str(Path(gpt_codex.__file__).parent), str(Path.home() / ".ssh"), str(Path.home() / "AppData" / "Roaming")])
def test_wide_or_private_folders_are_refused(codex, folder):
    codex()
    answer = _tool(action="work", goal="algo", folder=folder)
    assert "carpeta" in answer and not gpt_codex.busy()
    assert not (codex.box / "seen.json").exists()


def test_his_whole_documents_folder_is_refused(codex, tmp_path):
    (tmp_path / "documents").mkdir()
    codex()
    assert "carpeta" in _tool(action="work", goal="algo", folder=str(tmp_path / "documents"))
    assert not gpt_codex.busy()


def test_one_job_at_a_time_and_it_can_be_cancelled(codex):
    codex("time.sleep(60)")
    _tool(action="work", goal="uno")
    assert "otro trabajo" in _tool(action="work", goal="dos")
    assert "uno" in _tool(action="status")
    _tool(action="cancel")
    _wait()
    assert codex.said == []  # he asked for it: nothing to announce
    assert "No hay" in _tool(action="cancel")


def test_the_sandbox_he_chose_is_kept(tmp_path, monkeypatch):
    (tmp_path / "config.toml").write_text('model = "x"\n[windows]\nsandbox = "unelevated"\n', encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert gpt_codex._sandbox_setup() == ["-c", 'windows.sandbox="unelevated"']
    (tmp_path / "config.toml").write_text("broken [", encoding="utf-8")
    assert gpt_codex._sandbox_setup() == ["-c", 'windows.sandbox="elevated"']


def test_gate_asks_for_a_job_and_not_for_a_question():
    from core.permission_gate import PermissionGate
    gate = PermissionGate()
    assert gate.assess_risk("ask_gpt", {"action": "ask", "question": "qué hace rm -rf /"})[1] == "safe"
    assert gate.assess_risk("ask_gpt", {"action": "status"})[1] == "safe"
    needs, level, _ = gate.assess_risk("ask_gpt", {"action": "work", "goal": "haceme una web"})
    assert needs and level == "medium"
    assert gate.assess_risk("ask_gpt", {"goal": "haceme una web"})[1] == "medium"


def test_she_is_offered_the_tool_when_he_names_gpt():
    from core import gemini_text_chat as chat
    for words in ("preguntale a GPT qué opina", "que ChatGPT me haga una página", "decile a codex que lo arregle"):
        names = [d["name"] for d in chat._select_tools_for_intent(words, max_tools=40)]
        assert "ask_gpt" in names, words


def test_it_has_time_to_answer():
    from core.tool_dispatcher import LONG_TOOLS
    assert "ask_gpt" in LONG_TOOLS
