"""Eris uses her own bar (tool eris_bar)."""
from datetime import date, timedelta

import pytest

from actions import eris_bar as tool
from core import bar_desk, bar_keep, turn_notes
from core.permission_gate import PermissionGate

ask = tool.eris_bar


class Bar:
    def __init__(self): self.did = []
    def open_up(self): self.did.append("open")
    def close_up(self): self.did.append("close")
    def turn_to(self, page): self.did.append(page)
    def dress(self, look): self.did.append(look)
    def stay(self, seconds): pass
    def put_on(self, edge): self.did.append(edge)
    def redress(self): self.did.append("again")


@pytest.fixture
def bar(monkeypatch):
    found = Bar()
    monkeypatch.setattr(tool, "_on_the_bar", lambda work: work(found) or True)
    return found


def test_she_opens_the_page_he_names(bar):
    assert "calendar" in ask({"action": "show", "page": "Calendario"}) and "home" in ask({})
    assert "Hay: home" in ask({"action": "show", "page": "cocina"})
    ask({"action": "look", "look": "claro"})
    assert "negro, cristal y claro" in ask({"action": "look", "look": "verde"})
    ask({"action": "close"})
    ask({"action": "show", "page": "cámara"})
    assert bar.did == ["open", "calendar", "open", "home", "light", "close", "open", "camera"]


def test_she_moves_it_to_an_edge_or_lets_it_float(bar):
    assert ask({"action": "place", "where": "Izquierda"}) == "La barra quedó pegada a la izquierda."
    assert ask({"action": "place", "where": "suelta"}) == "La barra quedó suelta."
    assert "arriba, abajo" in ask({"action": "place", "where": "el techo"}) and bar.did == ["left", "free"]


@pytest.fixture
def kept(monkeypatch):
    """The settings of the bar, in memory."""
    found = {}
    monkeypatch.setattr(bar_desk, "config", lambda: found)
    monkeypatch.setattr(bar_desk, "_save", lambda **new: found.update(new))
    return found


def test_she_changes_its_size(bar, kept):
    assert ask({"action": "size", "size": "Grande"}) == "La barra ahora es grande." and kept == {"bar_size": "large"}
    assert ask({"action": "size", "size": "más chica"}) == "La barra ahora es normal."
    assert ask({"action": "size", "size": "mas chica"}) == "La barra ahora es chica."
    assert ask({"action": "size", "size": "más chica"}) == "La barra ya es chica: no hay una menor."
    assert "chica, normal o grande" in ask({"action": "size", "size": "enorme"})
    assert kept == {"bar_size": "small"} and bar.did == ["again"] * 3


def test_she_hides_a_page_and_shows_it_again(bar, kept):
    assert "Oculté Aplicaciones" in ask({"action": "hide_page", "page": "aplicaciones"})
    assert bar_desk.hidden() == ["apps"]
    assert "ya estaba oculta" in ask({"action": "hide_page", "page": "apps"})
    said = ask({"action": "pages"})
    assert said.startswith("Páginas de la barra: 1. Inicio, 2. Música") and said.endswith("Ocultas: Aplicaciones.")
    assert "Aplicaciones vuelve" in ask({"action": "add_page", "page": "programas"}) and bar_desk.hidden() == []
    assert "ya estaba a la vista" in ask({"action": "add_page", "page": "apps"})
    assert "Ocultas" not in ask({"action": "pages"}) and bar.did == ["again"] * 2


def test_the_first_page_and_hers_always_stay(bar, kept):
    for page in ("inicio", "eris"):
        assert "no se puede ocultar" in ask({"action": "hide_page", "page": page})
    assert kept == {} and bar.did == []


def test_she_moves_a_page(bar, kept):
    assert ask({"action": "move_page", "page": "cámara", "to": "2"}) == "Cámara quedó en el lugar 2."
    assert bar_desk.shown()[:3] == ["home", "camera", "music"]
    assert ask({"action": "move_page", "page": "música", "to": "última"}) == "Música quedó en el lugar 11."
    assert ask({"action": "move_page", "page": "charla", "to": "primera"}) == "Charla quedó en el lugar 1."
    assert bar_desk.shown()[0] == "chat" and bar_desk.shown()[-1] == "music"
    assert ask({"action": "move_page", "page": "charla", "to": 99}) == "Charla quedó en el lugar 11."
    assert "Falta el lugar" in ask({"action": "move_page", "page": "charla", "to": "por ahí"})
    assert "no existe" in ask({"action": "move_page", "page": "cocina", "to": 1})
    ask({"action": "hide_page", "page": "charla"})
    assert "está oculta" in ask({"action": "move_page", "page": "charla", "to": 1})


