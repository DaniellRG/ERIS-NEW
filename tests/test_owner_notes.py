"""After a talk she notes what she learned about her owner (core/owner_notes.py, eris-remembers S2, S3, S7, S8)."""
import json
import os

import pytest

from core import learning_log, memory_tags, owner, owner_facts, owner_notes

NOW = 1_800_000_000          # 2027-01-15
TALK = [("hola eris, hoy fue mi primer día de enfermería en la universidad", "¡Qué bueno! ¿Cómo te fue?"),
        ("bien, y mi hermana Laura me regaló un cuaderno", "Qué linda."),
        ("poné música de Bad Bunny", "Suena Bad Bunny.")]


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(learning_log, "LOG_DIR", tmp_path / "learning")
    monkeypatch.setattr(learning_log, "enabled", lambda now=None: True)
    monkeypatch.setattr(owner_facts, "PATH", tmp_path / "about_owner.json")
    monkeypatch.setattr(owner_facts, "_OLD", {})
    monkeypatch.setattr(memory_tags, "FOLLOWUPS_PATH", tmp_path / "followups.json")
    monkeypatch.setattr(owner, "owner_name", lambda: "Ana")
    monkeypatch.setattr(owner_notes, "_config", dict)
    owner_notes.reset()
    return tmp_path


def _talk(lines=TALK, at=NOW, channel="cascade"):
    """The lines, one every 20 s, the last one at `at`."""
    for i, (said, answer) in enumerate(lines):
        learning_log.decision(channel, user_text=said, reply_text=answer, now=at - 20 * (len(lines) - 1 - i))
    path = learning_log._events_path()
    os.utime(path, (at, at))


