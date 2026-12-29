"""What the bar offers while he writes, and the sums (S13 of odd/tasks/eris-bar.md)."""
import pytest

from core import bar_find

APPS = [{"id": "spot", "name": "Spotify"}, {"id": "calc", "name": "Calculator"}, {"id": "calen", "name": "Calendar"},
        {"id": "ver64", "name": "Application Verifier (X64)"}, {"id": "disc", "name": "Discord"}]
FILES = [{"path": "C:/x/Presupuesto 2027.xlsx", "name": "Presupuesto 2027.xlsx"}]


def names(text, **more):
    return [offer.words for offer in bar_find.find(text, APPS, FILES, **more)]


@pytest.mark.parametrize("text, first", [
    ("spo", "Spotify"), ("abrí Spotify", "Spotify"), ("abre el discord", "Discord"), ("verif", "Application Verifier (X64)"),
    ("musica", "Música"), ("portapa", "Portapapeles"), ("presup", "Presupuesto 2027.xlsx"), ("bloquear", "Bloquear la PC"),
    ("captura", "Captura de pantalla"), ("ajedrez", "Jugar con Eris"), ("ir a tareas", "Concentración")])
def test_it_finds_what_he_names(text, first):
    assert names(text)[0] == first


@pytest.mark.parametrize("text", ["", " ", "s", "abrí", "poné algo tranquilo", "¿qué clima hace mañana en la playa?",
                                  "abrí spotify y poné algo tranquilo por favor", "Recordame "])
def test_what_is_for_her_gets_no_offers(text):
    assert names(text) == []


def test_there_are_never_more_than_fit_and_his_usual_programs_come_first():
    many = [{"id": str(i), "name": f"Editor {i}"} for i in range(30)]
    found = bar_find.find("editor", many)
    assert [offer.what for offer in found] == ["0", "1", "2", "3"]
    assert len(bar_find.find("co", many + APPS, FILES)) <= bar_find.MOST


def test_every_page_and_order_offered_exists():
    from core import bar_desk
    from gui.widgets.bar_self import HerselfPage
    pages = {what for kind, what, *_ in bar_find._KNOWN if kind == "page"}
    assert pages == set(bar_desk.PAGES)
    orders = {what for kind, what, *_ in bar_find._KNOWN if kind == "order"}
    assert orders <= {name for name, *_ in HerselfPage.TILES} - set(HerselfPage.TWICE)  # those need a second press


@pytest.mark.parametrize("text, total", [
    ("23*7", "161"), ("3,5 x 4", "14"), ("10/4", "2.5"), ("10,5/2", "5,25"), ("15% de 240", "36"), ("(2+3)*4 =", "20"),
    ("0.1+0.2", "0.3"), ("-5+3", "-2"), ("100 - 100", "0")])
def test_sums(text, total):
    assert bar_find.reckon(text) == total


@pytest.mark.parametrize("text", ["", "7", "9**9**9", "1/0", "2+", "__import__('os')", "hola 2+2", "(1", "-4", "7//2", "1.2.3+1"])
def test_what_is_not_a_sum(text):
    assert bar_find.reckon(text) == ""


def test_the_text_of_the_screen_is_offered_only_where_it_can_be_read(monkeypatch):
    monkeypatch.setattr(bar_find.screen_text, "WINDOWS", True)
    assert ("do", "text") in [(o.kind, o.what) for o in bar_find.find("copiar texto")]
    monkeypatch.setattr(bar_find.screen_text, "WINDOWS", False)
    assert "text" not in [o.what for o in bar_find.find("copiar texto")]