def test_a_change_that_could_not_be_kept_is_said(bar, monkeypatch):
    def busy(**_new):
        raise OSError("busy")
    monkeypatch.setattr(bar_desk, "config", lambda: {})
    monkeypatch.setattr(bar_desk, "_save", busy)
    for request in ({"action": "size", "size": "grande"}, {"action": "hide_page", "page": "apps"},
                    {"action": "move_page", "page": "apps", "to": 1}):
        assert "No pude guardar" in ask(request)
    assert bar.did == []


def test_without_the_bar_its_size_and_pages_stay_as_they_were(monkeypatch, kept):
    monkeypatch.setattr(tool, "_on_the_bar", lambda work: False)
    for request in ({"action": "size", "size": "grande"}, {"action": "hide_page", "page": "apps"},
                    {"action": "add_page", "page": "apps"}, {"action": "move_page", "page": "apps", "to": 1}):
        assert "Apariencia" in ask(request)
    assert kept == {}


def test_without_the_bar_she_says_where_it_is_chosen(monkeypatch):
    monkeypatch.setattr(tool, "_on_the_bar", lambda work: False)
    for action in ({"action": "show"}, {"action": "close"}, {"action": "look", "look": "negro"}, {"action": "place", "where": "abajo"}):
        assert "Apariencia" in ask(action)


def test_she_writes_reads_and_erases_one_note():
    assert "No tiene notas" in ask({"action": "notes"}) and "Falta" in ask({"action": "note"})
    for text in ("Comprar pan", "Comprar luz", "Llamar"):
        ask({"action": "note", "text": text})
    assert "no borré" in ask({"action": "remove_note", "text": "comprar"}) and "Ninguna" in ask({"action": "remove_note", "text": "xyz"})
    assert ask({"action": "remove_note", "text": "llamar"}) == "Borré la nota: Llamar"
    assert ask({"action": "notes"}) == "Sus notas:\nComprar pan\nComprar luz"


def test_files_at_hand_and_the_phone(monkeypatch, tmp_path):
    file = tmp_path / "Presupuesto final.xlsx"
    file.write_text("x")
    sent = []
    monkeypatch.setattr(bar_keep, "to_phone", lambda path: sent.append(path) or "Mandé")
    assert "No encuentro" in ask({"action": "add_file", "path": str(tmp_path / "no.txt")})
    assert "Presupuesto" in ask({"action": "add_file", "path": f'"{file}"'}) and str(file) in ask({"action": "files"})
    assert ask({"action": "to_phone", "path": "presupuesto"}) == "Mandé" and sent == [str(file)]
    assert "No encuentro" in ask({"action": "to_phone", "path": "contrato"})
    ask({"action": "clear_files"})
    assert "No hay archivos" in ask({"action": "files"}) and file.exists()


def test_what_he_copied_is_material_and_never_a_key():
    assert "No hay nada" in ask({"action": "copied"})
    bar_keep.clips().add_text("una  idea\nlarga")
    bar_keep.clips().add_text("sk-" + "proj-" + "a1B2c3D4e5F6g7H8" * 3)
    bar_keep.clips().add_picture(b"x")
    assert ask({"action": "copied"}).splitlines()[1:] == ["- imagen", "- una idea larga"]


def test_the_week_and_a_marked_day(monkeypatch):
    today = date.today()
    asked = []
    monkeypatch.setattr(bar_keep, "agenda", lambda a, b: asked.append((a, b)) or [{"day": "2027-01-05", "hour": "", "title": "Cumple"}])
    monkeypatch.setattr(bar_keep, "add_to_day", lambda day, text: f"{day} {text}" if text else "")
    assert ask({"action": "agenda"}) == "2027-01-05 todo el día: Cumple" and asked == [(today, today + timedelta(days=7))]
    ask({"action": "agenda", "day": "2027-01-05"})
    assert asked[1] == (date(2027, 1, 5),) * 2
    assert ask({"action": "mark_day", "day": "2027-01-05", "text": "Cumple"}) == "2027-01-05 Cumple"
    assert "Falta el día" in ask({"action": "mark_day", "day": "mañana", "text": "x"}) and "Falta qué" in ask({"action": "mark_day", "day": "2027-01-05"})


def test_only_sending_a_file_out_of_the_pc_is_asked():
    gate = PermissionGate()
    assert gate.assess_risk("eris_bar", {"action": "to_phone", "path": "a.pdf"})[1] == "medium"
    assert all(gate.assess_risk("eris_bar", {"action": a})[1] == "safe" for a in ("show", "note", "files", "copied", "mark_day"))


