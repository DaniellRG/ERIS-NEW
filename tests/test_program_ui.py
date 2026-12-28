"""A program's window as a numbered list of controls (core/program_ui.py, eris-programs S2-S3)."""
import pytest

from core import program_ui as ui
from core.program_ui import Row


def _row(role, name="", depth=1, **kw):
    return Row(role=role, name=name, depth=depth, **kw)


def _obs():
    return ui.build("OBS 31.0 - Perfil: Sin título", [
        _row("Window", "OBS 31.0 - Perfil: Sin título", 0),
        _row("TitleBar", "", 1), _row("Button", "Minimizar", 2, can={"press"}), _row("Button", "Cerrar", 2, can={"press"}),
        _row("MenuBar", "", 1), _row("MenuItem", "Archivo", 2, can={"expand"}, open=False),
        _row("Group", "Controles", 1),
        _row("Button", "Iniciar grabación", 2, can={"press"}, shortcut="Ctrl+R"),
        _row("CheckBox", "Modo estudio", 2, can={"toggle"}, on=False),
        _row("Text", "Nombre del archivo", 2), _row("Edit", "", 2, can={"value"}, value="video.mkv"),
        _row("Button", "Pausar", 2, can={"press"}, enabled=False),
        _row("Text", "CPU: 0.3%", 1),
    ])


def test_a_window_is_a_numbered_list_without_its_title_bar():
    screen = _obs()
    assert [(c.n, c.role, c.name) for c in screen.controls] == [
        (1, "MenuItem", "Archivo"), (2, "Button", "Iniciar grabación"), (3, "CheckBox", "Modo estudio"),
        (4, "Edit", "Nombre del archivo"), (5, "Button", "Pausar")]
    assert screen.controls[1].where == "Controles"
    assert "CPU: 0.3%" in screen.texts


def test_the_list_shows_name_state_value_and_shortcut():
    text = ui.describe(_obs())
    assert "2 botón «Iniciar grabación» (Ctrl+R)" in text
    assert "3 casilla «Modo estudio» (sin marcar)" in text
    assert "4 campo «Nombre del archivo» = «video.mkv»" in text
    assert "5 botón «Pausar» (desactivado)" in text
    assert "1 menú «Archivo» (cerrado)" in text and "CPU: 0.3%" in text


def test_a_long_text_shows_how_it_ends():
    """She added a line at the end, only saw the beginning, took it for lost and added it twice more."""
    def pad(text):
        return ui.build("Notepad", [_row("Window", "Notepad", 0), _row("Document", "Texto", can={"value"}, value=text)])
    long = "lista de prueba\r" + "cosas para la casa\r" * 40
    before, after = pad(long), pad(long + "comprar piña")
    assert "lista de prueba" in ui.line(after.controls[0]) and "comprar piña»" in ui.line(after.controls[0])
    assert len(ui.line(after.controls[0])) < 200 and len(after.controls[0].value) == ui.VALUE_SHOWN
    assert "comprar piña" in ui.changes(before, after)[0][0]


@pytest.mark.parametrize("held, text, found, kept", [
    ("uno\r\ncomprar piña", "\ncomprar piña", None, True), ("uno\rcomprar pina", "\ncomprar piña", None, False),
    ("Comprar “pan”", 'comprar "pan"', None, True),  # Word writes its own capitals and quotes
    ("x" * 4000, "\nfin del cuento", True, True), ("x" * 4000, "\nfin del cuento", False, False), ("", "hola", None, None)])
def test_what_was_written_is_looked_for_in_the_field(monkeypatch, held, text, found, kept):
    """A page longer than what is read is searched by Windows; a field that shows nothing cannot tell."""
    asked = []
    monkeypatch.setattr(ui, "_value", lambda el: held)
    monkeypatch.setattr(ui, "_finds", lambda el, line: asked.append(line) or found)
    assert ui.Window(1).kept(ui.Control(1, "Document", "Texto"), text) is kept
    assert asked == (["fin del cuento"] if len(held) >= 4000 else [])


def test_a_password_field_never_shows_what_it_holds():
    screen = ui.build("Entrar", [_row("Window", "Entrar", 0),
                                 _row("Edit", "Contraseña", password=True, value="hunter2", can={"value"})])
    assert screen.controls[0].password and screen.controls[0].value == ""
    assert "hunter2" not in ui.describe(screen) and "contraseña" in ui.describe(screen).lower()


def test_a_long_list_keeps_what_the_goal_names_and_says_how_many_are_left_out():
    rows = [_row("Window", "Correo", 0)] + [_row("Button", f"Botón {chr(65 + i % 26)}{chr(65 + i // 26)}", can={"press"})
                                            for i in range(200)]
    rows.append(_row("Button", "Exportar vídeo", can={"press"}))
    text = ui.describe(ui.build("Correo", rows), goal="exportá el video", limit=50)
    assert "201 botón «Exportar vídeo»" in text
    assert text.count("botón «") == 50 and "151 más" in text


