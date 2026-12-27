"""Orders said in a Discord call (odd/tasks/eris-call-mind.md S1, S4).
The phrases are the ones ERIS got wrong in a real call, names changed."""
import pytest

from core import call_orders as co


@pytest.mark.parametrize("text, expected", [
    ("Eris. Eris, Eris, Eris, Eris, borra toda la cola, borra toda la cola.", [("clear", None)]),
    ("Eris, borrá la cola", [("clear", None)]),
    ("elimina todas las canciones de la cola por favor", [("clear", None)]),
    ("limpia la lista de reproducción", [("clear", None)]),
    ("Cancela todo.", [("stop", None)]),
    ("Deja de reproducir.", [("stop", None)]),
    ("Deja de reproducirla, cancélala.", [("stop", None)]),
    ("Bueno Eris, deja de reproducir, deja de reproducir Eris.", [("stop", None)]),
    ("Eris, deja de reproducir la música.", [("stop", None)]),
    ("Eris, deja reproducir eso.", [("stop", None)]),
    ("Eris, pero Eris, para la canción.", [("stop", None)]),
    ("Quita la canción.", [("stop", None)]),
    ("Eris, deja de reproducir todo y cancela la cola. Borra toda la cola.", [("stop", None)]),
    ("Eris para la canción y borra la cola", [("stop", None)]),
    ("Quita, quita esa canción, por favor.", [("drop", None)]),
    ("quitá esa", [("drop", None)]),
    ("esa no, esa no, esa no.", [("wrong", None)]),
    ("No no esa no es, esa no es.", [("wrong", None)]),
    ("Eche pero esa no es.", [("wrong", None)]),
    ("Eris esa no es la canción que te pedí", [("wrong", None)]),
    ("Eris reproduce la siguiente canción de la cola.", [("next", None)]),
    ("Eris siguiente", [("skip", None)]),
    ("Eris, reproducela de nuevo.", [("again", None)]),
    ("Pero ponla de nuevo.", [("again", None)]),
    ("Reproducela de una vez Eris.", [("promote", None)]),
    ("Eris, cállate y deja escuchar la canción.", [("hush", None)]),
    ("Ya, ya, ya, pero silencio mientras se reproduce la canción.", [("hush", None)]),
    ("Pero ya cállate.", [("hush", None)]),
    ("Eris ya podés hablar", [("unhush", None)]),
    ("Eris quita la segunda de la cola", [("remove", 2)]),
    ("Eris saca la última", [("remove", -1)]),
    ("Eris quita Despacito de la cola", [("remove", "despacito")]),
    ("Eris qué hay en la cola", [("queue", None)]),
    ("Eris qué sigue", [("queue", None)]),
    ("Eris qué canción es esa", [("now", None)]),
    ("Eris volumen 30", [("volume", 30)]),
    ("Eris súbele un poco a la música", [("volume", "+")]),
    ("Eris bajale al volumen", [("volume", "-")]),
    ("Eris pausa", [("pause", None)]),
    ("Eris sigue con la música", [("resume", None)]),
    ("Eris sigue reproduciendo la música", [("resume", None)]),
])
def test_orders(text, expected):
    assert co.understand(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("Eris, coloca Neblina de Anuel AA", ("play", "neblina de anuel aa")),
    ("Colocate un coco de Bad Bunny.", ("play", "coco de bad bunny")),
    ("Eric con loca Despacito de Luis Fonsi", ("play", "despacito de luis fonsi")),
    ("Eris, Eris, después de esa colócate After de Conep.", ("play_next", "after de conep")),
    ("Después de esta canción, coloca veinticinco ocho de Bad Bunny.",
     ("play_next", "veinticinco ocho de bad bunny")),
    ("Por favor, coloca ahora cabrón y vago.", ("play_next", "cabron y vago")),
    ("Eris pon ya Provenza de Karol G", ("play_now", "provenza de karol g")),
    ("Eris pon Provenza de Karol G ahora mismo", ("play_now", "provenza de karol g")),
    ("Eris, agrega ahora Lowkey.", ("play", "lowkey")),
    ("agrega a la cola Burlao de Bryant Myers", ("play", "burlao de bryant myers")),
    ("pon Vamos de nuevo. Neblina de Anuel A.A.", ("play", "neblina de anuel aa")),
    ("Eris podés poner Provenza", ("play", "provenza")),
    ("Coloca, por favor, la siguiente canción que se llama Las bonitas de Anuel",
     ("play", "bonitas de anuel")),
    ("Eris poné Despacito y después Provenza", ("play", "despacito|provenza")),
])
def test_songs(text, expected):
    assert co.understand(text) == [expected]


def test_an_order_and_then_a_song():
    assert co.understand("Quita esa canción, por favor. Ahora por favor colócame Provenza de Karol G") == [
        ("play_now", "provenza de karol g")]
    assert co.understand("Eris borra la cola. Pon Provenza de Karol G") == [
        ("clear", None), ("play", "provenza de karol g")]


@pytest.mark.parametrize("text", [
    "Si le digo que coloque una canción que suena apenas se acabe esta, lo hará.",
    "Soul, le voy a crear un comando para que uno coloque la música en la cola",
    "Eris, Eris, pon la canción, pon la canción la que te está pidiendo.",
    "Eris pon la misma de antes",
    "Eris pon otra",
    "creo que quedó con la cola todavía, no se borra.",
    "Mano te la estás dejando poner en la cola, mano.",
    "Eris contame un chiste",
    "Eris poneme un chiste",
    "para que sepas eris",
    "¿Y de qué te sirve comprar la nueva?",
    "Eris", "", "Yeah.", "no", "ya ya ya",
    "esa parte no me gusta cuando dice",
    "sí sí sí ve que ahora está cogiendo más rapidito",
])
def test_everything_else_is_for_her_brain(text):
    assert co.understand(text) == []


@pytest.mark.parametrize("text, expected", [
    ("Coloca.", True), ("Ahora, Eris coloca.", True), ("Eris, colócate.", True),
    ("Coloca por favor la canción que se llama", True), ("Bueno, ahora coloca, por favor.", True),
    ("Eris", False), ("Pon la canción, por favor.", False), ("Eris pon música", False),
    ("Eris coloca Provenza", False), ("Eris reproduce la siguiente canción", False),
])
def test_a_request_with_the_song_still_to_come(text, expected):
    assert co.unfinished(text) is expected


@pytest.mark.parametrize("text, expected", [
    ("De Bryant Myers.", "de bryant myers"), ("Con Ovy on the Drums.", "con ovy on the drums"),
    ("del Fantasma con los dos carnales.", "del fantasma con los dos carnales"),
    ("Pero no sé.", ""), ("de verdad que yo no entiendo cómo es que hacen todo eso", ""),
])
def test_the_rest_of_a_title(text, expected):
    assert co.rest_of_title(text) == expected
