"""What a phrase said in a call orders her to do (odd/tasks/eris-call-mind.md S1).

``understand`` reads the WHOLE phrase: every piece of it must be an order, a
filler ("por favor", her name, "ya") or a repetition. Anything else goes to
her brain. The loose patterns of ``discord_music.music_command`` matched one
word inside a sentence: "borra toda la cola" only recited the queue because it
says "cola", and friends talking about music moved the player.
"""
from __future__ import annotations

import re
import unicodedata


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


NAMES = r"eris|aeris|heris|erys|ery|eri|eres|eric|erick|eriz|ris"
_FILLER = (r"(?:" + NAMES + r"|che|oye|oiga|ey|hey|epa|dale|bueno|listo|mira|ya|ahora|ahorita|entonces|"
           r"pero|y|o|no|si|porfa|por favor|please|gracias|mano|marica|parce|hombre|mami|mi amor|vale|"
           r"eche|nojoda|ay|uy|ah|aja|hola|de una vez|de una|otra vez te digo|rapido|pues)")
_LEAD_RE = re.compile(r"^(?:" + _FILLER + r"\b\s*)+")
_TAIL_RE = re.compile(r"(?:\s*\b" + _FILLER + r")+$")

PLAY = (r"(?:pone|pones|poneme|ponme|pon|poner|ponenos|ponnos|pongas|reproduci|reproducime|reproduce|"
        r"reproduceme|reproducir|toca|tocame|tocar|tocanos|play|coloca|colocame|colocanos|colocale|"
        r"colocar|colocas|colocate|mete|metele|meteme|metenos)")
ADD = r"(?:agrega|agregame|agregar|agregale|anade|anademe|suma|sumale|encola|busca|buscame)"
_OUT = (r"(?:borra|borrar|borras|borre|borrame|borrale|elimina|eliminar|eliminame|limpia|limpiar|limpiame|"
        r"vacia|vaciar|quita|quitar|quitame|saca|sacar|sacame|cancela|cancelar|resetea)")
_HALT = (r"(?:para|pare|parar|paren|corta|cortar|apaga|apagar|deten|detene|detener|frena|frenar|quita|"
         r"quitar|quitame|saca|sacar|cancela|cancelar|elimina|borra)")
_THING = r"(?:musica|canciones|cancion|temas|tema|reproduccion|video|vaina|eso|esto|sonido)"
_THE = r"(?:(?:la|el|las|los|lo|toda|todo|todas|todos|esa|ese|esta|este|de)\s+)*"
_LIST = r"(?:cola|lista|playlist|lista de reproduccion|lista de canciones)"
_AGAIN = (r"(?:otra vez|de nuevo|nuevamente|una vez mas|desde el (?:inicio|principio|comienzo)|"
          r"desde cero)")
_NUMBERS = {"primera": 1, "primer": 1, "segunda": 2, "segundo": 2, "tercera": 3, "tercer": 3,
            "cuarta": 4, "quinta": 5, "ultima": -1, "ultimo": -1}


def _rx(pattern: str) -> re.Pattern:
    return re.compile(r"^(?:" + pattern + r")$")