def test_she_knows_she_is_the_bar_only_when_she_is(monkeypatch, tmp_path):
    assert bar_desk.note() == ""
    monkeypatch.setattr(bar_desk, "config", lambda: {"floating_visual": "bar"})
    (tmp_path / "a.pdf").write_text("x")
    bar_keep.add_files([str(tmp_path / "a.pdf")])
    note = turn_notes.build("hola", turn_notes.ReplyMemory(), recall=True)
    assert "[SOS UNA BARRA]" in note and "a mano: a.pdf" in note
    assert "[SOS UNA BARRA]" not in turn_notes.build("hola", turn_notes.ReplyMemory())
    from core.gemini_text_chat import _in_course
    assert "eris_bar" in _in_course()


def test_she_tells_what_is_being_worked_on_and_stops_what_he_names(monkeypatch):
    stopped = []
    monkeypatch.setattr(tool.bar_jobs, "said", lambda: "Trabajos en curso:\n- Imagen: un gato")
    monkeypatch.setattr(tool.bar_jobs, "stop", lambda key: stopped.append(key) or "Paré la imagen.")
    assert "un gato" in ask({"action": "jobs"})
    assert "Falta cuál" in ask({"action": "stop_job"}) and "un gato" in ask({"action": "stop_job", "which": "eris"}) and not stopped
    assert ask({"action": "stop_job", "which": "Image"}) == "Paré la imagen." and stopped == ["image"]


def test_she_silences_his_microphone_only_when_told_which_way(monkeypatch):
    done, state = [], {"muted": False}
    monkeypatch.setattr(tool.mic_mute, "look", lambda: state)
    monkeypatch.setattr(tool.mic_mute, "silence", lambda on: done.append(on) or ("silenciado" if on else "activado"))
    assert ask({"action": "mic"}) == tool.mic_mute.OPEN and not done
    assert ask({"action": "mic", "mic": "off"}) == "silenciado" and ask({"action": "mic", "mic": "ON"}) == "activado"
    assert done == [True, False]
    state["muted"] = True
    assert ask({"action": "mic"}) == tool.mic_mute.SILENCED
    monkeypatch.setattr(tool.mic_mute, "look", lambda: None)
    assert ask({"action": "mic"}) == tool.mic_mute.NONE


@pytest.fixture
def notices(bar, monkeypatch):
    from types import SimpleNamespace
    kept = {}
    bar.app_notices = SimpleNamespace(apply=lambda cfg: bar.did.append(dict(cfg)))
    monkeypatch.setattr(tool, "_WINDOWS", True)
    monkeypatch.setattr(bar_desk, "config", lambda: kept)
    monkeypatch.setattr(bar_desk, "_save", lambda **new: kept.update(new))
    monkeypatch.setattr(tool, "_programs", lambda: [("WhatsApp", "wa.id"), ("Discord", "dc.id"), ("Discord PTB", "ptb.id")])
    return kept


def test_he_asks_for_the_notices_of_a_program(bar, notices):
    assert "WhatsApp" in ask({"action": "notices_from", "program": "whatsapp"})
    assert notices == {"bar_notices": True, "bar_notice_apps": {"wa.id": "WhatsApp"}} and bar.did == [notices]
    ask({"action": "notices_from", "program": "Discord"})  # the whole name wins over a longer one
    assert notices["bar_notice_apps"] == {"wa.id": "WhatsApp", "dc.id": "Discord"}
    assert "No encontré" in ask({"action": "notices_from", "program": "cocina"}) and "Falta" in ask({"action": "notices_from"})
    ask({"action": "notices_not_from", "program": "discord"})
    assert notices["bar_notice_apps"] == {"wa.id": "WhatsApp"} and notices["bar_notices"]
    ask({"action": "notices_not_from", "program": "whatsapp"})
    assert notices == {"bar_notices": False, "bar_notice_apps": {}}


def test_notices_are_turned_on_off_and_shortened(bar, notices):
    assert "programa" in ask({"action": "notices", "notices": "on"}) and not notices  # of whom?
    notices["bar_notice_apps"] = {"wa.id": "WhatsApp"}
    ask({"action": "notices", "notices": "on"})
    ask({"action": "notices", "notices": "mensaje"})
    assert notices["bar_notices"] and notices["bar_notice_names_only"] is False
    ask({"action": "notices", "notices": "nombre"})
    assert notices["bar_notice_names_only"] is True
    ask({"action": "notices", "notices": "off"})
    assert notices["bar_notices"] is False and "apagados" in ask({"action": "notices"}) and "WhatsApp" in ask({"action": "notices"})


def test_notices_are_only_for_windows(bar, notices, monkeypatch):
    monkeypatch.setattr(tool, "_WINDOWS", False)
    assert "Windows" in ask({"action": "notices_from", "program": "whatsapp"}) and not notices


def test_jobs_and_microphone_run_without_asking():
    for params in ({"action": "jobs"}, {"action": "stop_job", "which": "gpt"}, {"action": "mic", "mic": "off"}):
        assert PermissionGate().assess_risk("eris_bar", params)[1] == "safe"
