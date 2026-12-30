"""Gemini text chat with full tool support — fallback when Live mode is unavailable.

Supports two backends:
  1. Ollama (local, no rate limits) — default
  2. Gemini API (cloud, rate limited) — fallback
"""
import collections
import contextvars
import json, time, traceback, sys
from pathlib import Path

from core import gemini_quota
from core.tool_declarations import TOOL_DECLARATIONS

_GEMINI_TIMEOUT_MS = 60_000  # a hung request must not silence ERIS forever

# ── Compactación de contexto (patrón compact de opencode) ──
# Cuando el historial supera _COMPACT_THRESHOLD turnos, los turnos viejos se
# resumen en una sola entrada y se conservan los últimos _KEEP_RECENT.
_COMPACT_THRESHOLD = 24
_KEEP_RECENT = 8

# Gemini limita a 128 function_declarations por request (429/400 si se pasa).
# ERIS tiene 448 tools: enviamos un subconjunto priorizado <= 120.
_GEMINI_TOOL_CAP = 120

# Tools imprescindibles que SIEMPRE deben llegar a Gemini, aunque esten fuera
# del bloque inicial de declaraciones (ordenadas por dominio).
_GEMINI_PRIORITY_TOOLS = [
    # Hermes (Fase 0.5 / B9): SOLO las 7 que existen de verdad. Las otras 5
    # (writer_articles, email_writer, test_generator, feed_monitor, github_sync)
    # salieron hasta que se necesiten: prometerle a Gemini una tool fantasma lo
    # empuja a "usarla" y a narrar un éxito que nunca pasó.
    "hermes_web_search",
    "hermes_web_scraper",
    "hermes_page_summarizer",
    "hermes_data_analyzer",
    "hermes_csv_processor",
    "hermes_code_review",
    "hermes_security_audit",
    "ask_user",
    "fabrica",
    "procedimientos",
    "auto_fabrica",
    "mcp_bridge",
    "pro_contexto",
    "prompt_ab",
    "edit_journal",
    "token_saver",
    "world_model",
    "auto_mejora",
    "sesiones",
    "ab_automated",
    "informe_semanal",
    "memoria",
    "pentest_lab",
    "system_monitor",
    "window_manager",
    "weather_report",
    "screen_vision",
    "network_monitor",
    "emo_core",
    "obsidian_note",
    "send_message",
    "web_search",
    "webfetch",
    "super_search",
    "web_navigation",
    "browser_unified",
    "terminal_agent",
    "shell_session",
    "shell_executor",
    "open_app",
    "app_discovery",
    "file_manager",
    "file_api",
    "code_engineer",
    "code_assistant",
    "whatsapp",
    "telegram_bot",
    "desktop_notifications",
    "reminder",
    "scheduler",
    "goals",
    "knowledge_base",
    "user_profile",
    "git_control",
    "file_editor",
    "context_read",
    "morning_brief",
    "document_handler",
    "image_analyzer",
    "translator",
    "web_jobs",
    "curar_memoria",
    "cron_scheduler",
    "reminders",
    "ocr_tool",
    "google_calendar",
    "voice_translator",
    "diagnostico",
    "wayland_input",
    "computer_control",
    "opencode_bridge",
    "agente_sub",
    "todo_yo",
    "evolucion",
    "rea"
]


_tools_cache: tuple = None  # (signature, user_text_hash, tools)

# ── Mapa de dominios → tools ──────────────────────────────────────────────────

_TOOL_DOMAIN_MAP: dict[str, list[str]] = {
    "web": [
        "web_search", "webfetch", "super_search", "web_navigation",
        "browser_unified", "hermes_web_search", "hermes_web_scraper",
        "hermes_page_summarizer", "hermes_data_analyzer",
    ],
    "archivos": [
        "file_manager", "file_api", "file_editor", "document_handler",
        "ocr_tool", "smart_file_organizer",
    ],
    "codigo": [
        "code_engineer", "code_assistant", "git_control", "shell_session",
        "shell_executor", "terminal_agent", "code_sandbox",
        "hermes_code_review", "hermes_security_audit",
    ],
    "sistema": [
        "desktop_control", "computer_control", "window_manager",
        "screen_vision", "system_monitor", "app_discovery", "open_app",
        "wayland_input",
    ],
    # GPT through the owner's ChatGPT account.
    "gpt": ["ask_gpt"],
    # Her floating bar: notes, files at hand, what was copied, the calendar.
    "barra": ["eris_bar"],
    "comunicacion": [
        "whatsapp", "telegram_bot", "send_message", "reminder",
        "google_calendar", "reminders",
    ],
    "memoria": [
        "memoria", "knowledge_base", "obsidian_note", "curar_memoria",
        "context_read", "user_profile", "sesiones",
    ],
    "media": [
        "image_analyzer", "voice_translator", "translator",
        "morning_brief", "hermes_csv_processor",
    ],
    "seguridad": ["pentest_lab", "diagnostico", "auto_defensa"],
    "agentes": [
        "agente_sub", "todo_yo", "evolucion", "fabrica",
        "auto_fabrica", "procedimientos", "rea", "opencode_bridge",
    ],
    "ia": [
        "emo_core", "world_model", "auto_mejora", "mcp_bridge",
        "pro_contexto", "prompt_ab", "ab_automated",
    ],
}

# Tools que van siempre, sin importar el intent
_CORE_TOOLS = [
    "ask_user", "show_expression", "memoria", "send_message",
    "desktop_notifications", "token_saver", "edit_journal",
    "informe_semanal", "sesiones",
    # Multi-step planner/executor (plan -> act with tools -> verify).
    "agent_loop",
    # Tasks left for ERIS to finish while the owner is away.
    "unattended_tasks",
    # "Avisame cuando…": watch the screen until something happens.
    "screen_alert",
    # "Marcame el botón de inicio": ring a thing on the screen.
    "screen_mark",
    "screen_clip",
    # "Mirame", "sacame una foto": the camera of the PC, only when asked.
    "flow_image",
    # "Concentración 25 minutos": quiet, with rests.
    "focus_mode",
    "ai_notice",
    "proactive_monitor",
    # "¿Qué sabés de mí?", "olvidate de eso".
    "owner_facts",
    # A PDF explained by parts, questions and a mark.
    "study_mode",
    # Her pixel-art body on the desktop: gestures, faces, steps.
    "eris_body",
    # Any program: by its own buttons, or looking at the screen with the mouse; and drawing in Paint.
    "use_program",
    "computer_use",
    "draw_picture",
    # Songs that really sound, and what plays on the PC.
    "music_player",
]

# Palabras clave por dominio para detectar el intent
_DOMAIN_KEYWORDS: dict[str, list[str]] = {
    "web": ["busca", "buscar", "google", "web", "url", "http", "navega", "abre", "abri",
            "pagina", "website", "fetch", "descarga", "scrape"],
    "archivos": ["archivo", "carpeta", "file", "documento", "crea", "escribe",
                 "guarda", "lee", "txt", "pdf", "excel", "word"],
    "codigo": ["codigo", "code", "python", "git", "commit", "push", "refactoriza",
               "terminal", "shell", "script", "pr", "pull request", "debug"],
    "sistema": ["pantalla", "screenshot", "ventana", "app", "abre", "abri", "cierra",
                "cerra", "programa", "escritorio", "volumen", "brillo", "monitor"],
    "gpt": ["gpt", "chatgpt", "codex"],
    "barra": ["barra", "portapapeles"],
    "comunicacion": ["whatsapp", "telegram", "mensaje", "email", "correo",
                     "recordatorio", "calendario", "reunión", "agenda"],
    "memoria": ["recuerda", "memoria", "guarda", "obsidian", "nota",
                "historial", "sesion", "contexto"],
    "media": ["imagen", "foto", "video", "audio", "traduce", "idioma",
              "resumen", "transcribe"],
    "seguridad": ["pentest", "seguridad", "ataque", "vulnerabilidad", "hack",
                  "escanea", "analiza red"],
    "agentes": ["agente", "fabrica", "crea modulo", "evolucion", "sub-agente",
                "opencode", "automatiza"],
    "ia": ["prompt", "modelo", "ia", "inteligencia", "emociones", "mundo",
           "mejora", "mcp"],
}


_STOPWORDS = {
    "que", "para", "con", "los", "las", "una", "uno", "unos", "unas", "del", "por",
    "este", "esta", "esto", "estos", "estas", "como", "pero", "mas", "muy", "ese",
    "esa", "eso", "the", "and", "for", "with", "you", "your", "mis", "tus", "sus",
    "porfa", "favor", "quiero", "puedes", "podes", "podrias", "hace", "hacer",
}
_RELEVANCE_INDEX = None  # (signature, idf, [(name_stems, desc_stems)])
_RANKED_FIRST = 15  # best-scored tools placed right after the core tools


def _stems(text: str) -> set[str]:
    """Accent/case-insensitive terms without stopwords: each word as `t:<word>`
    (exact) plus `p:<5-char prefix>` (covers inflections like canción/canciones)."""
    import re
    import unicodedata
    norm = unicodedata.normalize("NFKD", str(text or "").lower())
    norm = "".join(ch for ch in norm if not unicodedata.combining(ch))
    out = set()
    for tok in re.split(r"[^a-z0-9]+", norm):
        if len(tok) < 3 or tok in _STOPWORDS:
            continue
        out.add("t:" + tok)
        out.add("p:" + tok[:5])
    return out


def _relevance_index():
    global _RELEVANCE_INDEX
    import math
    sig = (id(TOOL_DECLARATIONS), len(TOOL_DECLARATIONS))
    if _RELEVANCE_INDEX and _RELEVANCE_INDEX[0] == sig:
        return _RELEVANCE_INDEX
    docs = []
    df: dict[str, int] = {}
    for decl in TOOL_DECLARATIONS:
        name_stems = _stems(str(decl.get("name", "")).replace("_", " "))
        desc_stems = _stems(decl.get("description", ""))
        docs.append((name_stems, desc_stems))
        for st in name_stems | desc_stems:
            df[st] = df.get(st, 0) + 1
    total = max(len(docs), 1)
    idf = {st: math.log(1 + total / n) for st, n in df.items()}
    _RELEVANCE_INDEX = (sig, idf, docs)
    return _RELEVANCE_INDEX


def _rank_tools(user_text: str) -> list[dict]:
    """Declarations with a positive lexical score, best first (ties keep file order)."""
    query = _stems(user_text)
    if not query:
        return []
    _, idf, docs = _relevance_index()
    scored = []
    for pos, (decl, (name_stems, desc_stems)) in enumerate(zip(TOOL_DECLARATIONS, docs)):
        score = 0.0
        for q in query:
            # exact words weigh twice a shared prefix; the name twice the description
            weight = 1.0 if q.startswith("t:") else 0.5
            if q in name_stems:
                score += 2 * weight * idf.get(q, 0)
            elif q in desc_stems:
                score += weight * idf.get(q, 0)
        if score > 0:
            scored.append((-score, pos, decl))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [decl for _, _, decl in scored]