# in this order: the first that takes the whole piece wins
_CONTROLS = (
    ("clear", _rx(_OUT + r"(?:la|lo|le|las|los)?\s+(?:(?:toda|todo|todas|todos|la|las|el|los|lo|de|"
                  r"canciones|cancion|musica|temas|que|esta|estan|hay|quedan|en|completa|entera)\s+)*"
                  + _LIST + r"(?:\s+(?:entera|completa|de (?:musica|canciones|reproduccion)))?")),
    ("clear", _rx(_OUT + r"\s+(?:todas las canciones|las canciones|las demas(?: canciones)?|"
                  r"las que (?:siguen|faltan|vienen))")),
    ("clear", _rx(r"(?:deja|dejame)\s+la\s+" + _LIST + r"\s+(?:vacia|limpia|en cero)")),
    ("drop", _rx(_HALT + r"(?:la|lo|me)?\s+(?:esa|ese|esta|este)(?:\s+" + _THING + r")?")),
    ("drop", _rx(r"(?:esa|ese|esta|este)(?:\s+" + _THING + r")?\s+no me gusta")),
    ("stop", _rx(_HALT + r"(?:\s+" + _THE + _THING + r"|\s+todo)?(?:\s+ya)?")),
    ("stop", _rx(r"(?:parala|paralo|parenla|cortala|cortalo|apagala|apagalo|detenla|detenlo|detente|"
                 r"frenala|quitala|quitalo|sacala|sacalo|cancelala|cancelalo|eliminala)")),
    ("stop", _rx(r"(?:deja|dejar|dejame|deje|dejen|para|parar)\s+(?:ya\s+)?(?:de\s+)?"
                 r"(?:reproducir|sonar|poner|colocar|tocar)(?:la|lo|las|los)?(?:\s+mas)?"
                 r"(?:\s+" + _THE + _THING + r"|\s+todo)?")),
    ("stop", _rx(r"(?:no\s+)?(?:quiero|pongas|reproduzcas|coloques)\s+mas\s+(?:" + _THING + r"|nada)|stop|"
                 r"deja\s+eso")),
    ("wrong", _rx(r"(?:no\s+)?(?:esa|ese|eso|asi)(?:\s+" + _THING + r")?\s+no(?:\s+(?:es|era))?"
                  r"(?:\s+(?:la|el|lo)(?:\s+" + _THING + r")?(?:\s+que\s+(?:te\s+)?"
                  r"(?:pedi|dije|pedimos|quiero|queria))?)?")),
    ("wrong", _rx(r"(?:no\s+)?(?:es|era)\s+(?:esa|ese|eso)(?:\s+" + _THING + r")?|"
                  r"te equivocaste(?:\s+de\s+" + _THING + r")?|"
                  r"(?:te dije|te pedi|era)\s+otra(?:\s+" + _THING + r")?")),
    ("next", _rx(r"(?:" + PLAY + r"|pasa|sigue|segui|continua|dale)\s+(?:a\s+|con\s+)?(?:la\s+|el\s+)?"
                 r"(?:siguiente|proxima|proximo|que sigue|que viene)(?:\s+" + _THING + r")?"
                 r"(?:\s+(?:de|en|que esta en)\s+la\s+(?:cola|lista))?")),
    ("skip", _rx(r"(?:la\s+)?siguiente(?:\s+" + _THING + r")?|skip|(?:salta|saltea|pasa|cambia)(?:la|lo)?"
                 r"(?:\s+(?:de\s+)?" + _THE + _THING + r")?|pasa(?:la)?\s+a\s+la\s+otra|"
                 r"(?:salta|pasa|cambia)(?:la|lo)?\s+esa")),
    ("again", _rx(r"(?:" + PLAY + r"|repite|repeti)(?:la|lo|mela|melo)?(?:\s+" + _THE + _THING + r")?\s+" + _AGAIN)),
    ("again", _rx(r"(?:repite|repeti|repetila|repitela|repitelo|repetir)(?:\s+" + _THE + _THING + r")?|"
                  + _AGAIN)),
    ("promote", _rx(r"(?:ponla|ponela|ponlo|ponmela|ponemela|reproducela|reproducila|reproducela|colocala|"
                    r"colocamela|tocala)")),
    ("unhush", _rx(r"(?:ya\s+)?(?:puedes|podes)\s+hablar|habla(?:me|nos)?|hablale(?: normal)?")),
    ("hush", _rx(r"(?:callate|callese|callada|silencio|(?:haz|hace|guarda|haga)\s+silencio|"
                 r"quedate\s+(?:callada|en silencio|quieta|calladita)|deja\s+de\s+hablar|sh+|"
                 r"no\s+hables(?:\s+mas)?|hables|digas\s+nada|deja(?:me|nos)?\s+(?:escuchar|oir)"
                 r"(?:\s+" + _THE + _THING + r")?)(?:\s+(?:mientras|hasta|cuando)\b.*)?|callate la boca")),
    ("pause", _rx(r"pausa|pausala|pausalo|pausar|posa|(?:pausa|pausar)\s+" + _THE + _THING + r"|"
                  + PLAY + r"\s+pausa")),
    ("resume", _rx(r"(?:sigue|segui|seguila|continua|continuala|reanuda|reanudala|despausa|despausala)"
                   r"(?:\s+(?:reproduciendo|sonando|tocando))?(?:\s+(?:con\s+)?" + _THE + r"(?:" + _THING
                   + r"|cola|lista))?|(?:quita|saca)\s+la\s+pausa|dale\s+play|play|"
                   + PLAY + r"\s+(?:la\s+|lo\s+)?(?:musica\s+|canciones\s+)?(?:que\s+(?:esta|estan|hay)\s+)?"
                   r"(?:en\s+)?(?:la\s+)?cola")),
    ("queue", _rx(r"(?:que\s+)?sigue\s*(?:despues)?|que\s+(?:canciones\s+)?(?:hay|esta|estan|queda|quedan|tienes|"
                  r"tenes)\s+en\s+(?:la\s+)?(?:cola|lista)|(?:di|dime|decime|lee|muestra|mostra|mostrame|cual es|"
                  r"como va|ver)\s+(?:la\s+)?(?:cola|lista)|que\s+viene\s+despues|"
                  r"cuantas\s+(?:canciones\s+)?(?:hay|quedan)(?:\s+en\s+la\s+(?:cola|lista))?|cola")),
    ("now", _rx(r"(?:que|cual)\s+(?:" + _THING + r"\s+)?(?:es|suena|esta\s+sonando|estas\s+reproduciendo)"
                r"(?:\s+(?:esa|esta|esto|ese))?|como\s+se\s+llama\s+(?:la\s+cancion|el\s+tema|esa|esta|esto|"
                r"esa\s+cancion|esta\s+cancion)|que\s+suena")),
)
_MUSIC_NOUN_RE = re.compile(r"\b(cancion|canciones|musica|cola|temas?|volumen|reproduc\w+|playlist)\b")
_VOLUME_RE = re.compile(r"^(?:.{0,20}\b)?volumen\b\D{0,14}(\d{1,3})(?:\s*(?:%|por ciento))?$")
_PUT_IT = r"(?:pon\w*\s+(?:(?:la|el)\s+(?:musica|cancion|volumen)\s+)?)?(?:un\s+poco\s+)?"  # "pon la música más duro"
_LOUDER_RE = _rx(r"(?:sube|subi|subile|subele|subir)(?:le)?(?:\s+(?:un\s+poco|mas|mucho))?(?:\s+(?:el|al|la|a la)\s+"
                 r"(?:volumen|musica))?|" + _PUT_IT + r"mas\s+(?:fuerte|alto|alta|duro|dura|volumen)")
