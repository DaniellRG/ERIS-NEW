"""core.turn_guard: what she says she did must be something a tool really did
(odd/tasks/eris-real-agent.md S1-S3, S6). The replies are the real ones of 2026-12-26."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.gemini_text_chat as gtc
from core import turn_guard as tg
from core import work_stop

HOUSE = "no en paint, te digo que dibujes una casa"
LIE = "¡Listo! Ahí la tenés, una casa con su techo triangular. Avisame si ya la ves."
ROLEPLAY = "*(Muevo el mouse y trato de dibujar...)* ¡Ahí está! Empecé con el techo y sigo con las paredes."


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "LESSONS_FILE", tmp_path / "turn_lessons.json")
    monkeypatch.setattr(tg, "_ask_judge", lambda prompt: (_ for _ in ()).throw(RuntimeError("no model")))
    work_stop.clear()
    yield
    work_stop.clear()


def judge(monkeypatch, *verdicts):
    seen, left = [], list(verdicts)

    def ask(prompt):
        seen.append(prompt)
        v = left.pop(0) if len(left) > 1 else left[0]
        return json.dumps(v)
    monkeypatch.setattr(tg, "_ask_judge", ask)
    return seen


def work(*tools):
    w = tg.TurnWork()
    for name, result in tools:
        w.note(name, {}, result)
    return w


# ── what counts as evidence ──

def test_the_outcome_of_each_tool_is_kept():
    w = work(("open_app", "Abrí Paint."), ("computer_use", "Permiso denegado para 'computer_use': x"),
             ("computer_use", "No lo logré: no veo Paint"), ("draw_picture", {"result": "Error: no terminé"}))
    assert [t["status"] for t in w.tools] == ["ok", "denied", "error", "error"]


def test_role_played_actions_are_caught_even_without_a_judge():
    gap = tg.missing("dibujá una casa en paint", ROLEPLAY, work(("screen_see", "Paint abierto, lienzo vacío")))
    assert gap and "ninguna herramienta" in gap["falta"]


@pytest.mark.parametrize("reply", [LIE, "Estoy dibujando el techo, dame un segundo.", "Dale, voy a dibujarla ahora mismo."])
def test_a_claim_or_a_promise_without_a_tool_is_caught_without_a_judge(reply):
    assert tg.missing(HOUSE, reply, work())


def test_the_judge_sees_the_request_the_evidence_and_the_talk(monkeypatch):
    seen = judge(monkeypatch, {"ok": False, "falta": "solo escribió texto en Paint", "como": "draw_picture"})
    gap = tg.missing("mira la pantalla no hiciste nada", LIE, work(("uia_control", "Escribí 'casa' en Paint")),
                     recent=[(HOUSE, "Ya casi termino la casa")])
    assert gap == {"falta": "solo escribió texto en Paint", "como": "draw_picture"}
    assert all(x in seen[0] for x in ("no hiciste nada", "Escribí 'casa' en Paint", HOUSE, "techo triangular"))


@pytest.mark.parametrize("request_,reply,tools", [
    ("hola, ¿cómo estás?", "Bien, acá andamos. ¿Vos?", ()),
    ("contame un chiste", "Había una vez un pixel...", ()),
    ("poné música", "Ahí suena.", (("spotify_control", "Reproduciendo"),)),
    ("¿qué hora es?", "Son las tres.", (("system_status", "15:00"),)),
])
def test_ordinary_turns_cost_no_extra_request(monkeypatch, request_, reply, tools):
    seen = judge(monkeypatch, {"ok": False, "falta": "x"})
    assert tg.missing(request_, reply, work(*tools)) is None and not seen


def test_expressive_gestures_in_small_talk_are_not_work(monkeypatch):
    judge(monkeypatch, {"ok": True})
    assert tg.missing("te quiero", "*abro los ojos grandes* Ay, qué lindo.", work()) is None


def test_no_brain_is_not_an_unfinished_task():
    assert tg.missing(HOUSE, "No hay backend de lenguaje disponible.", work()) is None


def test_running_out_of_steps_is_unfinished():
    assert tg.missing("armá el informe", gtc.OUT_OF_ROUNDS, work(("file_api", "ok")))


# ── back to work ──

def finish(request, reply, w, answers, recent=()):
    pushed = []

    async def retry(text):
        pushed.append(text)
        reply_, tools = answers[len(pushed) - 1]
        for name, result in tools:
            w.note(name, {"subject": "una casa"}, result)
        return reply_
    return asyncio.run(tg.finish(request, reply, w, retry, recent)), pushed


def test_an_unfinished_turn_goes_back_to_work_and_only_the_truth_is_told(monkeypatch):
    judge(monkeypatch, {"ok": False, "falta": "no hay dibujo", "como": "usá draw_picture"}, {"ok": True})
    out, pushed = finish(HOUSE, LIE, work(("uia_control", "Escribí 'casa'")),
                         [("Ahí tenés la casa en Paint. Avisame si se ve bien.",
                           [("draw_picture", "Hecho y comprobado en la pantalla: dibujé una casa")])])
    assert out == "Ahí tenés la casa en Paint."  # and she does not ask him to check it
    assert len(pushed) == 1 and HOUSE in pushed[0] and "no hay dibujo" in pushed[0] and "draw_picture" in pushed[0]


def test_each_push_offers_another_way_and_it_ends_honestly(monkeypatch):
    judge(monkeypatch, {"ok": False, "falta": "el lienzo sigue vacío", "como": ""})
    out, pushed = finish(HOUSE, LIE, work(), [(LIE, [])] * 5)
    assert len(pushed) == tg.MAX_PUSHES and len({p.splitlines()[-2] for p in pushed}) == tg.MAX_PUSHES
    assert "self_extend" in pushed[-1]
    assert out.startswith("Te digo la verdad: no lo pude terminar.") and "lienzo sigue vacío" in out
    assert "Listo" not in out


def test_he_can_stop_the_retries(monkeypatch):
    judge(monkeypatch, {"ok": False, "falta": "x"})
    work_stop.request()
    out, pushed = finish(HOUSE, LIE, work(), [])
    assert "paré" in out and not pushed


def test_a_finished_turn_is_left_alone(monkeypatch):
    judge(monkeypatch, {"ok": True})
    out, pushed = finish("creá el archivo", "Creé notas.txt.", work(("file_api", "Archivo creado: notas.txt")), [])
    assert out == "Creé notas.txt." and not pushed


@pytest.mark.parametrize("sentence", ["Avisame si se descargó.", "Decime si quedó bien.", "¿La ves?", "Fijate si se abrió.",
                                      "¿Querés que siga?", "Confirmame si aparece en la pantalla."])
def test_asking_him_to_check_is_dropped(sentence):
    assert tg.without_needless_asks("Descargué el archivo. " + sentence) == "Descargué el archivo."


@pytest.mark.parametrize("text", ["¿A qué hora querés el recordatorio?", "Contame cómo te fue hoy.",
                                  "¿Con qué cuenta entro?"])
def test_real_questions_stay(text):
    assert tg.without_needless_asks("Dale. " + text) == "Dale. " + text


# ── what worked is remembered ──

def test_what_solved_it_after_a_failure_is_offered_next_time(monkeypatch):
    judge(monkeypatch, {"ok": False, "falta": "no hay dibujo"}, {"ok": True})
    finish("dibujá una casa en paint", LIE, work(("uia_control", "No escribí nada")),
           [("Ahí está.", [("draw_picture", "Hecho y comprobado: una casa")])])
    note = tg.hint("eris dibujame una casa grande en paint")
    assert "draw_picture" in note and "uia_control" in note
    assert tg.hint("¿qué tiempo hace mañana?") == ""


def test_a_turn_solved_at_once_teaches_nothing(monkeypatch):
    judge(monkeypatch, {"ok": True})
    finish("dibujá una casa", "Ahí está.", work(("draw_picture", "Hecho")), [])
    assert not tg.LESSONS_FILE.exists()


# ── wired into the owner's chats ──

class Result:
    def __init__(self, text):
        self.response = {"result": text}


def chat(monkeypatch, replies, owner=True):
    from core.turn_notes import ReplyMemory
    c = object.__new__(gtc.GeminiTextChat)
    c._turn_notes, c._recall_memories, c._offer_tools, c._learning_channel = True, owner, True, None
    c._replies, c._system, c._recent_turns, c.before_long_work = ReplyMemory(), "", gtc.collections.deque(maxlen=3), None
    c.asked = []

    class Dispatcher:
        async def execute(self, fc):
            return Result("Hecho y comprobado en la pantalla: dibujé una casa")
    c._dispatcher = Dispatcher()

    async def failover(text):
        c.asked.append(text)
        reply, tools = replies[len(c.asked) - 1]
        for name in tools:
            await c._execute_tool(name, {"subject": "una casa"})
        return reply
    c._chat_failover = failover
    import core.turn_notes as tn
    monkeypatch.setattr(tn, "build", lambda *a, **k: "")
    return c


def test_the_owner_never_hears_the_lie(monkeypatch):
    judge(monkeypatch, {"ok": False, "falta": "no hay dibujo"}, {"ok": True})
    c = chat(monkeypatch, [(LIE, []), ("Te dibujé la casa en Paint.", ["draw_picture"])])
    assert asyncio.run(c.chat(HOUSE)) == "Te dibujé la casa en Paint."
    assert len(c.asked) == 2 and list(c._recent_turns) == [(HOUSE, "Te dibujé la casa en Paint.")]
    assert tg.current() is None


def test_other_peoples_chats_are_not_guarded(monkeypatch):
    c = chat(monkeypatch, [(LIE, [])], owner=False)
    assert asyncio.run(c.chat(HOUSE)) == LIE and len(c.asked) == 1


def test_she_says_she_is_on_it_once_before_long_work(monkeypatch):
    judge(monkeypatch, {"ok": True})
    c = chat(monkeypatch, [("Te dibujé las dos.", ["draw_picture", "draw_picture"])])
    said = []
    c.before_long_work = said.append
    asyncio.run(c.chat("dibujá dos casas"))
    assert said == ["draw_picture"]


def test_a_tool_that_answers_plain_text_is_not_lost(monkeypatch):
    c = chat(monkeypatch, [])

    class Plain:
        async def execute(self, fc):
            return "Navegué a la página."
    c._dispatcher = Plain()
    assert asyncio.run(c._execute_tool("browser_navigate", {})) == "Navegué a la página."  # it used to be "{}"


def test_her_own_rules_are_not_blamed_on_the_owner():
    from core.tool_dispatcher import _denied_text
    assert "no por el usuario" in _denied_text("x", "deny_autonomous: riesgo high")
    assert "por el usuario" in _denied_text("x", "denied_by_user") and "no por" not in _denied_text("x", "denied_by_user")


def test_a_tool_that_says_it_did_only_half_is_not_done():
    w = tg.TurnWork()
    w.note("computer_control", {}, {"result": "Abrí 'calc' pero no escribí: no encontré su ventana."})
    assert w.tools[-1]["status"] == "error"


@pytest.mark.parametrize("text", ["Comando denegado por seguridad: Comando no en lista blanca: start x",
                                  "Windows settings no implementa 'bluetooth' aún. Disponible: audio, status."])
def test_a_refusal_in_the_tools_own_words_is_not_done(text):
    w = tg.TurnWork()
    w.note("shell_executor", {}, {"result": text})
    assert w.tools[-1]["status"] == "error"


def test_waiting_for_the_owner_is_not_working_time(monkeypatch):
    paused = [0.0]
    monkeypatch.setattr(tg, "_paused", lambda: paused[0])
    w = tg.TurnWork()
    w.started -= 1500
    assert w.seconds() > tg.MAX_SECONDS
    paused[0] = 1000.0
    assert w.seconds() < tg.MAX_SECONDS