def _fold_accents(text: str) -> str:
    import unicodedata
    text = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _detect_domains(user_text: str) -> list[str]:
    """Tool domains named in the message; accents never matter ("código" = "codigo").
    A keyword starts a word, and one of two letters is a whole word: "ia" used to be
    found in "gracias" and "pr" in "programa"."""
    import re
    text = _fold_accents(user_text)

    def named(keyword: str) -> bool:
        word = re.escape(_fold_accents(keyword))
        return bool(re.search(rf"\b{word}" + (r"\b" if len(keyword) < 3 else ""), text))
    return [domain for domain, keywords in _DOMAIN_KEYWORDS.items() if any(map(named, keywords))]


# The tools that do not fit the request travel in few words. All 120 whole weigh about
# 35,000 tokens, and Gemini's free plan stops a model at 250,000 a minute.
_SHORT_TEXT, _SHORT_ACTIONS, _SHORT_PARAMS = 120, 160, 8
_SHORT: dict[tuple, tuple[dict, dict]] = {}  # (tool name, about) -> (its declaration, the short one)


def _cut(text: str, limit: int) -> str:
    """The first ``limit`` characters, ending at a whole word."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.(") + "…"


def _in_short(decl: dict, about: int = 0) -> dict:
    """The same tool in few words, enough to call it: what it does, its actions and the
    names of its first parameters (with ``about`` characters on each)."""
    known = _SHORT.get((decl["name"], about))
    if known and known[0] is decl:
        return known[1]
    short = {"name": decl["name"], "description": _cut(decl.get("description"), _SHORT_TEXT)}
    params = decl.get("parameters")
    if params:
        required = params.get("required") or []
        props = {}
        for name, spec in (params.get("properties") or {}).items():
            if len(props) >= _SHORT_PARAMS and name not in required:
                continue
            props[name] = {k: v for k, v in spec.items() if k != "description"}
            room = _SHORT_ACTIONS if name in ("action", "accion", "mode") else about
            if room and spec.get("description"):
                props[name]["description"] = _cut(spec["description"], room)
        short["parameters"] = {**params, "properties": props}
    _SHORT[(decl["name"], about)] = (decl, short)
    return short


def _in_course(user_text: str = "") -> list:
    """Tools a short phrase ("columna cuatro", "¿cómo me queda?") needs because of what is going on now."""
    from core import bar_desk, camera, gpt_codex, mini_games
    return ((["mini_games"] if mini_games.note() else []) + (["ask_gpt"] if gpt_codex.recent() else [])
            + (["eris_bar"] if bar_desk.chosen() else []) + (["camera_bus"] if camera.spoken_of(user_text) or camera.is_on() else []))


def _select_tools_for_intent(user_text: str, max_tools: int = 80) -> list:
    """Selecciona dinámicamente las tools más relevantes para el intent del usuario.

    Siempre incluye _CORE_TOOLS.
    Detecta dominios presentes en user_text y agrega sus tools.
    Respeta max_tools como techo.
    Whole declarations for the core, the best ranked and the domains named; the others
    travel in few words (_in_short).
    """
    detected_domains = _detect_domains(user_text)
    named_domains = list(detected_domains)

    # Si no detecta nada específico, incluir dominios generales
    if not detected_domains:
        detected_domains = ["web", "archivos", "sistema", "memoria"]

    # Construir lista de names prioritarios: core + mejor rankeadas + dominios
    ranked = _rank_tools(user_text)
    in_course = _in_course(user_text)
    priority_names: list[str] = [*_CORE_TOOLS, *in_course]
    for decl in ranked[:_RANKED_FIRST]:
        if decl["name"] not in priority_names:
            priority_names.append(decl["name"])
    for domain in detected_domains:
        for name in _TOOL_DOMAIN_MAP.get(domain, []):
            if name not in priority_names:
                priority_names.append(name)

    whole = {*_CORE_TOOLS, *in_course, *(d["name"] for d in ranked[:_RANKED_FIRST])}
    whole.update(name for domain in named_domains for name in _TOOL_DOMAIN_MAP.get(domain, []))

    # Mapear names → declaraciones completas
    decl_by_name = {d["name"]: d for d in TOOL_DECLARATIONS}
    picked: list[dict] = []
    picked_names: set[str] = set()

    # Primero los prioritarios (core + dominios detectados)
    for name in priority_names:
        if len(picked) >= max_tools:
            break
        if name in decl_by_name and name not in picked_names:
            picked.append(decl_by_name[name])
            picked_names.add(name)

    # Completar: primero el resto rankeado por relevancia, luego orden de archivo
    for decl in list(ranked) + list(TOOL_DECLARATIONS):
        if len(picked) >= max_tools:
            break
        if decl["name"] not in picked_names:
            picked.append(decl)
            picked_names.add(decl["name"])

    domains_str = ", ".join(detected_domains) if detected_domains else "general"
    print(f"[DynamicTools] 🎯 Dominios: [{domains_str}] → {len(picked)} tools seleccionadas")
    return [decl if decl["name"] in whole else _in_short(decl) for decl in picked]


def _gemini_tools(user_text: str = "") -> list:
    """Devuelve las declaraciones de tools para Gemini (<= _GEMINI_TOOL_CAP).

    Si user_text está presente: selección dinámica por intent (tu idea).
    Si está vacío: lista priorizada estática (compatibilidad hacia atrás).
    Cacheado por firma del registry + hash del texto.
    """
    global _tools_cache
    try:
        sig = (
            len(TOOL_DECLARATIONS),
            TOOL_DECLARATIONS[0]["name"] if TOOL_DECLARATIONS else "",
            TOOL_DECLARATIONS[-1]["name"] if TOOL_DECLARATIONS else "",
            hash(user_text),
        )
        if _tools_cache and _tools_cache[0] == sig:
            return _tools_cache[1]
    except Exception:
        sig = None

    if user_text:
        result = _select_tools_for_intent(user_text, _GEMINI_TOOL_CAP)
    else:
        # Algoritmo original (fallback estático)
        picked = []
        picked_names = set()
        for name in _GEMINI_PRIORITY_TOOLS:
            for decl in TOOL_DECLARATIONS:
                if decl["name"] == name and name not in picked_names:
                    picked.append(decl)
                    picked_names.add(name)
                    break
        for decl in TOOL_DECLARATIONS:
            if len(picked) >= _GEMINI_TOOL_CAP:
                break
            if decl["name"] not in picked_names:
                picked.append(decl)
                picked_names.add(decl["name"])
        result = picked

    _tools_cache = (sig, result)
    return result


def _get_api_key() -> str:
    from core.audio_config import get_config
    return get_config().get("gemini_api_key", "")


def _get_chat_model() -> str:
    from core.audio_config import get_config
    cfg = get_config()
    return cfg.get("model_for_conversation", "gemini-2.5-flash")


def _chat_chain() -> list[str]:
    """The Gemini `chat` fallbacks; each free-tier model has its own quota."""
    try:
        from core.model_config import chain
        return list(chain("chat"))
    except Exception:
        return []


# model -> time until which it is skipped (404: not available, hung or busy). A model
# out of quota (429) rests in core.gemini_quota, which every part of ERIS shares.
_MODEL_COOLDOWN: dict[str, float] = {}
_MODEL_SKIP_SECONDS = {"404": 86400, "timeout": 600, "5xx": 120, "slow": 120}

# How long a turn waits for a model that is only over its limit per minute.
QUOTA_WAIT_START = 10.0    # at the start of a turn: another brain may answer
QUOTA_WAIT_NO_OTHER = 25.0  # the others failed and the PC's own model is weaker
QUOTA_WAIT_WORKING = 70.0  # in the middle of a job: what it found is in Gemini's history

EMPTY_REPLY = "respuesta vacía"

# Every brain failed. The chats and their checks look for it; a person reads in_plain_words.
NO_BRAIN = "No hay backend de lenguaje disponible."


def no_answer(reply: str) -> bool:
    """``reply`` is not an answer: nobody could give one."""
    return str(reply or "").startswith(("No hay backend", *(
        f"Error de {name}" for name in ("Gemini", "OpenRouter", "xKiro", "Groq", "Ollama"))))


def in_plain_words(reply: str) -> str:
    """The reply for a person: when no brain answered, why and until when, said by her."""
    if not no_answer(reply):
        return reply
    left = min(map(_back_in, _all_chat_models()), default=0)
    if left > 180:
        return ("Se me acabó el cupo de Gemini por ahora y ningún respaldo me contesta. Vuelvo a probar sola "
                "cada rato; pedímelo más tarde.")
    if left > 0:
        return f"Me pasé del cupo por minuto de Gemini. En {max(5, round(left, -1)):.0f} segundos vuelvo: pedímelo de nuevo."
    return "No me contesta ningún cerebro, puede ser internet. Probá de nuevo en un momento."


def _empty(provider: str) -> str:
    """An empty model reply reads as that provider's error, so the turn moves
    on; it used to become "Listo." and ERIS answered that to everything."""
    print(f"[GeminiText] {provider}: {EMPTY_REPLY}, paso al siguiente")
    return f"Error de {provider}: {EMPTY_REPLY}"


# Spoken turns do not wait a minute for a hung model: the next one gets the turn.
VOICE_PATIENCE = 20.0  # seconds per model on the PC voice (tools, longer answers)


def _ask_within(call, seconds: float | None):
    """``call()``, given up after ``seconds`` (the late answer is dropped). The SDK
    cannot do this: Google refuses a request timeout under 10 s."""
    if not seconds:
        return call()
    import queue
    import threading
    box: queue.Queue = queue.Queue(maxsize=1)

    def run():
        try:
            box.put((call(), None))
        except Exception as e:
            box.put((None, e))
    threading.Thread(target=run, daemon=True, name="eris-gemini-ask").start()
    try:
        answer, error = box.get(timeout=seconds)
    except queue.Empty:
        raise RuntimeError(f"SLOW_MODEL: no answer in {seconds:.0f} s") from None
    if error is not None:
        raise error
    return answer


def _says_nothing(response) -> bool:
    """No text and no tool call."""
    cand = response.candidates[0] if getattr(response, "candidates", None) else None
    parts = getattr(getattr(cand, "content", None), "parts", None) or []
    return not any((getattr(p, "text", None) or "").strip() or getattr(p, "function_call", None)
                   for p in parts)


def _transient_code(err: str) -> str | None:
    """A hung request or an overloaded model (5xx): the next model may answer."""
    import re as _re
    if err.startswith("SLOW_MODEL"):
        return "slow"
    if _re.match(r"\W*(?:\w+Error:\s*)?5\d\d\b", err) or any(
            w in err for w in ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED")):
        return "5xx"
    if "timed out" in err.lower() or "timeout" in err.lower():
        return "timeout"
    return None


_SLOW_IN_A_ROW: dict[str, int] = {}  # a model that keeps hanging rests longer each time


def _rest_seconds(model: str, code: str) -> int:
    """How long a model that failed is skipped. One that hung seven times in a call
    was asked again every 2 minutes, 6 s lost each time."""
    if code != "slow":
        return _MODEL_SKIP_SECONDS[code]
    _SLOW_IN_A_ROW[model] = times = _SLOW_IN_A_ROW.get(model, 0) + 1
    return min(_MODEL_SKIP_SECONDS[code] * 3 ** (times - 1), 1800)


def _rest_model(model: str, code: str, error: str) -> None:
    """``model`` failed: later requests skip it for a while."""
    if code == "429":
        gemini_quota.spent(model, error)
    else:
        _MODEL_COOLDOWN[model] = time.time() + _rest_seconds(model, code)


def _back_in(model: str) -> float:
    """Seconds until ``model`` may be asked again (0: now)."""
    return max(0.0, max(_MODEL_COOLDOWN.get(model, 0), gemini_quota.until(model)) - time.time())


def _all_chat_models() -> list[str]:
    return list(dict.fromkeys(m for m in [_get_chat_model(), *_chat_chain()] if m))


def _chat_models(light_first: bool = False) -> list[str]:
    """The configured model first, then the chain, without the resting ones.
    ``light_first``: the lite models before the others (calls: they answer sooner)."""
    models = [m for m in _all_chat_models() if not _back_in(m)]
    if light_first:
        models.sort(key=lambda m: "lite" not in m)
    return models


def _skip_code(err: str) -> str | None:
    """429/404 from the status the error starts with (or its status word);
    a number elsewhere in the message (a trace id) does not count."""
    import re as _re
    m = _re.match(r"\W*(?:\w+Error:\s*)?(\d{3})\b", err)
    if m:
        return m.group(1) if m.group(1) in ("429", "404") else None
    if "RESOURCE_EXHAUSTED" in err:
        return "429"
    if "NOT_FOUND" in err:
        return "404"
    return None


def _get_ollama_config() -> dict:
    from core.audio_config import get_config
    cfg = get_config()
    return {
        "base_url": cfg.get("ollama_base_url", "http://localhost:11434"),
        "model": cfg.get("ollama_model", "qwen3:8b"),
        "enabled": cfg.get("ollama_enabled", False),
        "num_ctx": int(cfg.get("ollama_num_ctx", 16384) or 16384),
        "temperature": float(cfg.get("ollama_temperature", 0.3)),
        "max_tools": int(cfg.get("ollama_max_tools", 40) or 40),
    }


def _get_openrouter_config() -> dict:
    from core.audio_config import get_config
    cfg = get_config()
    return {
        "enabled": bool(cfg.get("openrouter_api_key")),
        "api_key": cfg.get("openrouter_api_key", ""),
        "model": cfg.get("openrouter_model", "") or "meta-llama/llama-3.3-70b-instruct",
        "base_url": cfg.get("openrouter_base_url", "https://openrouter.ai/api/v1").rstrip("/"),
        "max_tokens": cfg.get("openrouter_max_tokens", 512),
        "use_compact": cfg.get("openrouter_use_compact", True),
        "fallbacks": _openrouter_fallbacks(cfg),
    }


# Free OpenRouter models with tool calling, tried in order when the configured
# model answers 402 (no credit), 404, 429 (busy) or 5xx. The free list changes
# over time: override it with `openrouter_fallback_models` (list or comma text).
_OPENROUTER_FREE_FALLBACKS = (
    "nvidia/nemotron-3.5-super-vl:free",
    "z-ai/glm-5.3:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
)
_OPENROUTER_RETRY_STATUS = {402, 404, 408, 429, 500, 502, 503, 504}

# A model that failed is not asked again every turn: her free models took 10-40 s to say
# that they were busy, and the one without credit was asked first every time.
_OPENROUTER_REST: dict[str, float] = {}  # model (or ":free", all of them) -> until when
_OPENROUTER_REST_SECONDS = {402: 6 * 3600, 404: 86400, 429: 60}
_OPENROUTER_REST_OTHER = 600  # an empty reply, 5xx, hung


def _rest_openrouter(model: str, status: int = 0, body: str = "") -> None:
    rest = _OPENROUTER_REST_SECONDS.get(status, _OPENROUTER_REST_OTHER)
    if status == 429 and "per-day" in body:  # the account's limit: every free model
        model, rest = ":free", 3600
    _OPENROUTER_REST[model] = time.time() + rest


def _openrouter_resting(model: str) -> bool:
    until = _OPENROUTER_REST.get(model, 0)
    if model.endswith(":free"):
        until = max(until, _OPENROUTER_REST.get(":free", 0))
    return until > time.time()


def _openrouter_fallbacks(cfg: dict) -> list[str]:
    raw = cfg.get("openrouter_fallback_models")
    if isinstance(raw, str):
        raw = [m.strip() for m in raw.split(",")]
    models = [m for m in (raw or _OPENROUTER_FREE_FALLBACKS) if isinstance(m, str) and m.strip()]
    return models or list(_OPENROUTER_FREE_FALLBACKS)


_JSON_SCHEMA_TYPES = {"ARRAY": "array", "BOOLEAN": "boolean", "INTEGER": "integer",
                       "NULL": "null", "NUMBER": "number", "OBJECT": "object",
                       "STRING": "string"}


def _normalize_json_schema(schema) -> dict | None:
    """Normaliza un esquema JSON de las declaraciones de Eris (que usan tipos en
    MAYÚSCULA) a JSON Schema válido (minúsculas), como exige Groq estrictamente.
    Gemini era tolerante con los tipos en mayúscula; Groq los rechaza (400)."""
    if not isinstance(schema, dict):
        return schema
    out: dict = {}
    for k, v in schema.items():
        if k == "type":
            out[k] = _JSON_SCHEMA_TYPES.get(str(v), str(v).lower())
        elif k in ("properties", "definitions"):
            out[k] = {kk: _normalize_json_schema(vv) for kk, vv in (v.items() if isinstance(v, dict) else {})}
        elif k == "items":
            out[k] = _normalize_json_schema(v)
        elif k == "enum":
            out[k] = v
        elif isinstance(v, dict):
            out[k] = _normalize_json_schema(v)
        else:
            out[k] = v
    return out


_groq_tools_cache: tuple = None


def _mini_tool(decl: dict) -> dict:
    """Miniaturiza una declaración para Groq: description <=120 chars y parámetros
    sin descriptions (ahorra tokens; el tier gratuito limita a ~8000/request)."""
    params = _normalize_json_schema(decl.get("parameters", {"type": "object", "properties": {}}))
    props = params.get("properties")
    if isinstance(props, dict):
        for pv in props.values():
            if isinstance(pv, dict):
                pv.pop("description", None)
    return {
        "type": "function",
        "function": {
            "name": decl["name"],
            "description": (decl.get("description", "") or "")[:120],
            "parameters": params,
        },
    }


def _groq_tools(limit_tokens: int | None = None, extras: list | None = None) -> list:
    """Tools para Groq: miniaturizadas (description <=120 chars, parámetros sin
    descriptions) y limitadas por presupuesto de tokens. El tier gratuito de Groq
    limita cada request a ~8000 tokens, así que aquí batch = prompt compacto +
    resumen (unos 1.5-2K tokens) deja ~5-6K para las tools (~60 miniaturizadas).
    Cacheado con firma igual que _gemini_tools.
    `extras` = nombres obligatorios que SIEMPRE se incluyen (fuera de presupuesto),
    para cubrir tools que el prompt compacto conoce y Eris podría nombrar."""
    global _groq_tools_cache
    try:
        sig = (len(TOOL_DECLARATIONS),
               TOOL_DECLARATIONS[0]["name"] if TOOL_DECLARATIONS else "",
               TOOL_DECLARATIONS[-1]["name"] if TOOL_DECLARATIONS else "")
        if _groq_tools_cache and _groq_tools_cache[0] == sig:
            found: list = _groq_tools_cache[1]
            if limit_tokens is None or _groq_tools_cache[2] <= limit_tokens:
                if not extras:
                    return found
                have = {t["function"]["name"] for t in found}
                missing = [n for n in extras if n not in have]
                if not missing:
                    return found
                found_extra = list(found)
                for name in missing:
                    for decl in TOOL_DECLARATIONS:
                        if decl["name"] == name:
                            found_extra.append(_mini_tool(decl))
                            break
                return found_extra
    except Exception:
        sig = None

    _MAX_TOOL_TOKENS = limit_tokens if limit_tokens is not None else 5000  # aprox 80% del límite gratuito tras system+history
    picked, picked_names, budget = [], set(), 0
    # Extras siempre dentro
    for name in (extras or []):
        for decl in TOOL_DECLARATIONS:
            if decl["name"] == name and name not in picked_names:
                item = _mini_tool(decl)
                est = len(json.dumps(item)) // 4 + 1
                picked.append(item)
                picked_names.add(name)
                budget += est
                break
    order = list(_GEMINI_PRIORITY_TOOLS)
    for name in order:
        for decl in TOOL_DECLARATIONS:
            if decl["name"] == name and name not in picked_names:
                item = _mini_tool(decl)
                est = len(json.dumps(item)) // 4 + 1
                if budget + est > _MAX_TOOL_TOKENS:
                    break
                picked.append(item)
                picked_names.add(name)
                budget += est
                break
    for decl in TOOL_DECLARATIONS:
        if budget >= _MAX_TOOL_TOKENS:
            break
        if decl["name"] not in picked_names:
            item = _mini_tool(decl)
            est = len(json.dumps(item)) // 4 + 1
            if budget + est > _MAX_TOOL_TOKENS:
                continue
            picked.append(item)
            picked_names.add(decl["name"])
            budget += est
    _groq_tools_cache = (sig, picked, budget)
    print(f"[Groq] 📦 {len(picked)} tools declaradas (~{budget} tokens estimados)")
    return picked


def _get_groq_config() -> dict:
    from core.audio_config import get_config
    cfg = get_config()
    return {
        "enabled": bool(cfg.get("groq_api_key")),
        "api_key": cfg.get("groq_api_key", ""),
        "model": cfg.get("groq_model", "") or "llama-3.3-70b-versatile",
        "base_url": cfg.get("groq_base_url", "https://api.groq.com/openai/v1").rstrip("/"),
        "max_tokens": cfg.get("groq_max_tokens", 4096),
        "use_compact": cfg.get("groq_use_compact", False),
    }


def _get_xkairo_config() -> dict:
    """Config de xKiro: proveedor OpenAI-compatible alternativo.

    La key se resuelve vía core.key_manager (auto-gestión: scoped-token creation
    cuando xKiro lo permite, fallback a key de config, o petición al usuario).
    xKiro es el proveedor con más chances de permitir 'crear keys' programáticas
    (scoped sub-keys), que es lo que buscamos para la auto-gestión de Eris.
    """
    from core.audio_config import get_config
    cfg = get_config()
    # El key_manager decide: valida la key on-the-fly, rota si vence, crea scoped.
    try:
        from core.key_manager import resolve_key
        resolved = resolve_key(provider="xkiro", purpose="chat-fallback")
        api_key = resolved.get("key", "") if resolved and not resolved.get("need_user_input") else ""
        if resolved and resolved.get("need_user_input"):
            from core.key_manager import should_announce
            if should_announce("xkiro"):
                print(f"[ERIS] KeyManager: {resolved.get('message', '')[:120]}", file=sys.stderr)
    except Exception:
        api_key = ""
    # Fallback: si el key_manager no resolvió, usar la guardada en config
    if not api_key:
        api_key = cfg.get("xkairo_api_key", "")
    return {
        "enabled": bool(api_key),
        "api_key": api_key,
        "model": cfg.get("xkairo_model", "deepseek/deepseek-chat"),
        "base_url": (cfg.get("xkairo_base_url", "https://api.xkiro.com/v1") or
                     "https://api.xkiro.com/v1").rstrip("/"),
        "max_tokens": cfg.get("xkairo_max_tokens", 2048),
        "use_compact": bool(cfg.get("xkairo_use_compact", True)),
    }


# Tool rounds of one request. Real tasks take more than the 6-8 there used to be.
_TOOL_ROUNDS = 20
# What a turn that used them all answers: it used to be "Listo." with the work half done.
OUT_OF_ROUNDS = "No llegué a terminarlo: usé todos los pasos de este intento."


_TURN_PICTURE: "contextvars.ContextVar[bytes]" = contextvars.ContextVar("eris_turn_picture", default=b"")
_SEEN_NOW = ("[Así se ve tu persona ahora por la cámara, que prendió para que la veas mientras hablan. Tenelo en cuenta con naturalidad: "
             "no describas la imagen ni la nombres salvo que venga al caso o te lo pregunte, y no inventes lo que no se ve.]")
_TURN_NOTE: "contextvars.ContextVar" = contextvars.ContextVar("eris_turn_note", default=(0, ""))
# which backend answered this turn, for the learning log (a dict per turn)
_TURN_PROVIDER: "contextvars.ContextVar" = contextvars.ContextVar("eris_turn_provider", default=None)


def _won(provider: str, result):
    """`result`, noting that `provider` answered the running turn."""
    holder = _TURN_PROVIDER.get()
    if holder is not None:
        holder["provider"] = provider
    return result


def _with_note(chat, base):
    """`base` plus the note of the turn `chat` is running in this context."""
    owner, note = _TURN_NOTE.get()
    if not base or not note or owner != id(chat):
        return base
    return base.rstrip() + "\n\n" + note


def _without_note(chat, value):
    """`value` without this turn's note, so writing the prompt back mid-turn never keeps it."""
    owner, note = _TURN_NOTE.get()
    if not note or owner != id(chat) or not isinstance(value, str):
        return value
    return value.replace("\n\n" + note, "", 1)