_QUIETER_RE = _rx(r"(?:baja|bajale|bajar)(?:le)?(?:\s+(?:un\s+poco|mas|mucho))?(?:\s+(?:el|al|la|a la)\s+"
                  r"(?:volumen|musica))?|" + _PUT_IT + r"(?:mas\s+(?:bajo|baja|despacio|suave|bajito|bajita)|menos\s+volumen)")
_REMOVE_AT_RE = _rx(_OUT + r"\s+(?:la\s+|el\s+)?(?:cancion\s+)?(?:numero\s+)?(\d{1,2}|primera|segunda|tercera|"
                    r"cuarta|quinta|ultima|ultimo)(?:\s+(?:cancion|tema))?(?:\s+(?:de|en)\s+la\s+(?:cola|lista))?")
_REMOVE_RE = _rx(_OUT + r"\s+(.+?)\s+(?:de|en)\s+la\s+(?:cola|lista)")

_SPLIT_RE = re.compile(r"[.,;:!?¿¡…\n]+|\s+y\s+(?=(?:" + "|".join((_OUT, _HALT, PLAY, ADD))
                       + r"|deja|sigue|segui|callate|no)\b)")


def _strip(piece: str) -> str:
    piece = " ".join(piece.split())
    if any(rx.match(piece) for _, rx in _CONTROLS):
        return piece  # "de una vez", "ya" and "no" can be part of the order itself
    bare = _LEAD_RE.sub("", piece).strip()
    for candidate in (bare, _TAIL_RE.sub("", bare).strip()):
        if any(rx.match(candidate) for _, rx in _CONTROLS):
            return candidate
    return _TAIL_RE.sub("", bare).strip()


def _half(piece: str) -> str:
    """"para la cancion para la cancion" is one order said twice."""
    words = piece.split()
    n = len(words) // 2
    return " ".join(words[:n]) if n and len(words) % 2 == 0 and words[:n] == words[n:] else piece


def _control(piece: str):
    if m := _VOLUME_RE.match(piece):
        return ("volume", int(m.group(1)))
    if _LOUDER_RE.match(piece):
        return ("volume", "+")
    if _QUIETER_RE.match(piece):
        return ("volume", "-")
    for verb, rx in _CONTROLS:
        if rx.match(piece):
            return (verb, None)
    if m := _REMOVE_AT_RE.match(piece):
        n = m.group(1)
        return ("remove", _NUMBERS.get(n) or int(n))
    if m := _REMOVE_RE.match(piece):
        return ("remove", m.group(1))
    return None


