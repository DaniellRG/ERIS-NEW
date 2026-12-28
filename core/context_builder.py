# -*- coding: utf-8 -*-
"""core/context_builder.py — ARMADO DEL CONTEXTO DEL TURNO (Fase 1 resto).

Extrae de `main.py:_build_config` TODA la construcción del *system prompt*
enriquecido: memoria, semántica, RAG, digest, personalidad, cerebro, relaciones,
vida interior, mundo nuevo I/II, gustos, lecciones, conversación reciente,
contexto compartido, reconexión, resumen de sesión, voz, autoconocimiento,
recuerdos relevantes, estilo activo, verificación y anti-repetición; más el
*smart trim* a `MAX_SYSTEM_CHARS`.

Lo único que queda en `main.py` es lo específico de Gemini Live
(`SpeechConfig`, `tools`, transcripción, `realtime_input_config`,
`LiveConnectConfig`).

Reutilizable: la GUI lo llama con `host=self` (estado vivo de `ErisLive`); la
CLI y los subagentes pueden llamarlo con `host=None` (degradan en silencio a un
contexto sin estado de GUI) o con cualquier objeto que exponga los atributos
opcionales que se leen/escriben:

  _convo_ctx, _shared, _active_task, _last_tool_context, _session_summary,
  _last_text_trigger, _rag_last_hash, _rag_last_time, _active_style,
  _last_rep_nudge

Nunca lanza: cada bloque degrada en silencio si su dependencia falta.
"""

from __future__ import annotations

import json
import time
from datetime import datetime  # noqa: F401  (compat: el original lo importaba)
from pathlib import Path

import core.prompt_loader as _prompt_loader

_BASE = Path(__file__).resolve().parent.parent      # raíz del proyecto
_MEM_DIR = _BASE / "memory"


def _g(host, name: str, default=None):
    """Lee un atributo opcional del host sin romper si no está."""
    if host is None:
        return default
    return getattr(host, name, default)


def _set(host, name: str, value) -> None:
    """Escribe un atributo opcional del host sin romper si no se puede."""
    if host is None:
        return
    try:
        setattr(host, name, value)
    except Exception:
        pass


def _instincts_block(host=None) -> str:
    """Bloque `[INSTINTOS APRENDIDOS]` (Fase B). Aislado: nunca lanza.

    Usa el proyecto real del host (`_shared.project_root`) y la última línea
    `Usuario: ...` para priorizar instintos parecidos al pedido actual.
    """
    try:
        from core.instincts import instinct_block
        user_text = ""
        convo = _g(host, "_convo_ctx", None)
        if convo:
            last = str(convo[-1])
            if last.startswith("Usuario: "):
                user_text = last[len("Usuario: "):]
        project = None
        shared = _g(host, "_shared", None)
        if shared is not None:
            project = getattr(shared, "project_root", None)
        return instinct_block(project=project, user_text=user_text) or ""
    except Exception:
        return ""


# Gemini Live (native audio) stops answering with a system instruction over
# ~40K characters (probes: 20-30K fine, 60K dead), so Live keeps 30K. The text
# chat (cascade voice, Telegram, GUI) has no such limit and gets more room.
MAX_SYSTEM_CHARS = 30000
TEXT_SYSTEM_CHARS = 60000