class GeminiTextChat:
    """Multi-turn chat with tool execution.

    Cadena de failover REAL (Fase 0.7): Gemini (primario) → OpenRouter → xKiro
    → Groq → Ollama (local, solo si el server responde). Cada backend solo
    cuenta si está disponible (key presente / Ollama alcanzable), así que nunca
    se promete un respaldo que no existe."""

    def _pick_backend(self) -> str:
        """Nombre del backend preferido según disponibilidad REAL.

        BUG 0.7 [FIX 2026-10-12]: antes esta selección omitía xKiro — si SOLO
        xKiro estaba disponible, `backend_name` mentía 'none' aunque el chat sí
        podía responder por xKiro. Se alinea con el orden de failover."""
        if self._use_gemini:
            return f"gemini:{_get_chat_model()}"
        if self._use_openrouter:
            return f"openrouter:{self._openrouter_model}"
        if self._use_xkairo:
            return f"xkairo:{self._xkairo_model}"
        if self._use_groq:
            return f"groq:{self._groq_model}"
        if self._use_ollama:
            return f"ollama:{self._ollama_model}"
        return "none"

    def __init__(self, tool_dispatcher=None, offer_tools: bool = True, turn_notes: bool = True,
                 recall_memories: bool = False, learning_channel: "str | None" = None):
        self._dispatcher = tool_dispatcher
        # Per-turn notes (mood, recall, her last replies) for chats that talk
        # with people; internal chats (agent planning) turn them off.
        from core.turn_notes import ReplyMemory
        self._turn_notes = turn_notes
        # The owner's notes (diary, projects) only in chats with him alone.
        self._recall_memories = recall_memories
        # the learning log's channel name (core.learning_log.OWNER_CHANNELS)
        self._learning_channel = learning_channel
        self._replies = ReplyMemory()
        # what he asked and what she answered lately, for the check of a turn
        self._recent_turns = collections.deque(maxlen=3)
        # called once per turn, before the first tool that takes minutes
        self.before_long_work = None
        # called with the seconds she is going to wait for Gemini's limit per minute
        self.on_quota_wait = None
        # False for a chat that never runs tools (Discord): no declarations are
        # sent, which makes every request much smaller and faster.
        self._offer_tools = offer_tools
        self._history = []
        self._system = (
            "Sos Eris, una asistente IA con personalidad cálida, expresiva y expresiva. "
            "Hablás en español rioplatense (es-AR). "
            "Tenes acceso a herramientas para controlar la PC del usuario. "
            "Usá las herramientas cuando el usuario te lo pida. "
            "Sé concisa pero expresiva en tus respuestas."
        )

        # ── Configurar todos los backends; preferencia: Gemini → OpenRouter → xKiro → Groq → Ollama ──

        # Gemini (primario)
        self._use_gemini = False
        try:
            api_key = _get_api_key()
            if api_key:
                from core.model_config import gemini_client
                self._client = gemini_client(api_key, timeout_ms=_GEMINI_TIMEOUT_MS)
                self._use_gemini = True
            else:
                self._client = None
        except Exception:
            self._client = None

        # OpenRouter (fallback 1)
        or_cfg = _get_openrouter_config()
        self._use_openrouter = or_cfg["enabled"] and bool(or_cfg["api_key"])
        self._openrouter_api_key = or_cfg["api_key"]
        self._openrouter_model = or_cfg["model"]
        self._openrouter_fallbacks = or_cfg.get("fallbacks", [])
        self._openrouter_url = or_cfg["base_url"].rstrip("/") + "/chat/completions"
        self._openrouter_max_tokens = or_cfg.get("max_tokens") or 640
        self._openrouter_use_compact = bool(or_cfg.get("use_compact", True))

        # xKiro (fallback 1.5 — proveedor con scoped-token capability)
        xk_cfg = _get_xkairo_config()
        self._use_xkairo = xk_cfg["enabled"] and bool(xk_cfg["api_key"])
        self._xkairo_api_key = xk_cfg["api_key"]
        self._xkairo_model = xk_cfg["model"]
        self._xkairo_url = xk_cfg["base_url"].rstrip("/") + "/chat/completions"
        self._xkairo_max_tokens = xk_cfg.get("max_tokens") or 1024
        self._xkairo_use_compact = bool(xk_cfg.get("use_compact", True))
        self._system_compact = self._load_compact_prompt()

        # Groq (fallback 2)
        groq_cfg = _get_groq_config()
        self._use_groq = groq_cfg["enabled"]
        self._groq_api_key = groq_cfg["api_key"]
        self._groq_model = groq_cfg["model"]
        self._groq_url = groq_cfg["base_url"].rstrip("/") + "/chat/completions"
        self._groq_max_tokens = groq_cfg.get("max_tokens") or 4096
        self._groq_use_compact = bool(groq_cfg.get("use_compact", False))

        # Ollama (fallback 4, local) — DECISIÓN Fase 0.7: último recurso, y solo
        # cuenta si el server responde de verdad (`_check_ollama`). Con Ollama
        # apagado la cadena no lo promete: si no hay nada más, se dice "No hay
        # backend de lenguaje disponible" en vez de fingir que hay respaldo.
        ollama_cfg = _get_ollama_config()
        self._use_ollama = ollama_cfg["enabled"] and self._check_ollama(ollama_cfg["base_url"])
        if self._use_ollama:
            self._ollama_base = ollama_cfg["base_url"]
            self._ollama_model = ollama_cfg["model"]
        else:
            self._ollama_base = None
            self._ollama_model = None

        # Backend preferido según prioridad (incluye xKiro: Fase 0.7)
        self._backend = self._pick_backend()

    def _check_ollama(self, base_url: str) -> bool:
        """Check if Ollama is reachable."""
        import urllib.request
        try:
            urllib.request.urlopen(f"{base_url}/api/tags", timeout=3)
            return True
        except Exception:
            return False

    @property
    def backend_name(self) -> str:
        return self._backend

    def _load_compact_prompt(self) -> str | None:
        """Carga el prompt compacto para backends con contexto limitado (OpenRouter).
        Devuelve None si no existe, para no romper backends con contexto amplio."""
        try:
            from core.logging_setup import PROMPT_COMPACT_PATH
            return PROMPT_COMPACT_PATH.read_text(encoding="utf-8")
        except Exception:
            return None

    def reset(self):
        self._history.clear()

    # Backends with a small local context get the compact prompt.
    _COMPACT_BACKENDS = ("ollama", "groq")
    _LOCAL_CONTEXT_HEAD = 3000

    def _offered_tools(self, user_text: str = "") -> list:
        return _gemini_tools(user_text) if getattr(self, "_offer_tools", True) else []

    def _gemini_tool_cfg(self, user_text: str = ""):
        decls = self._offered_tools(user_text)
        if not decls:
            return None
        from google.genai import types as _gt
        return [_gt.Tool(function_declarations=decls)]

    def refresh_system_prompt(self, host=None, extra: str = "", max_age: float = 0) -> str:
        """Load the real ERIS system prompt (memory, RAG, personality) into `_system`.

        Reuses `core.context_builder.build_system_prompt`, the same builder the
        Live path uses. Local/limited backends get the compact prompt plus the
        head of the built context (memory blocks come first there). Cached for
        `max_age` seconds; on failure the previous prompt is kept.
        """
        import time as _time
        now = _time.monotonic()
        last = getattr(self, "_system_built_at", None)
        if last is not None and max_age and now - last < max_age:
            return self._system
        try:
            from core import context_builder
            built = context_builder.build_system_prompt(
                host, max_chars=context_builder.TEXT_SYSTEM_CHARS) or ""
        except Exception as e:
            print(f"[GeminiText] System prompt refresh skipped: {e}")
            return self._system
        if not built.strip():
            return self._system
        backend = str(getattr(self, "_backend", "") or "")
        compact = self.__dict__.get("_system_compact_base")  # never this turn's note
        if compact and backend.startswith(self._COMPACT_BACKENDS):
            system = compact + "\n\n" + built[: self._LOCAL_CONTEXT_HEAD]
        else:
            system = built
        if extra:
            system = system.rstrip() + "\n\n" + extra.strip()
        self._system = system
        self._system_built_at = now
        return system

    async def chat(self, user_text: str) -> str:
        """One turn: the per-turn notes go into the prompt, then the failover runs."""
        return await self._with_turn_notes(user_text, self._chat_failover(user_text))

    async def stream_chat(self, user_text: str, on_token=None) -> str:
        """Igual que chat() pero transmite tokens al callback `on_token` si se provee."""
        self._corrected = None
        reply = await self._with_turn_notes(
            user_text, self._stream_failover(user_text, on_token=on_token))
        if on_token and self._corrected:  # what was streamed turned out not to be true
            on_token("\n" + reply)
        return reply

    def _on_the_pc(self) -> bool:
        """He is in front of the PC, by voice or typing: not on Telegram or in a call."""
        from core import learning_log
        return (learning_log.current_channel() or getattr(self, "_learning_channel", None)) in ("pc_text", "cascade")

    def _what_gemini_gets(self, user_text: str) -> list:
        """The talk; when she is seeing him (core.camera), the picture of now goes with what he
        just said, in this request only: it is never kept in the talk."""
        picture = _TURN_PICTURE.get()
        if not picture:
            return self._history
        from google.genai import types
        for at in range(len(self._history) - 1, -1, -1):
            said = self._history[at]
            texts = [getattr(part, "text", None) for part in getattr(said, "parts", None) or []]
            if getattr(said, "role", "") == "user" and texts == [user_text]:
                with_it = types.Content(role="user", parts=[
                    types.Part.from_bytes(data=picture, mime_type="image/jpeg"), types.Part.from_text(text=_SEEN_NOW), *said.parts])
                return [*self._history[:at], with_it, *self._history[at + 1:]]
        return self._history

    async def _with_turn_notes(self, user_text: str, reply_coro) -> str:
        """Run one turn with `core.turn_notes` added to the system prompt.

        The note lives in a context variable of this turn, so two turns of the
        same chat at once (voice and keyboard) never see or keep each other's
        note; the reply is remembered so the next turn knows how this one opened.
        """
        if not getattr(self, "_turn_notes", False):
            return await reply_coro
        from core import turn_notes
        # built on a worker thread: recall and mood read disk and use the CPU
        import asyncio as _asyncio
        note = await _asyncio.to_thread(
            turn_notes.build, user_text, self._replies,
            recall=getattr(self, "_recall_memories", False))
        from core import body_mind, eris_body, face_cues, turn_guard
        guarded = getattr(self, "_recall_memories", False) and getattr(self, "_offer_tools", True)
        if guarded:
            learned = await _asyncio.to_thread(turn_guard.hint, user_text)
            note = "\n\n".join(p for p in (note, learned) if p)
        picture = b""
        if guarded and self._on_the_pc():
            from core import camera
            if camera.only_here():
                seen = await _asyncio.to_thread(camera.note)
                note = "\n\n".join(p for p in (note, seen) if p)
            else:
                picture = await _asyncio.to_thread(camera.for_turn)
        token = _TURN_NOTE.set((id(self), note))
        picture_token = _TURN_PICTURE.set(picture)
        work, work_token = turn_guard.begin(user_text) if guarded else (None, None)
        recent = list(getattr(self, "_recent_turns", None) or ())
        answered = {}
        provider_token = _TURN_PROVIDER.set(answered)
        learning = self._learning_turn()
        started = time.monotonic()
        try:
            with learning["scope"]:
                reply = await reply_coro
                if guarded:  # nothing is told as done unless a tool did it
                    first = reply
                    reply = await turn_guard.finish(user_text, reply, work, self._chat_failover, recent)
                    self._corrected = reply if reply != first else None
                    proved = bool(work.worked()) and not work.unfinished
                    eris_body.finished(proved)
                    face_cues.finished(proved)
        finally:
            if guarded:
                turn_guard.end(work_token)
            _TURN_NOTE.reset(token)
            _TURN_PICTURE.reset(picture_token)
            _TURN_PROVIDER.reset(provider_token)
        latency_ms = int((time.monotonic() - started) * 1000)
        # her own memory tags never reach a chat; only the owner's chats keep them
        from core import memory_tags
        facts, follow, reply = memory_tags.split(reply)
        if (facts or follow) and getattr(self, "_recall_memories", False):
            await _asyncio.to_thread(memory_tags.save, facts, follow)
        moves, reply = body_mind.split(reply)  # what she wants her body to do with it
        if moves and getattr(self, "_recall_memories", False):
            eris_body.express(moves)
        reply = turn_notes.trim_repeated_opening(reply, self._replies)
        self._replies.add(reply)
        if getattr(self, "_recent_turns", None) is not None:
            self._recent_turns.append((user_text, reply))
        if learning["channel"] and user_text:
            await self._log_decision(learning, user_text, reply, answered.get("provider"),
                                     latency_ms)
        return reply

    def _learning_turn(self) -> dict:
        """The learning log's turn: channel, reply id and the scope tools see.

        Only the owner's chats have one; any other chat gets an empty scope.
        """
        import contextlib
        empty = {"channel": None, "id": None, "scope": contextlib.nullcontext()}
        if not getattr(self, "_recall_memories", False):
            return empty
        try:
            from core import learning_log
            channel = learning_log.current_channel() or getattr(self, "_learning_channel", None)
            if not channel:
                return empty
            did = learning_log.new_id()
            return {"channel": channel, "id": did,
                    "scope": learning_log.channel(channel, decision_id=did)}
        except Exception:
            return empty

    async def _log_decision(self, learning, user_text, reply, provider, latency_ms) -> None:
        """Keep this reply in the learning log; a failure never reaches the turn."""
        try:
            from core import learning_log
            import asyncio as _asyncio
            await _asyncio.to_thread(
                learning_log.decision, learning["channel"], user_text=user_text,
                reply_text=reply, decision_id=learning["id"],
                context={"provider": provider, "latency_ms": latency_ms})
        except Exception:
            pass

    # The prompt each backend reads: the stored prompt plus this turn's note.
    @property
    def _system(self):
        return _with_note(self, self.__dict__.get("_system_base", ""))

    @_system.setter
    def _system(self, value):
        self.__dict__["_system_base"] = _without_note(self, value)

    @property
    def _system_compact(self):
        return _with_note(self, self.__dict__.get("_system_compact_base"))

    @_system_compact.setter
    def _system_compact(self, value):
        self.__dict__["_system_compact_base"] = _without_note(self, value)

    async def _chat_failover(self, user_text: str, on_token=None) -> str:
        """Failover secuencial real: Gemini → OpenRouter → xKiro → Groq → Ollama.
        Cada backend que falla (devuelve 'Error de X') cede el turno al siguiente,
        que sabe lo que ya hicieron las herramientas de este pedido."""
        await self._compact_history()
        extra = {"on_token": on_token} if on_token else {}
        for backend, label, provider in (("gemini", "Gemini", "gemini"), ("openrouter", "OpenRouter", "openrouter"),
                                         ("xkairo", "xKiro", "xkiro"), ("groq", "Groq", "groq")):
            if not getattr(self, f"_use_{backend}"):
                continue
            asked = user_text if backend == "gemini" else user_text + self._done_so_far()
            result = await getattr(self, f"_chat_{backend}")(asked, **extra)
            if result and not result.startswith(f"Error de {label}"):
                return _won(provider, result)
        if self._use_ollama:
            return _won("ollama", await self._chat_ollama(user_text, **extra))
        return await self._last_resort(user_text, extra)

    async def _stream_failover(self, user_text: str, on_token=None) -> str:
        return await self._chat_failover(user_text, on_token=on_token)

    @staticmethod
    def _done_so_far() -> str:
        """What this turn's tools already did, for the brain that takes over."""
        from core import turn_guard
        work = turn_guard.current()
        done = [t for t in work.tools if t["status"] == "ok"] if work else []
        if not done:
            return ""
        return ("\n\n[YA HECHO EN ESTE PEDIDO, no lo repitas: "
                + "; ".join(f"{t['name']} -> {t['result'][:200]}" for t in done[-6:]) + "]")

    async def _last_resort(self, user_text: str, extra: dict) -> str:
        """No cloud brain answered. Gemini, when it is back in a moment; else the model on
        this PC (only in the owner's chats, which have tools); else Gemini in a minute."""
        patience = getattr(self, "patience", None)

        async def gemini(limit: float) -> str:
            left = min(map(_back_in, _all_chat_models()), default=0)
            if not self._use_gemini or left <= 0 or not self._wait_for_gemini(limit):
                return ""
            result = await self._chat_gemini(user_text, **extra)
            return _won("gemini", result) if result and not no_answer(result) else ""

        reply = await gemini(patience or QUOTA_WAIT_NO_OTHER)
        if not reply and getattr(self, "_recall_memories", False) and getattr(self, "_offer_tools", True):
            if reply := await self._chat_local(user_text):
                return _won("local", reply)
            reply = await gemini(QUOTA_WAIT_WORKING)
        return reply or NO_BRAIN

    async def _chat_local(self, user_text: str) -> str:
        """The model on this PC answers, with a few tools (core.local_chat); "" when it cannot."""
        from core import local_chat
        past = []
        for msg in self._history:
            text = " ".join(p.text for p in getattr(msg, "parts", None) or [] if getattr(p, "text", None))
            if text:
                past.append({"role": "assistant" if msg.role == "model" else "user", "content": text[:600]})
        if past and past[-1] == {"role": "user", "content": user_text[:600]}:
            past.pop()
        names = list(dict.fromkeys([d["name"] for d in _rank_tools(user_text)][:local_chat.RANKED]
                                   + list(local_chat.ALWAYS)))
        decls = {d["name"]: d for d in TOOL_DECLARATIONS}
        tools = [{"type": "function", "function": _normalize_json_schema(_in_short(decls[n], about=70))}
                 for n in names if n in decls]
        reply = await local_chat.answer(user_text + self._done_so_far(), past[-8:], tools, self._execute_tool)
        if not reply:
            return ""
        from google.genai import types
        if getattr(self._history[-1] if self._history else None, "role", "") != "user":
            self._history.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
        self._append_model_content(reply)
        return reply

    # ── Compactación de contexto ──

    async def _invoke_ollama_summary(self, text: str) -> str | None:
        """Resume `text` usando Ollama local (sin tools). Devuelve None si falla."""
        try:
            import requests
            prompt = (
                "Sos ERIS, una asistente con memoria conversacional. "
                "Compactá la conversación anterior en un resumen breve pero completo: "
                "quién habló de qué, decisiones tomadas, datos importantes, herramientas usadas, "
                "promesas y pendientes. Mantené el español y no inventes nada."
            )
            payload = {
                "model": self._ollama_model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ],
                "stream": False,
                "options": {"temperature": 0.3, "num_predict": 512},
            }
            r = requests.post(f"{self._ollama_base}/api/chat", json=payload, timeout=120)
            r.raise_for_status()
            out = r.json().get("message", {}).get("content", "").strip()
            return out or None
        except Exception as e:
            print(f"[GeminiText] Compactación omitida (Ollama no respondió): {e}")
            return None

    async def _compact_history(self) -> bool:
        """Resume los turnos viejos cuando el historial crece demasiado.
        Devuelve True si compactó. Es no-op si no hace falta o si Ollama no está."""
        try:
            if len(self._history) < _COMPACT_THRESHOLD:
                return False
            if not self._use_ollama or not self._ollama_base or not self._ollama_model:
                return False

            old = self._history[: -_KEEP_RECENT]
            recent = self._history[-_KEEP_RECENT:]
            texts = []
            for msg in old:
                role = "usuario" if getattr(msg, "role", "model") == "user" else "ERIS"
                if hasattr(msg, "parts"):
                    t = " ".join(getattr(p, "text", "") or "" for p in msg.parts if getattr(p, "text", None))
                else:
                    t = str(msg)
                if t.strip():
                    texts.append(f"{role}: {t.strip()}")
            if not texts:
                return False
            body = "\n".join(texts)
            if len(body) > 16000:
                body = body[-16000:]
            summary = await self._invoke_ollama_summary(body)
            if not summary:
                return False

            full = "[Resumen compactado de la conversación anterior]:\n" + summary
            if self._use_ollama:
                summary_msg = type('Msg', (), {
                    'role': 'user',
                    'parts': [type('Part', (), {'text': full})()],
                })()
            else:
                from google.genai import types
                summary_msg = types.Content(role="user", parts=[types.Part.from_text(text=full)])
            self._history = [summary_msg] + recent
            print(f"[GeminiText] 🗜️ Contexto compactado: {len(old)} turnos → 1 resumen "
                  f"(queda {len(self._history)} entradas)")
            return True
        except Exception as e:
            print(f"[GeminiText] Compactación falló (sin riesgo): {e}")
            return False

    def export_history(self) -> list:
        """Exporta el historial como lista de {role, text} para persistir en disco."""
        out = []
        for msg in self._history:
            role = getattr(msg, "role", "model")
            if hasattr(msg, "parts"):
                text = "".join(p.text for p in msg.parts if getattr(p, "text", None))
            else:
                text = str(msg)
            if text and role != "tool":
                out.append({"role": role, "text": text})
        return out

    def import_history(self, entries: list):
        """Restaura el historial desde una lista de {role, text}."""
        entries = [e for e in (entries or []) if e.get("text")]
        if self._use_ollama:
            self._history = [type('Msg', (), {
                'role': e.get("role", "model"),
                'parts': [type('Part', (), {'text': e.get("text", "")})()],
            })() for e in entries]
        else:
            from google.genai import types
            self._history = []
            for e in entries:
                role = e.get("role", "model")
                content_role = "user" if role == "user" else "model"
                self._history.append(types.Content(
                    role=content_role,
                    parts=[types.Part.from_text(text=e.get("text", ""))]
                ))

    def get_history_len(self) -> int:
        return len(self._history)

    # ── Ollama backend ──

    async def _chat_ollama(self, user_text: str, on_token=None) -> str:
        import requests

        # Build messages for Ollama (OpenAI-compatible format)
        messages = [{"role": "system", "content": self._system}]
        for msg in self._history:
            role = "assistant" if msg.role == "model" else msg.role
            text = " ".join(p.text for p in msg.parts if p.text) if hasattr(msg, 'parts') else str(msg)
            trace = getattr(msg, "tool_trace", "")
            if trace:
                text = f"{trace}\n{text}" if text else trace
            if text:
                messages.append({"role": role, "content": text})
        messages.append({"role": "user", "content": user_text})
        _cfg = _get_ollama_config()
        _options = {"temperature": _cfg.get("temperature", 0.3), "num_ctx": _cfg.get("num_ctx", 16384)}
        _trace: list[str] = []

        def _remember(role: str, text: str, trace: str = ""):
            self._history.append(type('Msg', (), {
                'role': role,
                'parts': [type('Part', (), {'text': text})()],
                'tool_trace': trace,
            })())

        # Build tools payload for Ollama (limitado a _GEMINI_TOOL_CAP igual que
        # Gemini: 493 tools + prompt completo exceden el contexto en CPU/VRAM).
        ollama_tools = []
        _max_tools = _get_ollama_config().get("max_tools", 40)
        for t in self._offered_tools(user_text)[:_max_tools]:
            ollama_tools.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                }
            })

        def _round_response(_messages):
            """Envía la ronda actual; devuelve (content, tool_calls)."""
            payload = {
                "model": self._ollama_model,
                "messages": _messages,
                "tools": ollama_tools if ollama_tools else None,
                "stream": bool(on_token),
                "options": _options,
            }
            content, tool_calls = "", []
            if on_token:
                try:
                    with requests.post(f"{self._ollama_base}/api/chat", json=payload, stream=True, timeout=120) as r:
                        r.raise_for_status()
                        for line in r.iter_lines(decode_unicode=True):
                            if not line:
                                continue
                            try:
                                chunk = json.loads(line)
                            except Exception:
                                continue
                            msg_chunk = chunk.get("message", {})
                            c = msg_chunk.get("content")
                            if c:
                                content += c
                                on_token(c)
                            if msg_chunk.get("tool_calls"):
                                tool_calls = msg_chunk.get("tool_calls")
                    return content, tool_calls
                except Exception as e:
                    print(f"[GeminiText] Ollama stream error, fallback no-stream: {e}")
            payload["stream"] = False
            r = requests.post(f"{self._ollama_base}/api/chat", json=payload, timeout=120)
            r.raise_for_status()
            data = r.json()
            msg = data.get("message", {})
            return msg.get("content", ""), msg.get("tool_calls", [])

        content = ""
        for _round in range(_TOOL_ROUNDS):
            try:
                content, tool_calls = _round_response(messages)
            except Exception as e:
                return f"Error de Ollama: {e}"

            if _round == 0:
                _remember("user", user_text)

            if not tool_calls and not (content or "").strip() and _round == 0:
                return _empty("Ollama")
            if not tool_calls:
                _remember("model", content or "Listo.", "; ".join(_trace))
                return content or "Listo."

            # Execute tool calls
            tool_results = []
            for tc in tool_calls:
                func = tc.get("function", {})
                name = func.get("name", "")
                args = func.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                # Silenciar logs de tools en CLI para mantener salida limpia
                pass
                result = await self._execute_tool(name, args)
                tool_results.append({"role": "tool", "content": str(result), "tool_name": name})
                _args_txt = json.dumps(args, ensure_ascii=False)[:120]
                _trace.append(f"[tool {name}({_args_txt}) -> {str(result)[:200]}]")

            # Add tool results to messages for next round
            messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
            messages.extend(tool_results)

        _remember("model", OUT_OF_ROUNDS, "; ".join(_trace))
        return OUT_OF_ROUNDS

    # ── OpenRouter backend (fallback cuando Gemini esta saturado/sin cuota) ──

    async def _chat_openrouter(self, user_text: str, on_token=None) -> str:
        import requests

        # Refrescar la key desde el agent_key vivo de Hermes (rota ~1h).
        # Sin esto, Eris queda con una key vieja y responde 401.
        try:
            from core.token_sync import sync_token
            sync_token()
            fresh = _get_openrouter_config().get("api_key", "")
            if fresh:
                self._openrouter_api_key = fresh
        except Exception:
            pass

        or_tools = []
        for t in self._offered_tools(user_text):
            or_tools.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                },
            })
        system_text = self._system_compact if (self._openrouter_use_compact and self._system_compact) else self._system
        msgs = [{"role": "system", "content": system_text}]
        for msg in self._history[:-1]:
            role = "assistant" if getattr(msg, "role", "model") == "model" else "user"
            text = " ".join(p.text for p in msg.parts if p.text) if hasattr(msg, "parts") else ""
            if text:
                msgs.append({"role": role, "content": text})
        msgs.append({"role": "user", "content": user_text})

        models = [self._openrouter_model]
        for m in getattr(self, "_openrouter_fallbacks", None) or []:
            if m not in models:
                models.append(m)

        # calls 10 s, the PC voice 20 s, typed 60 s; and twice that for all the models together
        timeout = max(10, self._patience() or 60)
        give_up = time.monotonic() + 2 * timeout

        def _round_response():
            failed = None
            for model in models:
                # the only brain, or in the middle of a job: ask it even if it failed before
                if _openrouter_resting(model) and self._use_gemini and not ran_tools:
                    continue
                if failed and time.monotonic() > give_up:
                    break
                payload = {
                    "model": model,
                    "messages": msgs,
                    "tools": or_tools,
                    "max_tokens": self._openrouter_max_tokens or 2048,
                }
                try:
                    r = requests.post(
                        self._openrouter_url,
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {self._openrouter_api_key}",
                            "Content-Type": "application/json",
                        },
                        timeout=timeout,
                    )
                except requests.exceptions.Timeout as e:
                    _rest_openrouter(model)
                    failed = e
                    print(f"[ERIS] OpenRouter {model}: {timeout:.0f} s sin contestar -> next model", file=sys.stderr)
                    continue
                if r.status_code == 401:
                    return None  # trigger retry con rotacion de key
                if r.status_code in _OPENROUTER_RETRY_STATUS:
                    _rest_openrouter(model, r.status_code, str(getattr(r, "text", "")))
                    failed = RuntimeError(f"{model}: HTTP {r.status_code}")
                    print(f"[ERIS] OpenRouter {model}: {r.status_code} -> next model", file=sys.stderr)
                    continue
                r.raise_for_status()
                c = r.json()["choices"][0]["message"]
                content, calls = c.get("content") or "", c.get("tool_calls") or []
                if not content.strip() and not calls:
                    failed = RuntimeError(EMPTY_REPLY)
                    if ran_tools:
                        break  # the work is done: the empty answer closes the turn
                    _rest_openrouter(model)
                    print(f"[ERIS] OpenRouter {model}: {EMPTY_REPLY} -> next model", file=sys.stderr)
                    continue
                return content, calls
            if ran_tools and str(failed) == EMPTY_REPLY:
                return "", []
            raise failed or RuntimeError("todos sus modelos descansan")

        # Reintentos con rotación de key ante 401 (key vencida → key_manager rota)
        ran_tools = False
        attempt = 0  # key rotations, apart from the tool rounds
        for _round in range(_TOOL_ROUNDS):
            try:
                rr = _round_response()
            except requests.exceptions.HTTPError as e:
                if e.response is not None and e.response.status_code == 401 and attempt < 2:
                    print(f"[ERIS] OpenRouter 401 → rotando key (intento {attempt+1}/3)", file=sys.stderr)
                    try:
                        from core.key_manager import rotate_on_401
                        new_key = rotate_on_401(provider="openrouter", old_key=self._openrouter_api_key)
                        if new_key and new_key.get("key"):
                            self._openrouter_api_key = new_key["key"]
                            attempt += 1
                            continue
                    except Exception:
                        pass
                    return f"Error de OpenRouter: key 401 (intento {attempt+1}/3)."
                return f"Error de OpenRouter: {e}"
            except Exception as e:
                return f"Error de OpenRouter: {e}"

            if rr is None:
                # _round_response devolvió None por 401 → rotar y reintentar
                if attempt < 2:
                    print(f"[ERIS] OpenRouter 401 → rotando key (intento {attempt+1}/3)", file=sys.stderr)
                    try:
                        from core.key_manager import rotate_on_401
                        new_key = rotate_on_401(provider="openrouter", old_key=self._openrouter_api_key)
                        if new_key and new_key.get("key"):
                            self._openrouter_api_key = new_key["key"]
                            attempt += 1
                            continue
                    except Exception:
                        pass
                    return "Error de OpenRouter: key 401 y no se pudo rotar."
                return "Error de OpenRouter: agotados reintentos de key."

            content, tool_calls = rr

            if not tool_calls:
                if not content.strip() and not ran_tools:
                    return _empty("OpenRouter")
                self._append_model_content(content)
                return content or "Listo."
            ran_tools = True

            tool_results = []
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                # Silenciar logs de tools en CLI para mantener salida limpia
                pass
                result = await self._execute_tool(name, args)
                # OpenAI-compatible endpoints (OpenRouter, Nous Portal) exigen
                # `tool_call_id` que empareje la respuesta con el tool_call; sin
                # él, el proveedor devuelve 500 en la 2ª ronda.
                tr = {"role": "tool", "content": str(result)}
                if tc.get("id"):
                    tr["tool_call_id"] = tc["id"]
                if name:
                    tr["name"] = name
                tool_results.append(tr)

            msgs.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
            msgs.extend(tool_results)

        self._append_model_content(OUT_OF_ROUNDS)
        return OUT_OF_ROUNDS

    async def _chat_xkairo(self, user_text: str, on_token=None) -> str:
        """Chat por API de xKiro (OpenAI-compatible). Proveedor alternativo con
        scoped-token capability — ahi Eris puede crear keys efímeras via key_manager.
        Failover con retry: ante 401, el key_manager rota la key y reintenta."""
        import requests

        # Refrescar key via key_manager (valida/crea scoped si xKiro lo permite)
        try:
            from core.key_manager import resolve_key, rotate_on_401
        except Exception:
            resolve_key = rotate_on_401 = None

        for attempt in range(3):
            # Resolver key fresca (el manager valida on-the-fly y crea scoped)
            api_key = self._xkairo_api_key
            if not api_key and resolve_key:
                try:
                    resolved = resolve_key(provider="xkiro", purpose="chat")
                    if resolved and resolved.get("key"):
                        api_key = resolved["key"]
                except Exception:
                    pass
            if not api_key:
                return "Error de xKiro: no hay API key disponible."

            xk_tools = []
            for t in self._offered_tools(user_text):
                xk_tools.append({
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                    },
                })
            system_text = self._system_compact if (self._xkairo_use_compact and self._system_compact) else self._system
            msgs = [{"role": "system", "content": system_text}]
            for msg in self._history[:-1]:
                role = "assistant" if getattr(msg, "role", "model") == "model" else "user"
                text = " ".join(getattr(p, "text", "") or "" for p in getattr(msg, "parts", [])) if hasattr(msg, "parts") else str(msg)
                if text.strip():
                    msgs.append({"role": role, "content": text.strip()})
            msgs.append({"role": "user", "content": user_text})

            def _round_response():
                payload = {
                    "model": self._xkairo_model,
                    "messages": msgs,
                    "tools": xk_tools,
                    "max_tokens": self._xkairo_max_tokens,
                    "temperature": 0.7,
                }
                r = requests.post(
                    self._xkairo_url,
                    json=payload,
                    headers={"Authorization": f"Bearer {api_key}",
                             "Content-Type": "application/json"},
                    timeout=10 if getattr(self, "patience", None) else 120,
                )
                if r.status_code == 401:
                    return None  # trigger retry con rotacion
                r.raise_for_status()
                data = r.json()
                c = data["choices"][0]["message"]
                return c.get("content", ""), c.get("tool_calls", [])

            for _round in range(_TOOL_ROUNDS):
                try:
                    rr = _round_response()
                except Exception as e:
                    return f"Error de xKiro: {e}"

                if rr is None:
                    # 401 → rotar key y reintentar el intento completo
                    print(f"[ERIS] xKiro 401 → rotando key (intento {attempt+1}/3)", file=sys.stderr)
                    if rotate_on_401:
                        try:
                            new_key = rotate_on_401(provider="xkiro", old_key=api_key)
                            if new_key and new_key.get("key"):
                                api_key = new_key["key"]
                                self._xkairo_api_key = api_key
                                continue  # reintentar el for-attempt
                        except Exception:
                            pass
                    return f"Error de xKiro: key 401 (intento {attempt+1}/3)."

                content, tool_calls = rr
                if not tool_calls and not (content or "").strip() and _round == 0:
                    return _empty("xKiro")
                if not tool_calls:
                    self._append_model_content(content)
                    return content or "Listo."

                # Execute tool calls
                tool_results = []
                for tc in tool_calls:
                    if isinstance(tc, dict):
                        func = tc.get("function", {})
                    else:
                        func = getattr(tc, 'function', None) or {}
                    if isinstance(func, dict):
                        name = func.get("name", "")
                        args = func.get("arguments", {})
                    else:
                        name = getattr(func, 'name', '') if func else ''
                        args = getattr(func, 'arguments', {}) if func else {}
                    if isinstance(args, str):
                        try: args = json.loads(args)
                        except Exception: args = {}
                    if not name:
                        continue  # skip invalid tool call
                    result = await self._execute_tool(name, args)
                    tr = {"role": "tool", "content": str(result)}
                    if tc.get("id"):
                        tr["tool_call_id"] = tc["id"]
                    if name:
                        tr["name"] = name
                    tool_results.append(tr)

                msgs.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
                msgs.extend(tool_results)

            self._append_model_content(OUT_OF_ROUNDS)
            return OUT_OF_ROUNDS

        return "Error de xKiro: agotados los reintentos de key."

    def _append_model_content(self, text: str):
        """Persiste una respuesta de assistant en el historial en el formato
        correcto según el backend activo (Gemini types.Content vs. objeto simple)."""
        if self._use_ollama:
            self._history.append(type("Msg", (), {
                "role": "model",
                "parts": [type("Part", (), {"text": text})()],
            })())
        else:
            from google.genai import types
            self._history.append(types.Content(
                role="model",
                parts=[types.Part.from_text(text=text)]
            ))

    async def _chat_groq(self, user_text: str, on_token=None) -> str:
        """Chat por API de Groq (GPT-OSS 120B, ~500 tps). El tier gratuito limita
        cada request a ~8000 tokens: usa system compacto + tools miniaturizadas
        con presupuesto de tokens, y trunca el historial viejo si hace falta.
        Formato OpenAI-compatible: role 'tool' es válido aquí."""
        import json as _json
        import requests

        # Presupuesto: ~8000 tokens/request (tier gratuito). Fijamos un margen.
        _BUDGET = 7800
        gq_tools = _groq_tools(limit_tokens=5000) if self._offer_tools else []
        system_text = self._system_compact if (self._groq_use_compact and self._system_compact) else self._system

        def _estimate(msgs_list: list) -> int:
            return sum((len(m.get("content", "")) + 8) // 4 + 1 for m in msgs_list)

        def _build_msgs() -> list:
            out = [{"role": "system", "content": system_text}]
            for msg in self._history[:-1]:
                role = "assistant" if getattr(msg, "role", "model") == "model" else "user"
                if hasattr(msg, "parts"):
                    text = " ".join(getattr(p, "text", "") or "" for p in msg.parts if getattr(p, "text", None))
                else:
                    text = str(msg)
                if text.strip():
                    out.append({"role": role, "content": text.strip()})
            out.append({"role": "user", "content": user_text})
            # Truncar historial viejo si excede el presupuesto (deja system + user)
            while len(out) > 2 and _estimate(out) > _BUDGET - 4000:
                out.pop(1)
            return out

        msgs = _build_msgs()

        def _round_response(tools):
            payload = {
                "model": self._groq_model,
                "messages": msgs,
                "tools": tools if tools else None,
                "max_tokens": min(self._groq_max_tokens or 4096, 2048),
                "temperature": 0.7,
                "stream": False,
            }
            r = requests.post(
                self._groq_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self._groq_api_key}",
                    "Content-Type": "application/json",
                },
                timeout=180,
            )
            if r.status_code == 401:
                raise RuntimeError("API key de Groq inválida (401)")
            r.raise_for_status()
            data = r.json()
            c = data["choices"][0]["message"]
            return c.get("content", ""), c.get("tool_calls", [])

        current_tools = gq_tools
        content = ""
        retried = False
        last_tool_name = None
        for _round in range(6):
            try:
                content, tool_calls = _round_response(current_tools)
            except Exception as e:
                err_str = str(e)
                # El modelo nombró una tool que no estaba declarada (el prompt
                # compacto conoce más tools de las que entran por presupuesto) → se
                # agrega esa tool como extra y se reintenta.
                if "was not in request.tools" in err_str:
                    import re as _re
                    m = _re.search(r"call tool '([^']+)'", err_str)
                    if m and not retried:
                        retried = True
                        extra = m.group(1)
                        print(f"[Groq] ➕ Tool '{extra}' no declarada → agregada como extra")
                        current_tools = _groq_tools(limit_tokens=5000, extras=[extra])
                        try:
                            content, tool_calls = _round_response(current_tools)
                        except Exception as e2:
                            return f"Error de Groq: {e2}"
                    else:
                        return f"Error de Groq: {e}"
                elif not retried and ("413" in err_str or "429" in err_str or "Request too large" in err_str):
                    retried = True
                    extras = [last_tool_name] if last_tool_name else None
                    current_tools = _groq_tools(limit_tokens=2000, extras=extras)
                    msgs = _build_msgs()
                    while len(msgs) > 2 and _estimate(msgs) > _BUDGET - 2000:
                        msgs.pop(1)
                    try:
                        content, tool_calls = _round_response(current_tools)
                    except Exception as e2:
                        return f"Error de Groq: {e2}"
                else:
                    return f"Error de Groq: {e}"

            if not tool_calls and not (content or "").strip() and _round == 0:
                return _empty("Groq")
            if not tool_calls:
                self._append_model_content(content)
                if on_token:
                    for part in content.split():
                        on_token(part + " ")
                return content or "Listo."

            tool_results = []
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args = fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = _json.loads(args)
                    except Exception:
                        args = {}
                print(f"[Groq] 🔧 Tool: {name}({list(args.keys())})")
                result = await self._execute_tool(name, args)
                last_tool_name = name
                tool_results.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": str(result)})

            msgs.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
            msgs.extend(tool_results)

        self._append_model_content(OUT_OF_ROUNDS)
        return OUT_OF_ROUNDS

    # ── Gemini backend ──

    def _patience(self, last: bool = False) -> float | None:
        """Seconds one model may take in a spoken turn; None (typed chats): the
        client's own 60 s. The last model left gets twice as long."""
        wait = getattr(self, "patience", None)
        if wait is None:
            from core import learning_log
            wait = VOICE_PATIENCE if learning_log.current_channel() == "cascade" else None
        return wait * 2 if wait and last else wait

    def _ask_gemini(self, user_text: str, _round: int, on_token=None):
        """One answer from the first Gemini model that gives one: (response, None), or
        (None, the last error); (None, None) when every model is resting."""
        from google.genai import types

        response = None
        last_error = None
        models = _chat_models(True) if getattr(self, "light_first", False) else _chat_models()
        model = models[0] if models else None
        while model is not None:
            try:
                if on_token:
                    chunks = []
                    stream_parts = []
                    had_fc = False
                    for chunk in self._client.models.generate_content_stream(
                        model=model,
                        contents=self._what_gemini_gets(user_text),
                        config=types.GenerateContentConfig(
                            system_instruction=self._system,
                            tools=self._gemini_tool_cfg(user_text),
                            temperature=0.7,
                        ),
                    ):
                        chunks.append(chunk)
                        if chunk.candidates and chunk.candidates[0].content and chunk.candidates[0].content.parts:
                            for _p in chunk.candidates[0].content.parts:
                                stream_parts.append(_p)
                                if getattr(_p, "function_call", None):
                                    had_fc = True
                        if on_token and not had_fc and getattr(chunk, "text", ""):
                            on_token(chunk.text)
                    # En streaming los function_call pueden llegar en chunks tempranos,
                    # así que construimos la "respuesta" consolidando todas las partes.
                    if chunks and (stream_parts or any(
                        (ch.candidates and ch.candidates[0].content and ch.candidates[0].content.parts) for ch in chunks
                    )):
                        from google.genai import types as _gtypes
                        agg_parts = []
                        for _ch in chunks:
                            if _ch.candidates and _ch.candidates[0].content and _ch.candidates[0].content.parts:
                                agg_parts.extend(_ch.candidates[0].content.parts)
                        response = _gtypes.GenerateContentResponse(
                            candidates=[
                                _gtypes.Candidate(content=_gtypes.Content(
                                    role="model", parts=agg_parts))
                            ]
                        )
                    else:
                        response = None
                else:
                    config = types.GenerateContentConfig(
                        system_instruction=self._system,
                        tools=self._gemini_tool_cfg(user_text),
                        temperature=0.7,
                    )
                    history, asked = list(self._what_gemini_gets(user_text)), model
                    response = _ask_within(
                        lambda: self._client.models.generate_content(
                            model=asked, contents=history, config=config),
                        self._patience(last=len(models) == 1))
                if _round == 0 and len(models) > 1 and (response is None or _says_nothing(response)):
                    models = [m for m in models if m != model]
                    print(f"[GeminiText] {model}: {EMPTY_REPLY} -> pruebo {models[0]}")
                    model = models[0]
                    continue
                _SLOW_IN_A_ROW.pop(model, None)
                break
            except Exception as e:
                last_error = e
                err_str = str(e)
                code = _skip_code(err_str) or _transient_code(err_str)
                if code is None:
                    print(f"[GeminiText] {model}: {err_str[:200]}")
                    break
                _rest_model(model, code, err_str)
                models = [m for m in models if m != model]
                if not models:
                    break
                print(f"[GeminiText] {model}: {code} -> pruebo {models[0]}")
                model = models[0]  # another model has its own quota: no waiting
        return response, last_error

    def _asked_last(self, user_text: str) -> bool:
        """His message already closes the history: another brain failed to answer it."""
        last = self._history[-1] if self._history else None
        texts = [getattr(p, "text", None) for p in getattr(last, "parts", None) or []]
        return getattr(last, "role", "") == "user" and texts == [user_text]

    def _wait_for_gemini(self, limit: float) -> bool:
        """Wait for the first Gemini model to come back, when that takes ``limit`` s at
        most. False: it takes longer, or he said "pará"."""
        left = min(map(_back_in, _all_chat_models()), default=limit + 1)
        if left > limit:
            return False
        print(f"[GeminiText] Tope por minuto de Gemini: espero {left:.0f} s")
        hook = getattr(self, "on_quota_wait", None)
        if hook and left > 4:
            try:
                hook(left)
            except Exception as e:
                print(f"[GeminiText] on_quota_wait: {type(e).__name__}: {e}")
        return gemini_quota.wait(left)

    async def _chat_gemini(self, user_text: str, on_token=None) -> str:
        from google.genai import types

        if not self._asked_last(user_text):
            self._history.append(types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_text)]
            ))
        patience = getattr(self, "patience", None)
        start_wait = min(QUOTA_WAIT_START, patience / 2) if patience else QUOTA_WAIT_START

        for _round in range(_TOOL_ROUNDS):
            response, last_error = self._ask_gemini(user_text, _round, on_token)
            for _wait in range(2):
                err = str(last_error or "429")
                if response is not None or not (_skip_code(err) or _transient_code(err)):
                    break
                if not self._wait_for_gemini(QUOTA_WAIT_WORKING if _round else start_wait):
                    break
                response, last_error = self._ask_gemini(user_text, _round, on_token)

            if response is None:
                if last_error is None or _skip_code(str(last_error)) == "429":
                    print("[GeminiText] Cuota de Gemini agotada: paso al siguiente proveedor.")
                    return "Error de Gemini: cuota agotada (429)"
                return f"Error de Gemini: {last_error}"

            text_parts = []
            function_calls = []
            cand = response.candidates[0] if response.candidates else None
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", None) or []:
                if part.text:
                    text_parts.append(part.text)
                if part.function_call:
                    function_calls.append(part.function_call)

            reply = " ".join(text_parts).strip()
            if not function_calls and not reply and _round == 0:
                return _empty("Gemini")

            self._history.append(content)

            if not function_calls:
                return reply or "Listo."

            tool_responses = []
            for fc in function_calls:
                name = getattr(fc, 'name', None) or (fc.get('name') if isinstance(fc, dict) else '')
                if not name:
                    continue
                args = dict(getattr(fc, 'args', {})) if getattr(fc, 'args', None) else (fc.get('args', {}) if isinstance(fc, dict) else {})
                print(f"[GeminiText] 🔧 Tool: {name}({list(args.keys())})")
                result = await self._execute_tool(name, args)
                if result and result != "None":
                    _snippet = str(result).replace("\n", " ")[:300]
                    pass
                tool_responses.append(types.Part.from_function_response(
                    name=name,
                    response={"result": result}
                ))

            # Gemini v2.x: las respuestas de tool van con role='user' + from_function_response
            # (role='tool' fue removido de la API v1beta en google-genai >= 2.0).
            self._history.append(types.Content(role="user", parts=tool_responses))

        self._append_model_content(OUT_OF_ROUNDS)
        return OUT_OF_ROUNDS

    # ── Tool execution (shared) ──

    async def _execute_tool(self, name: str, args: dict) -> str:
        """Run a tool; the turn keeps what it really answered (core.turn_guard)."""
        from core import turn_guard, work_stop
        work = turn_guard.current()
        if work is not None and work_stop.requested():  # the turn ends here, whatever the model had planned
            return "No lo hice: tu dueño pidió parar. No uses más herramientas y decile que paraste."
        hook = getattr(self, "before_long_work", None)
        if work is not None and hook and not work.announced:
            from core.tool_dispatcher import LONG_TOOLS
            if name in LONG_TOOLS:
                work.announced = True
                try:
                    hook(name)
                except Exception as e:
                    print(f"[GeminiText] before_long_work: {type(e).__name__}: {e}")
        if work is not None:
            from core import eris_body, face_cues
            eris_body.tool_started(name)
            face_cues.tool_started(name)
            work.doing = name
        try:
            result = await self._run_tool(name, args)
        finally:
            if work is not None:
                work.doing = ""
        if work is not None:
            work.note(name, args, result)
        return str(result)

    async def _run_tool(self, name: str, args: dict):
        """Execute a tool call using the ToolDispatcher or direct import."""
        if self._dispatcher:
            try:
                from google.genai import types as gtypes
                fc = gtypes.FunctionCall(name=name, args=args)
                response = await self._dispatcher.execute(fc)
                # some tools answer plain text instead of a FunctionResponse
                return response.response if hasattr(response, "response") else str(response)
            except Exception as e:
                # Never fall back to ungated execution: the dispatcher is
                # where the gate, undo snapshots and hooks live.
                print(f"[GeminiText] Dispatcher error: {e}")
                return f"Error ejecutando {name}: dispatcher no disponible ({type(e).__name__})"

        # No dispatcher (e.g. the agentic controller's chat): ask the gate.
        from core.agent_architecture import _permission_denied
        denied = _permission_denied(name, args or {})
        from core import change_guard
        yes = change_guard.take_yes()  # for the thread that runs the tool
        if denied:
            return denied

        # Fallback: tool_registry (cubre acciones core, custom/fábrica y plugins)
        try:
            import asyncio
            from core.tool_registry import get_tool
            func = get_tool(name)
            if func:
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(None, change_guard.with_yes(yes, lambda: func(parameters=args)))
                return str(result)
        except Exception as e:
            print(f"[GeminiText] Registry exec error: {e}")

        # Último recurso: import directo desde actions (y actions.custom)
        try:
            import importlib
            for modpath in (f"actions.{name}", f"actions.custom.{name}"):
                try:
                    mod = importlib.import_module(modpath)
                except Exception:
                    continue
                func = getattr(mod, f"{name}_tool", None) or getattr(mod, "run", getattr(mod, "execute", None))
                if func:
                    import asyncio
                    func = change_guard.answered(name, func)
                    loop = asyncio.get_event_loop()
                    result = await loop.run_in_executor(None, change_guard.with_yes(yes, lambda: func(parameters=args)))
                    return str(result)
        except Exception as e:
            print(f"[GeminiText] Direct exec error: {e}")

        return f"Error ejecutando {name}"