def controls(text: str) -> list:
    """The orders in a phrase made only of orders; [] when any piece is not one."""
    found: list = []
    alone = False  # "quita, quita esa canción": the short one only repeats
    for piece in _SPLIT_RE.split(_plain(text)):
        piece = _half(_strip(piece or ""))
        if not piece:
            continue
        command = _control(piece)
        if command is None:
            return []
        if command == ("stop", None) and " " not in piece:
            alone = True
            continue
        if command not in found:
            found.append(command)
    if alone and not any(c[0] in ("drop", "wrong", "stop") for c in found):
        found.append(("stop", None))
    verbs = [c[0] for c in found]
    if "stop" in verbs:  # "para la canción, borra la cola": stopping does it all
        found = [c for c in found if c[0] not in ("clear", "drop", "wrong", "skip", "next")]
    elif "wrong" in verbs:
        found = [c for c in found if c[0] not in ("drop", "skip")]
    return found


# ── "pon X" ──────────────────────────────────────────────────────────────────

_AFTER_RE = re.compile(r"^(?:(?:y\s+)?(?:despues|luego|cuando|apenas)\b(?:\s+(?:de|que))?(?:\s+(?:se\s+)?"
                       r"(?:acabe|termine|acaba))?(?:\s+(?:esa|esta|ese|este))?(?:\s+(?:cancion|tema))?)[\s,]+")
_POLITE_RE = re.compile(r"^(?:[\s,.]*(?:" + NAMES + r"|por favor|porfa|y|(?:vamos|va) de nuevo)\b)+[\s,.]*")
_NEXT_WORDS = re.compile(r"^(?:ahora|despues|luego)\b(?!\s+(?:mismo|de)\b)\s*")
_NOW_WORDS = re.compile(r"^(?:ya(?:\s+mismo)?|ahora\s+mismo|ahorita(?:\s+mismo)?|de\s+una(?:\s+vez)?|primero)\b\s*")
_NOW_TAIL = re.compile(r"\s+(?:ya(?:\s+mismo)?|ahora\s+mismo|ahorita|de\s+una\s+vez)$")
_IN_QUEUE_RE = re.compile(r"^(?:a|en)\s+la\s+(?:cola|lista)\s*(?:de\s+)?|\s+(?:a|en)\s+la\s+(?:cola|lista)$|"
                          r"^la\s+cola\s+(?:de\s+)?")
_ANNOUNCED_RE = re.compile(r"^la\s+(?:musica|cancion)\s+(?=(?!(?:de|del|que|mas|menos|otra|bien|muy|duro|alto|alta|suave|por|en|al?|un|y|para|ahi)\b)\S+\s+\S)|"
                           r"^(?:la\s+|una\s+)?(?:siguiente\s+)?(?:cancion|musica|tema)\s+(?:que\s+se\s+llama|llamada)\s+|"
                           r"^(?:la\s+)?siguiente\s+(?:cancion|musica|tema)\s+(?=\S+\s+\S)")
_WHICH_RE = re.compile(  # "la que te está pidiendo", "la misma", "otra": only her brain knows which
    r"^(?:(?:la|el|lo|las|los|una|un)\s+)?(?:cancion\s+|musica\s+|tema\s+)?(?:que|misma|mismo|otra|otro|esa|ese|"
    r"eso|esta|este|anterior|de\s+(?:antes|hace|ahorita|ahora))\b|\bte\s+(?:esta|estaba|estan|estoy|dije|pedi|pidio)\b")
_REQUEST_RE = re.compile(r"^(" + PLAY + r"|" + ADD + r")\b\s*(.*)$")
_GLUED = ((re.compile(r"^((?:\W*(?:" + NAMES + r")\W+)+)con (?=la (?:musica|cancion)\b)"), r"\1pon "),  # "Eris, pon..."
          (re.compile(r"\bcon loca\b"), "coloca"), (re.compile(r"\bcoloca te\b"), "colocate"))
MAX_SONG_WORDS = 16