def test_a_nameless_button_is_known_by_its_help_or_left_out():
    screen = ui.build("X", [_row("Window", "X", 0), _row("Button", "", help="Compartir", can={"press"}),
                            _row("Button", "", can={"press"})])
    assert [c.name for c in screen.controls] == ["Compartir"]


def test_what_only_decorates_is_not_a_control():
    screen = ui.build("Descargas", [
        _row("Window", "Descargas", 0),
        _row("ScrollBar", "Vertical", 1), _row("Button", "Línea arriba", 2, can={"press"}),
        _row("MenuItem", "Archivo", 1, can={"expand"}), _row("Custom", "Archivo", 2, can={"press"}),
        _row("ListItem", "Inicio Voces Estudio", 1), _row("Hyperlink", "Inicio", 2, can={"press"}, value="https://x/y"),
        _row("Document", "Página", 1, can={"value"}, value="https://x", readonly=True),
        _row("Edit", "Tamaño", 2, can={"value"}, value="424 KB", readonly=True),
        _row("Custom", "Tarjeta", 1, can={"press"})])
    assert [c.name for c in screen.controls] == ["Archivo", "Inicio", "Tarjeta"]
    assert "Tamaño: 424 KB" in screen.texts
    assert "https" not in ui.describe(screen)


@pytest.mark.parametrize("said, expected", [
    ("OBS Studio", 20), ("obs", 20), ("ClipForge", 30), ("bloc de notas", 40), ("Firefox", 10), ("Photoshop", 0)])
