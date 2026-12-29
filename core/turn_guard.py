"""Nothing is told as done unless a tool really did it.

The prompt always forbade inventing results, and the model still answered "¡Listo!
Ahí la tenés" with an empty canvas. In the owner's chats every turn that asks for
an action is therefore checked in code before he hears the reply:

1. ``TurnWork`` keeps which tools really ran and what each one answered.
2. ``missing()`` compares the request, that evidence and the reply: role-played
   actions, claims without a tool and promises are caught here; the rest is judged
   by a small model that only believes tool results.
3. ``finish()`` sends an unfinished turn back to work with what is missing and
   another way to try, up to ``MAX_PUSHES`` times; then she says plainly what is
   not done.
4. A request solved after a failure is kept in ``memory/turn_lessons.json`` and
   offered the next time he asks for something alike.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import re
import threading
import time
import unicodedata
from pathlib import Path

LESSONS_FILE = Path(__file__).resolve().parent.parent / "memory" / "turn_lessons.json"
MAX_PUSHES = 3
MAX_SECONDS = 1200      # no new push after this long
_KEEP_LESSONS = 100
_LOCK = threading.Lock()

# Tools that only look, remember or express: they never prove an action.
_LOOKING = frozenset({
    "show_expression", "ask_user", "memoria", "memory_unified", "memory_search", "rag_search", "sesiones",
    "conversation_search", "emotional_state", "system_monitor", "system_status", "screen_see", "screen_vision",
    "screen_process", "vision_guardian", "file_reader", "token_saver", "edit_journal", "episodic_log",
    "save_memory", "world_model", "emo_core", "skill_manage"})
# Tools whose own answer proves a one-step request.
_PROVES_ITSELF = frozenset({
    "draw_picture", "flow_image", "eris_body", "open_app", "computer_settings", "system_volume", "spotify_control",
    "reminder", "reminders", "screen_mark", "screen_clip", "camera_bus", "screen_alert", "focus_mode", "study_mode",
    "ai_notice", "proactive_monitor", "owner_facts", "mini_games", "ask_gpt", "eris_bar",
    "weather_report", "web_search",
    "youtube_video", "music_player", "play_direct", "use_program", "smart_home", "live_reactions"})


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# ── what really ran ──

def _paused() -> float:
    from core.pc_console import paused_seconds
    return paused_seconds()


class TurnWork:
    """The tools of one owner turn, in order."""

    def __init__(self, request: str = ""):
        self.request, self.doing = request, ""  # what he asked, and the tool that runs now
        self.tools: list[dict] = []
        self.started = time.monotonic()
        self._paused = _paused()
        self.announced = False
        self.unfinished = False  # he stopped it, or it could not be done

    def seconds(self) -> float:
        """Time worked: waiting for the owner to finish using the PC does not count."""
        return time.monotonic() - self.started - (_paused() - self._paused)

    def note(self, name: str, args: dict, result) -> None:
        text = str(result.get("result", result) if isinstance(result, dict) else result)
        if _fold(text).startswith(("permiso denegado", "[denied")):
            status = "denied"
        else:
            from core.tool_dispatcher import _result_status
            status = "ok" if _result_status(text) == "ok" else "error"
            if status == "ok" and re.match(r"\s*(no lo logre|no escribi|no pude|no encontre|no hice)|[^\n]{0,200}\bpero no (escribi|pude|lo logre|logre|encontre|hice)\b", _fold(text)):
                status = "error"
        self.tools.append({"name": name, "args": _short(args), "status": status, "result": text[:400]})

    def acted(self) -> list[dict]:
        return [t for t in self.tools if t["name"] not in _LOOKING]

    def worked(self) -> list[dict]:
        return [t for t in self.acted() if t["status"] == "ok"]


def _short(args) -> str:
    try:
        return json.dumps(args, ensure_ascii=False)[:200]
    except (TypeError, ValueError):
        return str(args)[:200]


_WORK: contextvars.ContextVar[TurnWork | None] = contextvars.ContextVar("eris_turn_work", default=None)


def current() -> TurnWork | None:
    return _WORK.get()


_RUNNING: list[TurnWork] = []


def begin(request: str = ""):
    """Start an owner turn: (work, token). A new turn forgets an old "pará"."""
    from core import work_stop
    work_stop.clear()
    work = TurnWork(request)
    _RUNNING.append(work)
    return work, _WORK.set(work)


def end(token) -> None:
    work = _WORK.get()
    if work in _RUNNING:
        _RUNNING.remove(work)
    _WORK.reset(token)


def running() -> list[TurnWork]:
    """The owner's turns that are being answered now, from any thread."""
    return list(_RUNNING)


