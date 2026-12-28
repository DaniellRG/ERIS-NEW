"""She reaches a goal inside a program and remembers how (core/program_pilot.py, core/program_memory.py;
eris-programs S3-S7). The program is a fake: a notes app with a menu, a field and a delete button."""
import json

import pytest

from core import program_memory as memory
from core import program_pilot as pilot
from core import program_ui as ui
from core.program_ui import Row


class Notes:
    """Archivo > Nueva nota opens a field; Guardar keeps the note and lists it."""

    title = "Notas"

    def __init__(self):
        self.menu = self.editing = False
        self.text, self.notes, self.did, self.dead = "", ["vieja"], [], ()

    def read(self):
        rows = [Row("Window", "Notas", 0), Row("MenuItem", "Archivo", 1, can={"expand"}, open=self.menu)]
        if self.menu:
            rows += [Row("MenuItem", "Nueva nota", 2, can={"press"}), Row("MenuItem", "Borrar todo", 2, can={"press"})]
        if self.editing:
            rows += [Row("Edit", "Contenido", 1, can={"value"}, value=self.text), Row("Button", "Guardar", 1, can={"press"})]
        rows += [Row("ListItem", n, 1, can={"select"}) for n in self.notes]
        rows += [Row("Button", "Borrar", 1, can={"press"}), Row("Button", "Ayuda", 1, can={"press"})]
        return ui.build("Notas", rows)

    def settled(self, before=None, limit=3.0):
        return self.read()

    def press(self, c):
        self.did.append(c.name)
        if c.name in self.dead:
            raise ui.ProgramError(f"«{c.name}» está desactivado ahora")
        if c.name == "Archivo":
            self.menu = not self.menu
        elif c.name == "Nueva nota":
            self.menu, self.editing, self.text = False, True, ""
        elif c.name == "Guardar":
            self.notes.append(self.text)
            self.editing = False
        elif c.name.startswith("Borrar"):
            self.notes.clear()

    open_item = press

    def write(self, c, text, add=False):
        self.did.append(f"{c.name}={text}")
        self.text = (self.text if add else "") + text

    def keys(self, combo, c=None):
        self.did.append(combo)

    def holds(self, c):
        return self.text

    def kept(self, c, text):
        return text.strip() in self.text

    def picture(self):
        return b"png"

    def give_back(self):
        pass


class Mind:
    """The model: answers with the next prepared plan and keeps what it was asked."""

    def __init__(self, *plans):
        self.plans, self.asked = list(plans), []

    def __call__(self, prompt):
        self.asked.append(prompt)
        return json.dumps(self.plans.pop(0), ensure_ascii=False)


def _plan(*steps, state="sigo", why=""):
    return {"pasos": [dict(zip(("hacer", "n", "texto", "teclas"), s)) for s in steps], "estado": state, "por_que": why}


@pytest.fixture
def mind(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "DIR", tmp_path / "programs")
    monkeypatch.setattr(pilot, "_proved", lambda goal, window, screen, history: (True, "se ve la nota"))

    def use(*plans):
        m = Mind(*plans)
        monkeypatch.setattr(pilot, "_ask", m)
        return m
    return use


GOAL = "creá una nota que diga comprar pan"
FIRST = (_plan(("apretar", 1)), _plan(("apretar", 2)), _plan(("escribir", 2, "comprar pan"), ("apretar", 3)),
         _plan(state="listo", why="la nota está en la lista"))


def test_she_reaches_the_goal_step_by_step(mind):
    app, m = Notes(), mind(*FIRST)
    done = pilot.work(app, "Notas", GOAL)
    assert done.ok and app.notes == ["vieja", "comprar pan"]
    assert app.did == ["Archivo", "Nueva nota", "Contenido=comprar pan", "Guardar"]
    assert "Nueva nota" in m.asked[1] and "apareció" in m.asked[1]  # she saw what her first step did


def test_a_plan_keeps_going_while_its_controls_are_still_there(mind):
    app = Notes()
    app.editing = True
    m = mind(_plan(("escribir", 2, "hola"), ("apretar", 3), state="listo"))
    assert pilot.work(app, "Notas", "anotá hola").ok
    assert app.did == ["Contenido=hola", "Guardar"] and len(m.asked) == 1


