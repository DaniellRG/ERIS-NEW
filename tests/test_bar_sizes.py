"""The bar in three sizes and with the pages its owner wants (S21 of odd/tasks/eris-bar.md)."""
import pytest
from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from core import bar_desk
from gui.widgets import bar_parts, eris_bar as eb
from tests.test_eris_bar import SONG, app, asked, bar, facts, of_page, settle, turn_wheel  # noqa: F401  (fixtures)

OTHERS = ("small", "large")


def real(piece) -> QRectF:
    """Where a piece is, in the points of the screen."""
    return QRectF(QWidget.geometry(piece))


def opened(bar, page="home"):
    bar.open_up()
    bar.turn_to(page)
    bar._put(facts(**{"track": SONG, **of_page(page)}))
    settle(bar, lambda: bar._part == 1)


def layout(bar) -> list:
    """Every piece that is seen: what it is and its place, in the units of the bar."""
    unit = bar.unit
    return [(type(piece).__name__, *(side / unit for side in real(piece).getRect()))
            for piece in bar._inside.findChildren(bar_parts.Sized) if piece.isVisibleTo(bar._inside)]


# ── the three sizes ──

@pytest.mark.parametrize("size", OTHERS)
@pytest.mark.parametrize("page", list(eb.PAGES))
def test_a_page_is_laid_out_the_same_in_every_size(bar, page, size):
    opened(bar, page)
    usual = layout(bar)
    bar.grow_to(size)
    assert bar.unit == bar_desk.SIZES[size] and all(piece.unit == bar.unit for piece in bar._inside.findChildren(bar_parts.Sized))
    opened(bar, page)
    found = layout(bar)
    assert [one[0] for one in found] == [one[0] for one in usual]
    for one, other in zip(found, usual):
        assert one[1:] == pytest.approx(other[1:], abs=4), (one, other)  # words are a little wider or narrower


@pytest.mark.parametrize("size", OTHERS)
@pytest.mark.parametrize("edge", eb.EDGES)
def test_in_every_size_it_touches_its_edge_exactly(bar, size, edge):
    bar.grow_to(size)
    bar.put_on(edge)
    settle(bar, lambda: True)
    area = QRectF(bar._area_of(QApplication.primaryScreen()))
    box = QRectF(bar._real(bar._closed_box())).translated(QPointF(QWidget.pos(bar)))
    if edge == "free":
        assert QRectF(QApplication.primaryScreen().geometry()).contains(box)
        return
    side = {"top": box.top() - area.top(), "bottom": area.bottom() - box.bottom(),
            "left": box.left() - area.left(), "right": area.right() - box.right()}[edge]
    assert abs(side) <= 1


def test_another_size_keeps_the_page_the_talk_what_he_was_writing_and_its_place(bar):
    opened(bar, "timer")
    bar.said(True, "hola")
    bar.line.setText("recordame")
    said = list(bar.talk.said)
    assert said
    middle = QWidget.geometry(bar).center().x()
    for size in ("large", "small", "normal"):
        bar.grow_to(size)
        assert (bar.page, bar.line.text(), list(bar.talk.said)) == ("timer", "recordame", said)
        assert bar.opened and abs(QWidget.geometry(bar).center().x() - middle) <= 2
    assert [order for order in bar.desk.orders if order[0] == "set_size"] == [("set_size", s) for s in ("large", "small", "normal")]