def _opening(text: str) -> tuple[str, bool]:
    """The phrase from its play verb on, and whether it said "after this one"."""
    plain = _plain(text)
    for rx, good in _GLUED:
        plain = rx.sub(good, plain)
    after = False
    while True:
        plain = plain.strip(" .,;:!?¿¡…-")
        shorter = _LEAD_RE.sub("", plain)
        if m := _AFTER_RE.match(shorter):
            shorter, after = shorter[m.end():], True
        shorter = re.sub(r"^(?:me|nos)?\s*(?:podes|podrias|puedes|quieres|queres)\s+", "", shorter)
        if shorter == plain:
            return plain, after
        plain = shorter


def request(text: str) -> tuple | None:
    """("play" | "play_next" | "play_now", "song|song"), or None."""
    from core import discord_music as dm
    if dm._music_link(text):
        return dm.music_command(text)
    plain, after = _opening(text)
    m = _REQUEST_RE.match(plain)
    if not m:
        return None
    verb, query = m.group(1), m.group(2).strip(" ,.;:!?")
    query = _POLITE_RE.sub("", query)
    query = re.sub(r"\b([a-z])\.\s?([a-z])\b\.?", r"\1\2", query)  # "Anuel A.A."
    kind = "play_next" if after else "play"
    if _NOW_WORDS.match(query):
        query, kind = _NOW_WORDS.sub("", query), "play_now"
    elif _NEXT_WORDS.match(query):
        query, kind = _NEXT_WORDS.sub("", query), "play_next"
    if _NOW_TAIL.search(query):
        query, kind = _NOW_TAIL.sub("", query), "play_now"
    queued = _IN_QUEUE_RE.sub("", query)
    if queued != query:
        query, kind = queued, "play"
    query = _ANNOUNCED_RE.sub("", query).strip(" ,.")
    if re.fullmatch(ADD, verb) and kind == "play_next" and not after:
        kind = "play"
    if not query or _WHICH_RE.search(query) or len(query.split()) > MAX_SONG_WORDS:
        return None
    # the title filters (jokes, films, hurry words, "A y después B") live there
    command = dm.music_command("pon " + query)
    return (kind, command[1]) if command and command[0] == "play" else None


_BARE_PLAY_RE = re.compile(
    r"^(?:" + PLAY + r"|" + ADD + r")(?:\s+(?:" + _FILLER + r"|la|una|el|cancion|siguiente|musica|"
    r"tema|que se llama))*$")


def unfinished(text: str) -> bool:
    """"Coloca." or "pon la canción que se llama": the song comes in the next phrase."""
    plain = " ".join(re.sub(r"[.,;:!?¿¡…]+", " ", _opening(text)[0]).split())
    if not plain or not _BARE_PLAY_RE.match(plain):
        return False
    rest = _REQUEST_RE.match(plain).group(2)
    words = set(_TAIL_RE.sub("", rest).split())
    if "siguiente" in words:  # "la siguiente canción" is the queue's next one
        return False
    return not words - {"la", "el", "que", "se", "llama"} or rest.endswith("se llama")


_REST_RE = re.compile(r"^(?:de|del|con|feat|ft)\s+(?!(?:que|esa|ese|eso|esta|este|esto|verdad|pronto|una|mi|tu|"
                      r"todo|todos|nada|donde|aqui|aca)\b)\w+")


def rest_of_title(text: str) -> str:
    """"de Myke Towers" said right after the title, or ""."""
    plain = _LEAD_RE.sub("", _plain(text).strip(" .,;:!?¿¡…-")).strip(" .,;:!?")
    plain = re.sub(r"^(?:la|el)\s+(?=de\b)", "", plain)
    return plain if _REST_RE.match(plain) and len(plain.split()) <= 7 else ""


def speaks_of_music(text: str) -> bool:
    return bool(_MUSIC_NOUN_RE.search(_plain(text)))


def understand(text: str) -> list:
    """Every order in the phrase, or [] when her brain has to read it."""
    found = controls(text)
    if found:
        return found
    if song := request(text):
        return [song]
    # "Quita esa canción. Ahora colócame X": orders first, one song last
    pieces = re.split(r"[.;!?]+\s+|,\s+(?=(?:ahora\s+|y\s+)?(?:por favor\s+)?" + PLAY + r"\b)", _plain(text))
    if len(pieces) > 1 and (song := request(pieces[-1])):
        before = controls(". ".join(pieces[:-1]))
        if any(c[0] in ("drop", "wrong") for c in before):
            return [("play_now", song[1])]  # it takes the place of the one he does not want
        if before:
            return before + [song]
    return []