def test_done_is_not_believed_without_proof(mind, monkeypatch):
    app = Notes()
    looks = iter([(False, "la nota no está"), (True, "ahí está")])
    monkeypatch.setattr(pilot, "_proved", lambda *a: next(looks))
    m = mind(_plan(state="listo"), *FIRST)
    assert pilot.work(app, "Notas", GOAL).ok
    assert "la nota no está" in m.asked[1]


def test_without_proof_she_says_what_is_missing(mind, monkeypatch):
    monkeypatch.setattr(pilot, "_proved", lambda *a: (False, "no aparece la nota"))
    mind(*[_plan(state="listo")] * 5)
    done = pilot.work(Notes(), "Notas", GOAL)
    assert not done.ok and "no aparece la nota" in done.said


@pytest.mark.parametrize("goal, pressed", [("abrí la ayuda", False), ("borrá todas las notas", True)])
def test_nothing_is_deleted_unless_he_asked(mind, goal, pressed):
    app = Notes()
    m = mind(_plan(("apretar", 3)), _plan(state="no_se_puede", why="no hace falta"), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", goal)
    assert ("Borrar" in app.did) is pressed
    if not pressed:
        assert "no lo pidió" in m.asked[1]


HIS = "lista larga\nde cosas"


@pytest.mark.parametrize("goal, text, allowed", [
    ("agregá comprar pan", "comprar pan", False), ("reemplazá todo por comprar pan", "comprar pan", True),
    ("agregá comprar pan", HIS + "\ncomprar pan", True)])
def test_what_is_written_is_never_lost_unless_he_asked(mind, goal, text, allowed):
    app = Notes()
    app.editing, app.text = True, HIS
    m = mind(_plan(("escribir", 2, text)), _plan(state="no_se_puede"), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", goal)
    assert (app.text == text) is allowed
    if not allowed:
        assert app.text == HIS and "agregar" in m.asked[1].split("LO QUE YA HICISTE")[1]


def test_adding_first_does_not_open_the_door_to_overwriting(mind):
    app = Notes()
    app.editing, app.text = True, HIS
    mind(_plan(("agregar", 2, "comprar pan")), _plan(("escribir", 2, "comprar pan")), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", "agregá comprar pan")
    assert app.text == HIS + "comprar pan"


def test_she_may_correct_what_she_wrote_herself(mind):
    app = Notes()
    app.editing = True
    mind(_plan(("escribir", 2, "comprar pam\ny otras cosas")), _plan(("escribir", 2, "comprar pan"), state="listo"))
    assert pilot.work(app, "Notas", "anotá comprar pan").ok and app.text == "comprar pan"


def test_she_may_correct_a_line_that_came_out_wrong_when_his_text_stays(mind):
    app = Notes()
    app.editing, app.text = True, HIS
    mind(_plan(("agregar", 2, "\ncomprar ccche")), _plan(("escribir", 2, HIS + "\ncomprar leche"), state="listo"))
    assert pilot.work(app, "Notas", "agregá comprar leche").ok and app.text == HIS + "\ncomprar leche"


def test_a_document_that_does_not_show_its_text_is_read_before_writing_over_it(mind):
    """Word's page has no value in the list: it looks empty."""
    app = Notes()
    app.read = lambda: ui.build("Word", [Row("Window", "Word", 0), Row("Document", "Página 1", 1), Row("Button", "A", 1),
                                         Row("Button", "B", 1)])
    app.holds = lambda c: "el trabajo de toda la semana"
    m = mind(_plan(("escribir", 1, "hola")), _plan(state="no_se_puede"))
    pilot.work(app, "Word", "anotá hola")
    assert app.did == [] and "agregar" in m.asked[1].split("LO QUE YA HICISTE")[1]


def test_a_name_or_an_address_is_replaced_without_asking(mind):
    app = Notes()
    app.editing, app.text = True, "https://www.youtube.com/watch?v=abcdefg"
    mind(_plan(("escribir", 2, "https://github.com"), state="listo"))
    assert pilot.work(app, "Notas", "entrá a github").ok and app.text == "https://github.com"


def test_a_failed_step_is_told_and_another_way_is_tried(mind):
    app = Notes()
    app.dead = ("Archivo",)
    m = mind(_plan(("apretar", 1)), _plan(("teclas", 0, "", "f2")), _plan(state="no_se_puede", why="no hay forma"))
    done = pilot.work(app, "Notas", GOAL)
    assert app.did == ["Archivo", "f2"] and "desactivado" in m.asked[1]
    assert not done.ok and "no hay forma" in done.said


def _with_shortcut(app, combo):
    """The app's menu shows the shortcut of "Nueva nota"."""
    read = app.read

    def shown():
        screen = read()
        for c in screen.controls:
            if c.name == "Nueva nota":
                c.shortcut = combo
        return screen
    app.read = shown
    return app


def test_a_shortcut_the_program_does_not_show_is_not_guessed(mind):
    """Ctrl+S saves in an English Notepad; in a Spanish one it is Ctrl+G and Ctrl+A opens a file."""
    app = Notes()
    m = mind(_plan(("teclas", 0, "", "ctrl+s")), _plan(("teclas", 0, "", "ctrl+z"), ("teclas", 0, "", "esc")),
             _plan(state="no_se_puede"))
    pilot.work(app, "Notas", GOAL)
    assert app.did == ["ctrl+z", "esc"] and "idioma" in m.asked[1] and "menú" in m.asked[1]


def test_a_shortcut_seen_in_a_menu_is_used_and_kept_for_the_next_time(mind):
    app = _with_shortcut(Notes(), "Ctrl+U")
    mind(_plan(("apretar", 1)), _plan(("teclas", 0, "", "ctrl+u")), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", GOAL)
    assert app.did == ["Archivo", "ctrl+u"]
    app, m = Notes(), mind(_plan(("teclas", 0, "", "ctrl+u")), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", "otra cosa")
    assert app.did == ["ctrl+u"] and "Nueva nota = Ctrl+U" in m.asked[0]


def test_a_program_without_menus_takes_any_shortcut(mind):
    app = Notes()
    app.read = lambda: ui.build("Web", [Row("Window", "Web", 0)] + [Row("Button", b, 1, can={"press"}) for b in "ABCD"])
    mind(_plan(("teclas", 0, "", "ctrl+l")), _plan(state="no_se_puede"))
    pilot.work(app, "Web", "buscá algo")
    assert app.did == ["ctrl+l"]


@pytest.mark.parametrize("goal, title, tab, ok", [
    ("agregá pan y guardá", "*compras.txt - Notepad", "", False), ("agregá pan y guardá", "compras.txt - Notepad", "", True),
    ("guardalo", "Notepad", "compras.txt. Modified.", False), ("guardalo", "Notepad", "compras.txt. Unmodified.", True),
    ("agregá pan", "*compras.txt - Notepad", "", True), ("cerrá sin guardar", "*compras.txt - Notepad", "", True)])
def test_an_unsaved_file_is_not_saved_whatever_the_judge_says(monkeypatch, goal, title, tab, ok):
    monkeypatch.setattr(pilot, "_ask", lambda p: '{"ok": true, "why": "listo para guardar"}')
    screen = ui.build(title, [Row("Window", title, 0), Row("TabItem", tab, 1, can={"select"}, on=True)])
    said = pilot._proved(goal, Notes(), screen, [])
    assert said[0] is ok and (ok or "sin guardar" in said[1])


def test_a_wrong_number_with_the_right_name_presses_the_name(mind):
    app = Notes()
    app.editing = True
    wrong = {"pasos": [{"hacer": "apretar", "n": 5, "control": "Guardar"}], "estado": "no_se_puede"}
    mind(wrong)
    pilot.work(app, "Notas", "guardá la nota")
    assert app.did == ["Guardar"]


def _named(*steps, state="sigo"):
    """A plan whose steps say the name of their control, as the light models write them."""
    return {"pasos": [dict(zip(("hacer", "n", "control", "texto"), s)) for s in steps], "estado": state, "por_que": ""}


PAD = ui.build("Notepad", [
    Row("Window", "Notepad", 0), Row("Document", "Text editor", 1, can={"value"}), Row("MenuItem", "File", 1, can={"expand"}),
    Row("MenuItem", "Save", 2, can={"press"}), Row("MenuItem", "Save as", 2, can={"press"}),
    Row("TabItem", "Guía de Google Flow (. Modified.", 1, can={"select"}), Row("Button", "Reproducir Lista 1", 1, can={"press"})])


@pytest.mark.parametrize("n, called, name", [
    (3, "Save", "Save"), (5, "Save", "Save"), (4, "Save", "Save"),  # the name wins
    (3, "menú «Save» (Ctrl+G)", "Save"), (5, "4 menú «Save as» (Ctrl+Shift+S)", "Save as"),  # the whole line of the list
    (2, "Save as = Ctrl+Shift+S", "Save as"), (2, "botón Save", "Save"), (5, "Guía de Google", "Guía de Google Flow (. Modified."),
    (6, "Reproducir", "Reproducir Lista 1"), (1, "Editor de texto", "Text editor"), (1, "área de escritura", "Text editor"),
    (2, "", "File"), (2, "Print", None), (5, "Open", None), (99, "Print", None), (3, "Save all", None), (4, "Save all", None)])
def test_a_control_is_the_one_it_names(n, called, name):
    """Notepad: "Save" was not on the list, its number was a tab of his, and she pressed the tab."""
    found = pilot._pick(PAD, {"do": "add" if name == "Text editor" else "press", "n": n, "called": called})
    assert (found.name if found else None) == name


def test_what_a_step_opens_is_used_by_the_next_one(mind):
    """The menu is planned whole: its options are found by name once it is open."""
    app = Notes()
    m = mind(_named(("apretar", 1, "Archivo"), ("apretar", 4, "Nueva nota"), ("escribir", 2, "Contenido", "comprar pan"),
                    ("apretar", 9, "Guardar"), state="listo"))
    assert pilot.work(app, "Notas", GOAL).ok and len(m.asked) == 1
    assert app.did == ["Archivo", "Nueva nota", "Contenido=comprar pan", "Guardar"]


def test_a_name_that_is_not_there_is_told_and_nothing_else_is_pressed(mind):
    app = Notes()
    m = mind(_named(("apretar", 1, "Archivo"), ("apretar", 3, "Exportar")), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", "exportá las notas")
    assert app.did == ["Archivo"] and "«Exportar» no está en la lista" in m.asked[1]


def test_an_open_menu_is_not_closed_by_pressing_it_again(mind):
    app = Notes()
    app.menu = True
    mind(_named(("apretar", 1, "Archivo"), ("apretar", 2, "Nueva nota")), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", GOAL)
    assert app.did == ["Nueva nota"]


@pytest.mark.parametrize("answer", [
    '{"pasos": [], "estado": "listo", "por_que": "abr\\u00 el men\\u00uacute; File"}',
    '```json\n{"pasos": [], "estado": "listo", "por_que": "dos\nlíneas"}\n```'])
def test_a_badly_written_accent_does_not_lose_the_answer(answer):
    assert pilot._plan(answer)[1] == "listo"


class Pad(Notes):
    """A notepad whose tab says "Modified" until its menu saves."""

    def __init__(self):
        super().__init__()
        self.changed = False

    def read(self):
        rows = [Row("Window", "Notepad", 0), Row("Document", "Text editor", 1, can={"value"}, value=self.text),
                Row("TabItem", f"compras.txt. {'Modified' if self.changed else 'Unmodified'}.", 1, can={"select"}, on=True),
                Row("MenuItem", "File", 1, can={"expand"}, open=self.menu)]
        return ui.build("Notepad", rows + ([Row("MenuItem", "Save", 2, can={"press"})] if self.menu else []))

    def press(self, c):
        self.did.append(c.name)
        self.menu = c.name == "File" and not self.menu
        self.changed = self.changed and c.name != "Save"

    def write(self, c, text, add=False):
        super().write(c, text, add)
        self.changed = True


SAVING = _named(("agregar", 1, "Text editor", "pan"), ("apretar", 3, "File"), ("apretar", 4, "Save"))


def test_when_it_is_saved_the_proof_is_looked_for_at_once(mind, monkeypatch):
    """She kept pressing things after the file was saved."""
    seen = []
    monkeypatch.setattr(pilot, "_proved", lambda goal, window, screen, history: seen.append(history[-1]) or (True, "está"))
    app, m = Pad(), mind(SAVING)
    assert pilot.work(app, "Notepad", "agregá pan y guardá").ok
    assert app.did == ["Text editor=pan", "File", "Save"] and len(m.asked) == 1 and "quedó guardado" in seen[0]


def test_saved_but_not_finished_goes_on_from_there(mind, monkeypatch):
    looks = iter([(False, "falta la leche"), (True, "está")])
    monkeypatch.setattr(pilot, "_proved", lambda *a: next(looks))
    app, m = Pad(), mind(SAVING, _named(("agregar", 1, "Text editor", " y leche"), state="listo"))
    assert pilot.work(app, "Notepad", "agregá pan, guardá, y agregá leche").ok
    assert "falta la leche" in m.asked[1] and "Dijiste" not in m.asked[1]
    assert len(memory.load("Notepad")["known"][0]["steps"]) == 4  # what went before was no wrong turn


def test_a_job_without_saving_does_not_ask_for_proof_before_time(mind):
    app, m = Pad(), mind(SAVING, _plan(state="listo"))
    assert pilot.work(app, "Notepad", "agregá pan").ok and len(m.asked) == 2


def test_what_she_wrote_is_read_back_and_told_to_the_judge(mind, monkeypatch):
    told = []
    monkeypatch.setattr(pilot, "_proved", lambda goal, window, screen, history: told.append(history[-1]) or (True, "está"))
    mind(_named(("agregar", 1, "Text editor", "pan"), state="listo"))
    assert pilot.work(Pad(), "Notepad", "agregá pan").ok and "quedó escrito" in told[0]
    app = Pad()  # the program mixed it up, and she repeats what she knows
    app.kept = lambda c, text: False
    app.holds = lambda c: "lista⏎pna"
    m = mind(_plan(state="no_se_puede"))
    pilot.work(app, "Notepad", "agregá pan")
    assert len(told) == 1 and "no quedó como lo mandé" in m.asked[0] and "pna" in m.asked[0]


ADD = _named(("agregar", 1, "Text editor", "\npan"), state="listo")


@pytest.mark.parametrize("goal, times", [("agregá pan", 1), ("agregá pan dos veces", 2), ("agregá pan, leche y pan", 2)])
def test_a_judge_that_is_wrong_does_not_make_her_write_it_again(mind, monkeypatch, goal, times):
    looks = iter([(False, "no veo la línea"), (True, "ahora sí")])
    monkeypatch.setattr(pilot, "_proved", lambda *a: next(looks))
    app, m = Pad(), mind(ADD, ADD, _plan(state="listo"))
    assert pilot.work(app, "Notepad", goal).ok and app.text.count("pan") == times
    assert ("ya quedó escrito" in m.asked[-1]) is (times == 1)


@pytest.mark.parametrize("goal, text, after", [
    ("agregá una línea que diga pan", "pan", "\npan"), ("agregá un renglón: pan", "\npan", "\npan"),
    ("agregá la palabra pan al final", " pan", " pan")])
def test_a_line_of_its_own_starts_on_a_new_line(mind, goal, text, after):
    """The model forgot the line break and two of his lines became one."""
    app = Pad()
    app.text = HIS
    mind(_named(("agregar", 1, "Text editor", text), state="listo"))
    assert pilot.work(app, "Notepad", goal).ok and app.text == HIS + after


def test_a_job_learned_without_the_line_break_gets_it_too(mind):
    goal = "agregá una línea que diga pan"
    memory.remember("Notepad", goal, [{"do": "add", "text": "pan", "keys": "", "role": "Document", "name": "Text editor"}],
                    ["compras.txt. Modified. (elegida)"])
    app, m = Pad(), mind()
    app.text = HIS
    assert pilot.work(app, "Notepad", goal).ok and app.text == HIS + "\npan" and not m.asked


def test_the_judge_knows_a_long_text_is_cut_and_looks_only_at_what_was_asked(monkeypatch):
    asked = []
    monkeypatch.setattr(pilot, "_ask", lambda p: asked.append(p) or '{"ok": true, "why": "está"}')
    pilot._proved("agregá pan", Notes(), Notes().read(), ["agregar «pan» → quedó escrito"])
    assert "cortado" in asked[0] and "quedó escrito" in asked[0] and "de antes" in asked[0]


def test_the_menus_she_opens_are_kept_for_the_next_time(mind):
    mind(_named(("apretar", 1, "Archivo")), _plan(state="no_se_puede"))
    pilot.work(Notes(), "Notas", GOAL)
    assert memory.load("Notas")["menus"] == {"Archivo": ["Nueva nota", "Borrar todo"]}
    m = mind(_plan(state="no_se_puede"))
    pilot.work(Notes(), "Notas", "otra cosa")
    assert "Archivo > Nueva nota, Borrar todo" in m.asked[0]


def test_the_proof_is_read_before_it_is_looked_at(monkeypatch):
    from core import screen_grounding as sg
    looked = []
    monkeypatch.setattr(sg, "achieved", lambda *a: looked.append(1) or (True, "se ve"))
    app = Notes()
    monkeypatch.setattr(pilot, "_ask", lambda p: '{"ok": true, "why": "la lista muestra la nota"}')
    assert pilot._proved("x", app, app.read(), []) == (True, "la lista muestra la nota") and not looked
    monkeypatch.setattr(pilot, "_ask", lambda p: '{"ok": null, "why": "hay que verlo"}')
    assert pilot._proved("x", app, app.read(), []) == (True, "se ve") and looked


def test_an_unknown_number_is_never_pressed(mind):
    app = Notes()
    m = mind(_plan(("apretar", 99)), _plan(state="no_se_puede"))
    pilot.work(app, "Notas", GOAL)
    assert app.did == [] and "99" in m.asked[1]


def test_the_owner_taking_the_mouse_pauses_and_the_step_is_done_again(mind, monkeypatch):
    from core import pc_console
    app, waited = Notes(), []
    monkeypatch.setattr(pc_console, "wait_until_free", lambda *a, **k: waited.append(1))
    real, hits = app.press, []

    def press(c):
        hits.append(c.name)
        if len(hits) == 1:
            raise pc_console.OwnerMoved()
        real(c)
    app.press = press
    mind(*FIRST)
    assert pilot.work(app, "Notas", GOAL).ok
    assert waited == [1] and hits[:2] == ["Archivo", "Archivo"]


def test_a_program_without_controls_is_left_to_her_eyes(mind):
    app, m = Notes(), mind()
    app.read = lambda: ui.build("Juego", [Row("Window", "Juego", 0), Row("Pane", "", 1)])
    done = pilot.work(app, "Juego", "abrí el mapa")
    assert done.blind and not done.ok and not m.asked


# ── what she remembers ──

def test_the_second_time_no_model_is_asked(mind):
    mind(*FIRST)
    assert pilot.work(Notes(), "Notas", GOAL).ok
    app, m = Notes(), mind()
    done = pilot.work(app, "Notas", "Eris, creá una nota que diga comprar pan, porfa")
    assert done.ok and not m.asked and app.notes == ["vieja", "comprar pan"]


def test_a_wrong_turn_is_not_part_of_what_she_remembers(mind, monkeypatch):
    looks = iter([(False, "dice otra cosa"), (True, "ahora sí")])
    monkeypatch.setattr(pilot, "_proved", lambda *a: next(looks))
    app = Notes()
    app.editing = True
    mind(_plan(("escribir", 2, "comprar pam"), state="listo"), _plan(("escribir", 2, "comprar pan"), ("apretar", 3), state="listo"))
    assert pilot.work(app, "Notas", GOAL).ok
    steps = memory.load("Notas")["known"][0]["steps"]
    assert [s["name"] for s in steps] == ["Contenido", "Guardar"] and steps[0]["text"] == "{1}"


def test_the_same_request_with_another_text_is_the_same_job(mind):
    mind(*FIRST)
    pilot.work(Notes(), "Notas", GOAL)
    app, m = Notes(), mind()
    assert pilot.work(app, "Notas", "Creá una nota que diga Llamar a Ana el Lunes").ok
    assert not m.asked and app.notes[-1] == "Llamar a Ana el Lunes"


def test_a_repeated_text_keeps_its_own_line(mind):
    app = Notes()
    app.editing, app.text = True, HIS
    mind(_plan(("agregar", 2, "\ncomprar pan"), state="listo"))
    assert pilot.work(app, "Notas", "agregá una línea que diga comprar pan").ok
    pilot.work(app, "Notas", "agregá una línea que diga comprar leche")
    assert app.text == HIS + "\ncomprar pan\ncomprar leche"


def test_repeating_a_job_never_overwrites_what_he_wrote(mind):
    app = Notes()
    app.editing = True
    mind(_plan(("escribir", 2, "comprar pan"), state="listo"))
    assert pilot.work(app, "Notas", "anotá comprar pan").ok and app.text == "comprar pan"
    his = Notes()
    his.editing, his.text = True, HIS
    m = mind(_plan(state="no_se_puede"))
    pilot.work(his, "Notas", "anotá comprar leche")
    assert his.text == HIS and "agregar" in m.asked[0].split("LO QUE YA HICISTE")[1]


def test_when_the_program_changed_she_thinks_again_from_there(mind):
    mind(*FIRST)
    pilot.work(Notes(), "Notas", GOAL)
    app = Notes()
    read = app.read

    def renamed():
        screen = read()
        for c in screen.controls:
            if c.name == "Guardar":
                c.name = "Aceptar"
        return screen
    app.read = renamed
    real = app.press
    app.press = lambda c: real(ui.Control(c.n, c.role, "Guardar") if c.name == "Aceptar" else c)
    m = mind(_plan(("apretar", 3), state="listo"))
    assert pilot.work(app, "Notas", GOAL).ok
    assert len(m.asked) == 1 and "escribir" in m.asked[0]  # it knows what was already done
    assert app.notes == ["vieja", "comprar pan"]


def test_a_similar_job_is_shown_to_the_model_as_an_example(mind):
    mind(*FIRST)
    pilot.work(Notes(), "Notas", GOAL)
    m = mind(_plan(state="no_se_puede"))
    pilot.work(Notes(), "Notas", "creá dos notas distintas")
    assert "Nueva nota" in m.asked[0] and "Guardar" in m.asked[0]


def test_what_did_not_work_is_never_remembered(mind, monkeypatch):
    monkeypatch.setattr(pilot, "_proved", lambda *a: (False, "nada"))
    mind(_plan(("apretar", 1), state="listo"), *[_plan(state="listo")] * 4)
    pilot.work(Notes(), "Notas", GOAL)
    assert not memory.load("Notas").get("known")


def test_guides_are_listed_told_and_forgotten(mind):
    mind(*FIRST)
    pilot.work(Notes(), "Notas", GOAL)
    assert [g["name"] for g in memory.everything()] == ["Notas"]
    told = memory.tell(memory.load("notas"))
    assert "creá una nota que diga" in told and "Nueva nota" in told
    assert memory.forget("Notas") and not memory.everything()


def test_a_broken_guide_is_kept_aside_and_she_starts_again(mind):
    memory.DIR.mkdir(parents=True)
    (memory.DIR / "notas.json").write_text("{", encoding="utf-8")
    assert memory.load("Notas") == {"name": "Notas"}
    assert (memory.DIR / "notas.broken").exists()


# ── learning a program ──

def test_she_walks_the_menus_without_running_anything(mind):
    app = Notes()
    app.expand = lambda c, on=True: setattr(app, "menu", on)
    _with_shortcut(app, "Ctrl+U")
    m = mind({"para_que": "tomar notas", "partes": ["Archivo: crear y borrar"], "atajos": ["Ctrl+N: nueva", "F11: pantalla completa"],
              "como": [{"tarea": "crear una nota", "pasos": "Archivo > Nueva nota"}]})
    guide = pilot.study(app, "Notas")
    assert app.did == [] and app.notes == ["vieja"] and app.menu is False
    assert guide["menus"] == {"Archivo": ["Nueva nota (Ctrl+U)", "Borrar todo"]}
    assert guide["keys"] == {"Nueva nota": "Ctrl+U"} and guide["shortcuts"] == ["F11: pantalla completa"]  # not the guess
    assert "Borrar todo" in m.asked[0] and memory.load("Notas")["about"] == "tomar notas"
    m = mind(_plan(state="no_se_puede"))
    pilot.work(Notes(), "Notas", "hacé una lista")
    assert "Archivo > Nueva nota" in m.asked[0]  # and uses what she learned
