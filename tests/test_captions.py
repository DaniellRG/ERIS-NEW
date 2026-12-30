"""What she says, a phrase at a time (S12 of odd/tasks/eris-bar.md)."""
import pytest

from core import captions

TEXT = "Dale. Tenés dos tareas para hoy, terminar la presentación y llamar al taller. ¿Querés que te las recuerde a la tarde?"


@pytest.fixture(autouse=True)
def usual_pace(monkeypatch):
    monkeypatch.setattr(captions, "_pace", captions.PACE)
    monkeypatch.setattr(captions, "_measured", False)


def fits(line):
    return len(line) <= 44


def test_every_word_is_there_once_and_every_line_fits():
    pieces = captions.phrases(TEXT, fits)
    assert " ".join(pieces) == TEXT and all(fits(piece) for piece in pieces)
    assert pieces[0] != "Dale."  # alone it would only flash


def test_a_word_that_never_fits_and_no_words_at_all():
    assert captions.phrases("a" * 90, fits) == ["a" * 90]
    assert captions.phrases("  \n ", fits) == [] and captions.Captions("", fits).now() == ""


def test_no_line_ends_in_a_word_that_leans_on_the_next():
    pieces = captions.phrases("Podemos terminar juntos la presentación nueva y la llamada larga del taller mecánico", fits)
    assert not any(piece.split()[-1] in captions._JOINS for piece in pieces)


def test_it_moves_only_while_she_sounds():
    said = captions.Captions(TEXT, fits)
    first = said.now()
    said.go_on(0)
    assert said.now() == first == said.pieces[0]
    seen = []
    while not said.over():
        said.go_on(0.1)
        seen.append(said.now())
    assert list(dict.fromkeys(seen)) == said.pieces


def test_her_pace_is_learned_from_a_whole_reply_and_not_from_a_cut_one():
    said = captions.Captions(TEXT, fits)
    said.go_on(len(TEXT) / 12)
    said.finish()
    assert captions._pace == pytest.approx(12, abs=0.3)  # the first one is all there is to go by
    slower = captions.Captions(TEXT, fits)
    slower.go_on(len(TEXT) / 10)
    slower.finish()
    assert captions._pace == pytest.approx(11, abs=0.3)
    learned = captions._pace
    cut = captions.Captions(TEXT, fits)
    cut.go_on(2.5)
    cut.finish()
    assert captions._pace == learned