class Model:
    """Answers with what the test gives it and keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, prompt):
        self.asked.append(prompt)
        answer = self.answers.pop(0) if self.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)


def _texts():
    return [f.text for f in owner_facts.everything()]


GOOD = {"nuevo": [{"tipo": "quien", "dato": "Estudia enfermería en la universidad", "cita": "mi primer día de enfermería en la universidad", "hasta": ""},
                  {"tipo": "persona", "dato": "Su hermana se llama Laura", "cita": "mi hermana Laura", "hasta": ""}]}


def test_a_talk_is_read_once_ten_minutes_after_it_ended():
    model = Model(GOOD)
    _talk()
    assert owner_notes.look(now=NOW + 300, ask=model) is None and not model.asked       # it may go on
    assert owner_notes.look(now=NOW + 700, ask=model)["nuevo"] == 2
    kept = owner_facts.everything()
    assert [(f.kind, f.text, f.day, f.said) for f in kept] == [
        ("quien", "Estudia enfermería en la universidad", "2027-01-15", "mi primer día de enfermería en la universidad"),
        ("persona", "Su hermana se llama Laura", "2027-01-15", "mi hermana Laura")]
    assert owner_notes.look(now=NOW + 760, ask=model) is None and len(model.asked) == 1
    assert "mi hermana Laura" in model.asked[0] and "¡Qué bueno!" in model.asked[0] and "15 de enero de 2027" in model.asked[0]


@pytest.mark.parametrize("quote", ["", "me encanta el fútbol", "¿Cómo te fue?", "Suena Bad Bunny", "bien", "enfermería Laura"])
def test_what_the_owner_did_not_say_is_not_noted(quote):
    _talk()
    got = owner_notes.look(now=NOW + 700, ask=Model({"nuevo": [{"tipo": "gusto", "dato": "Le gusta mucho el fútbol", "cita": quote}]}))
    assert got["nuevo"] == 0 and _texts() == []


def test_a_short_answer_counts_when_it_is_all_that_was_said():
    _talk([("contame algo de vos y yo te cuento algo mío", "¿Qué estudiás?"), ("Enfermería.", "¡Qué lindo!")])
    owner_notes.look(now=NOW + 700, ask=Model({"nuevo": [{"tipo": "quien", "dato": "Estudia enfermería", "cita": "enfermería"}]}))
    assert _texts() == ["Estudia enfermería"]


def test_what_changed_is_corrected_and_what_ended_is_taken_out():
    owner_facts.add("Vive en Medellín", "quien")
    owner_facts.add("Tiene un gato", "persona")
    owner_facts.add("Juega ajedrez", "gusto")
    _talk([("ya me mudé a Bogotá con toda mi familia", "¡Qué cambio!"), ("el gato se lo quedó mi mamá allá", "Pobre.")])
    model = Model({"cambia": [{"antes": "Vive en Medellín", "dato": "Vive en Bogotá", "cita": "me mudé a Bogotá"},
                              {"antes": "Juega ajedrez", "dato": "Juega fútbol", "cita": "ya no juego ajedrez"}],
                   "ya_no": [{"antes": "Tiene un gato", "cita": "el gato se lo quedó mi mamá"}, {"antes": "Juega ajedrez", "cita": "nunca lo dijo"}]})
    got = owner_notes.look(now=NOW + 700, ask=model)
    assert (got["cambia"], got["ya_no"]) == (1, 1) and _texts() == ["Vive en Bogotá", "Juega ajedrez"]
    assert "Vive en Medellín" in model.asked[0] and owner_facts.undo(now=NOW + 800).text == "Tiene un gato"


def test_a_change_of_something_she_did_not_know_is_new():
    _talk([("ya me mudé a Bogotá con toda mi familia", "¡Qué cambio!")])
    got = owner_notes.look(now=NOW + 700, ask=Model({"cambia": [{"antes": "Vive en Cali", "dato": "Vive en Bogotá", "cita": "me mudé a Bogotá"}]}))
    assert got["nuevo"] == 1 and _texts() == ["Vive en Bogotá"]


def test_the_name_is_never_changed_by_a_reading(monkeypatch):
    class Name:
        def read(self):
            return [("nombre", "quien", "Se llama Ana", "")]

        def write(self, key, text):
            raise AssertionError("the name was touched")
    monkeypatch.setattr(owner_facts, "_OLD", {"trato": Name()})
    _talk([("mis amigos me dicen Nani desde chiquita", "Nani, qué lindo.")])
    owner_notes.look(now=NOW + 700, ask=Model({"cambia": [{"antes": "Se llama Ana", "dato": "Sus amigos le dicen Nani", "cita": "mis amigos me dicen Nani"}],
                                               "ya_no": [{"antes": "Se llama Ana", "cita": "mis amigos me dicen Nani"}]}))
    assert _texts() == ["Se llama Ana", "Sus amigos le dicen Nani"]


def test_a_question_for_later_goes_to_her_small_talk():
    _talk([("mañana tengo el examen de anatomía", "¡Éxitos!")])
    got = owner_notes.look(now=NOW + 700, ask=Model({"preguntar": [{"pregunta": "¿Cómo te fue en el examen de anatomía?", "cita": "tengo el examen de anatomía"},
                                                                   {"pregunta": "¿Y tu novio?", "cita": "mi novio"}]}))
    assert got["preguntar"] == 1 and memory_tags.due_followup(now=NOW + 8 * 3600)["text"] == "¿Cómo te fue en el examen de anatomía?"


def test_a_plan_keeps_its_last_day_and_a_wrong_one_is_dropped():
    _talk([("el 20 viajo a Cali y en junio a España con mi hermana", "¡Qué planazo!")])
    owner_notes.look(now=NOW + 700, ask=Model({"nuevo": [
        {"tipo": "plan", "dato": "El 20 de enero de 2027 viaja a Cali", "cita": "el 20 viajo a Cali", "hasta": "2027-01-20"},
        {"tipo": "plan", "dato": "En junio de 2027 viaja a España", "cita": "en junio a España", "hasta": "junio"}]}))
    assert [f.until for f in owner_facts.everything()] == ["2027-01-20", ""]


@pytest.mark.parametrize("lines", [[("poné música", "Va."), ("más fuerte", "Listo."), ("gracias", "De nada.")], [("hola", "¡Hola!")]])
def test_short_orders_cost_no_request(lines):
    model = Model(GOOD)
    _talk(lines)
    assert owner_notes.look(now=NOW + 700, ask=model) is None and not model.asked
    _talk(at=NOW + 1000)                      # a real talk after it is read without those
    assert owner_notes.look(now=NOW + 1700, ask=model)["nuevo"] == 2 and "más fuerte" not in model.asked[0]


def test_when_no_model_answers_the_talk_waits():
    model = Model(RuntimeError("no brain"), GOOD)
    _talk()
    assert owner_notes.look(now=NOW + 700, ask=model) is None
    assert owner_notes.look(now=NOW + 760, ask=model) is None and len(model.asked) == 1    # not every minute
    assert owner_notes.look(now=NOW + 700 + owner_notes.RETRY_S, ask=model)["nuevo"] == 2


def test_an_answer_that_is_not_json_is_asked_once_more_and_then_left():
    model = Model("no sé", "tampoco", GOOD)
    _talk()
    for k in range(4):
        owner_notes.look(now=NOW + 700 + k * owner_notes.RETRY_S, ask=model)
    assert len(model.asked) == 2 and _texts() == []


def test_a_long_talk_is_read_in_pieces(monkeypatch):
    monkeypatch.setattr(owner_notes, "MOST_CHARS", 400)
    model = Model()
    _talk([(f"te cuento la parte {i} de mi historia de la semana pasada en el trabajo", "Ajá.") for i in range(12)])
    for k in range(9):
        owner_notes.look(now=NOW + 700 + 60 * k, ask=model)
    assert 2 <= len(model.asked) <= 6 and all(f"parte {i} de" in "".join(model.asked) for i in range(12))
    assert "".join(model.asked).count("parte 3 de") == 1


def test_at_most_some_requests_a_day(monkeypatch):
    monkeypatch.setattr(owner_notes, "MOST_A_DAY", 2)
    model = Model()
    for k in range(4):
        _talk(at=NOW + 2000 * k)
        owner_notes.look(now=NOW + 2000 * k + 700, ask=model)
    assert len(model.asked) == 2
    assert owner_notes.look(now=NOW + 86400, ask=model) is not None          # the rest is read tomorrow


def test_the_first_reading_looks_at_the_last_three_days_only():
    model = Model()
    _talk([("hace mucho te conté que trabajaba en una panadería", "Sí.")], at=NOW - 5 * 86400)
    _talk()
    owner_notes.look(now=NOW + 700, ask=model)
    assert "panadería" not in model.asked[0] and "mi hermana Laura" in model.asked[0]


@pytest.mark.parametrize("why", ["off", "no log", "nothing"])
def test_nothing_is_read_when_it_should_not(why, monkeypatch):
    model = Model(GOOD)
    if why != "nothing":
        _talk()
    if why == "off":
        monkeypatch.setattr(owner_notes, "_config", lambda: {"owner_notes_enabled": False})
    if why == "no log":
        monkeypatch.setattr(learning_log, "enabled", lambda now=None: False)
        learning_log._events_path().unlink()
    assert owner_notes.look(now=NOW + 700, ask=model) is None and not model.asked


def test_the_log_says_how_many_and_never_what(capsys):
    _talk()
    owner_notes.look(now=NOW + 700, ask=Model(GOOD))
    out = capsys.readouterr().out
    assert "[MEMORIA]" in out and "2" in out and "Laura" not in out and "enferm" not in out


def test_after_forgetting_everything_old_talks_are_not_read_again(monkeypatch):
    model = Model(GOOD)
    _talk()
    monkeypatch.setattr(owner_facts.time, "time", lambda: NOW + 100)
    owner_facts.forget_all()
    assert owner_notes.look(now=NOW + 800, ask=model) is None and not model.asked


def test_the_reader_lives_in_one_thread_and_survives_a_failure(monkeypatch):
    calls = []
    monkeypatch.setattr(owner_notes, "LOOK_S", 0.01)
    monkeypatch.setattr(owner_notes, "look", lambda: calls.append(1) or 1 / 0)
    reader = owner_notes.start()
    assert owner_notes.start() is reader
    import time
    end = time.time() + 5
    while len(calls) < 3 and time.time() < end:
        time.sleep(0.01)
    owner_notes.stop()
    assert len(calls) >= 3 and not reader.is_alive()


def test_eris_starts_reading_when_she_starts():
    import ast
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "core" / "runtime" / "startup.py").read_text(encoding="utf-8")
    calls = [ast.unparse(node.func) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)]
    assert "owner_notes.start" in calls


def test_her_guides_send_what_he_asks_about_himself_to_her_notes():
    from pathlib import Path
    prompts = Path(__file__).resolve().parents[1] / "core"
    about = next((prompts / "prompts").glob("16-*.md")).read_text(encoding="utf-8")
    memory = (prompts / "prompts" / "34-memoria.md").read_text(encoding="utf-8")
    compact = (prompts / "prompt_compact.txt").read_text(encoding="utf-8")
    assert all("owner_facts" in text for text in (about, memory, compact))
    assert "`relationship` action=status" not in about  # it only knows the nickname and a few moments


@pytest.mark.parametrize("day", ["2027-01-20", ""])
def test_a_question_about_a_plan_is_asked_after_its_day(day):
    said = "el 20 de enero tengo el examen de manejo"
    _talk([(said, "Te va a ir bien."), ("sí, ojalá que salga todo bien", "Seguro.")])
    model = Model({"nuevo": [{"tipo": "plan", "dato": "Tiene el examen de manejo", "cita": said, "hasta": "2027-01-20"}],
                   "preguntar": [{"pregunta": "¿Cómo te fue en el examen de manejo?", "cita": said, "dia": day}]})
    assert owner_notes.look(now=NOW + 700, ask=model)["preguntar"] == 1
    question, = memory_tags._load()
    assert question["about"] == "2027-01-20"     # from the plan itself when the model leaves it out