# ── cheap signs in the words ──

_ACTION = re.compile(
    r"\b(abr(i|e|ir|ime|ilo|ila)|cerra\w*|crea\w*|hace(me|lo|la|r|rlo|rla|rme)|haz\w*|realiz\w*|dibuj\w*|pint(a|ar|ame|alo)|"
    r"escrib\w*|busca(me|r|lo|la)?|descarg\w*|baja(r|me|lo|la)|instal\w*|guarda\w*|borra\w*|elimina\w*|manda\w*|"
    r"envia\w*|pon(e|eme|er|elo|ela|me|lo|la)|coloca\w*|reproduc\w*|graba\w*|mov(e|er|elo)|copia\w*|renombr\w*|"
    r"ordena\w*|organiza\w*|arma(r|me|lo|la)|genera\w*|edita\w*|cambia\w*|configura\w*|prend\w*|encend\w*|"
    r"apaga\w*|completa\w*|llena\w*|proba\w*|arregla\w*|soluciona\w*|termina(r|lo|la)?|segui|continua\w*|"
    r"intenta\w*|prepara\w*|traduc\w*|converti\w*|subi(r|lo|la)?|ejecuta\w*|corre(r|lo)|programa(r|me)?|agenda\w*|"
    r"recorda\w*|avisa\w*|marca\w*|mostra\w*|"
    # her body on the desktop (core/eris_body.py)
    r"saluda(me|lo|la|los|r)?|camina(r)?|senta(te|rte)|parate|gestos?|bosteza(r)?|estirate|arrodillate|agachate|ponete|acostate|"
    r"festeja(r)?|salta(r)?|reite|llora(r)?|mirate)\b")
_COMPLAINT = re.compile(r"\bno (hiciste|hizo|has hecho|se ve|veo|funcion\w*|anda|sirve|aparec\w*|esta hecho|dibuj\w*|hay nada)\b")
_CLAIM = re.compile(
    r"\b(listo|hecho|ya (esta|quedo|lo|la|te|hice|abri|cree|termine|empece)|ahi (esta|lo tenes|la tenes|va|quedo)|"
    r"termine|acabo de|quedo (listo|lista|hecho|hecha|guardad[oa])|empece|segui con|te (hice|deje|arme|cree|dibuje))\b")
_PROMISE = re.compile(
    r"\b(estoy (\w+ando|\w+iendo|en eso|por)|voy (a|por)|ahora (te|lo|la|me) \w+|dame un (segundo|momento|toque|ratito)|"
    r"enseguida|en un momento|ya casi|me pongo)\b")
_ACTS = r"(muev|mover|dibuj|abr|escrib|clic|mouse|traz|tecl|pint|busc|descarg|guard|cre[oa]|arrastr|copi|instal)"
_ROLEPLAY = re.compile(r"[*_(\[]{1,3}[^*\n]{0,80}\b" + _ACTS + r"\w*[^*\n]{0,120}?[*_)\]]{1,3}")
_HANDS_BACK = re.compile(
    r"(\b(avisame|avisa|decime|deci|contame|confirmame|confirma|fijate|revisa|chequea|mira|verifica)\b[^.!?\n]{0,40}"
    r"\b(si|que|como|cuando)\b[^.!?\n]{0,60}\b(quedo|abrio|descarg\w*|baj[oa]|ve|ves|creo|hizo|funcion\w*|aparec\w*|"
    r"esta|este|salio|anda|guardo|listo|dibuj\w*|termin\w*)\b)"
    r"|¿?\b(lo|la|los|las) ves\b|\bte aparece\b"
    r"|\bqueres que (siga|lo intente|continue|lo haga|la haga|empiece|pruebe|proceda|lo termine|la termine)\b"
    r"|\b(me das|necesito tu|tengo tu) permiso\b|\b(procedo|confirmas)\s*\?")


def hands_work_back(reply: str) -> bool:
    """She asks him to check, to confirm or for a needless go-ahead."""
    return bool(_HANDS_BACK.search(_fold(reply)))


def without_needless_asks(reply: str) -> str:
    """Drop the sentences that ask him to check finished work; the rest stays."""
    pieces = re.split(r"(?<=[.!?…])\s+", (reply or "").strip())
    kept = [p for p in pieces if not hands_work_back(p)]
    return " ".join(kept).strip() if kept else reply


def _wants_action(request: str) -> bool:
    folded = _fold(request)
    return bool(_ACTION.search(folded) or _COMPLAINT.search(folded))


