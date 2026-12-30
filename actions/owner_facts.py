"""Tool ``owner_facts``: what she knows about her owner, seen, corrected and deleted by talking."""
import re

from core import owner_facts as _of
from core import owner_notes as _notes
from core.program_ui import fold

_SHOWN = 80
_ALL = re.compile(r"^(?:todo|todos|todas|todo lo que .*|todos los recuerdos)$")


def _by_kind(facts: list) -> str:
    lines, shown = [], facts[-_SHOWN:]
    for kind, title in _of.KINDS.items():
        rows = [f"- {f.text}" for f in shown if f.kind == kind]
        lines += [f"{title}:", *rows] if rows else []
    if len(facts) > len(shown):
        lines.append(f"(y {len(facts) - len(shown)} más: están en la ventana, acción show)")
    return "\n".join(lines)


def _meant(text: str) -> list:
    """The fact with exactly those words, or the ones the words are about."""
    return [f for f in _of.everything() if fold(f.text) == fold(text)][:1] or _of.find(text)


def _window() -> bool:
    try:
        from gui.widgets import memories_window
        return bool(memories_window.show())
    except Exception as exc:
        print(f"[ERIS] The window of what she knows did not open: {exc}")
        return False


def _one(text: str, verb: str):
    """The only fact meant, or the words that explain why there is not one."""
    found = _meant(text)
    if len(found) == 1:
        return found[0]
    if found:
        return f"Hay varias cosas así, ¿cuál {verb}? (repetí la acción con el texto exacto)\n" + _by_kind(found)
    facts = _of.everything()
    return "No encontré eso entre lo que sé." + ("\nEsto es lo que tengo anotado:\n" + _by_kind(facts) if facts else "")


def owner_facts(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "list").strip().lower()
    text = " ".join(str(p.get("text") or "").split())
    if action == "list":
        facts = _of.everything()
        if not facts:
            return "Todavía no tengo nada anotado sobre vos."
        some = _meant(text) if text else []
        return _by_kind(some) if some else ("Nada con esas palabras. " if text else "") + "Esto es lo que sé:\n" + _by_kind(facts)
    if action == "add":
        kept = _of.add(text, str(p.get("kind") or ""), said=text)
        return f"Listo, me lo guardé: {kept.text}" if kept else _of.refusal(text)
    if action == "forget":
        if not text:
            return "Decime qué tengo que olvidar (text)."
        if _ALL.match(fold(text)):
            opened = _window()
            return ("Todo junto se borra solo desde la ventana" + (", que ya te abrí" if opened else " de la configuración") +
                    ": abajo está «Olvidar todo», y pregunta antes de hacerlo. No borré nada.")
        fact = _one(text, "olvido")
        if isinstance(fact, str):
            return fact
        if fact.fixed:
            return "Tu nombre no lo puedo olvidar, necesito saber cómo llamarte; sí lo puedo corregir (change)."
        _of.forget(fact.id)
        return f"Listo, ya no lo tengo: {fact.text}. Si no era eso, se puede deshacer durante una semana (undo)."
    if action == "change":
        new = " ".join(str(p.get("new_text") or "").split())
        if not text or not new:
            return "Necesito text (lo que está anotado) y new_text (cómo tiene que quedar)."
        fact = _one(text, "corrijo")
        if isinstance(fact, str):
            return fact
        now = _of.change(fact.id, new, said=new)
        return f"Corregido: antes decía «{fact.text}», ahora dice «{now.text}»." if now else _of.refusal(new)
    if action == "undo":
        back = _of.undo()
        return f"Lo recuperé: {back.text}" if back else "No hay nada para deshacer."
    if action == "show":
        return "Te abrí la ventana con todo lo que sé de vos." if _window() else "No pude abrir la ventana: solo existe con Eris abierta en la PC."
    if action in ("on", "off"):
        _notes.turn(action == "on")
        return ("Listo, después de cada charla anoto sola lo importante." if action == "on"
                else "Listo, no anoto nada más por mi cuenta; solo lo que me lo pidas.")
    return "Acciones: list, add, forget, change, undo, show, on, off."