def build_system_prompt(host=None, max_chars: int = MAX_SYSTEM_CHARS) -> str:
    """Arma el *system instruction* completo (bloques + sys_prompt + trim).

    Es el cuerpo extraído de `main.py:_build_config`. Devuelve el texto listo
    para `system_instruction`, de a lo sumo ``max_chars`` caracteres. Nunca
    lanza.
    """

    from core.time_utils import get_time_context
    from memory.memory_manager import load_memory, format_memory_for_prompt

    try:
        memory = load_memory()
    except OSError:      # the file is held by somebody else at this moment
        memory = {}
    mem_str    = format_memory_for_prompt(memory)
    sys_prompt = _prompt_loader.load_system_prompt()

    # ── Inject real memory context (partes aparte, ANTES del sys_prompt
    #    para que sobrevivan al truncado) ──
    memory_context = ""
    try:
        from actions.eris_db import memory_all, episodic_recent
        mems = memory_all(5)
        if mems:
            memory_context += "[MEMORIAS]\n"
            for m in mems[:4]:
                memory_context += f"- {m['key']}: {str(m['value'])[:120]}\n"
        eps = episodic_recent(8)
        if eps:
            _clean_eps = [e for e in eps
                          if e.get("category") != "idle_learning"
                          and "no encontre" not in str(e.get("event", "")).lower()]
            if _clean_eps:
                memory_context += "\n[EVENTOS RECIENTES]\n"
                for e in _clean_eps[:3]:
                    memory_context += f"- {e['event'][:120]}\n"
    except Exception:
        pass

    # ── Hechos guardados (facts.json, dueño: core.memory_unified) ──
    #    Son los hechos que la tool de memoria persiste en vivo
    #    (tool_wrappers → memory_unified.fact_add). Antes el prompt leía
    #    semantic.json (nunca escrito), así que los hechos que el usuario pedía
    #    recordar no aparecían. La episódica ya se inyecta desde SQLite en
    #    [EVENTOS RECIENTES]; no se vuelve a leer episodic.json (muerto y vacío).
    semantic_context = ""
    try:
        from core.memory_unified import facts_summary as _facts_summary
        _facts_txt = (_facts_summary() or "").strip()
        if _facts_txt and _facts_txt != "No hay hechos registrados.":
            _fact_lines = [
                ln for ln in _facts_txt.splitlines()
                if ln.strip()
                and "no encontre" not in ln.lower()
                and "no se encontraron" not in ln.lower()
            ]
            if _fact_lines:
                semantic_context += "[HECHOS SEMANTICOS]\n" + "\n".join(_fact_lines) + "\n"
    except Exception:
        pass

    # ── RAG knowledge context: solo si Ollama responde rápido
    #    (evita el stall de 30s por timeout de embed al reconectar) ──
    rag_context = ""
    try:
        from core.llm_bridge import ping as _ollama_ping
        from core.rag_pipeline import query_documents, stats
        if _ollama_ping(1.0):
            _rag_stats = stats()
            if _rag_stats.get("documents", 0) > 0:
                # Usar la conversación reciente (sobrevive a reconexiones)
                # como base de la query, NO memory.keys() (conocimiento genérico).
                _recent = _g(host, "_convo_ctx", None) or []
                _query_txt = " ".join(_recent[-4:]).strip()
                if not _query_txt:
                    _query_txt = "temas principales"
                _rag_results = query_documents(_query_txt[:500], top_k=4)
                if _rag_results:
                    rag_context = "[CONOCIMIENTO INDEXADO]\n"
                    for r in _rag_results:
                        rag_context += f"- {r['filename']}: {r['text'][:200]}\n"
    except Exception:
        pass

    # ── Digest diario (memoria de largo plazo) ──
    digest_block = ""
    try:
        from core.daily_digest import inject_digest
        digest_block = inject_digest()
    except Exception:
        pass

    # Get time context (from worldtimeapi.org or system fallback)
    time_ctx = get_time_context()

    parts = [time_ctx]

    # ── Inject emotional state & personality into prompt ──
    # (antes de sys_prompt para que sobrevivan al truncado de 32K)
    try:
        from actions.emotional_growth import _load as _eg_load, get_prompt_injection
        from core.personality_engine import get_tone_for_response
        from core.emotional_state import get_tone_instruction as _state_tone
        from actions.relationship import inject_relationship
        from core.style_engine import inject_style
        from core.emotional_core import get_core_injection
        _eg_state = _eg_load()
        _injection = get_prompt_injection(_eg_state)
        _tone = get_tone_for_response()
        parts.append(f"[PERSONALIDAD] {_tone}")
        parts.append(f"[EMOCION] {_injection}")
        _sentir = get_core_injection()
        if _sentir:
            parts.append(_sentir)
        try:
            from core.observer import get_situation_injection
            _sit = get_situation_injection()
            if _sit:
                parts.append(_sit)
        except Exception:
            pass
        _state_tone_txt = _state_tone() if _state_tone else ""
        if _state_tone_txt:
            parts.append(f"[TONO] {_state_tone_txt}")
        _rel = inject_relationship()
        if _rel:
            parts.append(_rel)
        _style = inject_style()
        if _style:
            parts.append(_style)
    except Exception:
        pass

    # ── CONCIENCIA DEL EQUIPO: pulso de la máquina (CPU/RAM/disco/batería) +
    #    TODAS las ventanas abiertas (no solo el foco). Barato y cacheado;
    #    se inyecta cada turno para que Eris sepa cómo está la PC y qué tenés
    #    abierto, sin tener que consultar una tool. ──
    try:
        from core.equipo import pulso as _pulso_eq, ventanas as _vent_eq
        _pulso_txt = _pulso_eq()
        if _pulso_txt:
            parts.append(f"[EQUIPO] {_pulso_txt}")
        _vent_txt = _vent_eq()
        if _vent_txt:
            parts.append(_vent_txt)
    except Exception:
        pass

    # ── HARDWARE LOCAL: perfil de CPU/RAM/GPU detectado al arranque ──
    _hw_ctx = _g(host, "_hw_context", None)
    if _hw_ctx:
        parts.append(_hw_ctx)

    # ── ALINEACIÓN DE METAS: la meta activa ("el por qué") para que las tareas
    #    arrastren propósito. Federado de goal_setting + goal_tracker. Barato;
    #    incluye el id para pasarlo como goal_id a agente_sub/proyectar. ──
    try:
        from core.goal_context import linea_meta as _linea_meta
        _meta_txt = _linea_meta()
        if _meta_txt:
            parts.append(_meta_txt)
    except Exception:
        pass

    # ── CEREBRO: homúnculo (estado cerebral unificado) + expresión humana.
    #    Se inyecta ANTES del sys_prompt (sobrevive al trim de 30K). ──
    try:
        from core.cerebro import get_brain_state
        from core.expression_engine import get_expression_injection
        _cerebro_block = get_brain_state(text="")
        if _cerebro_block:
            parts.append(_cerebro_block)
        from core.expression_engine import get_expression_injection, get_saludo_vivo
        _expr_block = get_expression_injection()
        if _expr_block:
            parts.append(_expr_block)
        _saludo_block = get_saludo_vivo()
        if _saludo_block:
            parts.append(_saludo_block)
    except Exception:
        pass

    # ── ESENCIA: núcleo inalterable ──
    try:
        from core.essence import inject_essence
        _ess = inject_essence()
        if _ess:
            parts.append(_ess)
    except Exception:
        pass

    # ── LECCIONES APRENDIDAS: conocimiento cristalizado ──
    try:
        from core.lesson_applier import inject_learned_lessons
        _lessons = inject_learned_lessons()
        if _lessons:
            parts.append(_lessons)
    except Exception:
        pass

    # ── SOLUCIONES DE PROBLEMAS YA VIVIDOS ──
    try:
        from core.aprendizaje_errores import inject_relevant as _inject_soluciones
        _pedido_actual = ""
        _convo = _g(host, "_convo_ctx", None)
        if _convo:
            for _it in reversed(_convo):
                _s = str(_it)
                if _s.startswith("Usuario: "):
                    _pedido_actual = _s[len("Usuario: "):]
                    break
                if not _s.startswith("ERIS: "):
                    _pedido_actual = _s
                    break
        _soluciones = _inject_soluciones(_pedido_actual)
        if _soluciones:
            parts.append(_soluciones)
    except Exception:
        pass

    # ── NO REPETIR ACCIONES YA HECHAS ──
    try:
        from core.action_repeat_guard import inject_reminder as _no_repeat
        _pedido_actual = ""
        _convo = _g(host, "_convo_ctx", None)
        if _convo:
            for _it in reversed(_convo):
                _s = str(_it)
                if _s.startswith("Usuario: "):
                    _pedido_actual = _s[len("Usuario: "):]
                    break
                if not _s.startswith("ERIS: "):
                    _pedido_actual = _s
                    break
        _nr = _no_repeat(_pedido_actual)
        if _nr:
            parts.append(_nr)
    except Exception:
        pass

    # ── RELACIONES: vida social (multi-persona) y VIDA INTERIOR:
    #    rituales/huellas/diario. Inyectadas ANTES del sys_prompt
    #    (sobreviven al trim). ──
    try:
        from core.relaciones import inject_relaciones_vivas
        _relaciones = inject_relaciones_vivas()
        if _relaciones:
            parts.append(_relaciones)
    except Exception:
        pass
    try:
        from core.vida_interna import maybe_ritual, inject_vida, recuperar_huella
        _ritual_txt = maybe_ritual()
        _huella_txt = recuperar_huella()
        _vida = inject_vida(_ritual_txt, _huella_txt)
        if _vida:
            parts.append(_vida)
    except Exception:
        pass

    # ── MUNDO NUEVO: autoimagen, temas propios, ambiente, sueños, voz.
    #    Bloques breves; ANTES del sys_prompt (sobreviven al trim). ──
    try:
        from core.autoimagen import get_autoimagen
        _autoimg = get_autoimagen()
        if _autoimg:
            parts.append(_autoimg)
    except Exception:
        pass

    try:
        from core.intereses import inyect_intereses
        _interes = inyect_intereses()
        if _interes:
            parts.append(_interes)
    except Exception:
        pass

    try:
        from core.ambiente import inyect_ambiente
        _amb = inyect_ambiente()
        if _amb:
            parts.append(_amb)
    except Exception:
        pass

    try:
        from core.suenos import ilustrar_si_hay_sueno_nuevo, inyect_suenos
        try:
            ilustrar_si_hay_sueno_nuevo()  # dispara en hilo, no bloquea
        except Exception:
            pass
        _sueno = inyect_suenos()
        if _sueno:
            parts.append(_sueno)
    except Exception:
        pass

    try:
        from core.expression_engine import get_voz_propia
        _vozb = get_voz_propia()
        if _vozb:
            parts.append(_vozb)
    except Exception:
        pass

    # ── MUNDO NUEVO II: caprichos, reloj, momentos, bienestar, cuadernos, cierre.
    #    Bloques breves; ANTES del sys_prompt (sobreviven al trim). ──
    try:
        from core.caprichos import inyect_caprichos
        _capr = inyect_caprichos()
        if _capr:
            parts.append(_capr)
    except Exception:
        pass
    try:
        from core.tiempo_interno import inyect_tiempo_interno
        _tiemp = inyect_tiempo_interno()
        if _tiemp:
            parts.append(_tiemp)
    except Exception:
        pass
    try:
        from core.festejos import inyect_festejos
        _feste = inyect_festejos()
        if _feste:
            parts.append(_feste)
    except Exception:
        pass
    try:
        from core.bienestar import inyect_bienestar
        _biens = inyect_bienestar()
        if _biens:
            parts.append(_biens)
    except Exception:
        pass
    try:
        from core.cuadernos import inyect_cuadernos
        _cuad = inyect_cuadernos()
        if _cuad:
            parts.append(_cuad)
    except Exception:
        pass
    try:
        from core.despedidas import inyect_despedidas
        _desp = inyect_despedidas()
        if _desp:
            parts.append(_desp)
    except Exception:
        pass

    # ── Inject gustos into prompt ──
    try:
        from actions.gustos import inject_gustos
        _gustos = inject_gustos()
        if _gustos:
            parts.append(_gustos)
    except Exception:
        pass


    if memory_context:
        parts.append(memory_context)
    if semantic_context:
        parts.append(semantic_context)
    if rag_context:
        parts.append(rag_context)
    if digest_block:
        parts.append(digest_block)
    if mem_str:
        parts.append(mem_str)
    # ── Lecciones aprendidas y correcciones: el auto-aprendizaje SÍ impacta
    #    respuestas futuras (solo lecciones de calidad, sin placeholders) ──
    learning_context = ""
    try:
        _lessons_file = _MEM_DIR / "learned_lessons.json"
        _corrections_file = _MEM_DIR / "auto_corrections.json"
        if _lessons_file.exists():
            _lessons = json.loads(_lessons_file.read_text(encoding="utf-8"))
            if isinstance(_lessons, list):
                _good = [l for l in _lessons
                         if not str(l.get("lesson", "")).startswith("[Sin corrección")
                         and str(l.get("lesson", "")).strip()]
                if _good:
                    learning_context += "[LECCIONES APRENDIDAS]\n"
                    for l in _good[-5:]:
                        _cat = l.get("category", "general")
                        _txt = str(l.get("lesson", ""))[:160]
                        learning_context += f"- [{_cat}] {_txt}\n"
        if _corrections_file.exists():
            _corr = json.loads(_corrections_file.read_text(encoding="utf-8"))
            if isinstance(_corr, list):
                _good = [c for c in _corr
                         if str(c.get("corrected", "")).strip()
                         and not str(c.get("corrected", "")).startswith("[Sin corrección")]
                if _good:
                    learning_context += "\n[CORRECCIONES RECIENTES (evitar estos errores)]\n"
                    for c in _good[-3:]:
                        learning_context += f"- {str(c.get('reason', ''))[:100]} → {str(c.get('corrected', ''))[:120]}\n"
        if learning_context:
            parts.append(learning_context)
    except Exception:
        pass
    # ── Instintos aprendidos (Fase B): reglas trigger→acción con confianza ──
    _instincts = _instincts_block(host)
    if _instincts:
        parts.append(_instincts)
    try:
        from core.skill_proposals import pending_hint
        _proposals = pending_hint()
    except Exception:
        _proposals = ""
    if _proposals:
        parts.append(_proposals)
    try:
        from core.gui_prepare import pending_hint as _prep_hint
        _prepared = _prep_hint()
    except Exception:
        _prepared = ""
    if _prepared:
        parts.append(_prepared)
    # ── Contexto de conversación reciente (sobrevive a reconexiones) ──
    _convo_ctx = _g(host, "_convo_ctx", None)
    if _convo_ctx:
        parts.append(
            "[CONTEXTO DE CONVERSACIÓN RECIENTE (lo que veníamos haciendo)]\n"
            + "\n".join(_convo_ctx)
        )
    # ── Contexto compartido (Fase 1.2): proyecto, archivo activo, app en foco
    #    y modo solo-lectura. La conversación y el resumen ya se inyectan
    #    arriba, así que acá van omitidos para no duplicar. ──
    try:
        _shared = _g(host, "_shared", None)
        if _shared is not None:
            _shared_block = _shared.context_block(include_convo=False, include_summary=False)
            if _shared_block:
                parts.append(_shared_block)
    except Exception:
        pass
    # ── Tarea activa: si se cortó a mitad, Eris DEBE continuar ──
    _active = _g(host, "_active_task", "")
    _tool_ctx = _g(host, "_last_tool_context", "")
    if _active or _tool_ctx:
        reconnect_block = (
            "[⚠️ IMPORTANTE: RECONEXIÓN DE SESIÓN]\n"
            "Tu conexión con Gemini se cortó y se reconectó automáticamente. "
            "NO es una conversación nueva. Estabas en medio de una tarea.\n"
        )
        if _active:
            reconnect_block += f"TAREA EN CURSO: {_active}\n"
        if _tool_ctx:
            reconnect_block += f"ÚLTIMO CONTEXTO: {_tool_ctx}\n"
        reconnect_block += (
            "CONTINUÁ exactamente donde te quedaste. "
            "NO saludes de nuevo. NO preguntes qué querés hacer. "
            "Retomá la tarea interrumpida como si nada hubiera pasado.\n"
            "Si ya terminaste la tarea, informá el resultado.\n"
        )
        parts.append(reconnect_block)
    # ── Resumen de sesión larga: lo ya descartado, comprimido ──
    _session_summary = _g(host, "_session_summary", None)
    if _session_summary:
        parts.append(
            "[RESUMEN DE SESIÓN LARGA (historial más viejo, comprimido)]\n"
            + _session_summary
        )
    # ── Instrucción de voz: evitar los sonidos de relleno ("mmm"/"um")
    #    que el modelo emite al arrancar la respuesta (suenan a "mmmmm"
    #    distorsionado por el altavoz). ──
    parts.append(
        "[VOZ] Al responder por voz NO emitas sonidos de relleno ni "
        "vocalizaciones (mmm, um, ah, eh, mmmh). Empezá a hablar "
        "directamente con la respuesta, sin humedades ni arrastres."
    )
    # ── AUTOCONOCIMIENTO VIVO: el mapa integral de Eris, SIEMPRE presente.
    #    Así sabe qué es, qué tiene (cuerpo/mente/corazón/herramientas) y
    #    qué novedades de su evolución le llegaron. Inyectado ANTES del
    #    sys_prompt → sobrevive al trim. ──
    try:
        from core.todo_yo import inyect_todo_yo
        _tuyo = inyect_todo_yo()
        if _tuyo:
            parts.append(_tuyo)
    except Exception:
        pass

    # ── RECUERDOS RELEVANTES: búsqueda semántica en la memoria total
    #    (vault + memory + knowledge) sobre lo último que dijo el usuario.
    #    Throttle: solo recalcula si pasó 45s y el tema cambió (hash distinto).
    #    Se inyecta ANTES del sys_prompt; degrada en silencio sin índice. ──
    try:
        import hashlib as _hl
        from core.rag_engine import recall_texto, _EMBED_FILE, _META_FILE
        _rec_q = _g(host, "_last_text_trigger", "") or ""
        _rec_h = _hl.md5(_rec_q.encode()).hexdigest()[:10]
        _rec_now = time.time()
        _last_h = _g(host, "_rag_last_hash", "")
        _last_t = _g(host, "_rag_last_time", 0.0)
        if (len(_rec_q) >= 15 and _rec_h != _last_h
                and (_rec_now - _last_t) >= 45
                and _EMBED_FILE.exists() and _META_FILE.exists()):
            _rec_block = recall_texto(_rec_q, 3)
            if _rec_block:
                parts.insert(-1, _rec_block)
            _set(host, "_rag_last_hash", _rec_h)
            _set(host, "_rag_last_time", _rec_now)
    except Exception:
        pass

    # ── ESTILO ACTIVO: la variante ganadora del A/B automático de prompts.
    #    Se recarga una vez por sesión (cache) para no leer disco por turno. ──
    try:
        from core.ab_automated import get_active_style
        if _g(host, "_active_style", None) is None:
            _set(host, "_active_style", get_active_style())
        _active_style = _g(host, "_active_style", None)
        if _active_style:
            parts.insert(-1, _active_style)
    except Exception:
        pass

    # ── VERIFICACIÓN: la evidencia REAL de las últimas tools + corrección
    #    si en el turno anterior Eris afirmó un éxito que no pasó. ──
    try:
        from core.truth_audit import evidence_block
        _ev = evidence_block()
        if _ev:
            parts.insert(-1, _ev)
    except Exception:
        pass

    # ── Guardrail anti-repetición: si su última respuesta repitió una
    #    muletilla/construcción reciente, se lo avisa ANTES de responder
    #    para que lo haga distinto. Máx 1 nudge cada ~2 turnos. ──
    try:
        from core.repetition_guard import recent_replies, block
        _recents = recent_replies()
        if _recents:
            _rb = block(_recents[-1])
            if _rb:
                _now_rg = time.time()
                if (_g(host, "_last_rep_nudge", 0.0) + 60.0) < _now_rg:
                    _set(host, "_last_rep_nudge", _now_rg)
                    parts.insert(-1, _rb)
    except Exception:
        pass

    # Rasgos de personalidad configurables
    try:
        from core.personality_traits import to_prompt_injection as _pt_inject
        _pt_block = _pt_inject()
        if _pt_block:
            parts.append(_pt_block)
    except Exception:
        pass

    # ── Fit: the context blocks (memory, digest, relationship...) always
    #    stay; the base prompt keeps whole sections chosen by priority
    #    (core/prompts/PRIORITY.txt: personality first) instead of losing its
    #    tail. The old character cut is only the fallback when the sections
    #    are unavailable. ──
    parts.append(sys_prompt)
    system_text = "\n".join(parts)
    if len(system_text) > max_chars:
        _essential = "\n".join(parts[:-1])
        _budget = max_chars - len(_essential) - 1
        _fitted = None
        if _budget > 2000:
            try:
                _fitted = _prompt_loader.load_system_prompt_within(_budget)
            except Exception:
                _fitted = None
        if _fitted:
            system_text = _essential + "\n" + _fitted
        elif _budget > 2000:
            sys_prompt = sys_prompt[:_budget - 80] + "\n[CONTEXTO TRUNCADO]"
            system_text = _essential + "\n" + sys_prompt
        else:
            system_text = system_text[:max_chars - 20] + "\n[CONTEXTO TRUNCADO]"
    return system_text


__all__ = ["build_system_prompt"]