def _worth_checking(request: str, reply: str, work: TurnWork) -> bool:
    folded = _fold(reply)
    asked = _wants_action(request)
    acted = work.acted()
    if any(t["status"] != "ok" for t in acted) or _ROLEPLAY.search(folded):
        return True
    if acted and len(_ACTION.findall(_fold(request))) <= 1 and not hands_work_back(reply) \
            and all(t["name"] in _PROVES_ITSELF for t in acted):
        return False
    if acted:
        return True
    return asked and bool(_CLAIM.search(folded) or _PROMISE.search(folded) or hands_work_back(reply)
                          or _COMPLAINT.search(_fold(request))) or (asked and not work.tools)


# ── the judge ──

_JUDGE = """Controlás que ERIS (asistente en la PC de su dueño) cumpla de verdad lo que él pide.
Solo cuentan como prueba los RESULTADOS de las herramientas. Lo que ella dice no prueba nada.

Charla anterior:
{recent}
Pedido de ahora: «{request}»
Herramientas que corrieron en este turno:
{tools}
Respuesta que ella quiere dar: «{reply}»

ok=true si: es charla o una pregunta ya contestada; o los resultados prueban que quedó hecho TODO lo pedido; o el
trabajo arrancó de verdad en segundo plano y ella lo dice; o falta un dato que solo él sabe; o es algo que no debe
hacer sola (pagar, borrar lo de él, contraseñas) y lo dice; o él pidió que pare.
ok=false si: dice o actúa que hizo algo sin un resultado que lo pruebe; hizo otra cosa distinta (escribir texto no
es dibujar, abrir un programa no es usarlo); quedó a medias; promete hacerlo después; falló y hay otros caminos sin
probar; o le pide a él permiso, que revise o que confirme algo que ella puede hacer o comprobar.
Si él se queja de que algo no se hizo, el pedido es el de la charla anterior.
Respondé solo JSON: {{"ok": true|false, "falta": "qué falta, corto y concreto", "como": "otro camino concreto"}}"""


def _ask_judge(prompt: str) -> str:
    from core.model_router import quick_chat
    return quick_chat(prompt, task="agent", fast=True)


def _tools_text(work: TurnWork) -> str:
    if not work.tools:
        return "(ninguna)"
    return "\n".join(f"- {t['name']} {t['args']} -> [{t['status']}] {t['result'][:300]}" for t in work.tools[-14:])


def missing(request: str, reply: str, work: TurnWork, recent=()) -> dict | None:
    """None when the turn is really finished, else {"falta": ..., "como": ...}."""
    from core.gemini_text_chat import OUT_OF_ROUNDS
    if not reply or reply.startswith(("No hay backend", "Error de ")):
        return None  # no brain answered: another round cannot help
    if reply == OUT_OF_ROUNDS:
        return {"falta": "se acabaron los pasos y quedó a medias", "como": "seguí desde donde quedaste"}
    if not _worth_checking(request, reply, work):
        return None
    folded = _fold(reply)
    if _ROLEPLAY.search(folded) and _wants_action(request) and not work.worked():
        return {"falta": "contaste una acción como si la hicieras, pero ninguna herramienta la hizo", "como": ""}
    prompt = _JUDGE.format(recent="\n".join(f"Él: {q[:200]}\nElla: {a[:200]}" for q, a in recent) or "(nada)",
                           request=request[:1500], tools=_tools_text(work), reply=reply[:1500])
    try:
        match = re.search(r"\{.*\}", _ask_judge(prompt), re.DOTALL)
        verdict = json.loads(match.group(0))
        if isinstance(verdict.get("ok"), bool):
            if verdict["ok"]:
                return None
            return {"falta": str(verdict.get("falta") or "no quedó hecho")[:300],
                    "como": str(verdict.get("como") or "")[:300]}
    except Exception:
        pass  # no judge: the plain signs decide
    if _wants_action(request) and not work.worked() and (
            _CLAIM.search(folded) or _PROMISE.search(folded) or hands_work_back(reply)):
        return {"falta": "ninguna herramienta hizo lo pedido", "como": ""}
    return None


# ── back to work ──

_LADDER = (
    "Elegí la herramienta que de verdad hace eso. use_program maneja cualquier programa por sus botones, menús y campos; "
    "computer_use con target='pc' mira la pantalla y usa el mouse, para los que no muestran botones; draw_picture dibuja "
    "en Paint.",
    "Cambiá de camino: averiguá cómo se hace (web_search), escribí y corré un programa que lo haga (code_sandbox, "
    "terminal_agent) o armá el plan completo con agent_loop.",
    "Si te falta la capacidad, creala: self_extend para una herramienta nueva o dependency_manager para lo que haga "
    "falta, y usala ahora.")


