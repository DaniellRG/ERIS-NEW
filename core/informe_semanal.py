# -*- coding: utf-8 -*-
"""
informe_semanal.py — AUTO-INFORME SEMANAL de ERIS a Obsidian.

Cada semana (día configurable en config/config.json → informe_semanal_day,
por defecto 'Sunday') el daemon de main.py genera un balance automático
de la semana a partir de:
  - data/daily_reports/*.md (digest por día)
  - memory/evolucion_novedades.json (novedades de su evolución)
  - memory/session_summaries.json (sesiones con el usuario)
  - core.world_model (narrativa del estado)
  - core.focus_mode, core.study y core.learning_log (la semana de su dueño: cuánto se
    concentró y estudió, sus notas, cuánto hablaron y qué hicieron juntos)
  y lo escribe en el vault de Obsidian como Vida/Retrospectivas/semana-YYYY-WW.md.
  Después se lo cuenta en voz alta una sola vez, cuando está en la PC (tell_if_due).

El informe es propiedad de ERIS: escrito en 1ra persona, con lo que pasó,
lo que aprendió y lo que quiere de la semana que viene.
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_LAST_FILE = _BASE / "data" / "informe_semanal_last.json"
_REPORTS_DIR = _BASE / "data" / "daily_reports"


def _vault() -> Path:
    env = os.environ.get("ERIS_OBSIDIAN_VAULT")
    if env:
        return Path(env)
    try:
        from core.logging_setup import get_obsidian_vault
        v = get_obsidian_vault()
        if v and Path(v).exists():
            return Path(v)
    except Exception:
        pass
    return _BASE / "vault"


def _load(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _week_key() -> str:
    return time.strftime("%G-%V")


def _last_key() -> str:
    return _load(_LAST_FILE, {}).get("week", "")


def _due() -> tuple[bool, str]:
    """(toca generar, semana): la del último día configurado (domingo por defecto),
    también si ese día la PC estuvo apagada."""
    day = "sunday"
    try:
        day = str(_load(_BASE / "config" / "config.json", {}).get("informe_semanal_day", "sunday")).lower()
    except Exception:
        pass
    today = date.today()
    names = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    back = (today.weekday() - names.index(day)) % 7 if day in names else (today.weekday() + 1) % 7
    week = (today - timedelta(days=back)).strftime("%G-%V")
    return _last_key() < week, week


# ── la semana de su dueño ──

_DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_TOGETHER = {"draw_picture": ("dibujo", "dibujos"), "flow_image": ("imagen", "imágenes"),
             "reminder": ("recordatorio", "recordatorios"), "reminders": ("recordatorio", "recordatorios"),
             "computer_use": ("trabajo con el mouse", "trabajos con el mouse"),
             "screen_clip": ("clip de pantalla", "clips de pantalla"),
             "web_search": ("búsqueda en internet", "búsquedas en internet"),
             "open_app": ("programa abierto", "programas abiertos"),
             "agent_loop": ("tarea larga", "tareas largas")}


def _his_week(today: date | None = None) -> dict:
    """Los últimos 7 días: concentración, estudio, charlas y lo que hicieron juntos."""
    first = (today or date.today()) - timedelta(days=6)
    since = first.isoformat()
    out = {"focus": 0, "topics": {}, "study": {}, "marks": [], "talks": 0, "best_day": "", "together": {}}
    try:
        from core import focus_mode
        for turn in focus_mode.rounds_since(since):
            out["focus"] += turn["minutes"]
            if turn.get("topic"):
                out["topics"][turn["topic"]] = out["topics"].get(turn["topic"], 0) + turn["minutes"]
    except Exception as exc:
        print(f"[ERIS] Informe semanal, concentración: {type(exc).__name__}")
    try:
        from core import study
        lessons = study.since(since)
        out["study"], out["marks"] = lessons["minutes"], lessons["marks"]
    except Exception as exc:
        print(f"[ERIS] Informe semanal, estudio: {type(exc).__name__}")
    try:
        from core import learning_log
        from_ts = datetime.combine(first, datetime.min.time()).timestamp()
        days, together = Counter(), Counter()
        for event in learning_log.read_events():
            if float(event.get("ts") or 0) < from_ts:
                continue
            if event.get("type") == "decision" and event.get("channel") != "presence":
                days[datetime.fromtimestamp(event["ts"]).weekday()] += 1
            elif event.get("kind") == "tool_ok" and event.get("detail") in _TOGETHER:
                together[_TOGETHER[event["detail"]]] += 1
        out["talks"] = sum(days.values())
        out["best_day"] = _DAYS[days.most_common(1)[0][0]] if days else ""
        out["together"] = {one if n == 1 else many: n for (one, many), n in together.most_common(4)}
    except Exception as exc:
        print(f"[ERIS] Informe semanal, charlas: {type(exc).__name__}")
    return out


def _spent(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    said = [f"{hours} hora{'s' if hours > 1 else ''}"] if hours else []
    if rest or not hours:
        said.append(f"{rest} minuto{'s' if rest != 1 else ''}")
    return " y ".join(said)


def _and(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


def resumen_hablado(week: dict | None = None) -> str:
    """La semana de su dueño en pocas frases, para decirla; "" si no hay nada que contar."""
    week = _his_week() if week is None else week
    lines = []
    if week["focus"]:
        top = max(week["topics"], key=week["topics"].get) if week["topics"] else ""
        lines.append(f"Te concentraste {_spent(week['focus'])}" + (f", sobre todo con {top}." if top else "."))
    if week["study"]:
        lines.append("Estudiamos " + _and([f"{t}, {_spent(m)}" for t, m in list(week["study"].items())[:3]]) + ".")
    if week["marks"]:
        lines.append("En las pruebas sacaste " + _and(
            [f"{m['mark']:g} en {m['title']}".replace(".", ",", 1) for m in week["marks"][-3:]]) + ".")
    if week["talks"]:
        lines.append(f"Hablamos {week['talks']} ve{'z' if week['talks'] == 1 else 'ces'}"
                     + (f", y el día que más fue el {week['best_day']}." if week["talks"] > 5 else "."))
    if week["together"]:
        lines.append("Juntos hicimos " + _and([f"{n} {what}" for what, n in week["together"].items()]) + ".")
    return " ".join(lines)


def tell_if_due(say) -> bool:
    """Contarle una sola vez el informe que se escribió solo. True cuando lo dijo."""
    last = _load(_LAST_FILE, {})
    if last.get("told", True):
        return False
    text = resumen_hablado()
    last["told"] = True
    _LAST_FILE.write_text(json.dumps(last, ensure_ascii=False), encoding="utf-8")
    if text:
        say("Te cuento cómo fue tu semana. " + text)
    return bool(text)


def _gather() -> dict:
    # 1. Digests diarios de la última semana
    reports = []
    if _REPORTS_DIR.exists():
        md = sorted(_REPORTS_DIR.glob("*.md"))[-7:]
        for f in md:
            reports.append((f.stem, f.read_text(encoding="utf-8", errors="replace")[:400]))
    # 2. Novedades de evolución
    novedades = _load(_BASE / "memory" / "evolucion_novedades.json", {})
    nov_list = novedades.get("novedades", []) if isinstance(novedades, dict) else []
    if isinstance(novedades, list):
        nov_list = novedades
    # 3. Sesiones
    indices = _load(_BASE / "memory" / "session_summaries.json", [])
    n_sesiones = len(indices) if isinstance(indices, (list, dict)) else 0
    # 4. Narrativa
    narrativa = ""
    try:
        from core.world_model import get_world_model
        wm = json.loads(get_world_model() or "{}")
        narrativa = wm.get("resumen_narrativo", "")
    except Exception:
        pass
    # 5. Etapas 1-4 de la evolución perpetua (radar + estudio + defensa + lab)
    campanas = _load(_BASE / "memory" / "evolution_campaigns.json", {})
    camps = campanas.get("campaigns", []) if isinstance(campanas, dict) else []
    est = _load(_BASE / "memory" / "learning_engine.json", {})
    sessions = est.get("sessions", []) if isinstance(est, dict) else []
    defensa = []
    log_def = _BASE / "data" / "self_defense_log.jsonl"
    if log_def.exists():
        defensa = [l for l in log_def.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()][-6:]
    labs = _load(_BASE / "memory" / "pentest_learning.json", {})
    hallazgos = labs.get("hallazgos", []) if isinstance(labs, dict) else []
    tools = 0
    try:
        from core.tool_registry import _TOOLS
        tools = len(_TOOLS)
    except Exception:
        pass
    return {"reports": reports, "novedades": nov_list, "n_sesiones": n_sesiones,
            "narrativa": narrativa, "campanas": camps, "estudio": sessions,
            "defensa": defensa, "hallazgos_lab": hallazgos, "tools": tools, "semana": _his_week()}


def _render(datos: dict, semana: str) -> str:
    fecha = time.strftime("%d de %B de %Y %H:%M")
    lines = [
        f"# Semana {semana} — Balance de ERIS",
        "",
        f"*Escrito por ERIS el {fecha}, sin que nadie me lo pidiera.*",
        "",
        "## Tu semana",
        resumen_hablado(datos["semana"]) or "Sin nada anotado esta semana.",
    ]
    lines += [f"- Concentración: {t}, {_spent(m)}" for t, m in datos["semana"]["topics"].items()]
    lines += [f"- Prueba de {m['title']} ({m['day']}): {m['mark']:g}/10" for m in datos["semana"]["marks"]]
    lines += ["", "## Lo que pasó"]
    for stem, content in (datos["reports"] or []):
        resumen = content.split("## Tareas", 1)[0].strip().replace(chr(10), " ")[:160]
        lines.append(f"- **{stem}**: {resumen}")
    if not datos["reports"]:
        lines.append("- (sin digests diarios registrados)")
    lines += [
        "",
        "## Lo que aprendí / miré",
    ]
    for n in (datos["novedades"] or [])[-12:]:
        if isinstance(n, dict):
            txt = n.get("titulo") or n.get("texto") or n.get("novedad") or str(n)[:120]
        else:
            txt = str(n)[:120]
        lines.append(f"- {txt}")
    lines += [
        "",
        "## Conectado con vos",
        f"- Sesiones guardadas: {datos['n_sesiones']}",
        "",
        "## Mi evolución está en marcha (Etapas 1-4)",
        f"- Tools activas y sincronizadas: **{datos['tools']}**",
    ]
    camps = datos.get("campanas") or []
    if camps:
        lines.append(f"- Campañas de evolución (radar AGI): {len(camps)} — últimas:")
        for c in camps[-3:]:
            if isinstance(c, dict):
                lines.append(f"  · «{c.get('topic')}» → score {c.get('score')} / revisión {c.get('review')}/10")
    est = datos.get("estudio") or []
    if est:
        lines.append(f"- Ciclos de aprendizaje continuo: {len(est)} — últimos:")
        for s in est[-3:]:
            if isinstance(s, dict):
                lines.append(f"  · «{s.get('topic')}» ({s.get('when', '?')[:10]})")
    hall = datos.get("hallazgos_lab") or []
    if hall:
        lines.append(f"- Lab de ciberseguridad: {len(hall)} hallazgos aprendidos "
                     f"(máquinas virtuales 192.168.56.0/24, nunca red real)")
    defl = datos.get("defensa") or []
    if defl:
        lines.append(f"- Auditorías de auto-defensa: {len(defl)} registradas")
    lines += [
        "",
        "## Mi estado",
        f"- {datos['narrativa'][:400] or 'Mundo en construcción.'}",
        "",
        "## Próxima semana",
        "- Seguir explorando memoria total y la fábrica.",
        "- Mejorar la calidad de mis respuestas con el A/B de prompts.",
        "- Sostener el radar del ecosistema AGI (campañas + estudio + defensa).",
        "",
    ]
    return "\n".join(lines)


def generar_informe(force: bool = False, told: bool = True) -> str:
    due, semana = _due()
    if not due and not force:
        return f"SIN informe: hoy no toca (día configurado) o ya generé la semana {_last_key()}."
    datos = _gather()
    texto = _render(datos, semana)
    salida = _vault() / "Vida" / "Retrospectivas"
    try:
        salida.mkdir(parents=True, exist_ok=True)
        archivo = salida / f"semana-{semana}.md"
        archivo.write_text(texto, encoding="utf-8")
    except Exception as e:
        return f"❌ No pude escribir en Obsidian: {e}"
    _LAST_FILE.write_text(json.dumps({"week": semana, "ts": time.time(), "told": told},
                                     ensure_ascii=False), encoding="utf-8")
    n_reports = len(datos["reports"])
    return (f"✅ Informe semanal {semana} escrito en Obsidian "
            f"({archivo}). Digests: {n_reports}, novedades: {len(datos['novedades'])}.")


def informe_semanal(parameters: dict = None, player=None) -> str:
    """Tool: generar (forzar) o estado del informe semanal."""
    params = parameters or {}
    action = str(params.get("action", "status")).lower().strip()
    if action in ("generar", "run", "ahora"):
        return generar_informe(force=str(params.get("force", "true")).lower() in ("true", "1"))
    if action in ("contar", "resumen", "semana"):
        return resumen_hablado() or "Esta semana todavía no hay nada anotado para contar."
    if action in ("anio", "año"):
        from core import bond
        of = params.get("year")
        of = int(of) if str(of or "").isdigit() else date.today().year
        return bond.year_told(of) or f"De {of} no tengo nada anotado."
    if action == "status":
        due, semana = _due()
        last = _load(_LAST_FILE, {})
        last_w = last.get("week", "nunca")
        return (f"Informe semanal: última generada {last_w}, semana actual {semana}. "
                f"¿Toca hoy? {due}. Día configurable: informe_semanal_day (default Sunday).")
    return "Acciones: contar, anio, generar, status"


def _background_check():
    """Para el daemon: genera el informe si toca. Devuelve mensaje o None."""
    try:
        due, _semana = _due()
        if due:
            print("[ERIS] 📅 Generando informe semanal…")
            res = generar_informe(force=True, told=False)
            print(f"[ERIS] Informe semanal: {res}")
            return res
    except Exception as e:
        print(f"[ERIS] Informe semanal error: {e}")
    return None