@pytest.mark.parametrize("size", OTHERS)
def test_a_press_lands_where_it_is_drawn(bar, size):
    bar.grow_to(size)
    opened(bar, "controls")
    slider = bar.controls.sound.volume
    bar.desk.orders.clear()
    wide = QWidget.width(slider)
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(wide - 3, QWidget.height(slider) // 2))
    assert bar.desk.orders == [("set_volume", 100)]
    opened(bar, "calendar")
    days = bar.month.days()
    at = bar.month.box(9).center() * bar.unit
    QTest.mouseClick(bar.month, Qt.MouseButton.LeftButton, pos=at.toPoint())
    assert bar.agenda.day == days[9]


@pytest.mark.parametrize("size", OTHERS)
def test_closed_and_open_it_only_takes_the_mouse_where_it_is_drawn(bar, size):
    bar.grow_to(size)
    bar.close_up()
    settle(bar, lambda: bar._part == 0)
    assert bar.mask().boundingRect().height() <= (eb.TALL + 3) * bar.unit + 2
    opened(bar)
    box = bar.mask().boundingRect()
    assert box.width() == pytest.approx(eb.OPEN_W * bar.unit, abs=2 * eb.EAR * bar.unit + 3)


def test_the_menu_has_the_sizes(bar):
    def sizes():
        inside = next(a for a in bar.menu().actions() if a.text() == "Tamaño").menu().actions()
        return {a.text(): a for a in inside}
    assert [name for name, a in sizes().items() if a.isChecked()] == ["Normal"]
    sizes()["Grande"].trigger()
    assert bar.unit == 1.25 and [name for name, a in sizes().items() if a.isChecked()] == ["Grande"]


# ── its pages ──

def test_a_hidden_page_has_no_button_but_opens_when_it_is_asked_for(bar):
    bar.open_up()
    bar.show_page("apps", False)
    assert "apps" not in bar._tabs and ("keep_pages", list(bar_desk.PAGES), ["apps"]) in bar.desk.orders
    bar.turn_to("apps")
    assert bar.page == "apps" and bar._pages["apps"].isVisibleTo(bar._inside)
    turn_wheel(bar, 20, -1)
    assert bar.page in bar._tabs
    bar.show_page("apps", True)
    assert "apps" in bar._tabs


def test_hiding_the_page_that_is_open_goes_to_the_first(bar):
    opened(bar, "files")
    bar.show_page("files", False)
    assert bar.page == "home" and bar.opened


def test_buttons_keys_and_wheel_follow_the_order(bar):
    order = ["camera", *[p for p in bar_desk.PAGES if p != "camera"]]
    bar.redress(pages=(order, ["music", "files"]))
    shown = [p for p in order if p not in ("music", "files")]
    assert list(bar._tabs) == shown and [t for t in sorted(shown, key=lambda p: bar._tabs[p].x())] == shown
    middle = (bar._tabs[shown[0]].x() + bar._tabs[shown[-1]].x() + 32) / 2
    assert abs(middle - eb.OPEN_W / 2) <= 2
    bar.open_up()
    control = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(bar, Qt.Key.Key_1, control)
    assert bar.page == "camera"
    QTest.keyClick(bar, Qt.Key.Key_3, control)
    assert bar.page == shown[2]
    QTest.keyClick(bar, Qt.Key.Key_0, control)
    assert bar.page == shown[-1]
    QTest.keyClick(bar, Qt.Key.Key_Tab, control)
    assert bar.page == "camera"
    turn_wheel(bar, 20, -1)
    assert bar.page == shown[1]


def test_with_few_pages_a_number_without_one_does_nothing(bar):
    bar.redress(pages=(list(bar_desk.PAGES), [p for p in bar_desk.PAGES if p not in bar_desk.FIXED]))
    bar.open_up()
    assert list(bar._tabs) == ["home", "eris"]
    QTest.keyClick(bar, Qt.Key.Key_5, Qt.KeyboardModifier.ControlModifier)
    assert bar.page == "home"


def test_the_menu_has_the_pages_that_can_be_hidden(bar):
    def pages():
        inside = next(a for a in bar.menu().actions() if a.text() == "Páginas").menu().actions()
        return {a.text(): a for a in inside}
    found = pages()
    assert len(found) == len(eb.PAGES) - 2 and not {"Inicio", "Eris"} & set(found) and all(a.isChecked() for a in found.values())
    found["Música"].trigger()
    assert "music" not in bar._tabs and not pages()["Música"].isChecked()
    pages()["Música"].trigger()
    assert "music" in bar._tabs


def test_a_file_dropped_with_its_page_hidden_does_not_break_the_bar(bar, tmp_path):
    from core import bar_keep
    (tmp_path / "a.txt").write_text("x")
    bar.show_page("files", False)
    bar_keep.add_files([str(tmp_path / "a.txt")])
    bar._put(facts(files=bar_keep.files()))
    bar.show_page("files", True)
    bar._put(facts(files=bar_keep.files()))
    assert bar._tabs["files"]._count == 1


def test_a_bar_that_starts_takes_the_size_and_the_pages_of_the_settings(app, asked, monkeypatch, tmp_path):
    from tests.test_eris_bar import Desk
    monkeypatch.setattr(eb, "PLACE", tmp_path / "bar.json")
    saved = {"bar_size": "small", "bar_pages": ["home", "chat", *list(bar_desk.PAGES)[1:]], "bar_pages_off": ["music"]}
    monkeypatch.setattr(bar_desk, "config", lambda: saved)
    made = eb.ErisBar(desk=Desk())
    try:
        assert made.unit == 0.85 and list(made._tabs)[:2] == ["home", "chat"] and "music" not in made._tabs
        saved.update(bar_size="large", bar_pages_off=[])
        made.redress()  # as after Settings
        assert made.unit == 1.25 and "music" in made._tabs
    finally:
        made.deleteLater()