def _push(request: str, gap: dict, work: TurnWork, n: int) -> str:
    lines = ["[CONTROL INTERNO: esto no lo escribió tu dueño, no lo menciones]",
             f"Pedido: «{request[:1500]}»",
             f"Todavía NO está hecho: {gap['falta']}."]
    tried = [f"{t['name']} [{t['status']}]: {t['result'][:120]}" for t in work.acted()[-6:]]
    if tried:
        lines.append("Lo que ya corrió (no repitas lo que no sirvió):\n- " + "\n- ".join(tried))
    if gap.get("como"):
        lines.append(f"Probá: {gap['como']}")
    lines += [_LADDER[min(n, len(_LADDER) - 1)],
              "Hacelo AHORA con herramientas, de punta a punta, y comprobá el resultado vos misma. No narres acciones, "
              "no prometas, no pidas permiso ni que él revise. Al terminar contale en una o dos frases solo lo que "
              "una herramienta comprobó."]
    return "\n".join(lines)


def _honest(gap: dict) -> str:
    return f"Te digo la verdad: no lo pude terminar. {gap['falta'][:1].upper()}{gap['falta'][1:].rstrip('.')}."


async def finish(request: str, reply: str, work: TurnWork, retry, recent=()) -> str:
    """The reply he hears, after sending an unfinished turn back to work.

    ``retry(text)`` runs one more turn of the same chat and returns its reply.
    """
    from core import work_stop
    pushes, gap = 0, None
    while True:
        if work_stop.requested():
            work.unfinished = True
            return "Listo, paré. Lo dejé como estaba."
        gap = await asyncio.to_thread(missing, request, reply, work, recent)
        if gap is None or pushes >= MAX_PUSHES or work.seconds() > MAX_SECONDS:
            break
        print(f"[ERIS] [CONTROL] Sin terminar ({pushes + 1}/{MAX_PUSHES}): {gap['falta'][:160]}")
        answer = await retry(_push(request, gap, work, pushes))
        pushes += 1
        if not answer or answer.startswith(("No hay backend", "Error de ")):
            break
        reply = answer
    if gap is not None:
        print(f"[ERIS] [CONTROL] No se terminó: {gap['falta'][:160]}")
        work.unfinished = True
        return _honest(gap)
    if pushes:
        print(f"[ERIS] [CONTROL] Terminado después de {pushes} intento(s) más")
        await asyncio.to_thread(learn, request, work)
    return without_needless_asks(reply) if work.worked() else reply


# ── what worked last time ──

def _load() -> list:
    try:
        data = json.loads(LESSONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _stems(text: str) -> set[str]:
    from core.gemini_text_chat import _stems as stems
    return {s for s in stems(text) if s.startswith("p:")}


def learn(request: str, work: TurnWork) -> None:
    """Keep which tools solved this request and which did not."""
    good = [f"{t['name']} {t['args']}" for t in work.worked()][-3:]
    bad = sorted({t["name"] for t in work.acted() if t["status"] != "ok"})
    if not good:
        return
    try:
        from core.ai_watch import redact
        entry = {"request": redact(request)[:200], "worked": [redact(g)[:200] for g in good],
                 "failed": bad[:6], "at": time.strftime("%Y-%m-%d %H:%M")}
        with _LOCK:
            data = [e for e in _load() if e.get("request") != entry["request"]] + [entry]
            LESSONS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = LESSONS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data[-_KEEP_LESSONS:], ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(LESSONS_FILE)
    except Exception as e:
        print(f"[ERIS] [CONTROL] No pude guardar lo aprendido: {type(e).__name__}")


def hint(request: str) -> str:
    """What worked for a request alike, for this turn's prompt."""
    words = _stems(request)
    if len(words) < 2:
        return ""
    best, score = None, 0.0
    for entry in _load():
        theirs = _stems(entry.get("request", ""))
        share = len(words & theirs) / max(1, min(len(words), len(theirs)))
        if len(words & theirs) >= 2 and share >= max(0.6, score):
            best, score = entry, share
    if not best:
        return ""
    text = (f"[YA APRENDISTE ESTO] Para algo parecido («{best['request']}») funcionó: "
            + "; ".join(best.get("worked") or []) + ".")
    if best.get("failed"):
        text += " No sirvió: " + ", ".join(best["failed"]) + "."
    return text