def test_the_window_of_a_program_is_its_own_not_a_page_about_it(monkeypatch, said, expected):
    windows = {10: "Tutorial de OBS Studio y ClipForge - YouTube — Mozilla Firefox", 20: "OBS 31.0 - Perfil: Sin título",
               30: "ClipForge Studio", 40: "ideas.txt: Bloc de notas"}
    programs = {10: "firefox", 20: "obs64", 30: "clipforgestudio", 40: "notepad"}
    apps = [("OBS Studio", r"{6D80}\obs-studio\bin\64bit\obs64.exe"), ("ClipForge Studio", r"C:\x\ClipForgeStudio.exe"),
            ("Bloc de notas", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"), ("Firefox", r"C:\f\firefox.exe")]
    from actions import open_app
    monkeypatch.setattr(open_app, "_top_windows", lambda: windows)
    monkeypatch.setattr(open_app, "_window_program", lambda h: programs[h])
    monkeypatch.setattr(open_app, "_start_apps", lambda: apps)
    monkeypatch.setattr(ui, "_minimized", lambda h: False)
    monkeypatch.setattr(ui, "_mine", lambda h: False)
    assert ui.find_window(said) == expected


def test_a_site_is_found_in_the_browser_that_shows_it_but_an_installed_program_is_not(monkeypatch):
    from actions import open_app
    monkeypatch.setattr(open_app, "_top_windows", lambda: {10: "Lofi y OBS Studio - YouTube — Mozilla Firefox"})
    monkeypatch.setattr(open_app, "_window_program", lambda h: "firefox")
    monkeypatch.setattr(open_app, "_start_apps", lambda: [("OBS Studio", r"C:\x\obs64.exe")])
    monkeypatch.setattr(ui, "_minimized", lambda h: False)
    monkeypatch.setattr(ui, "_mine", lambda h: False)
    assert ui.find_window("YouTube") == 10 and ui.find_window("obs") == 0 and ui.find_window("Netflix") == 0


def test_her_own_window_is_never_the_program(monkeypatch):
    from actions import open_app
    monkeypatch.setattr(open_app, "_top_windows", lambda: {5: "ERIS - obs"})
    monkeypatch.setattr(open_app, "_window_program", lambda h: "pythonw")
    monkeypatch.setattr(open_app, "_start_apps", lambda: [])
    monkeypatch.setattr(ui, "_minimized", lambda h: False)
    monkeypatch.setattr(ui, "_mine", lambda h: True)
    assert ui.find_window("obs") == 0


def test_a_step_finds_its_control_again_even_when_a_counter_changed():
    screen = ui.build("Chat", [_row("Window", "Chat", 0), _row("Button", "Mensajes (12)", can={"press"}),
                               _row("Button", "Enviar", id="send", can={"press"}),
                               _row("ListItem", "Enviar", can={"select"})])
    assert ui.match(screen, {"role": "Button", "name": "Mensajes (3)"}).n == 1
    assert ui.match(screen, {"role": "Button", "name": "Enviar"}).n == 2
    assert ui.match(screen, {"role": "Button", "name": "Mandar", "id": "send"}).n == 2
    assert ui.match(screen, {"role": "Button", "name": "Borrar"}) is None


def test_what_changed_between_two_looks():
    after = _obs()
    after.controls[1].name = "Detener grabación"
    came, went = ui.changes(_obs(), after)
    assert came == ["Detener grabación"] and went == ["Iniciar grabación"]


def test_a_number_that_changed_is_told_apart_from_a_new_window():
    def calc(shown):
        return ui.build("Calculadora", [_row("Window", "Calculadora", 0), _row("Text", f"Display is {shown}"),
                                        _row("Button", "One", can={"press"})])
    assert ui.changes(calc(12), calc(128)) == ([], [])
    assert ui.numbers(calc(12), calc(128)) == ["Display is 128"] and ui.numbers(calc(12), calc(12)) == []


@pytest.mark.parametrize("role, can, expected", [
    ("Button", {"press"}, "Invoke"), ("CheckBox", {"toggle", "press"}, "Toggle"), ("TabItem", {"select"}, "Select"),
    ("MenuItem", {"expand", "press"}, "Expand"), ("Hyperlink", {"press"}, "Invoke"), ("ListItem", {"select", "press"}, "Select"),
    ("Text", {"default"}, "DoDefaultAction"), ("ComboBox", {"expand", "value"}, "Expand")])
def test_each_control_is_pressed_its_own_way(monkeypatch, role, can, expected):
    done = []
    monkeypatch.setattr(ui, "_call", lambda el, pattern, method, *a: done.append(method) or True)
    window = ui.Window(1)
    monkeypatch.setattr(window, "_real_click", lambda c, double=False: done.append("mouse"))
    window.press(ui.Control(1, role, "x", can=frozenset(can)))
    assert done == [expected]


def test_a_control_windows_cannot_press_gets_a_real_click(monkeypatch):
    done = []
    monkeypatch.setattr(ui, "_call", lambda *a: False)
    window = ui.Window(1)
    monkeypatch.setattr(window, "_real_click", lambda c, double=False: done.append(c.name))
    window.press(ui.Control(1, "Button", "Aceptar", can=frozenset({"press"})))
    assert done == ["Aceptar"]


def test_a_disabled_control_is_not_pressed(monkeypatch):
    monkeypatch.setattr(ui, "_call", lambda *a: pytest.fail("pressed"))
    with pytest.raises(ui.ProgramError, match="desactivado"):
        ui.Window(1).press(ui.Control(1, "Button", "Pausar", enabled=False, can=frozenset({"press"})))


def test_a_password_is_never_written(monkeypatch):
    monkeypatch.setattr(ui, "_call", lambda *a: pytest.fail("written"))
    with pytest.raises(ui.ProgramError, match="contraseña"):
        ui.Window(1).write(ui.Control(1, "Edit", "Clave", password=True, can=frozenset({"value"})), "x")


def test_writing_is_read_back_and_falls_to_the_keyboard_when_it_did_not_stay(monkeypatch):
    held, typed = {"v": "hola"}, []

    def call(el, pattern, method, *args):
        held["v"] = args[0] if el == "good" else held["v"]
        return True
    monkeypatch.setattr(ui, "_call", call)
    monkeypatch.setattr(ui, "_value", lambda el: held["v"])
    window = ui.Window(1)
    monkeypatch.setattr(window, "_type", lambda c, text, add: typed.append(text))
    window.write(ui.Control(1, "Edit", "Nota", can=frozenset({"value"}), el="good"), " mundo", add=True)
    assert held["v"] == "hola mundo" and not typed
    window.write(ui.Control(1, "Edit", "Nota", can=frozenset({"value"}), el="bad"), "otra")
    assert typed == ["otra"]


def test_a_document_with_text_is_only_changed_with_the_keyboard(monkeypatch):
    """Setting its whole value would lose the format, what did not fit in the reading and the undo."""
    typed = []
    monkeypatch.setattr(ui, "_call", lambda el, pattern, method, *a: typed.append(("set", *a)) or True)
    held = {"v": "capítulo uno"}
    monkeypatch.setattr(ui, "_value", lambda el: held["v"])
    window = ui.Window(1)
    monkeypatch.setattr(window, "_type", lambda c, text, add: typed.append((text, add)))
    doc = ui.Control(1, "Document", "Texto", can=frozenset({"value"}), value="capítulo uno")
    window.write(doc, "fin", add=True)
    window.write(doc, "otro")
    assert typed == [("fin", True), ("otro", False)]


def test_an_added_line_leaves_no_empty_line_before_it(monkeypatch):
    typed = []
    monkeypatch.setattr(ui, "_value", lambda el: "uno\r")
    window = ui.Window(1)
    monkeypatch.setattr(window, "_type", lambda c, text, add: typed.append(text))
    doc = ui.Control(1, "Document", "Texto", can=frozenset({"value"}))
    window.write(doc, "\ndos", add=True)
    monkeypatch.setattr(ui, "_value", lambda el: "uno")
    window.write(doc, "\ndos", add=True)
    assert typed == ["dos", "\ndos"]
    monkeypatch.setattr(ui, "_value", lambda el: "")  # nothing written yet; a page that shows no text keeps it
    monkeypatch.setattr(ui, "_call", lambda *a: False)
    window.write(doc, "\nuno", add=True)
    window.write(ui.Control(1, "Document", "Página", can=frozenset()), "\nuno", add=True)
    assert typed[2:] == ["uno", "\nuno"]


@pytest.mark.parametrize("by_windows", [True, False])
def test_everything_is_selected_without_a_shortcut_that_depends_on_the_language(monkeypatch, by_windows):
    """Ctrl+A is "open" in a Spanish Notepad."""
    from core import pc_console
    sent = []
    monkeypatch.setattr(pc_console, "press", lambda keys, vm=None: sent.append(keys))
    monkeypatch.setattr(pc_console, "type_text", lambda text, vm=None: sent.append(("text", text)))
    monkeypatch.setattr(ui, "_run", lambda work, limit: None)
    monkeypatch.setattr(ui, "_select_all", lambda el: by_windows)
    window = ui.Window(1)
    monkeypatch.setattr(window, "_front", lambda: None)
    window._type(ui.Control(1, "Document", "Texto"), "nuevo", add=False)
    window._type(ui.Control(1, "Document", "Texto"), "", add=False)
    select = [] if by_windows else ["ctrl+home", "ctrl+shift+end"]
    assert sent == [*select, ("text", "nuevo"), *select, "delete"]


def test_a_menu_windows_lists_twice_counts_once():
    """An open menu is a window of its own and also hangs from the program's window."""
    entry = dict(role="MenuItem", name="Save", id="save", can={"press"}, box=(10, 10, 90, 30))
    screen = ui.build("Notepad", [_row("Window", "Notepad", 0), Row(depth=1, **entry), _row("MenuItem", "File", can={"expand"}),
                                  Row(depth=3, **entry), Row(depth=3, **{**entry, "box": (10, 40, 90, 60)})])
    assert [(c.name, c.box[1:2]) for c in screen.controls] == [("Save", (10,)), ("File", ()), ("Save", (40,))]


@pytest.mark.parametrize("said, combo", [
    ("Ctrl+G", "ctrl+g"), ("Ctrl + Mayús + S", "ctrl+shift+s"), ("shift+control+s", "ctrl+shift+s"), ("Supr", "delete"),
    ("Alt+F4", "alt+f4"), ("", "")])
def test_a_shortcut_is_written_in_one_way(said, combo):
    assert ui.combo(said) == combo


class _Menu(ui.Window):
    """A program whose File menu holds ``entries``; it writes down what was pressed."""

    def __init__(self, menu="Archivo", entries=("Abrir", "Guardar", "Guardar como"), asks=False):
        super().__init__(1)
        self.menu, self.entries, self.opened, self.did, self.asks = menu, entries, False, [], asks

    def blocked(self):
        return self.asks and bool(self.did)

    def settled(self, before=None, limit=3.0):
        rows = [_row("Window", "Notas", 0), _row("MenuItem", self.menu, can={"expand"}, open=self.opened)]
        return ui.build("Notas", rows + [_row("MenuItem", e, 2, can={"press"}) for e in self.entries if self.opened])

    def expand(self, c, on=True):
        self.opened = on

    def press(self, c):
        self.did.append(c.name)


def test_saving_goes_through_the_programs_own_menu():
    window = _Menu()
    assert window.save() and window.did == ["Guardar"]
    english = _Menu("File", ("Open", "Save", "Save as"))
    assert english.save() and english.did == ["Save"]
    assert _Menu(asks=True).save() is False  # a new file: it wants a name first
    without = _Menu(entries=("Abrir",))
    assert without.save() is None and without.did == [] and without.opened is False
    assert _Menu("Ayuda").save() is None


def test_line_breaks_are_seen():
    screen = ui.build("Nota", [_row("Window", "Nota", 0), _row("Document", "Texto", can={"value"}, value="uno\rdos\r\ntres")])
    assert "uno⏎dos⏎tres" in ui.describe(screen)


def test_a_terminal_is_never_typed_into(monkeypatch):
    monkeypatch.setattr(ui, "_class_name", lambda h: "CASCADIA_HOSTING_WINDOW_CLASS")
    with pytest.raises(ui.ProgramError, match="terminal"):
        ui.Window(1).keys("enter")
    with pytest.raises(ui.ProgramError, match="terminal"):
        ui.Window(1).write(ui.Control(1, "Edit", "x", can=frozenset({"value"})), "dir")
