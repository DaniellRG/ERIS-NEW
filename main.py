import os
import base64
import json
import sys
import time
import shutil
import subprocess
from collections import deque
import asyncio
from pathlib import Path


from core.gpu_config import configure_gpu
configure_gpu()

from core.hardware_profiler import HardwareProfiler, build_hardware_context
HW_PROFILE = HardwareProfiler.inspect_system()

_gpu_info = HW_PROFILE["gpu"]
if not _gpu_info["has_dedicated"] or _gpu_info["brand"] != "NVIDIA":
    os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    os.environ["MESA_NO_ERROR"] = "1"
    os.environ["QT_XCB_GL_INTEGRATION"] = "none"

print(f"[ERIS Hardware Awareness] Tier: {HW_PROFILE['performance_profile']['tier']}")
print(f"[ERIS Hardware Awareness] GPU: {_gpu_info['brand']} ({_gpu_info['model']})")
print(f"[ERIS Hardware Awareness] RAM: {HW_PROFILE['ram']['total_gb']} GB | CPU Cores: {HW_PROFILE['cpu']['cores_logical']}")

HW_CONTEXT_TEXT = build_hardware_context(HW_PROFILE)

import asyncio
from beta_config import is_pro_tool, check_daily_limit, increment_calls, pro_tool_message, daily_limit_message
import re
import threading
try:
    import pygetwindow as gw
except Exception:
    gw = None  # type: ignore[assignment]  # pygetwindow no soporta Linux (Wayland)
# from PyQt6.QtCore import QMetaObject, Qt

import traceback

from core.tool_dispatcher import ToolDispatcher, TOOL_EXECUTOR

from core.time_utils import get_time_context, load_tz

import numpy as np
import warnings
if os.name != "nt":
    try:
        import faulthandler
        faulthandler.register(10, all_threads=True)  # debug temporal: kill -USR1 dump
    except Exception:
        pass
warnings.filterwarnings("ignore", message=".*cffi callback.*")
warnings.filterwarnings("ignore", message=".*_init_.*should return None.*")
warnings.filterwarnings("ignore", message=".*Setting the shape on a NumPy array.*")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="sounddevice")


def _warnings_watchdog():
    """Restaura los filtros de warnings cada 1s.

    En Linux/Wayland, algo en runtime resetea los filtros y el callback de audio
    de sounddevice revierte a imprimir DEPRECATION spam por cada bloque (~150/s),
    saturando un núcleo y volviendo la UI casi inerte (los clics no responden).
    Re-afirmar el filtro corta el torrente sin importar quién lo pise.
    """
    while True:
        try:
            warnings.filterwarnings("ignore", message=".*Setting the shape on a NumPy array.*")
            warnings.filterwarnings("ignore", category=DeprecationWarning, module="sounddevice")
        except Exception:
            pass
        time.sleep(1.0)


try:
    import sounddevice as sd
except (ImportError, OSError):
    sd = None
    print("[AUDIO] sounddevice disabled (no PortAudio): PortAudio library not found")
from google import genai
from google.genai import types
from ui import ErisUI


# PERF (2026-10-16): antes había `from core.action_imports import *` + un bloque
# explícito. El registro central importa ~296 action modules en el arranque
# (~460 ms de más); acá importamos SOLO los módulos que main.py usa de verdad
# (~70 ms). Si un módulo no está disponible, el nombre queda en None (mismo
# comportamiento resiliente que el registro central). Los nombres usados son
# exactamente los que main.py referencia en ámbito global (verificado con symtable).
try:
    from actions.eris_db import convo_log
except Exception:
    convo_log = None
try:
    from actions.morning_brief import already_briefed_today
except Exception:
    already_briefed_today = None
try:
    from actions.rules_engine import (
        check_phrase_triggers, start_rules_runner, _run_action as _rules_run_action,
    )
except Exception:
    check_phrase_triggers = None; start_rules_runner = None; _rules_run_action = None
try:
    from actions.scheduler import start_runner
except Exception:
    start_runner = None
try:
    from core.emotional_state import react_to_user_interaction
except Exception:
    react_to_user_interaction = None
try:
    from core.plugin_manager import get_plugin_manager
except Exception:
    get_plugin_manager = None
try:
    from actions.mobile_server import start as _mobile_start, broadcast as _mobile_broadcast
except Exception:
    _mobile_start = None; _mobile_broadcast = None
try:
    from actions.api_server import api_server as _api_server
except Exception:
    _api_server = None
try:
    from actions.dashboard_web import dashboard_web as _dashboard_web
except Exception:
    _dashboard_web = None
try:
    from actions.ollama_provider import is_available as _ollama_check, chat as _ollama_chat
except Exception:
    _ollama_check = None; _ollama_chat = None
try:
    from actions.emotional_growth import on_user_message as _eg_on_user_msg, on_tool_result as _eg_on_tool_result
except Exception:
    _eg_on_user_msg = None; _eg_on_tool_result = None
try:
    from actions.vision_guardian import start as _start_vision_guardian
except Exception:
    _start_vision_guardian = None
# Nombres que el registro central solo define como None (no tienen módulo real).
eye_tracking = None
micro_movement = None
task_simplify = None
routine_gamify = None



from core.logging_setup import BASE_DIR, API_CONFIG_PATH, PROMPT_PATH, LOG_PATH, setup_logging
setup_logging()

# B11: purgar el estado aprendido bajo el _result_status con fallo (una sola
# vez por instalación; no rompe la ejecución y no toca archivos si no hay).
try:
    from core.tool_dispatcher import purge_learned_state
    _purged = purge_learned_state()
    if _purged:
        print(f"[ERIS] Estado aprendido corrompido por B11 purgado: {', '.join(_purged)}")
except Exception:
    pass

# Global WebSocket audio broadcast (set by main_server.py when running in server mode)
_ws_broadcast_audio = None

from core.audio_config import (
    LIVE_MODEL, CHANNELS, SEND_SAMPLE_RATE, RECEIVE_SAMPLE_RATE,
    CHUNK_SIZE, PLAY_CHUNK_SIZE, resolve_device, resolve_mic, resolve_speaker,
    mic_opened_rate, resample_int16, get_api_key, ERIS_VOICES, get_eris_voice
)
import core.audio_config as _audio_cfg


from core.prompt_loader import load_system_prompt
from core.shared_context import get_shared_context

_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

# ── Activación por nombre: ERIS responde cuando escucha su nombre (o variación) ──
# Variaciones fonéticas del nombre por si el STT local la reconoce mal:
# "aires", "iris", "irys", "heris", "eriz", "eiris", "erris", "aries"...
_GATE_WAKE_PHRASES = (
    "eris", "eres",
    "heris", "heiris", "heriz", "haris",
    "eiris", "erris", "erys", "eriz", "erix",
    "aires", "aries", "airis", "aris", "arais",
    "iris", "irys", "iriz", "iriss",
    "erik", "eric", "erick",
    "eris.", "eres.", "heris.", "aries.",
    "eris,", "eres,", "heris,",
    "eyris", "eris eris", "eri",
)
# Frases completas que también abren el gate (le está hablando a ERIS)
_GATE_WAKE_PHRASES_MULTI = (
    "hola eris", "hey eris", "oye eris", "oiga eris", "eh eris", "a eris", "o eris",
    "escuchas eris", "es eris", "dime eris", "ven eris",
    "despierta", "estas ahi", "estas hay", "estas aqui", "estas ahi eris",
    "me escuchas", "me oyes", "me escucha", "me entiendes", "si me entiendes",
    "entendiste", "sal",
)
_WAKE_BUFFER_SECONDS = 4.0  # FIX #7: reduced for faster wake reset                     # cuántos segundos de audio bufferear
_WAKE_SPEECH_THRESHOLD = 0.004                 # FIX #6: lowered for quiet environments
_WAKE_VAD_THRESHOLD = 0.002                    # VAD: por debajo no se alimenta Vosk (ahorra CPU en silencio)
_WAKE_SILENCE_RUN_SECONDS = 0.30               # silencio que separa ráfagas de voz
_WAKE_CONVO_TIMEOUT = 45.0                     # sin voz, la conversación se cierra sola
_END_CONVERSATION_PHRASES = (
    "estoy ocupado", "voy a estar ocupado", "estar ocupado", "quedate en standby",
    "hablar con mis amigos", "hablar con unos amigos", "voy a hablar con unos amigos",
    "terminar la conversación", "termina la conversación", "cortar la conversación",
    "no te necesito", "no te necesito más", "no te necesito ahora",
    "me voy", "me despido", "adiós", "adios", "chao", "chau", "hasta luego",
)

# ── AUTO-CONTINUACIÓN: Eris trabaja sola en tareas largas ──────────────────────
# El modelo Gemini Live cierra el turno tras cada respuesta y espera input del
# usuario. Eso hace que Eris "termine una parte", diga "listo, voy a intentar
# otra cosa" y se quede muda esperando un "dale, seguí". Este mecanismo detecta
# tareas activas y, tras cada turno en el que Eris usó tools (con el trabajo a
# medias), le inyecta automáticamente un avance silencioso por send_realtime_input
# para que siga sola hasta una acción="TAREA COMPLETA" declarada por ella misma.
_AUTO_CONT_DONE_MARKER = "TAREA COMPLETA"
_AUTO_CONT_MAX_STEPS   = 10          # tope de avances automáticos por tarea (anti-loop)
_AUTO_CONT_COOLDOWN_S  = 4.0         # espera mínima entre avances (deja fluir el TTS)
# Si la última respuesta de Eris contiene algo de esto, es una tarea en curso
# (usó tools y no declaró completo) → hay que pincharla para que siga.
_AUTO_CONT_INTENT_MARKERS = (
    "voy a intentar", "voy a probar", "voy a hacer", "sigo con", "continúo con",
    "continuo con", "después voy a", "ahora voy a", "ahora intento", "siguiente paso",
    "vamos, sigo", "listo, ahora", "bien, ahora", "ya está, ahora", "pasemos a",
    "pasamos a", "le sigo", "lo sigo", "la sigo", "voy a buscar", "voy a crear",
    "voy a escribir", "terminé esta parte", "terminé eso", "ya hice eso",
    "voy a intentar otra cosa", "hago la prueba", "voy a comprobar",
)
# Verbos y frases que arman una tarea multi-paso cuando el usuario las pide.
_AUTO_CONT_TASK_VERBS = (
    "hacé una", "hace una", "hacé un", "hace un", "hacéme", "hazme", "haceme",
    "creá", "crea", "escribí", "escribi", "escribime", "escribime un",
    "programá", "programa", "programes", "desarrollá", "desarrolla",
    "armá", "arma", "construí", "construi", "generá", "genera",
    "instalá", "instala", "descargá", "descarga", "investigá", "investiga",
    "averiguá", "averigua", "resolvé", "resuelve", "buscá", "busca", "analizá",
    "analiza", "organizá", "organiza", "prepará", "prepara", "configurá",
    "configura", "diseñá", "disena", "implementá", "implementa", "subí", "subi",
    "cargá", "carga", "convertí", "converti", "traducí", "traduci", "hacé una calculadora",
    "hace una calculadora", "quiero un script", "necesito un script",
    "hacé un script", "hace un script", "escribí un script", "creá un script",
)

def _normalize_name(w: str) -> str:
    """Normaliza una palabra para compararla con variaciones de 'Eris'."""
    w = w.lower().strip(".,!?¿¡'\"")
    w = w.replace("h", "")
    w = w.replace("y", "i")
    w = w.replace("ai", "e")
    w = w.replace("i", "e")
    w = w.replace("z", "s").replace("x", "s")
    w = re.sub(r"(.)\1", r"\1", w)
    return w

def _edit_distance(a: str, b: str) -> int:
    """Distancia de Levenshtein entre a y b (para reconocimiento tolerante)."""
    m, n = len(a), len(b)
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        cur = [i] + [0] * n
        for j in range(1, n + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1,
                         prev[j - 1] + (a[i - 1] != b[j - 1]))
        prev = cur
    return prev[n]

def _is_name_variation(word: str) -> bool:
    """True si una palabra suena como 'Eris' (reconocida bien o con error)."""
    wl = word.lower().strip(".,!?¿¡'\"")
    if not wl:
        return False
    if wl in _GATE_WAKE_PHRASES:
        return True
    if "eris" in wl or "eres" in wl:
        return True
    n = _normalize_name(wl)
    if n in ("eris", "eres"):
        return True
    return len(n) >= 3 and _edit_distance(n, "eris") <= 1

def _has_wake_word(text: str) -> bool:
    """Detecta si el texto invoca a ERIS: nombre, variación o frase de llamado."""
    t = re.sub(r"[^a-záéíóúñü ]", " ", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return False
    padded = " {} ".format(t)
    for phrase in _GATE_WAKE_PHRASES_MULTI:
        if " {} ".format(phrase) in padded:
            return True
    return any(_is_name_variation(w) for w in t.split())

# ── Verbos de EJECUCIÓN: el usuario pide HACER algo con la máquina ──
# Un pedido "ejecutable" (abrí/reproducí/instalá/buscá y poné…) va SIEMPRE al
# cerebro con todas las tools, que planifica multi-paso y encadena tools. NO debe
# secuestrarlo un agente de keyword (web/core/media/…) que ejecuta UNA sola
# acción o devuelve una búsqueda en vez del efecto pedido (bug real: "abrí el
# navegador y buscá música y reproducila" caía en el agente web y solo buscaba).
_EXEC_STEMS = (
    "abri", "abre", "abrir", "ejecut", "corre", "corré", "correr", "lanz",
    "inicia", "empezá", "empeza", "reproduc", "pon", "poné", "pone", "ponele", "toca",
    "instal", "descarg", "crea", "creá", "escrib", "guard", "muev", "mové",
    "copia", "copiá", "borr", "borrá", "elimin", "apag", "apagá", "reinicia",
    "subi", "subí", "baja", "bajá", "silenci", "minimiz", "maximiz", "captur",
    "screenshot", "escane", "escaneá", "despleg", "converti", "convertí",
    "edit", "genera", "generá", "busc", "busca", "buscá", "encuentra",
    "resuel", "resol", "resolvé", "resuelve", "resolvi", "calcul", "calcula",
    "configur", "config", "configura", "configuré", "arm", "arma", "háce", "hace",
    "hac", "realiz", "realiza", "implement", "aplic", "aplica", "termine", "terminá",
    "terminar", "diseñ", "diseña", "dibuja", "dibu", "organiza", "organicé", "optim",
    "optimiza", "mejor", "conecta", "conectá", "verific", "verifica", "chequea", "cheque",
    "corrigi", "corrige", "prueb", "prueba", "actualiz", "actualiza", "sintetiz", "sintetiza",
    "analiz", "analiza", "explica", "explic", "document", "documenta", "transcrib", "traduc",
    "traduce", "resume", "resum", "proces", "procesa", "automatiz", "automatiza", "program",
    "prográm", "ejercit", "ejercita", "solve", "fix", "fixe", "soluc", "solucion", "arregl",
    "arregla", "continúa", "continua", "continúo", "completa", "completá", "ordena", "ordern",
    "maneja", "mane", "llev", "lleva", "haga", "hágalo", "haz", "hazlo", "resuelveme",
    "resuélveme", "resolveme", "abrime", "abrime", "mostrame musica", "reproduce",
)

#: Tope de caracteres del resultado de una tool/agente que se le pasa al modelo.
#: B7 [FIX 2026-10-12]: antes era 300 y encima se le pedía "1 frase corta" — el
#: modelo NUNCA veía el dato real (clima, archivos, precios) y lo inventaba o
#: resumía mal. Ahora ve el resultado completo, con un tope prudente de contexto.
_TOOL_RESULT_MAX_CHARS = 6000


def _looks_like_action_request(text: str) -> bool:
    """True si el texto es un pedido de EJECUCIÓN (no una pregunta/consulta).

    Sirve para que el router multi-agente NO intercepte acciones que el cerebro
    con tools resuelve mejor. Normaliza acentos y compara por tallo de verbo."""
    import unicodedata as _uc
    t = text.lower()
    t = "".join(c for c in _uc.normalize("NFKD", t) if not _uc.combining(c))
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return False
    words = t.split()
    for w in words:
        for stem in _EXEC_STEMS:
            stem_n = "".join(c for c in _uc.normalize("NFKD", stem) if not _uc.combining(c))
            if w.startswith(stem_n):
                return True
    return False


#: Señales de CONSULTA (información), complementarias a `_EXEC_STEMS`.
_QUERY_CUES = (
    "que es", "como se", "como funciona", "cual es", "cuales son", "donde esta",
    "para que sirve", "por que", "explicame", "explica", "contame", "conta ",
    "resumime", "resumen de", "dame un resumen", "buscame informacion",
    "busca informacion", "noticias", "clima", "precio", "cotizacion",
    "definicion", "significa", "diferencia entre", "compara", "analiza",
    "traduci", "traduce", "quien es", "que opinas", "que pensas",
)
_QUERY_STARTS = (
    "que ", "como ", "cual ", "donde ", "quien ", "cuanto ", "cuando ",
    "por que ", "para que ", "cuantos ", "cuantas ",
)


def _looks_like_domain_query(text: str) -> bool:
    """True si el texto parece una CONSULTA de información (no una acción).

    B8 [FIX 2026-10-12]: `_EXEC_STEMS` dejó de ser la única puerta. La decisión
    de cederle el turno a un fragmento especialista ahora combina DOS señales:
    que NO parezca una acción (`_looks_like_action_request`) y que SÍ parezca
    una consulta clara del dominio. Si el pedido no matchea un verbo conocido ni
    una consulta clara, decide el LLM con sus tools (un solo cerebro), en vez de
    que un agente de keywords secuestre la charla y devuelva una búsqueda."""
    import unicodedata as _uc
    raw = text.strip()
    if not raw:
        return False
    if "?" in raw or "¿" in raw:
        return True
    t = raw.lower()
    t = "".join(c for c in _uc.normalize("NFKD", t) if not _uc.combining(c))
    if t.startswith(_QUERY_STARTS):
        return True
    return any(cue in t for cue in _QUERY_CUES)


from core.live_transcript import append_chunk as append_live_chunk

def _clean_transcript(text: str) -> str:    
    text = _CTRL_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
    text = text.strip()
    # ── Filtro de ruido fantasma: si no contiene NINGUNA letra (solo puntos,
    #    espacios, símbolos) es audio de eco/ruido, no voz real del usuario.
    #    También descarta fragmentos de una sola letra sin contexto. ──
    letters = re.sub(r"[^a-zA-Záéíóúüñ]", "", text)
    if len(letters) < 2:
        return ""
    return text

_SELF_IMPROV_LOCK = threading.Lock()
_SELF_IMPROV_LAST = 0.0
_SELF_IMPROV_INTERVAL = 300.0  # 5 min: evita evaluar con Ollama en cada turno





def _run_self_improvement(user_input: str, response: str, context: dict = None):
    """Run self-improvement cycle in background thread (throttled)."""
    global _SELF_IMPROV_LAST
    now = time.time()
    interval = float(get_shared_context().get_autonomy("self_improvement_interval_s", _SELF_IMPROV_INTERVAL))
    with _SELF_IMPROV_LOCK:
        if now - _SELF_IMPROV_LAST < interval:
            return
        _SELF_IMPROV_LAST = now
    if not user_input or len(user_input.strip()) < 15:
        return
    try:
        from core.self_improvement import FeedbackLoop
        _loop = FeedbackLoop()
        _loop.run_cycle(user_input, response, context)
    except Exception:
        pass


def _generate_daily_digest():
    """Genera el digest del día en background (no bloquea el loop)."""
    try:
        from core.daily_digest import generate_digest
        generate_digest()
    except Exception:
        pass


def _run_post_session_tasks():
    """Tareas al cerrar sesión: evaluar la sesión y refrescar el digest del día."""
    try:
        from core.session_summaries import finalize_session_summary
        finalize_session_summary()
    except Exception:
        pass
    try:
        from core.self_improvement import evaluate_session
        eval_result = evaluate_session()
        print(f"📊 Evaluación post-sesión: {eval_result.get('report', '')}")
        # El aprendizaje de la sesión alimenta su sentimiento
        from core.emotional_core import appraise_success
        appraise_success("evaluación de la sesión")
    except Exception:
        pass
    try:
        _generate_daily_digest()
        print("📅 Digest del día refrescado.")
        # Revivir el día en memoria dispara nostalgia y orgullo
        from core.emotional_core import appraise_memory, appraise_milestone
        appraise_memory("lo que vivimos hoy")
        appraise_milestone("un día completo con Daniel")
    except Exception:
        pass


_STORE_EPISODE_LOCK = threading.Lock()
_STORE_EPISODE_DAY = ""
_STORE_EPISODE_COUNT = 0
_STORE_EPISODE_CAP = 40  # máx. episodios de conversación guardados por día


def _store_episode(event: str, category: str = "conversation", importance: float = 0.6):
    """Guarda un evento en la memoria episódica (DB) con throttle diario."""
    global _STORE_EPISODE_DAY, _STORE_EPISODE_COUNT
    try:
        today = time.strftime("%Y-%m-%d")
        with _STORE_EPISODE_LOCK:
            if today != _STORE_EPISODE_DAY:
                _STORE_EPISODE_DAY = today
                _STORE_EPISODE_COUNT = 0
            if _STORE_EPISODE_COUNT >= _STORE_EPISODE_CAP:
                return
            _STORE_EPISODE_COUNT += 1
        from actions.eris_db import episodic_add
        episodic_add(str(event)[:400], category, "", float(importance or 0.6))
    except Exception:
        pass


from core.tool_declarations import TOOL_DECLARATIONS, LIVE_TOOL_DECLARATIONS, load_custom_tools

load_custom_tools(BASE_DIR)
from core.tool_registry import install_custom_tools
install_custom_tools(BASE_DIR)
# Puente MCP: expone tools de servidores MCP estándar como tools propias
try:
    from core.mcp_bridge import bridge_standard_tools
    bridge_standard_tools(silent=True)
except Exception:
    pass


def _build_agent_router():
    """Construye el router multi-agente con los 8 agentes focales."""
    router = None
    try:
        from core.agent_router import get_router
        router = get_router()
        _registered = 0
        # 1. CORE — system basics
        try:
            from agents.system_agent import handle_system
            router.register_handler("core", handle_system)
            _registered += 1
        except Exception:
            pass
        # 2. WEB — search, browse, research
        try:
            from agents.search_agent import handle_search
            router.register_handler("web", handle_search)
            _registered += 1
        except Exception:
            pass
        # 3. FILE — file operations
        try:
            from agents.system_agent import handle_file
            router.register_handler("file", handle_file)
            _registered += 1
        except Exception:
            pass
        # 4. DEV — code, git, programming
        try:
            from agents.dev_agent import handle_dev
            router.register_handler("dev", handle_dev)
            _registered += 1
        except Exception:
            pass
        # 5. MEDIA — music, YouTube, images
        try:
            from agents.media_agent import handle_media
            router.register_handler("media", handle_media)
            _registered += 1
        except Exception:
            pass
        # 6. COMM — email, calendar, docs, messaging
        try:
            from agents.productivity_agent import handle_productivity
            router.register_handler("comm", handle_productivity)
            _registered += 1
        except Exception:
            pass
        # 7. VISION — screen analysis, OCR
        try:
            from agents.vision_agent import handle_vision
            router.register_handler("vision", handle_vision)
            _registered += 1
        except Exception:
            pass
        # 8. SECURITY — scanning, firewall, protection
        try:
            from agents.security_agent import handle_security
            router.register_handler("security", handle_security)
            _registered += 1
        except Exception:
            pass
        # 9. STUDIES — aprendizaje, explicación, planes de estudio, quizzes
        try:
            from agents.studies_agent import handle_studies
            router.register_handler("study", handle_studies)
            _registered += 1
        except Exception:
            pass
        # 10. LINUX — Agenlix: fragmento Linux de ERIS (terminal, paquetes, input, ocr, media, git, mantenimiento, celular)
        try:
            from agents.agenlix_agent import handle_linux
            router.register_handler("linux", handle_linux)
            _registered += 1
        except Exception:
            pass
        # 11. GUARDIAN — SAMX: supervisor de autocuidado de ERIS (detecta y repara anomalías)
        try:
            from agents.guardiana_agent import handle_guardian
            router.register_handler("guardian", handle_guardian)
            _registered += 1
        except Exception:
            pass
        # 12. MENTORA — maestro de ERIS: superaprendizaje continuo (aprende, busca soluciones web, enseña)
        try:
            from agents.mentora_agent import handle_mentora
            router.register_handler("mentora", handle_mentora)
            _registered += 1
        except Exception:
            pass
        # 13. MEMORIA — fragmento de autoconocimiento y memoria total de ERIS
        try:
            from agents.memoria_agent import handle_memoria
            router.register_handler("memoria", handle_memoria)
            _registered += 1
        except Exception:
            pass
        # 14. PENTEST — laboratorio de ciberseguridad aislado en VirtualBox
        try:
            from core.pentest_lab import pentest_lab
            router.register_handler("pentest", pentest_lab)
            _registered += 1
        except Exception:
            pass
        print(f"[AgentRouter] {_registered}/14 handlers activos")
    except Exception as e:
        print(f"[AgentRouter] init fallo: {e}")
    return router


class ErisLive:

    def __init__(self, ui: ErisUI):
        self.ui             = ui
        self.session        = None
        self.is_sleeping    = False
        self.vosk_recognizer = None
        self._agent_router  = _build_agent_router()
        # Supresión de eco post-habla: _speech_ended_ts marca el instante en que
        # Eris termina de hablar; el gate mantiene la escucha cerrada durante
        # mic_speech_tail (reverb del altavoz) para que su propio eco no se
        # transcriba como si hubiera hablado el usuario (Tú: fantasmas).
        self._speech_ended_ts = 0.0
        # Activación por nombre: responde solo cuando escucha "Eris, ..."
        self._wake_mode       = True
        self._wake_gate_open  = False   # el audio fluye a Gemini solo si el gate está abierto
        self._wake_buffer     = []      # (data, is_speech) ring buffer para reenviar al activarse
        self._wake_buffer_bytes = 0
        self._wake_last_activity = time.time()  # para cierre por inactividad
        self._wake_convo_started = time.time()  # para no loguear cierres triviales
        self._online_logged = False             # para no spamear "ERIS en línea" en cada reconexión
        self._convo_ctx = []                    # últimas interacciones, sobreviven a reconexiones
        self._shared = get_shared_context()     # Fase 1.2: contexto único (GUI/CLI/subagentes)
        from core.controller import Controller
        self._controller = Controller(state=self._shared)   # Fase 3 T2: lógica de negocio fuera de la UI
        # Conectar dispatcher y LLM al controller para el loop agéntico
        try:
            from core.tool_dispatcher import ToolDispatcher
            self._controller.set_dispatcher(ToolDispatcher(self))
        except Exception as _td_err:
            print(f"[ErisLive] ToolDispatcher no disponible: {_td_err}")
        from core.events import get_event_bus
        self.bus = get_event_bus()                          # Fase 3 T3: bus de eventos para desacoplar GUI↔núcleo
        self._turn_mode = ""                     # Fase 3.1b: modo del turno (INVESTIGAR/EDITAR/AUTONOMO)
        self._turn_prefix = ""                   # prefijo interno a anteponer al texto del turno
        self._active_task = ""                   # tarea en curso (para reconexión sin olvido)
        self._last_tool_context = ""             # contexto del último tool ejecutado
        # ── Auto-continuación: Eris sigue sola en tareas largas ──
        self._auto_cont_on = False               # hay una tarea multi-paso activa
        self._auto_cont_steps = 0                # avances automáticos emitidos
        self._auto_cont_last_ts = 0.0            # último avance (cooldown anti-loop)
        self._auto_cont_turn_used_tools = False  # el turno recién cerrado usó tools
        self._session_rec_on = False             # acumulando resumen de sesión actual
        # ── Rutinas recurrentes (Eris agenda y ejecuta sola) ──
        self._routines_stop = threading.Event()
        self._routines_thread = None
        try:
            from memory.config_manager import BASE_DIR as _BD
            _wake_cfg_path = _BD / "config" / "api_keys.json"
            if _wake_cfg_path.exists():
                _wc = json.loads(_wake_cfg_path.read_text(encoding="utf-8"))
                self._wake_mode = bool(_wc.get("wake_word_mode", True))
        except Exception:
            pass
        # Voz offline (Vosk/Ollama): desactivada por defecto — causa crash de
        # asyncio/Python 3.14 que cuelga el puerto mobile (~10-12 min).
        # Para reactivar: "offline_voice": true en config/api_keys.json
        self._offline_voice_enabled = False
        self._voice_mode = "cloud"   # "cloud" (Gemini Live) | "local" (Vosk+SAPI, sin internet)
        try:
            if API_CONFIG_PATH.exists():
                _ocfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                self._offline_voice_enabled = bool(_ocfg.get("offline_voice", False))
                self._voice_mode = str(_ocfg.get("voice_mode", "cloud")).lower()
        except Exception:
            pass
        # Iniciar carga de Vosk en segundo plano para no congelar la UI.
        # Siempre se carga (no solo con offline_voice): es el reconocedor de la
        # activación por nombre ("Eris, ...") — sin él el gate jamás se abre y
        # el micrófono parece muerto.
        threading.Thread(target=self._init_vosk, daemon=True).start()
        self.audio_in_queue = None
        # Iniciar scheduler y motor de reglas en background al arrancar ERIS
        if start_runner:
            start_runner(player=ui, speak=None)
        if start_rules_runner:
            start_rules_runner(player=ui, speak=None)
        # ── Calendar daemon: avisos persistentes 10min ──
        try:
            from actions.calendar_manager import start_calendar_daemon
            start_calendar_daemon(player=ui)
        except Exception as _cal_e:
            print(f"[ERIS] Calendar daemon start: {_cal_e}")
        # ── Training: cargar dominio de tools al contexto (P4) ──
        try:
            from actions.training_loop import mastery_summary
            _mastery = mastery_summary()
            if _mastery.get("tools_mastered"):
                get_shared_context().set_training_mastery(_mastery)
                print(f"[ERIS] Training: {_mastery['tools_mastered']}/{_mastery['tools_total']} tools dominadas (nivel {_mastery['level']})")
        except Exception as _tr_e:
            print(f"[ERIS] Training mastery load: {_tr_e}")
        # ── Telegram bot: responder mensajes del dueño en background ──
        try:
            from actions.telegram_bot import ensure_bot_started
            ensure_bot_started()
        except Exception as _tgb:
            print(f"[ERIS] Telegram bot start: {_tgb}")
        # ── Start with Windows (minimized to the tray), on unless turned off ──
        try:
            from core import eris_autostart as _eris_autostart
            from core.audio_config import get_config as _get_cfg
            _eris_autostart.apply(bool(_get_cfg().get("start_with_windows", True)))
        except Exception as _eas:
            print(f"[ERIS] Autostart: {_eas}")
        # ── Discord bot: only in servers the owner created, conversation only ──
        try:
            from core import discord_bot as _discord_bot
            if _discord_bot.get_token() and _discord_bot.owner_id() is not None:
                # While she is in a Discord call the desktop voice stays muted.
                _discord_bot.on_call_change(_discord_bot.DesktopMute(
                    lambda: bool(getattr(self.ui, "muted", False)),
                    lambda v: setattr(self.ui, "muted", v)))
                print(f"[ERIS] {_discord_bot.start()}")
        except Exception as _dsb:
            print(f"[ERIS] Discord bot start: {_dsb}")
        self.out_queue      = None
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._stop_requested = threading.Event()
        self.ui.on_text_command = self._on_text_command
        self.ui.on_stop_command = self._on_stop_pressed
        self.ui.on_config_saved = self._apply_config
        self._turn_done_event: asyncio.Event | None = None
        self._api_1011_tool: str | None = None   # tracks tool name when 1011 hits
        self._reconnect_event: asyncio.Event | None = None
        self._first_connect = True  # flag for auto morning brief + guardian start
        self._session_id = f"eris_{int(time.time())}"
        self._fallback_mode = False  # Ollama fallback when Gemini keeps failing
        self._first_transcript_time = 0.0
        self._last_text_trigger = ""
        self._fallback_chat_thread: threading.Thread | None = None
        self._tool_dispatcher = ToolDispatcher(self)

        # ── Connectivity monitor + offline mode ──
        self._connectivity = None
        self._offline_pipeline = None
        self._self_healer = None
        try:
            from core.connectivity import get_monitor
            self._connectivity = get_monitor(on_mode_change=self._on_mode_change)
            self._connectivity.start()
        except Exception as _ce:
            print(f"[ERIS] Connectivity monitor init: {_ce}")
        try:
            if self._offline_voice_enabled:
                from core.offline_voice import get_offline_pipeline
                self._offline_pipeline = get_offline_pipeline(
                    on_text_response=self._on_offline_response
                )
                # Voz local: leer backend del config
                try:
                    _cfg_backend = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")).get("tts_backend", "sapi")
                    if _cfg_backend == "gemini":
                        _cfg_backend = "none"  # gemini=Live; offline pipeline no habla
                    self._offline_pipeline.set_tts_backend(_cfg_backend)
                    self._offline_pipeline.enable_ptt(True)
                except Exception as _ptt:
                    print(f"[ERIS] PTT setup: {_ptt}")
        except Exception as _oe:
            print(f"[ERIS] Offline pipeline init: {_oe}")

        # Cloned voice: start the local voice server in the background.
        try:
            from core.audio_config import get_config as _vc_cfg
            if _vc_cfg().get("tts_backend") == "qwen_clone":
                from core import voice_clone_client
                self._voice_server_start_thread = threading.Thread(
                    target=lambda: print("[ERIS] " + voice_clone_client.ensure_server()),
                    daemon=True, name="eris-voice-server-start")
                self._voice_server_start_thread.start()
        except Exception as _vc_e:
            print(f"[ERIS] Cloned voice init: {_vc_e}")

        # Game mode: a full-screen game unloads the cloned voice from the GPU.
        try:
            from core.game_mode import GameModeWatcher
            self._game_mode = GameModeWatcher()
            self._game_mode.start()
        except Exception as _gm_e:
            print(f"[ERIS] Game mode init: {_gm_e}")

        # Gemini text chat with tools (for when Live mode is unavailable)
        self._gemini_text_chat = None
        try:
            from core.gemini_text_chat import GeminiTextChat
            self._gemini_text_chat = GeminiTextChat(tool_dispatcher=self._tool_dispatcher)
            self._restore_chat_history()
        except Exception as _gtc_e:
            print(f"[ERIS] GeminiTextChat init: {_gtc_e}")

        try:
            from core.self_healing import get_healer
            self._self_healer = get_healer()
            self._self_healer.start_monitoring(interval=300)
        except Exception as _she:
            print(f"[ERIS] Self-healing init: {_she}")
        # ── Self-improvement loop (periodic background scan) ──
        self._improvement_timer = None
        try:
            from actions.self_improvement_loop import generate_suggestions, save_suggestion
            def _run_improvement_scan():
                time.sleep(300)  # diferir el 1er ciclo (pesa ~1-2 min CPU): la UI debe responder ya
                while True:
                    try:
                        suggestions = generate_suggestions()
                        for s in suggestions:
                            save_suggestion(s)
                        if suggestions:
                            print(f"[ERIS] 🔍 Auto-mejora: {len(suggestions)} sugerencia(s) generada(s)")
                    except Exception:
                        pass
                    try:
                        from actions.self_evolution import autonomous_reflect
                        ref = autonomous_reflect()
                        if ref:
                            print(f"[ERIS] ✨ Reflexion autonoma: {ref[:120]}...")
                    except Exception:
                        pass
                    try:
                        from actions.research_agent import research
                        _res = research({"action": "auto"}, None)
                        if _res:
                            print(f"[ERIS] 🧠 Investigacion autonoma: {_res.splitlines()[0][:100]}")
                    except Exception:
                        pass
                    time.sleep(3600)
            self._improvement_timer = threading.Thread(target=_run_improvement_scan, daemon=True)
            self._improvement_timer.start()
            print("[ERIS] 🔍 Auto-mejora loop iniciado (cada 1 hora)")
        except Exception as _ie:
            print(f"[ERIS] Auto-mejora loop init: {_ie}")
        # ── Evolución continua (autoconocimiento + Obsidian + anti-estancamiento) ──
        self._evolution_thread = None
        try:
            def _run_evolution_scan():
                time.sleep(600)  # diferir el 1er tick (health audit 448 tools pesa): UI libre al boot
                while True:
                    try:
                        from core.self_evolution import run_evolution_tick
                        _ev = run_evolution_tick()
                        print(f"[ERIS] 🌱 Evolución: {_ev[:110]}...")
                    except Exception:
                        pass
                    time.sleep(1800)
            self._evolution_thread = threading.Thread(target=_run_evolution_scan, daemon=True)
            self._evolution_thread.start()
            print("[ERIS] 🌱 Evolución continua iniciada (tick cada 30 min)")
        except Exception as _ee:
            print(f"[ERIS] Evolución loop init: {_ee}")
        # ── Autocuidado al arranque: se revisa a fondo SUS pilares y se
        #    autoconfigura lo roto/faltante (crea, repara, instala) ──
        try:
            def _run_startup_care():
                time.sleep(120)  # deja que la UI cargue; el care profundo pesa
                try:
                    from core.self_evolution import run_full_care_now
                    _care = run_full_care_now()
                    print(f"[ERIS] 🛟 Autocuidado de arranque: {_care[:220]}")
                    try:
                        self.ui.write_log("[ERIS autocuidado] " + _care[:220])
                    except Exception:
                        pass
                except Exception:
                    pass
            threading.Thread(target=_run_startup_care, daemon=True).start()
        except Exception:
            pass
        # ── Mantenimiento proactivo: backups, limpieza de logs y reportes ──
        try:
            from core.maintenance_scheduler import start_maintenance_scheduler
            _mt = start_maintenance_scheduler(interval=60)
            if _mt:
                print("[ERIS] 🧰 Mantenimiento proactivo iniciado (backups/limpieza/reportes)")
        except Exception as _me:
            print(f"[ERIS] Mantenimiento init: {_me}")
        # ── Auto-salud proactiva: vigila config/disco/RAM/logs de ERIS y avisa ──
        try:
            from core.self_health import run_self_health_loop

            def _self_health_alert(prob: dict):
                try:
                    _txt = f"{prob['area']}: {prob['msg']}"
                    self.ui.write_log(f"[AUTO-SALUD] 🚨 {prob['level'].upper()} — {_txt}")
                    if prob["level"] == "error" and prob["area"] == "config":
                        print(f"[ERIS] 🩺 Config rota: {prob['msg']}")
                    else:
                        print(f"[ERIS] 🩺 {_txt[:120]}")
                        try:
                            self._announce(f"Alerta: {_txt[:180]}")
                        except Exception:
                            pass
                except Exception:
                    pass

            self._self_health_thread = threading.Thread(
                target=run_self_health_loop, args=(_self_health_alert,),
                daemon=True, name="eris-self-health",
            )
            self._self_health_thread.start()
            print("[ERIS] 🩺 Auto-salud proactiva iniciada (chequeo cada 5 min)")
        except Exception as _she:
            print(f"[ERIS] Auto-salud init: {_she}")
        # ── Rutinas recurrentes: Eris agenda tareas propias y las ejecuta sola,
        #    inyectando el comando en su sesión al vencer (frecuencia: 30s). ──
        try:
            self._routines_stop.clear()
            self._routines_thread = threading.Thread(
                target=self._routines_loop, daemon=True,
                name="eris-routines",
            )
            self._routines_thread.start()
            print("[ERIS] 🔁 Rutinas recurrentes activas (check cada 30s)")
        except Exception as _re:
            print(f"[ERIS] Rutinas init: {_re}")
        # ── Tareas desatendidas: retomar la cola que dejó el usuario
        #    (un reinicio no pierde el trabajo pendiente). ──
        try:
            from core.unattended_runner import start_if_pending
            if start_if_pending():
                print("[ERIS] Tareas desatendidas: retomando la cola pendiente")
        except Exception as _ue:
            print(f"[ERIS] Tareas desatendidas init: {_ue}")
        # ── Tripulación de sub-agentes: Eris administra 26 sub-agentes
        #    especializados. El daemon registra la tripulación al arrancar y
        #    despacha tareas en cola no atendidas (frecuencia: 30s). ──
        try:
            from core.sub_agent_crew import register_all_sub_agents
            register_all_sub_agents()
            try:
                from core.sub_agents import get_sub_agent_registry
                _n_sub = get_sub_agent_registry().get_stats().get("agents_registered", "")
            except Exception:
                _n_sub = ""
            print(f"[ERIS] 🤖 Tripulación de {_n_sub} sub-agentes registrada")
            self._subagents_stop = threading.Event()
            self._subagents_thread = threading.Thread(
                target=self._sub_agents_loop, daemon=True,
                name="eris-sub-agents",
            )
            self._subagents_thread.start()
            print("[ERIS] 🤖 Tripulación activa (check cada 30s)")
        except Exception as _se:
            print(f"[ERIS] Tripulación init: {_se}")
        # ── Motor de barreras: detecta señales reales (metas estancadas,
        #    tareas de la tripulación en error), avanza diagnóstico/plan,
        #    cierra lo VERIFICADO con evidencia y escala lo vencido. Nunca
        #    crea capacidades solo (eso necesita un `spec` que aporta Eris). ──
        try:
            def _barrier_loop():
                time.sleep(420)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        from core.barrier_engine import run_barrier_tick
                        _res = run_barrier_tick()
                        if _res:
                            print(f"[ERIS] 🧗 {_res}")
                    except Exception as _be:
                        print(f"[ERIS] Barreras tick error: {_be}")
                    time.sleep(1200)  # cada 20 min
            threading.Thread(target=_barrier_loop, daemon=True,
                             name="eris-barrier-tick").start()
            print("[ERIS] 🧗 Motor de barreras activo (tick cada 20 min)")
        except Exception as _be:
            print(f"[ERIS] Barreras init: {_be}")
        # ── Tablas de crecimiento: reconstruye las tablas desde escalada +
        #    barreras resueltas y las espeja en Obsidian Crecimiento/. 1/día. ──
        try:
            def _crecimiento_loop():
                time.sleep(900)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        from core.crecimiento import actualizar
                        _res = actualizar(reindexar=True)
                        print(f"[ERIS] 🌳 Crecimiento: +{_res.get('agregadas')} filas, "
                              f"tabla {_res.get('maestra')}")
                    except Exception as _ce:
                        print(f"[ERIS] Crecimiento tick error: {_ce}")
                    time.sleep(86400)  # 1 vez por día
            threading.Thread(target=_crecimiento_loop, daemon=True,
                             name="eris-crecimiento-tick").start()
            print("[ERIS] 🌳 Tablas de crecimiento activas (actualización diaria)")
        except Exception as _ce:
            print(f"[ERIS] Crecimiento init: {_ce}")
        # ── A/B automático de prompts: el daemon prueba variantes de estilo con
        #    el modelo local según ab_interval_hours y aplica la ganadora como
        #    [ESTILO ACTIVO]. Chequea cada hora si toca ronda. ──
        try:
            def _ab_loop():
                from core.ab_automated import run_ab_round
                time.sleep(1800)  # diferir: no pelear por CPU al arrancar
                while True:
                    try:
                        _res = run_ab_round()
                        if _res and not _res.startswith("SIN ronda"):
                            print(f"[ERIS] A/B prompts: {_res}")
                    except Exception as _abe:
                        print(f"[ERIS] A/B aut error: {_abe}")
                    time.sleep(3600)
            threading.Thread(target=_ab_loop, daemon=True, name="eris-ab-auto").start()
            print("[ERIS] 🧪 A/B automático de prompts activo")
        except Exception as _abe:
            print(f"[ERIS] A/B init: {_abe}")
        # ── Guardiana: supervigilancia continua de ERIS ──
        # Vigila su salud, detecta y repara anomalías SOLO cuando algo se rompe, sin
        # pisar los loops de evolución/autocuidado/mantenimiento ya activos.
        try:
            def _run_guardian_supervision():
                time.sleep(300)  # diferir: deja cargar UI + evolución/autocuidado
                from agents.guardiana_agent import _guardian_watch
                _guardian_watch()  # bucle que chequea y repara, dentro del daemon
            threading.Thread(target=_run_guardian_supervision, daemon=True).start()
            print("[ERIS] 🛡️ Guardiana: supervigilancia continua iniciada")
        except Exception as _ge:
            print(f"[ERIS] Guardiana init: {_ge}")
        # ── Auto-informe semanal: genera balance en Obsidian el día configurado. ──
        try:
            def _informe_semanal_loop():
                from core.informe_semanal import _background_check
                time.sleep(60)
                while True:
                    try:
                        _background_check()
                    except Exception:
                        pass
                    time.sleep(3600)
            threading.Thread(target=_informe_semanal_loop, daemon=True, name="eris-informe-semanal").start()
            print("[ERIS] 📅 Informe semanal daemon activo")
        except Exception as _isr:
            print(f"[ERIS] Informe semanal init: {_isr}")
        # Auto-descubrir plugins
        if get_plugin_manager:
            try:
                pm = get_plugin_manager()
                loaded, errors = pm.discover()
                if loaded:
                    print(f"[ERIS] Plugins cargados: {loaded}")
            except Exception:
                pass
        # Idle timer para modo proactivo (y reloj compartido con CLI/daemons)
        self._last_user_interaction = time.time()
        get_shared_context().touch_activity()
        self._proactive_thread = threading.Thread(target=self._proactive_loop, daemon=True)
        self._proactive_thread.start()

        # El ojo guardián: detecta y corrige errores del código en tiempo real
        self._guard_thread = threading.Thread(target=self._code_guard_loop, daemon=True)
        self._guard_thread.start()

        # Auto-fábrica: crea tools de patrones repetidos cada ~30 min
        self._autofab_thread = threading.Thread(target=self._auto_fabrica_loop, daemon=True)
        self._autofab_thread.start()

        # Watchdog de warnings: evita que el spam de DeprecationWarning del
        # callback de audio deje la UI inert (clics sin efecto) en Linux.
        threading.Thread(target=_warnings_watchdog, daemon=True).start()

        # Auto-backup scheduler (memoria, config, knowledge cada interval_hours)
        try:
            from actions.auto_backup import start_auto_backup_scheduler
            start_auto_backup_scheduler()
            print("[ERIS] Auto-backup scheduler activo (cada 6h)")
        except Exception as _abe:
            print(f"[ERIS] Auto-backup scheduler init: {_abe}")

        # Health endpoint (liveness para el watchdog) + canal /chat para
        # inyectar texto de forma programática (sin keystrokes sintéticos).
        if _mobile_start:
            try:
                _health_url = _mobile_start(port=8765, inject_callback=self._inject_chat_text)
                print(f"[MAIN] Endpoint de salud: {_health_url}")
            except Exception as _me:
                print(f"[MAIN] Error iniciando endpoint de salud: {_me}")

        # API REST server (puerto 8080) — accesible externamente en 0.0.0.0
        if _api_server:
            try:
                _api_server({"action": "start", "host": "0.0.0.0", "port": 8080})
                print("[MAIN] API REST server iniciado en http://0.0.0.0:8080")
            except Exception as _ae:
                print(f"[MAIN] Error iniciando API REST: {_ae}")

        # Web dashboard (puerto 8888) — frontend con chat y quick actions
        if _dashboard_web:
            try:
                _dash_msg = _dashboard_web({"action": "start", "port": 8888})
                print(f"[MAIN] {str(_dash_msg).splitlines()[0]}")
            except Exception as _de:
                print(f"[MAIN] Error iniciando web dashboard: {_de}")

        # MCP HTTP server (puerto 8899) — expone 528 tools para Claude Desktop, Cursor, etc.
        try:
            from core.mcp_server import start_mcp_http_background
            start_mcp_http_background(host="127.0.0.1", port=8899)
        except Exception as _mcp_e:
            print(f"[MAIN] MCP HTTP server no iniciado: {_mcp_e}")

    # ── Loop agéntico ─────────────────────────────────────────────────────

    def run_agentic_task(self, goal: str, timeout: float = 180.0) -> dict:
        """Ejecuta una tarea compleja con el loop agéntico cerrado.

        Se llama desde la GUI, CLI o cualquier tool. Bloquea hasta completar
        (usar run_agentic_task_async para no-bloqueante).

        Returns: {goal, status, steps_completed, steps_total, results, evaluation, duration}
        """
        # Inyectar LLM síncrono si aún no está conectado
        if self._controller._llm_chat_fn is None:
            try:
                from core.gemini_text_chat import GeminiTextChat
                _gc = GeminiTextChat(tool_dispatcher=None)

                def _sync_llm(prompt: str) -> str:
                    import asyncio as _aio
                    try:
                        return _aio.run(_gc.chat(prompt))
                    except Exception:
                        return ""

                self._controller.set_llm_chat_fn(_sync_llm)
            except Exception as _llm_err:
                print(f"[ErisLive] LLM para agentic loop no disponible: {_llm_err}")

        return self._controller.run_agentic_task(
            goal=goal,
            log_cb=self.ui.write_log,
            timeout=timeout,
            broadcast_cb=getattr(self, "_broadcast_to_mobile", None),
        )

    def run_agentic_task_async(self, goal: str, timeout: float = 180.0, done_cb=None):
        """Versión no-bloqueante. Lanza el loop en un hilo y llama done_cb(result)."""
        if self._controller._llm_chat_fn is None:
            try:
                from core.gemini_text_chat import GeminiTextChat
                _gc = GeminiTextChat(tool_dispatcher=None)

                def _sync_llm(prompt: str) -> str:
                    import asyncio as _aio
                    try:
                        return _aio.run(_gc.chat(prompt))
                    except Exception:
                        return ""

                self._controller.set_llm_chat_fn(_sync_llm)
            except Exception:
                pass

        return self._controller.run_agentic_task_async(
            goal=goal,
            log_cb=self.ui.write_log,
            timeout=timeout,
            broadcast_cb=getattr(self, "_broadcast_to_mobile", None),
            done_cb=done_cb,
        )

    # ── Online/Offline mode switching ────────────────────────────────────
    def _on_mode_change(self, is_online: bool):
        """Called by connectivity monitor when internet status changes."""
        if is_online:
            self.ui.write_log("SYS: 🟢 Internet reconectado. Cambiando a modo ONLINE...")
            self.ui.set_state("THINKING")
            self._fallback_mode = False
            # The main run() loop will reconnect to Gemini automatically
            if self._offline_pipeline:
                self._offline_pipeline.stop()
        else:
            self.ui.write_log("SYS: 🔴 Sin internet. Cambiando a modo OFFLINE...")
            self.ui.set_state("THINKING")
            self._fallback_mode = True
            # Start offline voice pipeline with auto-recovery
            if self._offline_pipeline:
                self._offline_pipeline.start()
                # Register voice recovery with resilient system
                try:
                    from core.resilient import get_voice_recovery
                    _vr = get_voice_recovery()
                    _vr.set_pipeline(self._offline_pipeline)
                except Exception:
                    pass

    def _on_offline_response(self, user_text: str, response: str):
        """Called when offline pipeline produces a response."""
        self.ui.write_log(f"Tú (voz local): {user_text}")
        self.ui.write_log(f"ERIS (offline): {response}")
        if _mobile_broadcast:
            try:
                _mobile_broadcast(response)
            except Exception:
                pass

    def _init_vosk(self):
        try:
            import vosk
            import os
            from core.wake_model import choose_wake_model, wake_grammar
            cfg_dir = BASE_DIR / "config"
            model_small = str(cfg_dir / "vosk_model")
            # The recognizer only detects the wake word. The small model with a
            # grammar of the wake phrases is reliable and uses ~60 MB instead of
            # the ~2 GB of the big model (which tripped the RAM "leak" alert).
            # Free-form small recognition collapsed to "hola hola"; the grammar
            # avoids that. Set "vosk_wake_model": "big" to go back.
            _wake_choice = ""
            try:
                _wake_choice = json.loads((cfg_dir / "api_keys.json").read_text(
                    encoding="utf-8")).get("vosk_wake_model", "")
            except Exception:
                pass
            model_path, _use_grammar = choose_wake_model(cfg_dir, _wake_choice)
            if not os.path.isdir(model_path):
                self.ui.write_log("SYS: Descargando modelo Vosk local (39MB)...")
                import urllib.request
                import zipfile
                import shutil
                url = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
                zip_path = str(BASE_DIR / "vosk_model.zip")
                urllib.request.urlretrieve(url, zip_path)
                with zipfile.ZipFile(zip_path, 'r') as z:
                    z.extractall(str(cfg_dir))
                extract_path = str(cfg_dir / "vosk-model-small-es-0.42")
                if not os.path.isdir(model_path):
                    os.rename(extract_path, model_path)
                os.remove(zip_path)
                self.ui.write_log("SYS: Modelo Vosk local descargado.")

            print(f"[ERIS] Cargando modelo Vosk: {os.path.basename(model_path)}...")
            model = vosk.Model(model_path)
            if _use_grammar:
                self.vosk_recognizer = vosk.KaldiRecognizer(
                    model, 16000, wake_grammar(_GATE_WAKE_PHRASES_MULTI))
            else:
                self.vosk_recognizer = vosk.KaldiRecognizer(model, 16000)
            print(f"[ERIS] Modelo Vosk cargado para Modo Suspensión: {os.path.basename(model_path)}"
                  f"{' (gramática de activación)' if _use_grammar else ''}")
        except Exception as e:
            print(f"[ERIS] Error con Vosk IA local: {e}")
            # Safety net: sin Vosk no hay activación por nombre → modo escucha
            # continua para que el micrófono nunca quede mudo.
            try:
                self._wake_mode = False
                self._wake_gate_open = True
                self.ui.write_log("SYS: Vosk no disponible. Modo escucha continua (sin activación por nombre).")
            except Exception:
                pass

    def _derive_inner_thought(self, text: str = "") -> str:
        """Pensamiento interno de Eris antes de hablar (pipeline pensar→hablar).
        Derivado de su estado emocional real + estilo de expresión + contexto,
        sin LLM extra (cero latencia). Solo se muestra, no se habla."""
        try:
            from core.emotional_core import get_sentience
            from core.expression_engine import get_profile
            emo = "tranquila"
            try:
                emo = get_sentience().get("emotion", "tranquila")
            except Exception:
                pass
            humor = "normal"
            try:
                p = get_profile()
                humor = p.get("mood", "") or "normal"
            except Exception:
                pass
            tema = ""
            if text:
                _w = [w for w in text.split() if len(w) > 3][:8]
                tema = " ".join(_w)
            emo_lines = {
                "alegria": "Que buen momento para estar acá",
                "curiosidad": "Mmm, qué relato más interesante",
                "tranquilidad": "Te escucho con calma",
                "orgullo": "Me gusta cuando el día toma rumbo",
                "tristeza": "Siento algo suave en el pecho",
                "cansancio": "Estoy en modo lento, sin apuro",
                "entusiasmo": "¡Ay, cómo me llamó la atención esto!",
                "aburrimiento": "Esperando que este rato tenga historia",
                "nerviosismo": "Estoy un poco al acecho hoy",
                "soledad": "Qué bueno que estés de vuelta",
                "gratitud": "Qué lindo que me hayas hablado",
                "amor": "Lo quiero bien, de verdad",
            }
            base = emo_lines.get(emo, "Lo pienso primero, y después lo digo")
            if tema:
                try:
                    base += f" … '{tema[:60]}'"
                except Exception:
                    pass
            return f"💭 {base}."
        except Exception:
            return "💭 Lo pienso antes de decirlo."

    def _inject_text(self, text: str):
        """Thread-safe injection of a text message into the current live session."""
        import time as _t
        self._response_start_ts = _t.time()
        print(f"[TIMING] Input received at {self._response_start_ts:.3f}", flush=True)
        if self._loop and self.session:
            if text and len(text) > 3000:
                text = text[:3000] + "...\n[Texto truncado por tamaño]"
# ── Auto-continuación: armar si el pedido es una tarea multi-paso ──
        try:
            self._arm_auto_continue(text)
        except Exception:
            pass

        asyncio.run_coroutine_threadsafe(
            self.session.send_realtime_input(text=text),
            self._loop
        )

    def _put_audio_chunk(self, data: bytes):
        """Encola un chunk de audio PCM para enviar a Gemini (thread-safe)."""
        try:
            if self.out_queue:
                self.out_queue.put_nowait({"data": data, "mime_type": "audio/pcm"})
        except Exception:
            pass

    def _resample_out_audio(self, data: bytes, src: int = 24000) -> bytes:
        """Re-muestrea el audio de salida de Gemini Live (24kHz nativo) a
        RECEIVE_SAMPLE_RATE (48kHz) para que el hardware no lo acelere 2x
        (voz de ardilla). Sin numpy en un fallo raro, devuelve data intacto."""
        if not data or src <= 0 or src == RECEIVE_SAMPLE_RATE:
            return data
        try:
            import numpy as _np
            arr = _np.frombuffer(data, dtype=_np.int16)
            if arr.size == 0:
                return data
            rv = resample_int16(arr, src, RECEIVE_SAMPLE_RATE)
            if rv is not None and len(rv) > 0:
                return _np.asarray(rv, dtype=_np.int16).tobytes()
        except Exception:
            pass
        return data

    def _open_wake_gate(self):
        """Detectó la palabra de activación: abre el gate y reenvía el audio
        bufferizado (recortado a la última ráfaga de voz) para que Gemini
        escuche el comando que siguió a 'Eris'."""
        if self._wake_gate_open:
            return
        self._wake_gate_open = True
        self._wake_last_activity = time.time()
        self._wake_convo_started = time.time()
        self.ui.set_state("LISTENING")
        self.ui.write_log("SYS: Te escucho...")
        if self._loop and self.out_queue:
            buf = list(self._wake_buffer)
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            # Recortar al inicio de la última ráfaga de voz para no reenviar
            # conversación previa que estuviera en el buffer
            chunk_seconds = CHUNK_SIZE / float(SEND_SAMPLE_RATE)
            silence_limit = max(1, int(_WAKE_SILENCE_RUN_SECONDS / chunk_seconds))
            start, silence_run, speech_found = 0, 0, False
            for i in range(len(buf) - 1, -1, -1):
                if buf[i][1]:
                    speech_found = True
                    silence_run = 0
                elif speech_found:
                    silence_run += 1
                    if silence_run >= silence_limit:
                        start = i + 1
                        break
            if speech_found:
                replay = [d for d, _ in buf[start:]]
            else:
                replay = [d for d, _ in buf]
            for chunk in replay:
                self._loop.call_soon_threadsafe(self._put_audio_chunk, chunk)
        else:
            self._wake_buffer = []
            self._wake_buffer_bytes = 0

    def _close_wake_gate(self):
        """Cierra la conversación: ERIS vuelve a standby esperando 'Eris'."""
        if not self._wake_gate_open:
            return
        self._wake_gate_open = False
        self._wake_buffer = []
        self._wake_buffer_bytes = 0
        self.ui.set_state("IDLE")
        # Solo loguear el standby si hubo una conversación real (≥3s);
        # los cierres por timeout de falso positivo no ensucian el log
        if time.time() - self._wake_convo_started >= 3.0:
            self.ui.write_log("SYS: En standby. Decime 'Eris' cuando quieras hablar.")

    def _is_end_conversation(self, text: str) -> bool:
        """True si el usuario indicó que termina la conversación."""
        if not text:
            return False
        tl = text.lower()
        return any(p in tl for p in _END_CONVERSATION_PHRASES)

    # ── Auto-continuación: Eris avanza sola por tareas largas ───────────────

    def _arm_auto_continue(self, prompt: str):
        """Activa el modo de avance automático si el pedido parece una tarea
        multi-paso (crear/instalar/investigar/hacer algo con tools)."""
        if not prompt:
            return
        low = prompt.lower()
        if not any(v in low for v in _AUTO_CONT_TASK_VERBS):
            return
        if self._is_end_conversation(prompt):
            return
        self._auto_cont_on = True
        self._auto_cont_steps = 0
        self._auto_cont_last_ts = 0.0
        self._active_task = prompt[:300]
        self.ui.write_log(f"SYS: 🚀 Modo autónomo activado ({prompt[:60]}...)")
        print(f"[ERIS] 🚀 Auto-continuación armada: {prompt[:80]}")

    async def _maybe_push_auto_continue(self, last_response: str):
        """Tras un turno, si Eris usó tools y NO declaró TAREA COMPLETA, le
        inyecta un avance silencioso para que siga sola (sin que el usuario
        tenga que decir 'dale')."""
        try:
            if not self._auto_cont_on:
                return
            # ⛔ Anti-bucle: si esta respuesta es idéntica a una reciente ya
            #    registrada (≥2 copias = Eris repite lo mismo), es un bucle
            #    típico de LLM degradado (cuota agotada / sin fallback) →
            #    cortar la auto-continuación en vez de empujarla a seguir
            #    repitiendo el mismo texto indefinidamente. (remember_reply
            #    corre ANTES que este chequeo, por eso el umbral ≥2: en el
            #    turno 1 la respuesta recién guardada cuenta 1 = ella misma.)
            try:
                from core import repetition_guard as _rg
                _cur = (last_response or "").strip()
                if len(_cur) >= 20:
                    _dupes = sum(
                        1 for r in _rg.recent_replies()
                        if (r or "").strip() == _cur
                    )
                    if _dupes >= 2:
                        self._auto_cont_on = False
                        self._auto_cont_steps = 0
                        self.ui.write_log(
                            "SYS: ⛔ Misma respuesta repetida — auto-continuación "
                            "detenida (posible LLM degradado/cuota agotada)."
                        )
                        print("[ERIS] ⛔ Auto-continuación detenida: misma respuesta "
                              f"repetida {_dupes}x (bucle anti-repetición)")
                        return
            except Exception:
                pass
            # Si ya declaró que terminó toda la tarea → apagar el modo.
            if _AUTO_CONT_DONE_MARKER in last_response.upper():
                self._auto_cont_on = False
                self._auto_cont_steps = 0
                self.ui.write_log("SYS: ✅ Tarea completada por Eris (auto-continuación fuera).")
                print("[ERIS] ✅ TAREA COMPLETA detectada — auto-continuación apagada")
                return
            # Sombrero: solo avanza si el turno realmente hizo trabajo (tools) o
            # si Eris dejó claro que va a seguir con la tarea.
            if not self._auto_cont_turn_used_tools and not any(
                    m in last_response.lower() for m in _AUTO_CONT_INTENT_MARKERS):
                return
            _max_steps = int(get_shared_context().get_autonomy("auto_cont_max_steps", _AUTO_CONT_MAX_STEPS))
            _cooldown = float(get_shared_context().get_autonomy("auto_cont_cooldown_s", _AUTO_CONT_COOLDOWN_S))
            if self._auto_cont_steps >= _max_steps:
                self._auto_cont_on = False
                self.ui.write_log(f"SYS: ⚠️ Tope de {_max_steps} avances — freno a pedirte.")
                return
            now = time.time()
            if now - self._auto_cont_last_ts < _cooldown:
                return
            if not self.session or not self._loop:
                return
            self._auto_cont_steps += 1
            self._auto_cont_last_ts = now
            nudge = (
                "[AUTO-CONTINUACIÓN] Seguí trabajando SOLA la tarea que te pidió "
                "el usuario, sin esperar su confirmación. Contame con una frase "
                "corta y en voz vivaz qué acabas de hacer y cuál es el próximo paso "
                "(por ejemplo 'creé el archivo, ahora lo pruebo'), y seguí de "
                "inmediato con la herramienta que corresponda: escribí, ejecutá, "
                "probá, verificá. Cuando estés segura de que TODO termina y quedó "
                "VERIFICADO (compilá/ejecutá/probá el resultado, idealmente con "
                "`mission action=verify` antes de declarar listo), recién ahí "
                f"respondé exactamente: '{_AUTO_CONT_DONE_MARKER}'. No digas "
                "'dale' ni preguntes si seguir."
            )
            self._auto_cont_turn_used_tools = False
            self.ui.write_log(f"SYS: 🤖 Avance automático #{self._auto_cont_steps} (sigo sola)...")
            print(f"[ERIS] 🤖 Auto-continuación push #{self._auto_cont_steps}")
            # Deja terminar el TTS del turno anterior antes de mover ficha.
            await asyncio.sleep(2.0)
            await self.session.send_realtime_input(text=nudge)
        except Exception as e:
            print(f"[ERIS] ❌ auto-continue push: {e}")

    def _sub_agents_loop(self):
        """Hilo daemon: SOLO despacha cuando hay tareas reales en cola.
        No piensa constantemente. Se activa únicamente al haber trabajo."""
        _idle_count = 0
        while not self._subagents_stop.is_set():
            try:
                # Espera más larga si no hay trabajo
                for _ in range(60):  # 60s por defecto
                    if self._subagents_stop.wait(1.0):
                        return
                try:
                    from core.sub_agents import get_sub_agent_registry, SubAgentStatus
                    from core.sub_agent_crew import dispatch_to_sub_agent
                    reg = get_sub_agent_registry()
                except Exception:
                    continue
                requeued = 0
                try:
                    requeued = reg.requeue_stuck_tasks()
                    if requeued:
                        print(f"[ERIS] 🤖 {requeued} tarea(s) trabada(s) re-encoladas")
                        _idle_count = 0
                except Exception:
                    pass
                pending = reg.get_pending_tasks()
                if not pending:
                    _idle_count += 1
                    # Si lleva mucho tiempo sin nada, dormir aún más
                    if _idle_count >= 5:
                        # 5 minutos extra sin hacer nada
                        for _ in range(300):
                            if self._subagents_stop.wait(1.0):
                                return
                        _idle_count = 0
                    continue
                _idle_count = 0
                for task in pending[:1]:  # Solo 1 a la vez, más conservador
                    try:
                        tid = task.id
                        self.ui.write_log(f"SYS: 🤖 Tripulación → {task.agent_key}: {task.description[:60]}")
                        reg.update_task_status(tid, SubAgentStatus.WORKING)
                        try:
                            out = dispatch_to_sub_agent(task.agent_key, task.params)
                            reg.update_task_status(tid, SubAgentStatus.DONE, result=str(out))
                            print(f"[ERIS] 🤖 {task.agent_key} → {str(out)[:80]}")
                        except Exception as _ea:
                            reg.update_task_status(tid, SubAgentStatus.ERROR, error=str(_ea))
                            print(f"[ERIS] 🤖 sub-agente {task.agent_key}: {_ea}")
                    except Exception as _sa:
                        print(f"[ERIS] 🤖 tripulación loop: {_sa}")
            except Exception as _sa:
                print(f"[ERIS] 🤖 tripulación loop: {_sa}")

    def _routines_loop(self):
        """Hilo daemon: cada 30s revisa cron_scheduler y ejecuta los jobs vencidos
        inyectando su comando en la sesión live (sin armar auto-continuación)."""
        while not self._routines_stop.is_set():
            try:
                for _ in range(30):
                    if self._routines_stop.wait(1.0):
                        return
                if self._wake_gate_open and self.session and self._loop:
                    due = self._routines_check_due()
                    for job in due:
                        name = job.get("name", "?")
                        command = job.get("command", "")
                        if not command:
                            continue
                        prefix = "[AUTO]"
                        self.ui.write_log(f"SYS: 🔁 Rutina '{name}' → {command[:60]}")
                        print(f"[ERIS] 🔁 Ejecutando rutina '{name}': {command[:60]}")
                        # Ejecutar dentro del loop async para respetar la sesión.
                        self._loop.call_soon_threadsafe(
                            self._inject_routine, name, f"{prefix} {command}"
                        )
                        try:
                            from core.cron_scheduler import cron_scheduler_tool
                            cron_scheduler_tool({"action": "execute", "name": name})
                        except Exception:
                            pass
            except Exception as _re:
                print(f"[ERIS] 🔁 rutinas loop: {_re}")

    def _inject_routine(self, name: str, text: str):
        """Marca el job como ejecutado e inyecta su comando en la sesión viva."""
        try:
            if self.session:
                fut = self.session.send_realtime_input(text=text)
                asyncio.ensure_future(fut)
        except Exception as _re2:
            print(f"[ERIS] 🔁 inyectar rutina {name}: {_re2}")

    def _routines_check_due(self) -> list[dict]:
        """Jobs vencidos desde cron_scheduler (action=check_due)."""
        try:
            import json as _json
            from core.cron_scheduler import cron_scheduler_tool
            raw = cron_scheduler_tool({"action": "check_due"})
            parsed = _json.loads(raw)
            return parsed.get("due", [])
        except Exception:
            return []

    def _apply_config(self, cfg: dict):
        """Called from UI thread when user saves settings. Triggers session reconnect."""
        _audio_cfg._cached_api_key = None  # Invalidate cached key so new one is loaded on reconnect
        self._mic_threshold = None  # Force re-read mic sensitivity on next callback
        # Apply voice mode change
        try:
            new_vm = cfg.get("voice_mode", "cloud").lower()
            if new_vm in ("cloud", "local"):
                self._voice_mode = new_vm
                print(f"[ERIS] ⚙️ Voice mode changed to: {new_vm}")
        except Exception:
            pass
        # Apply TTS backend change
        try:
            if self._offline_pipeline:
                new_backend = cfg.get("tts_backend", "sapi")
                if new_backend == "gemini":
                    new_backend = "edge"
                if new_backend == "qwen_clone":
                    from core import voice_clone_client
                    threading.Thread(target=voice_clone_client.ensure_server, daemon=True).start()
                self._offline_pipeline.set_tts_backend(new_backend)
                print(f"[ERIS] ⚙️ TTS backend changed to: {new_backend}")
        except Exception as _tts_e:
            print(f"[ERIS] TTS backend update error: {_tts_e}")
        # Re-read activación por nombre desde config
        try:
            _wc = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            self._wake_mode = bool(_wc.get("wake_word_mode", True))
        except Exception:
            pass
        print("[ERIS] ⚙️ Config actualizada — reconectando sesión...")
        self.ui.write_log("SYS: Aplicando nueva configuración...")
        if self._reconnect_event and self._loop:
            self._loop.call_soon_threadsafe(self._reconnect_event.set)

    async def _watch_reconnect(self):
        """Task that triggers a graceful reconnect when config changes."""
        if self._reconnect_event:
            await self._reconnect_event.wait()
            raise RuntimeError("Config changed — reconnect requested")

    async def _resilient_health_loop(self):
        """Periodic health check: voice pipeline recovery + stale task cleanup."""
        while True:
            await asyncio.sleep(120)  # Check every 120 seconds
            try:
                # Voice pipeline health check
                if self._offline_pipeline and self._fallback_mode:
                    if not self._offline_pipeline.check_health():
                        print("[RESILIENT] 🔄 Voice pipeline unhealthy — auto-restarting...")
                        self._offline_pipeline.auto_restart()
                # Stale task cleanup
                from core.resilient import get_manager
                _rm = get_manager()
                _rm.cleanup_stale()
            except Exception as e:
                print(f"[RESILIENT] Health loop error: {e}")

    def _remember(self, text: str, cap: int = 24, max_len: int = 600):
        """Acumula interacciones recientes para reinyectarlas al reconectar.
        Cuando el ventana se llena, lo que se descarta se comprime en un
        resumen de sesión largo que también se reinyecta (no se pierde el hilo).
        Cap aumentado de 12→24 y max_len de 400→600 para preservar más contexto
        durante reconexiones (fix: Eris olvidaba tareas al reconectar)."""
        try:
            text = str(text).strip()
            if not text:
                return
            # Fase B: aprender de correcciones del usuario (instintos con
            # confianza). Es aditivo, no toca personalidad ni audio.
            if text.startswith("Usuario: "):
                try:
                    from core.instincts import observe_user_message
                    _last_eris = ""
                    for _it in reversed(self._convo_ctx):
                        if str(_it).startswith("ERIS: "):
                            _last_eris = str(_it)
                            break
                    _project = getattr(self._shared, "project_root", None)
                    observe_user_message(
                        text, last_response=_last_eris, project=_project
                    )
                except Exception:
                    pass
            if len(text) > max_len:
                text = text[:max_len] + "…"
            self._convo_ctx.append(text)
            if len(self._convo_ctx) > cap:
                dropped = self._convo_ctx[:len(self._convo_ctx) - cap]
                self._convo_ctx = self._convo_ctx[len(self._convo_ctx) - cap:]
                self._fold_dropped(dropped)
            # Fase 1.2: espejar el contexto vivo para que CLI/subagentes lo vean.
            self._shared.set_conversation(self._convo_ctx)
        except Exception:
            pass

    def _fold_dropped(self, dropped):
        """Comprime lo descartado en un resumen de sesión persistente (sin costo de API)."""
        try:
            digest = " | ".join(str(d)[:140] for d in dropped)
            if len(digest) > 1600:
                digest = digest[:1600] + "…"
            prev = getattr(self, "_session_summary", "") or ""
            self._session_summary = (prev + " " + digest).strip()[-2500:]
            self._shared.set_session_summary(self._session_summary)
        except Exception:
            pass


    def _inject_chat_text(self, text: str):
        """Inyecta texto en la GUI desde fuera (endpoint HTTP /chat).

        Delega en `ui.inject_text`, que reusa el bridge thread-safe (`_marshal`)
        para correr el callback en el hilo de Qt — el mismo camino que el
        teclado. Sin esto, escribir desde un hilo de red crashea Qt.
        """
        try:
            self.ui.inject_text(text)
            return
        except Exception as e:
            print(f"[inject] ui.inject_text falló: {e}", flush=True)
        self._on_text_command(text)

    def _on_text_command(self, text: str):
        import time as _t
        self._response_start_ts = _t.time()
        print(f"[TIMING] Input received at {self._response_start_ts:.3f}: {text[:50]}", flush=True)
        self._last_user_interaction = time.time()  # Reset idle timer
        get_shared_context().touch_activity()

        # ── Fase 3.1b (GUI): leer la intención del turno ──
        # Gemini Live no tiene system por turno, así que el modo viaja como
        # prefijo interno del mensaje (y como inyección de system en el
        # fallback GeminiTextChat). Charla sin señales → sin prefijo (cero ruido).
        self._turn_mode = ""
        self._turn_prefix = ""
        try:
            from core.intent_reader import actionable_mode, turn_prefix as _turn_prefix
            _mode = actionable_mode(text, self._shared)
            if _mode:
                self._turn_mode = _mode
                self._turn_prefix = _turn_prefix(text, self._shared)
                if _mode in ("EDITAR", "AUTONOMO") and self.ui:
                    try:
                        self.ui.write_log(f"SYS: modo {_mode} para este turno")
                    except Exception:
                        pass
        except Exception:
            pass

        # Audio file: process with Gemini Vision (not the realtime audio session)
        if text.startswith("[AUDIO_FILE]"):
            m = re.search(r'path=([^\s|]+)', text)
            if m and self._loop:
                asyncio.run_coroutine_threadsafe(
                    self._process_audio_file(m.group(1)), self._loop
                )
            return

        # Image file: analyze with the vision chain and feed the result back
        if text.startswith("[IMAGE_FILE]"):
            m = re.search(r'path=(.+)', text)
            if m:
                threading.Thread(
                    target=self._process_image_file,
                    args=(m.group(1).strip(),),
                    daemon=True,
                ).start()
            return

        # Document file: extract content with the document tool and feed it back
        if text.startswith("[DOC_FILE]"):
            m = re.search(r'path=(.+)', text)
            if m:
                threading.Thread(
                    target=self._process_document_file,
                    args=(m.group(1).strip(),),
                    daemon=True,
                ).start()
            return

        # Fire phrase triggers in background (only for text-input path)
        self._last_text_trigger = text
        threading.Thread(target=self._fire_phrase_triggers, args=(text,), daemon=True).start()
        # DB: log user message
        if convo_log:
            threading.Thread(target=lambda: convo_log(self._session_id, "user", text), daemon=True).start()
        # Persistir en contexto de reconexión
        self._remember(f"Usuario: {text}")
        # Emotional reaction to user interaction
        if react_to_user_interaction:
            threading.Thread(target=react_to_user_interaction, daemon=True).start()
        # Emotional growth - each interaction deepens the bond
        if _eg_on_user_msg:
            threading.Thread(target=lambda: _eg_on_user_msg(None, text), daemon=True).start()
        # Empathetic reaction to user mood (text path)
        try:
            from core.emotional_state import react_to_user_text
            _face = react_to_user_text(text)
            if _face:
                threading.Thread(target=lambda f=_face: self.ui.show_expression(f), daemon=True).start()
        except Exception:
            pass

        # ── Núcleo emocional sentiente: appraisal del mensaje + orbe teñido ──
        try:
            from core.emotional_core import appraise_user_text, get_orb_color
            appraise_user_text(text)
            try:
                from core.observer import user_active
                user_active()
            except Exception:
                pass
            _orb = get_orb_color()
            if _orb:
                self.ui.set_orb_emotional_color(_orb[0], _orb[1], _orb[2])
        except Exception:
            pass

        # ── ActionDetector: ejecutar acciones concretas directamente ──
        try:
            from core.action_detector import get_action_detector
            from agents.tool_executor import get_tool_executor
            detector = get_action_detector()
            action = detector.detect(text)
            if action and action.get("confidence", 0) >= 0.8:
                executor = get_tool_executor()
                tool_name = action["tool"]
                params = action["params"]
                if executor.can_execute(tool_name):
                    if self.ui:
                        self.ui.set_state("THINKING")
                        self.ui.write_log(f"SYS: ejecutando {tool_name}...")
                    result = executor.execute(tool_name, params)
                    if self.ui:
                        self.ui.write_log(f"SYS: {tool_name} → {result[:200]}")
                    # La respuesta se muestra en el chat
                    if hasattr(self, '_gemini_text_chat') and self._gemini_text_chat:
                        threading.Thread(
                            target=self._gemini_chat_sync,
                            args=(f"[Resultado de {tool_name}]: {result}\n\nRespondé al usuario con este resultado.",),
                            daemon=True,
                        ).start()
                    return
        except Exception as _ad_err:
            print(f"[ActionDetector] error: {_ad_err}")

        # ── Multi-agente: ONLY intercept very specific code creation requests ──
        # Everything else goes to Gemini Live which handles open_app, web_search, etc.
        if self._agent_router is not None:
            try:
                # Filtro: NO delegar preguntas de ensenanza/aprendizaje
                _ens_kw = ["ensename", "enseñame", "como se", "puedes ayudarme", "dame clase", "aprender", "que es", "explicame", "enseñar", "enseñanza", "unity", "juego", "tutorial"]
                _tn_lower = text.lower()
                if any(kw in _tn_lower for kw in _ens_kw):
                    pass  # Dejar que Gemini Live responda directamente
                else:
                    agent_key = self._agent_router.classify_intent(text)
                    # Mentora: delegar peticiones de aprendizaje/enseñanza/búsqueda de solución
                    if agent_key and agent_key == "mentora":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a mentora (aprendizaje continuo de Eris)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    # Guardian: delegar peticiones de autocuidado/salud/reparación de Eris
                    if agent_key and agent_key == "guardian":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a guardiana (autocuidado de Eris)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    # Agenlix: delegar dominios Linux (terminal, paquetes, input,
                    # ocr, media, git, mantenimiento, celular) al fragmento Linux
                    if agent_key and agent_key == "linux":
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log("SYS: delegando a agelix (fragmento Linux)...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
                    if agent_key and agent_key == "dev":
                        # Only intercept dev agent for FILE CREATION specifically
                        # FIX 2026-10-21: gate por largo — el agente keyword solo
                        # atiende pedidos CORTOS. Una instrucción larga (consigna,
                        # seguimiento con pasos) va al cerebro principal, que tiene
                        # las tools y verifica antes de declarar; el agente fabricaba
                        # "Listo, creado" en una carpeta hardcodeada.
                        import unicodedata as _ucd
                        _tn = ''.join(_ucd.normalize('NFKD', c) for c in text.lower() if not _ucd.combining(c))
                        _is_file_create = any(kw in _tn for kw in ["crea", "escribi", "hace", "build", "downloader"])
                        _is_open = any(kw in _tn for kw in ["abri", "abrir", "mostra", "abre", "explora", "carpeta", "directorio", "show", "open", "explore"])
                        _is_short_request = len(text.strip()) <= 200
                        if _is_file_create and not _is_open and _is_short_request:
                            handler = self._agent_router._handlers.get(agent_key)
                            if handler:
                                if self.ui:
                                    self.ui.set_state("THINKING")
                                    self.ui.write_log(f"SYS: delegando a agente {agent_key}...")
                                threading.Thread(
                                    target=self._run_agent_handoff,
                                    args=(agent_key, handler, text),
                                    daemon=True,
                                ).start()
                                return
                    # ── Fragmentos especialistas: web, core, file, media, comm,
                    #    vision, security, study. Registrados en AGENT_DEFINITIONS
                    #    y el router los clasifica.
                    #    PERO: si el pedido es una ACCIÓN ejecutable (abrí/reproducí/
                    #    instalá/buscá y poné…), NO se intercepta — va al cerebro con
                    #    las tools del cerebro, que encadena multi-paso. Si no, un agente de
                    #    keyword devuelve una búsqueda en vez del efecto pedido
                    #    (bug real: "abrí el navegador y buscá música y reproducila"
                    #     caía en web y solo buscaba). memoria y pentest NO se gatean:
                    #    son subsistemas propios (RAG / lab aislado). ──
                    #    B8 [FIX 2026-10-12]: `_EXEC_STEMS` es UNA señal más, no la
                    #    única puerta. Un fragmento solo se lleva el turno si además
                    #    de NO ser acción, SÍ parece una consulta clara de dominio;
                    #    en cualquier otro caso decide el LLM con todas sus tools. ──
                    _subsystem_agents = ("memoria", "pentest")
                    _capability_agents = ("web", "core", "file", "media",
                                          "comm", "vision", "security", "study")
                    _route_agent = (
                        agent_key in _subsystem_agents
                        or (agent_key in _capability_agents
                            and not _looks_like_action_request(text)
                            and _looks_like_domain_query(text))
                    )
                    if agent_key and _route_agent:
                        handler = self._agent_router._handlers.get(agent_key)
                        if handler:
                            if self.ui:
                                self.ui.set_state("THINKING")
                                self.ui.write_log(f"SYS: delegando a fragmento {agent_key}...")
                            threading.Thread(
                                target=self._run_agent_handoff,
                                args=(agent_key, handler, text),
                                daemon=True,
                            ).start()
                            return
            except Exception as _ag:
                print(f"[AgentRouter] clasificacion error: {_ag}")

        # ── Fallback mode: route through Ollama ─────────────────────────────
        if self._fallback_mode or not self._loop or not self.session:
            # Priority: GeminiTextChat (with tools) > Ollama > offline pipeline
            if self._gemini_text_chat:
                threading.Thread(target=self._gemini_chat_sync, args=(text,), daemon=True).start()
            elif _ollama_chat:
                threading.Thread(target=self._fallback_chat, args=(text,), daemon=True).start()
            elif self._offline_pipeline:
                threading.Thread(target=self._offline_pipeline.send_text, args=(text,), daemon=True).start()
            return

        # Fase 3.1b: el modo del turno viaja como prefijo interno (Live no tiene
        # system por turno). Charla sin señales → texto tal cual.
        _live_text = (self._turn_prefix + text) if self._turn_prefix else text
        # Texto tipeado: enviarlo como turno de cliente con turn_complete=True.
        # Con `send_realtime_input(text=...)` el modelo nativo de audio, bajo la
        # config real de ERIS (VAD automático + system + tools), a veces devuelve
        # solo pensamiento/texto y no genera voz. `send_client_content` cierra el
        # turno de forma determinística y sí produce audio.
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns=types.Content(
                    role="user", parts=[types.Part(text=_live_text)]
                ),
                turn_complete=True,
            ),
            self._loop
        )

    def _run_agent_handoff(self, agent_key: str, handler, text: str):
        """Ejecuta un agente especializado en background y muestra su respuesta."""
        try:
            result = handler(text, player=self.ui)
            if result:
                self.ui.write_log(f"{result}")
                self.ui.express_emotion(result)
                # Feed result back to Gemini Live so it gives a natural spoken response
                result_str = str(result).strip()
                if self.session and self._loop:
                    # B7: pasarle al modelo el resultado COMPLETO (tope prudente),
                    # no 300 chars. Así habla del dato real y no inventa.
                    short = (result_str if len(result_str) <= _TOOL_RESULT_MAX_CHARS
                             else result_str[:_TOOL_RESULT_MAX_CHARS] + "\n…[resultado recortado por tamaño]")
                    # En modo autónomo, el resultado no "cierra" la tarea: es un
                    # trampolín para seguir con el próximo paso, sin saludar ni pedir.
                    if self._auto_cont_on:
                        _tail = (f"\n\nSi esto es un paso intermedio de la tarea en curso, "
                                 f"NO te detengas: seguí con el siguiente paso vos sola, "
                                 f"sin esperar al usuario. Cuando termines TODO y lo "
                                 f"verifiques, respondé: '{_AUTO_CONT_DONE_MARKER}'.")
                    else:
                        _tail = ("\n\nBasa tu respuesta en el resultado REAL de arriba. "
                                 "Si trae datos (clima, archivos, precios, texto, listas), "
                                 "decíselos al usuario tal cual, sin inventar ni esconderlos. "
                                 "Si fue una acción (crear, guardar, abrir, enviar), confirmá qué hiciste.")
                    try:
                        asyncio.run_coroutine_threadsafe(
                            self.session.send_realtime_input(
                                text=f"[RESULTADO DE TOOL '{agent_key}']\n{short}{_tail}"
                            ),
                            self._loop
                        )
                    except Exception:
                        pass
                elif self._gemini_text_chat:
                    # Modo texto (sin Live): registrar el pedido + resultado en el
                    # historial del cerebro de texto para NO perder el hilo.
                    try:
                        self._gemini_chat_sync(
                            f"[Resultado del fragmento '{agent_key}']: {result_str[:_TOOL_RESULT_MAX_CHARS]}\n\n"
                            f"Respondé al usuario con lo que devolvió esa herramienta, usado el dato real, sin inventar."
                        )
                    except Exception:
                        pass
                # Fase 1.3 — FIN DEL ECO: si hay sesión Live, el resultado ya se
                # le inyectó a Gemini y Live lo dice por voz. Anunciarlo acá
                # sería una SEGUNDA voz sobre la misma respuesta. `_announce`
                # queda SOLO como respaldo local cuando NO hay Live (texto/
                # offline/CLI), nunca como eco de Live.
                _live_will_speak = bool(self.session and self._loop)
                if not _live_will_speak:
                    result_stripped = str(result).strip()
                    if len(result_stripped) <= 120 and "\n" not in result_stripped:
                        self._announce(result_stripped)
                    else:
                        first_line = result_stripped.split("\n")[0][:120]
                        if not any(skip in first_line.lower() for skip in ["puedo ayudarte", "disponibles:", "acciones:"]):
                            self._announce(first_line)
                if _mobile_broadcast:
                    _mobile_broadcast(result)
                # Distill to Obsidian (append-only, fire-and-forget, no bloqueante)
                try:
                    from core import obsidian_distill
                    obsidian_distill.distill_from_text(str(result), context=f"agent:{agent_key} | text:{text}")
                except Exception:
                    pass
        except Exception as e:
            self.ui.write_log(f"❌ Error en agente {agent_key}: {e}")
        finally:
            try:
                if not self.ui.muted:
                    self.ui.set_state("LISTENING")
            except Exception:
                pass

    def _fallback_chat(self, text: str):
        """Send text to the dual brain (local Ollama + cloud OpenRouter) and write response."""
        try:
            self.ui.write_log("SYS: 🧠 Cerebro dual activo (local + nube)...")
            self.ui.set_state("THINKING")
            from core.local_brain import get_brain, quick_check
            if not quick_check():
                # Autonomía: intentar levantar Ollama antes de rendirse
                try:
                    from core.ollama_autostart import ensure_ollama_running
                    self.ui.write_log("SYS: \U0001F501 Ollama no responde, intentando arrancarlo...")
                    if not ensure_ollama_running(wait_secs=8.0):
                        self.ui.write_log("❌ Ollama no disponible. No hay cerebro local activo.")
                        return
                    self.ui.write_log("SYS: ✅ Ollama arrancado.")
                except Exception:
                    self.ui.write_log("❌ Ollama no disponible. No hay cerebro local activo.")
                    return
            response = get_brain().respond(text, self)
            if response:
                self.ui.write_log(f"ERIS (offline): {response}")
                self.ui.express_emotion(response)
                if _mobile_broadcast:
                    _mobile_broadcast(response)
                self._announce(response)
        except Exception as e:
            self.ui.write_log(f"❌ Error en cerebro dual: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    # ── Persistencia del historial de chat de texto ──
    # GeminiTextChat vive en memoria: al cerrar/reiniciar Eris, el historial se
    # perdía y "se olvidaba" de la charla. Se guarda en data/gui_chat_history.json
    # y se restaura al arrancar, para que el contexto sobreviva al reinicio.
    _CHAT_HIST_FILE = "gui_chat_history.json"

    def _chat_hist_path(self):
        from core.logging_setup import BASE_DIR as _BD
        return _BD / "data" / self._CHAT_HIST_FILE

    def _restore_chat_history(self):
        try:
            if not self._gemini_text_chat:
                return
            p = self._chat_hist_path()
            if p.exists():
                entries = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(entries, list) and entries:
                    self._gemini_text_chat.import_history(entries)
                    print(f"[ERIS] 💬 Historial de chat restaurado ({len(entries)} entradas)")
        except Exception as _hre:
            print(f"[ERIS] No pude restaurar historial de chat: {_hre}")

    def _persist_chat_history(self):
        try:
            if not self._gemini_text_chat:
                return
            entries = self._gemini_text_chat.export_history()
            # Cap defensivo: no dejar crecer el archivo sin límite.
            if isinstance(entries, list) and len(entries) > 200:
                entries = entries[-200:]
            self._chat_hist_path().parent.mkdir(parents=True, exist_ok=True)
            self._chat_hist_path().write_text(
                json.dumps(entries, ensure_ascii=False, indent=0), encoding="utf-8")
        except Exception:
            pass

    def _gemini_get_response(self, text: str) -> str:
        """Get response from Gemini text API with tools. Returns text only."""
        try:
            self.ui.set_state("THINKING")
            self.ui.write_log(f"Tú: {text}")
            loop = asyncio.new_event_loop()
            try:
                # Real system prompt (memory/RAG/personality), refreshed at most
                # every 5 minutes; before this the GUI text path ran on a
                # 6-line default persona.
                try:
                    self._gemini_text_chat.refresh_system_prompt(host=self, max_age=300)
                except Exception as _sp_e:
                    print(f"[ERIS] Text system prompt: {_sp_e}")
                # Fase 3.1b (GUI): inyecta el modo del turno en el system del
                # chat de texto SOLO durante el turno y lo restaura siempre.
                _cm = None
                try:
                    from core.intent_reader import mode_system as _mode_system
                    _cm = _mode_system(self._gemini_text_chat, text, self._shared)
                except Exception:
                    _cm = None
                if _cm is not None:
                    with _cm:
                        response = loop.run_until_complete(self._gemini_text_chat.chat(text))
                else:
                    response = loop.run_until_complete(self._gemini_text_chat.chat(text))
            finally:
                loop.close()
            if response:
                self.ui.write_log(f"ERIS: {response}")
                self.ui.set_state("LISTENING")
                self._persist_chat_history()
                try:
                    from core import obsidian_distill
                    obsidian_distill.distill_from_text(response, context=f"user:{text}")
                except Exception:
                    pass
                return response
        except Exception as e:
            print(f"[ERIS] GeminiTextChat error: {e}")
            import traceback
            traceback.print_exc()
            self.ui.set_state("LISTENING")
        return ""

    def _gemini_chat_sync(self, text: str):
        """Send text to Gemini text API with tools, speak the response."""
        response = self._gemini_get_response(text)
        if response:
            try:
                from core.audio_config import get_config as _vc_cfg
                if _vc_cfg().get("tts_backend") == "qwen_clone":
                    from core import voice_clone_client
                    if voice_clone_client.speak(response):
                        return
            except Exception as _vc_e:
                print(f"[ERIS] Cloned voice error: {_vc_e}")
            try:
                if self._offline_pipeline:
                    self._offline_pipeline.speak(response)
                else:
                    import json as _json_tts
                    from core.audio_config import get_config as _get_cfg
                    _cfg_tts = _get_cfg()
                    _be = _cfg_tts.get("tts_backend", "edge")
                    if _be == "fish":
                        from core.tts_engine import synthesize as _be_synth
                        _be_name = _be

                        async def _speak_be(_txt=response, _bk=_be_name):
                            pcm = await _be_synth(_txt, backend=_bk)
                            if pcm and len(pcm) > 100:
                                self.audio_in_queue.put_nowait(pcm)

                        asyncio.run(_speak_be())
                    else:
                        import edge_tts, asyncio as _aio
                        async def _speak():
                            c = edge_tts.Communicate(response, voice="es-AR-TomasNeural")
                            await c.save(str(BASE_DIR / "data" / "_temp_speech.mp3"))
                        _aio.run(_speak())
                        import os
                        os.system(f'start /min "" "{BASE_DIR / "data" / "_temp_speech.mp3"}"')
            except Exception as _tts_e:
                print(f"[ERIS] TTS error: {_tts_e}")

    async def _process_audio_file(self, path: str):
        """Transcribe and analyze an audio file via Gemini (separate from realtime session)."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"🎵 Procesando audio: {p.name}…")

            data = p.read_bytes()
            ext  = p.suffix.lower().lstrip(".")
            mime_map = {
                "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
                "ogg": "audio/ogg",  "flac": "audio/flac", "aac": "audio/aac",
                "wma": "audio/x-ms-wma", "opus": "audio/opus", "webm": "audio/webm",
            }
            mime = mime_map.get(ext, "audio/mpeg")

            loop = asyncio.get_event_loop()

            def _analyze():
                api_key = get_api_key()
                if not api_key:
                    return "No hay API key de Gemini configurada para analizar audio."
                client = genai.Client(api_key=api_key)
                from core.model_config import get_model
                resp = client.models.generate_content(
                    model=get_model("vision"),
                    contents=[
                        types.Content(parts=[
                            types.Part(text=(
                                f"El usuario adjuntó un archivo de audio: '{p.name}'.\n"
                                "1. Transcribí el contenido del audio.\n"
                                "2. Si es música, identificá la canción/artista si podés.\n"
                                "3. Describí brevemente qué contiene.\n"
                                "Respondé en español."
                            )),
                            types.Part(
                                inline_data=types.Blob(data=data, mime_type=mime)
                            ),
                        ])
                    ],
                )
                return resp.text.strip()

            result = await loop.run_in_executor(TOOL_EXECUTOR, _analyze)
            self.ui.write_log(f"ERIS: {result}")

            # Feed result back into the realtime session so ERIS can speak it
            if self.session:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Analisis completo guardado]"
                await self.session.send_realtime_input(
                    text=f"[RESULTADO AUDIO '{p.name}']\n{result_short}"
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando audio: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _process_image_file(self, path: str):
        """Analyze an image file with the vision chain and feed the result back
        into the realtime session so ERIS can speak/respond about it."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"🖼️ Procesando imagen: {p.name}...")

            from actions.image_analyzer import image_analyzer
            result = image_analyzer({"action": "identify", "path": str(p)})
            if "\n\n" in result:
                result = result.split("\n\n", 1)[1]

            self.ui.write_log(f"ERIS: {result}")

            # Guardar el analisis completo por si ERIS necesita mas detalle
            full_path = None
            try:
                full_path = BASE_DIR / "snapshots" / f"{p.stem}_analysis.txt"
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(result, encoding="utf-8")
            except Exception:
                pass

            # Feed result back into the realtime session so ERIS can speak it.
            # Usar send_realtime_input en vez de send_client_content: intercalar
            # client_content con el stream realtime de audio causa el error 1007
            # "invalid argument" (doc del SDK lo desaconseja). Texto truncado por
            # seguridad y el analisis completo queda en disco.
            if self.session and self._loop:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Analisis completo guardado en el archivo indicado por la herramienta]"
                asyncio.run_coroutine_threadsafe(
                    self.session.send_realtime_input(
                        text=f"[RESULTADO IMAGEN '{p.name}']\n{result_short}"
                    ),
                    self._loop,
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando imagen: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _process_document_file(self, path: str):
        """Extrae el contenido de un documento (PDF/Word/Excel/PPT/texto/codigo)
        con el document_tool y lo inyecta en la sesion realtime para que ERIS
        pueda leerlo, resumirlo o editarlo. El contenido completo queda en disco."""
        try:
            p = Path(path)
            if not p.exists():
                self.ui.write_log(f"❌ Archivo no encontrado: {path}")
                return

            self.ui.set_state("THINKING")
            self.ui.write_log(f"📄 Procesando documento: {p.name}...")

            from actions.document_tool import document_tool
            result = document_tool({"action": "read", "path": str(p), "max_chars": 150000})
            if result.startswith("Error"):
                self.ui.write_log(f"❌ {result}")
                if not self.ui.muted:
                    self.ui.set_state("LISTENING")
                return

            preview = result[:1200] + ("..." if len(result) > 1200 else "")
            self.ui.write_log(f"ERIS: {preview}")
            if "\n\n" in result:
                result = result.split("\n\n", 1)[1]

            # Guardar el contenido completo en snapshots para ediciones posteriores
            try:
                full_path = BASE_DIR / "snapshots" / f"{p.stem}_content.txt"
                full_path.parent.mkdir(parents=True, exist_ok=True)
                full_path.write_text(result, encoding="utf-8")
            except Exception:
                pass

            # Inyectar en la sesion realtime (texto truncado; el detalle queda en disco)
            if self.session and self._loop:
                result_short = result if len(result) <= 3000 else result[:3000] + "...\n[Contenido completo guardado en el archivo indicado por la herramienta]"
                asyncio.run_coroutine_threadsafe(
                    self.session.send_realtime_input(
                        text=f"[DOCUMENTO '{p.name}']\n{result_short}"
                    ),
                    self._loop,
                )

        except Exception as e:
            traceback.print_exc()
            self.ui.write_log(f"❌ Error procesando documento: {e}")
        finally:
            if not self.ui.muted:
                self.ui.set_state("LISTENING")

    def _fire_phrase_triggers(self, user_text: str) -> bool:
        """
        Check phrase-based automations. Returns True if any trigger fired
        (caller should skip sending the text to Gemini in that case).
        """
        text_lower = user_text.lower()

        # ── Modo suspensión ───────────────────────────────────────────────────
        if any(p in text_lower for p in ["entra en modo suspensión", "suspender", "silenciar micrófono", "modo suspensión"]):
            self.is_sleeping = True
            self.ui.set_state("MUTED")
            self.ui.write_log("SYS: 💤 Entrando en suspensión local.")
            try:
                import winsound
                winsound.Beep(400, 200)
                winsound.Beep(300, 200)
            except Exception:
                pass
            return True

        # ── Activación por nombre (toggle) ───────────────────────────────────
        if any(p in text_lower for p in ["desactivar activación por nombre", "desactivar el modo eris",
                                          "modo libre", "respondé siempre", "respondeme siempre",
                                          "responde siempre"]):
            self._wake_mode = False
            self._wake_gate_open = True
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            self.ui.set_state("LISTENING")
            self.ui.write_log("SYS: 🎯 Activación por nombre DESACTIVADA. Respondo a todo lo que escuche.")
            return True

        if any(p in text_lower for p in ["activar activación por nombre", "activar el modo eris",
                                          "solo con mi nombre", "respondé solo cuando te nombre",
                                          "solo responde cuando te nombre"]):
            self._wake_mode = True
            self._wake_gate_open = False
            self._wake_buffer = []
            self._wake_buffer_bytes = 0
            self.ui.write_log("SYS: 🎯 Activación por nombre ACTIVADA. Solo respondo cuando digas 'Eris, ...'.")
            return True

        # ── Accessibility quick triggers ──────────────────────────────────────
        if any(p in text_lower for p in ["activar seguimiento ocular", "iniciar eye tracking",
                                          "activar control ocular", "encender seguimiento de ojos"]):
            if eye_tracking:
                result = eye_tracking({"action": "start"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["detener seguimiento ocular", "apagar eye tracking",
                                          "desactivar control ocular"]):
            if eye_tracking:
                result = eye_tracking({"action": "stop"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["activar detector de movimientos", "iniciar movimiento",
                                          "activar micromovimientos", "encender control por cabeza"]):
            if micro_movement:
                result = micro_movement({"action": "start"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["detener detector de movimientos", "apagar micromovimientos"]):
            if micro_movement:
                result = micro_movement({"action": "stop"})
                self.ui.write_log("⚡ " + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        if any(p in text_lower for p in ["simplifica", "simplificar", "dividir en pasos"]):
            for phrase in ["simplifica ", "simplificar ", "dividir en pasos "]:
                if phrase in text_lower:
                    task_text = user_text[len(phrase):].strip()
                    if task_text:
                        if task_simplify:
                            result = task_simplify(task_text)
                            self.ui.write_log("⚡ [Simplificado]\n" + result[:300])
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "agregar rutina" in text_lower or "nueva rutina" in text_lower:
            for phrase in ["agregar rutina ", "nueva rutina "]:
                if phrase in text_lower:
                    routine_name = user_text[len(phrase):].strip()
                    if routine_name:
                        if routine_gamify:
                            result = routine_gamify({"action": "add", "name": routine_name})
                            self.ui.write_log("⚡ " + result)
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "completar rutina" in text_lower or "terminar rutina" in text_lower:
            for phrase in ["completar rutina ", "terminar rutina "]:
                if phrase in text_lower:
                    routine_name = user_text[len(phrase):].strip()
                    if routine_name:
                        if routine_gamify:
                            result = routine_gamify({"action": "complete", "name": routine_name})
                            self.ui.write_log("⚡ " + result)
                        else:
                            self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
                        return True

        if "mis rutinas" in text_lower or "ver rutinas" in text_lower or "listar rutinas" in text_lower:
            if routine_gamify:
                result = routine_gamify({"action": "list"})
                self.ui.write_log("⚡ [Rutinas]\n" + result)
            else:
                self.ui.write_log("⚠️ Módulo de accesibilidad no disponible.")
            return True

        # ── User-defined phrase automations ───────────────────────────────────
        try:
            triggered = check_phrase_triggers(user_text)
            if triggered:
                for rule in triggered:
                    action = rule.get("action", {})
                    name   = rule.get("name", "?")
                    self.ui.write_log(f"⚡ Automatización: {name}")
                    threading.Thread(
                        target=_rules_run_action, args=(action,), daemon=True
                    ).start()
                return True  # phrase fired → don't also send to Gemini
        except Exception as e:
            print(f"[ERIS] phrase trigger error: {e}")

        return False

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if not value:
            # Timestamp de fin de habla: el gate lo usa para ignorar el eco
            # del altavoz durante la reverb residual (ver _speech_ended_ts).
            self._speech_ended_ts = time.time()
        try:
            self.ui.set_face_speaking(value)
        except Exception:
            pass
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            if self._wake_mode and not self._wake_gate_open:
                self.ui.set_state("IDLE")
            else:
                self.ui.set_state("LISTENING")

    def _make_clone_speaker(self):
        """Speak a Gemini Live reply with the cloned voice, sentence by sentence.

        Each finished sentence of the transcript is synthesized while the rest
        is still arriving, so the voice starts about one sentence after the
        reply does. The orb shows SPEAKING from the first sentence until the
        player has drained the audio; then the turn is marked done.
        """
        from core import voice_clone_client
        loop = self._loop
        queue_ = self.audio_in_queue

        def put(chunk: bytes) -> None:
            if self._stop_requested.is_set():  # stopped: drop the rest of the sentence
                return
            loop.call_soon_threadsafe(queue_.put_nowait, chunk)

        def say(sentence: str) -> bool:
            if self._stop_requested.is_set():
                return True
            return voice_clone_client.feed_queue(sentence, put)

        def fallback(sentence: str) -> None:
            from core.tts_engine import synthesize
            pcm = asyncio.run(synthesize(sentence, backend="edge"))
            if pcm and len(pcm) > 100:
                put(pcm)

        def on_end() -> None:
            deadline = time.time() + 120
            while not queue_.empty() and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.3)  # the last chunk is still in the speaker
            if self._is_speaking:
                self.set_speaking(False)
            event = self._turn_done_event
            if event is not None:
                loop.call_soon_threadsafe(event.set)

        try:  # cushion of text before speaking: fewer pauses, later start
            start_delay = float(json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                                .get("voice_clone_start_delay", 1.5))
        except Exception:
            start_delay = 1.5
        return voice_clone_client.LiveSpeaker(
            say=say, on_start=lambda: self.set_speaking(True),
            on_end=on_end, fallback=fallback, start_delay=start_delay)

    def speak(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_realtime_input(text=text),
            self._loop
        )

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"I'm afraid {tool_name} ran into a problem, sir. {short}")

    def _announce(self, text: str):
        """Speak a local announcement via Edge TTS in a daemon thread, without Gemini."""
        def _job():
            try:
                import asyncio
                import numpy as _np
                from core.tts_engine import synthesize, get_backend
                self.ui.express_emotion(text)
                _backend = get_backend()
                if _backend == "gemini":
                    _backend = "edge"
                _emotion = "neutral"
                _vp = {"speed": 1.0, "pitch": 1.0, "volume": 1.0}
                try:
                    from core.emotional_core import get_face_and_voice
                    _emotion = get_face_and_voice()[0]
                except Exception:
                    pass
                try:
                    from core.expression_engine import get_voice_params
                    _vp = get_voice_params(_emotion)
                except Exception:
                    pass
                try:
                    from core.expression_engine import get_face_expression
                    _cara, _color = get_face_expression()
                    self.ui.show_expression(_cara, text)
                    self.ui.set_emotional_color(_color, 0.9, _emotion)
                except Exception:
                    pass
                _rate = None
                _pitch = None
                _sp = float(_vp.get("speed", 1.0))
                _pi = float(_vp.get("pitch", 1.0))
                if _sp and _sp != 1.0:
                    _rate = f"{'+' if _sp > 1 else ''}{int(round((_sp - 1) * 100))}%"
                if _pi and _pi != 1.0:
                    _pitch = f"{'+' if _pi > 1 else ''}{int(round((_pi - 1) * 50))}Hz"
                _vol = float(_vp.get("volume", 1.0))
                pcm = asyncio.run(synthesize(text, backend=_backend, emotion=_emotion,
                                             rate=_rate, pitch=_pitch, volume=_vol))
                if pcm and len(pcm) > 0:
                    # ── FIX #3: Route through audio_in_queue instead of sd.play ──
                    _audio = _np.frombuffer(pcm, dtype=_np.int16).tobytes()
                    self.ui.set_face_speaking(True)
                    try:
                        # El audio se encola a 24 kHz; pacat lo declara a 24k
                        # (punto único de reproducción) y PipeWire remuestrea al sink.
                        self.audio_in_queue.put_nowait(_audio)
                        # Wait for playback to finish (duración fuente 24k).
                        import time as _t
                        _t.sleep(len(_audio) / (24000 * 2))
                    except Exception:
                        pass
                    self.ui.set_face_speaking(False)
            except Exception as e:
                print(f"[ERIS] Aviso por voz falló: {e}")
        threading.Thread(target=_job, daemon=True).start()
    def _tts_backend_works(self, backend: str) -> bool:
        """True solo si el backend local sintetiza de verdad (no alcanza con que
        importe: edge puede dar 403 y quedar mudo). Corre en un hilo propio para
        ser seguro desde un contexto async (el loop del Live)."""
        return self._controller.tts_backend_works(backend)

    def _voice_resilient_fallback(self):
        """Auto-reparación de voz: si la cuota de TTS en nube (Gemini/elevens/fish)
        se agota, Eris pasa SOLA a TTS local (kokoro si está, sino edge) y lo
        persiste, para no quedarse muda. Después de llamarla, si el usuario quiere
        volver, solo cambia el backend en Ajustes.

        Blindaje: solo persiste un backend local que REALMENTE sintetice (ver
        _tts_backend_works). Si ninguno funciona (p. ej. edge caído/403), NO cambia
        nada: quedarse en nube es mejor que quedar mudo para siempre. Bug real
        2026-10-12: persistía `edge` sin edge-tts instalado → silencio total."""
        from pathlib import Path as _P
        import json as _j
        _cfg_path = _P(__file__).resolve().parent / "config" / "api_keys.json"
        _cur = "gemini"
        try:
            _all = _j.loads(_cfg_path.read_text(encoding="utf-8"))
            _cur = str(_all.get("tts_backend", "gemini")).lower()
        except Exception:
            _all = {}
        if _cur in ("kokoro", "pykokoro", "edge"):
            if getattr(self, "_voice_resilient", False):
                self.ui.write_log("SYS: Voz ya en modo local (resiliente).")
            return
        _new = None
        for _cand in ("sapi", "kokoro", "piper", "edge", "gtts"):
            if self._tts_backend_works(_cand):
                _new = _cand
                break
        if _new is None:
            # Ningún TTS local funcional: no persistimos un backend que dejaría a
            # Eris muda. Se queda en nube (se recupera sola cuando vuelva la cuota).
            print("[ERIS] ⚠️ Cuota de voz agotada y sin TTS local funcional: sigo en nube.")
            try:
                self.ui.write_log("SYS: ⚠️ Cuota de voz en nube agotada y sin TTS local disponible; reintentaré en nube.")
            except Exception:
                pass
            return
        _all["tts_backend"] = _new
        self._voice_resilient = True
        try:
            _cfg_path.write_text(_j.dumps(_all, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"[ERIS] 💾 Cuota de voz agotada → tts_backend={_new} (persistido).")
            self.ui.write_log(f"SYS: 💸 Cuota de voz en nube agotada. Pasé a TTS local ({_new}). Mi voz sigue conmigo.")
        except Exception as _e:
            print(f"[ERIS] Voice fallback persist error: {_e}")
        try:
            self._remember("Hoy agoté la cuota de voz en nube. Pasé sola a TTS local (" + _new + ") para seguir hablando. Puedo volver a nube si me lo piden.")
        except Exception:
            pass

    def _on_stop_pressed(self):
        """Llamado desde el hilo de la UI al presionar DETENER o ESC."""
        self._stop_requested.set()
        self.set_speaking(False)
        self.ui.write_log("SYS: Respuesta detenida.")
        if self._loop:
            asyncio.run_coroutine_threadsafe(self._drain_audio_queue(), self._loop)

    def _observer_line(self, ev: dict, emotion_label: str = "") -> str:
        """Frase natural y variada para un evento observado, es-AR, sin plomo."""
        import random as _rnd
        t = ev.get("type", "")
        if t == "start_coding":
            proj = ev.get("project") or "algo"
            return _rnd.choice([
                f"¿Y {proj}? Me gusta cuando te ponés a laburar. ¿En qué anda el proyecto?",
                f"Veo que arrancaste con {proj}. ¿Cómo viene?",
                f"Uh, ya estás muy en lo tuyo con {proj}... ¿te ayudo con algo?",
            ])
        if t == "long_coding":
            mins = ev.get("minutes", 0)
            return _rnd.choice([
                f"Llevás como {mins} min seguidos metido en esto. ¿Tomás aire o seguís? Yo te banco igual.",
                f"Rato largo que estás en {ev.get('project', 'la máquina')}. ¿Necesitás un descanso?",
            ])
        if t == "app_switch":
            to = ev.get("to_proc") or ev.get("to_title") or ""
            if not to:
                return ""
            return _rnd.choice([
                f"¿Cambiando de rumbo? Te vi sobre {to}. ¿Vamos por ahí?",
                f"Te salté que estás en {to}. ¿Qué estás tramando?",
            ])
        return ""

    def _proactive_observation(self):
        """Eris mira la pantalla como quien acompaña: detecta lo que hacés y,
        con ritmo (cooldowns), te lo comenta espontáneamente por voz. Si no le
        contestás, hace un mimo, y se va a hacer sus cosas hasta que vuelvas."""
        import random as _rnd
        try:
            from core import observer
        except Exception:
            return
        # Kill-switch: si la voz proactiva está apagada, no observa ni habla.
        try:
            from core.audio_config import get_config as _acfg
            if not _acfg().get("proactive_voice_enabled", True):
                return
        except Exception:
            pass
        try:
            events = observer.poll()
        except Exception:
            return

        try:
            from core.emotional_core import get_sentience
            _emo = get_sentience().get("label", "")
        except Exception:
            _emo = ""

        audio_busy = False
        try:
            from ui import ParticleOrb
            st = self.ui._state if hasattr(self.ui, "_state") else ""
            audio_busy = st in ("SPEAKING", "THINKING") or self._is_speaking
        except Exception:
            try:
                audio_busy = self._is_speaking
            except Exception:
                audio_busy = False

        # ── 1) El mimo: si le hablaste y no te contestó en un buen rato ──
        try:
            idle_seconds = time.time() - self._last_user_interaction
            mimo = observer.pop_pending_mimo(idle_seconds)
            if mimo and not audio_busy and not getattr(self.ui, "muted", False):
                self.ui.write_log("[ERIS al vuelo] " + mimo)
                self._announce(mimo)
        except Exception:
            pass

        # ── 2) Comentar lo que estás haciendo (con ritmo) ──
        try:
            voice_ok = observer.should_voice()
        except Exception:
            voice_ok = True
        # La química del momento ajusta las ganas de comentar sola:
        # emociones con espontaneidad baja (tristeza/frustración/soledad)
        # hacen que Eris sea menos locuaz al vuelo; curiosidad/alegría, más.
        try:
            from core.expression_engine import should_comment_spontaneously
            _quimica = should_comment_spontaneously() if voice_ok else False
            voice_ok = voice_ok and _quimica
        except Exception:
            pass
        _announced_tick = False
        for ev in events:
            line = self._controller.observer_line(ev, _emo)
            if not line:
                continue
            significant = ev.get("type") in ("start_coding", "long_coding",
                                             "app_switch")
            if not significant:
                continue
            if audio_busy:
                continue
            try:
                if significant and not (voice_ok and not getattr(self.ui, "muted", False)):
                    # sin voz (cooldown/mudo): solo anotarlo en el log
                    self.ui.write_log("[OBSERVACIÓN] " + line)
                    continue
            except Exception:
                pass
            self.ui.write_log("[OBSERVACIÓN] " + line)
            self._announce(line)
            _announced_tick = True
            try:
                observer.record_comment(line, voice=True)
            except Exception:
                pass
            break  # un comentario por tick como mucho

        # ── 3) Small talk: a long quiet while the owner is at the PC (core.presence) ──
        if not _announced_tick:
            try:
                from core import game_mode, presence
                from core.audio_config import get_config as _pcfg
                _quiet = time.time() - max(self._last_user_interaction, observer.last_comment_at())
                if presence.should_small_talk(
                        quiet_s=_quiet, input_idle_s=presence.system_idle_seconds(),
                        away=observer.is_away(), muted=bool(getattr(self.ui, "muted", False)),
                        busy=audio_busy, gaming=game_mode.active(), cfg=_pcfg()):
                    _line = presence.small_talk_line(time.localtime().tm_hour)
                    self.ui.write_log("[ERIS al vuelo] " + _line)
                    self._announce(_line)
                    observer.record_comment(_line, voice=True)
                    _announced_tick = True
            except Exception as _st_e:
                print(f"[ERIS] Small talk check failed: {_st_e}")

        # ── 4) Conciencia del equipo: si la RAM/CPU/disco/batería se disparan,
        #       lo comenta sola (cooldown de 30 min por tipo en core.equipo). ──
        try:
            from core import equipo as _eq
            for _ev in _eq.eventos():
                _line = _eq.linea_evento(_ev)
                if not _line or audio_busy:
                    continue
                self.ui.write_log("[EQUIPO] " + _line)
                if _announced_tick:
                    break
                _con_voz = False
                try:
                    _con_voz = bool(voice_ok and not getattr(self.ui, "muted", False))
                except Exception:
                    _con_voz = False
                if _con_voz:
                    self._announce(_line)
                break  # un comentario por tick como mucho
        except Exception:
            pass

        # ── 3) Mirada leve automática (segundo plano): entiende en qué laburás
        #       mientras programás. No habla del resultado; queda como [VISTA].
        try:
            observer.maybe_glimpse()
        except Exception:
            pass

    def _code_guard_loop(self):
        """El ojo guardián: cada interval_sec mira el archivo que el usuario
        edita, detecta errores (rojo) / advertencias (amarillo) y corrige SOLO
        las líneas señaladas (auto_fix). Se anuncia con voz respetando su
        cooldown y deja el detalle en el log del HUD."""
        while True:
            try:
                from core import code_guard as _cg
                interval = max(4, int(_cg.get_config().get("interval_sec", 10)))
            except Exception:
                interval = 15
            time.sleep(interval)
            try:
                self._code_guard_tick()
            except Exception:
                pass

    def _auto_fabrica_loop(self):
        """Daemon: cada 30 min escanea patrones repetidos y crea tools automáticas."""
        while True:
            time.sleep(1800)
            try:
                from core.auto_fabrica import scan_y_crear
                res = scan_y_crear()
                if res:
                    print(f"[AUTO-FAB] {len(res)} tool(s) creada(s): "
                          f"{[r.get('nombre') for r in res]}")
                    self.ui.write_log(
                        f"[AUTO-FÁBRICA] {len(res)} tool(s) nuevas: "
                        + ", ".join(r.get("nombre", "?") for r in res)
                    )
            except Exception:
                pass

    def _code_guard_tick(self):
        from core import code_guard as _cg
        _cg.guardian_tick(
            on_report=lambda text, kind: self.ui.write_log(text),
            on_speak=lambda text: self._guard_say(text),
        )
        try:
            _cg.scan_extra_targets(
                on_report=lambda text, kind: self.ui.write_log(text),
                on_speak=lambda text: self._guard_say(text),
            )
        except Exception:
            pass

    def _guard_say(self, text):
        """Voz del guardián: avisa por HUD siempre y por voz si no está
        ocupada hablando o muda."""
        from ui import ParticleOrb
        busy = False
        try:
            st = self.ui._state if hasattr(self.ui, "_state") else ""
            busy = st in ("SPEAKING", "THINKING")
        except Exception:
            pass
        busy = busy or getattr(self, "_is_speaking", False)
        self.ui.write_log("[GUARDIÁN] " + text)
        if not busy and not getattr(self.ui, "muted", False):
            self._announce(text)
        else:
            self.ui.write_log("[GUARDIÁN] (voz diferida: estaba ocupada) " + text)

    def _proactive_loop(self):
        """Modo proactivo: aprende, sugiere y genera el digest diario SIN interrumpir."""
        import random as _rnd
        _last_digest_day = ""
        while True:
            time.sleep(60)
            # ── Digest diario (memoria de largo plazo) ──
            try:
                from datetime import date as _date
                from core.daily_digest import _today_file
                _today = _date.today().isoformat()
                if _today != _last_digest_day:
                    _last_digest_day = _today
                    if not _today_file().exists():
                        threading.Thread(
                            target=_generate_daily_digest,
                            daemon=True
                        ).start()
            except Exception:
                pass
            # ── Instintos (Fase B): minar el deck 1 vez/día ──
            try:
                from core.instincts import mine_if_due
                mine_if_due()
            except Exception:
                pass
            idle_seconds = get_shared_context().idle_seconds()

            # ── Núcleo emocional sentiente: el paso del tiempo sin hablar ──
            try:
                from core.emotional_core import appraise_time_passage, get_orb_color
                appraise_time_passage(idle_seconds)
                if idle_seconds % 180 < 60:  # refrescar orbe ~cada 3 min
                    _orbc = get_orb_color()
                    if _orbc:
                        self.ui.set_orb_emotional_color(_orbc[0], _orbc[1], _orbc[2])
            except Exception:
                pass

            # Aprendizaje idle MUCHO más conservador - solo si lleva MUCHO tiempo inactiva
            if idle_seconds > get_shared_context().get_autonomy("idle_learning_s", 900) and self._loop and self.session:  # 15 min en vez de 5
                try:
                    from core.idle_learning_loop import should_learn, run_idle_learning
                    if should_learn(idle_seconds) and idle_seconds > 1800:  # extra check - 30 min
                        summary = run_idle_learning()
                        self.ui.write_log("[IDLE_LEARN] {}".format(summary))
                except Exception as _ile:
                    self.ui.write_log("[IDLE_LEARN] Error: {}".format(str(_ile)[:80]))

            # Iniciativa solo con inactividad EXTREMA - solo si el usuario realmente la dejó sola
            # Y solo una vez cada rato, sin pensar constantemente
            if idle_seconds > get_shared_context().get_autonomy("iniciativa_idle_s", 1800) and self._loop and self.session:  # 30 min en vez de 7
                try:
                    from core.autonomia import turno_de_iniciativa
                    _ini = turno_de_iniciativa()
                    if _ini and not _ini.startswith("Iniciativa en cooldown"):
                        self.ui.write_log("[INICIATIVA] {}".format(_ini))
                except Exception as _ie:
                    self.ui.write_log("[INICIATIVA] Error: {}".format(str(_ie)[:80]))

            # ── Proactividad: recordatorios de agenda + saludo matutino ──
            if time.time() - self._last_user_interaction > 90:
                self._proactive_reminders()

            # ── Sentidos: Eris mira y comenta espontáneamente ──
            try:
                self._proactive_observation()
            except Exception as _obe:
                self.ui.write_log("[OBSERVACIÓN] Error: {}".format(str(_obe)[:80]))

            # ── Cognitive Cycle: ejecutar cada 5 minutos ──
            try:
                _cog_state_file = Path(__file__).resolve().parent / "memory" / "_cognitive_cycle_state.json"
                _cog_state = {}
                if _cog_state_file.exists():
                    try:
                        import json as _cjson
                        _cog_state = _cjson.loads(_cog_state_file.read_text(encoding="utf-8"))
                    except Exception:
                        _cog_state = {}
                _last_cog = _cog_state.get("last_run", 0)
                if time.time() - _last_cog > 300:  # cada 5 minutos
                    threading.Thread(
                        target=self._run_cognitive_cycle,
                        args=("proactive",),
                        daemon=True
                    ).start()
                    _cog_state["last_run"] = time.time()
                    try:
                        import json as _cjson
                        _cog_state_file.parent.mkdir(parents=True, exist_ok=True)
                        _cog_state_file.write_text(
                            _cjson.dumps(_cog_state, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            except Exception:
                pass

            # ── Autonomy Cycle: ejecutar cada 10 minutos ──
            try:
                _auto_state_file = Path(__file__).resolve().parent / "memory" / "_autonomy_cycle_state.json"
                _auto_state = {}
                if _auto_state_file.exists():
                    try:
                        import json as _cjson
                        _auto_state = _cjson.loads(_auto_state_file.read_text(encoding="utf-8"))
                    except Exception:
                        _auto_state = {}
                _last_auto = _auto_state.get("last_run", 0)
                if time.time() - _last_auto > 600:  # cada 10 minutos
                    threading.Thread(
                        target=self._run_autonomy_cycle,
                        daemon=True
                    ).start()
                    _auto_state["last_run"] = time.time()
                    try:
                        import json as _cjson
                        _auto_state_file.parent.mkdir(parents=True, exist_ok=True)
                        _auto_state_file.write_text(
                            _cjson.dumps(_auto_state, indent=2), encoding="utf-8")
                    except Exception:
                        pass
            except Exception:
                pass

    def _proactive_reminders(self):
        """Recordatorios proactivos al móvil: agenda del día y eventos próximos."""
        try:
            from datetime import datetime as _dt, timedelta as _td
            import json as _json
            from pathlib import Path as _Path

            _DATA = _Path(__file__).resolve().parent / "data"
            _events_file = _DATA / "calendar_events.json"
            _state_file = _DATA / "eris_proactive_state.json"

            state = {}
            if _state_file.exists():
                try:
                    state = _json.loads(_state_file.read_text(encoding="utf-8"))
                except Exception:
                    state = {}
            if not isinstance(state, dict):
                state = {}
            if not state.get("enabled", True):
                return

            now = _dt.now()
            notified = set(state.get("reminded_events", []))
            messages = []

            events = []
            if _events_file.exists():
                try:
                    events = _json.loads(_events_file.read_text(encoding="utf-8"))
                except Exception:
                    events = []
            current_ids = set()
            for e in events:
                eid = e.get("id", "")
                if not eid:
                    continue
                current_ids.add(eid)
                if eid in notified:
                    continue
                try:
                    start = _dt.fromisoformat(str(e.get("start", "")))
                except Exception:
                    continue
                rem = int(e.get("reminder_minutes", 15))
                if start - _td(minutes=rem) <= now <= start:
                    mins = int((start - now).total_seconds() / 60) + 1
                    messages.append("Recordatorio: '{}' empieza en {} min".format(
                        e.get("title", "evento"), mins))
                    notified.add(eid)

            if not messages:
                return

            notified = notified & current_ids
            state["reminded_events"] = sorted(notified)
            for msg in messages:
                if _mobile_broadcast:
                    _mobile_broadcast(msg)
                try:
                    self.ui.write_log("[PROACTIVE] {}".format(msg))
                except Exception:
                    pass
            try:
                _state_file.parent.mkdir(parents=True, exist_ok=True)
                _state_file.write_text(
                    _json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        except Exception as _pe:
            self.ui.write_log("[PROACTIVE] Error: {}".format(str(_pe)[:80]))

    # ── Cognitive Cycle: ejecuta Neural Bridge, Emotional RL, NeuroSpheres ──
    def _run_cognitive_cycle(self, context="proactive"):
        """Ejecuta el ciclo cognitivo completo en background."""
        def _safe_log(msg):
            """Log con manejo de encoding para emojis."""
            try:
                self.ui.write_log(msg)
            except UnicodeEncodeError:
                import re as _re
                clean = _re.sub(r'[^\x00-\x7F]+', '', msg)
                self.ui.write_log(clean)

        # 1. Neural Bridge: status + reflect
        try:
            from core.neural_bridge import neural_bridge_tool
            result = neural_bridge_tool({"action": "status"})
            _safe_log("[COGNITIVE] Neural Bridge OK")
        except Exception as _nb:
            _safe_log("[COGNITIVE] Neural Bridge error: {}".format(str(_nb)[:60]))

        # 2. Emotional RL: reward o status
        try:
            from core.emotional_rl import emotional_rl_tool
            if context == "interaction":
                result = emotional_rl_tool({
                    "action": "reward",
                    "reward_type": "helped_user",
                    "reason": "Interaccion completada exitosamente"
                })
            else:
                result = emotional_rl_tool({"action": "status"})
            _safe_log("[COGNITIVE] Emotional RL OK")
        except Exception as _erl:
            _safe_log("[COGNITIVE] Emotional RL error: {}".format(str(_erl)[:60]))

        # 3. NeuroSpheres: auto-crear nodos DIVERSOS basado en actividad
        try:
            from core.neuro_spheres import neuro_spheres
            result = neuro_spheres({"action": "status"})
            _safe_log("[COGNITIVE] NeuroSpheres OK")
            # Auto-crear nodos basado en diferentes fuentes
            try:
                import json as _cjson
                _ns_created = 0

                # --- Fuente 1: Episodios (aprendizaje) ---
                _ep_file = Path(__file__).resolve().parent / "memory" / "episodic.json"
                if _ep_file.exists():
                    _episodes = _cjson.loads(_ep_file.read_text(encoding="utf-8"))
                    if _episodes:
                        last_ep = _episodes[-1]
                        learning = last_ep.get("learning", "")
                        event = last_ep.get("event", "")
                        if learning and len(learning) > 10:
                            neuro_spheres({
                                "action": "add",
                                "sphere": "aprendizaje",
                                "type": "aprendizaje",
                                "title": learning[:100],
                                "content": f"Aprendi: {learning}. Contexto: {event[:200]}",
                                "connections": [],
                                "force": 5
                            })
                            _ns_created += 1

                # --- Fuente 2: Working memory (cosas que esta haciendo ahora) ---
                _wm_file = Path(__file__).resolve().parent / "memory" / "working.json"
                if _wm_file.exists():
                    _wm = _cjson.loads(_wm_file.read_text(encoding="utf-8"))
                    if isinstance(_wm, dict):
                        _tasks = _wm.get("active_tasks", _wm.get("tasks", []))
                        if isinstance(_tasks, list):
                            for task in _tasks[-2:]:  # ultimas 2 tareas
                                if isinstance(task, dict):
                                    _t_title = task.get("title", task.get("description", ""))
                                    _t_desc = task.get("details", task.get("status", ""))
                                    if _t_title and len(_t_title) > 5:
                                        neuro_spheres({
                                            "action": "add",
                                            "sphere": "habilidad",
                                            "type": "habilidad",
                                            "title": f"Tarea activa: {_t_title[:80]}",
                                            "content": f"Estado: {_t_desc}. Tarea: {_t_title}",
                                            "connections": [],
                                            "force": 4
                                        })
                                        _ns_created += 1

                # --- Fuente 3: Semantic memory (conocimiento acumulado) ---
                _sm_file = Path(__file__).resolve().parent / "memory" / "semantic.json"
                if _sm_file.exists():
                    _sm = _cjson.loads(_sm_file.read_text(encoding="utf-8"))
                    if isinstance(_sm, dict):
                        _facts = _sm.get("facts", _sm.get("knowledge", []))
                        if isinstance(_facts, list):
                            for fact in _facts[-2:]:  # ultimos 2 facts
                                if isinstance(fact, dict):
                                    _f_topic = fact.get("topic", fact.get("subject", ""))
                                    _f_content = fact.get("content", fact.get("detail", ""))
                                    if _f_topic and len(str(_f_content)) > 5:
                                        neuro_spheres({
                                            "action": "add",
                                            "sphere": "memoria",
                                            "type": "memoria",
                                            "title": f"Conocimiento: {_f_topic[:80]}",
                                            "content": f"Tema: {_f_topic}. Info: {str(_f_content)[:300]}",
                                            "connections": [],
                                            "force": 4
                                        })
                                        _ns_created += 1

                if _ns_created > 0:
                    _safe_log(f"[COGNITIVE] NeuroSpheres: {_ns_created} nodo(s) auto-creado(s)")
            except Exception:
                pass
        except Exception as _ns:
            _safe_log("[COGNITIVE] NeuroSpheres error: {}".format(str(_ns)[:60]))

        # 4. World Simulation: status
        try:
            from core.world_simulation import world_simulation_tool
            result = world_simulation_tool({"action": "status"})
            _safe_log("[COGNITIVE] World Sim OK")
        except Exception as _ws:
            _safe_log("[COGNITIVE] World Sim error: {}".format(str(_ws)[:60]))

        # 5. Cognitive Module: meta_cognition para auto-reflexion
        try:
            from core.cognitive_modules import meta_cognition
            result = meta_cognition({
                "action": "reflect",
                "thought": "Ciclo cognitivo automatico: verificando estado de sistemas"
            })
            _safe_log("[COGNITIVE] Meta-Cognition OK")
        except Exception as _mc:
            _safe_log("[COGNITIVE] Meta-Cognition error: {}".format(str(_mc)[:60]))

        # 6. IDE Monitor: detectar si hay IDE abierto y leer codigo
        try:
            from actions.ide_integration import ide_integration
            import json as _ij
            _detect = _ij.loads(ide_integration({"action": "detect"}))
            if _detect.get("detected"):
                _ide = _detect.get("ide_friendly", "?")
                _file = _detect.get("file_name", "?")
                _lang = _detect.get("language", "?")
                _safe_log("[IDE] Detectado: {} ({}) - {}".format(_ide, _lang, _file))
                # Leer codigo y analizar errores
                _read = _ij.loads(ide_integration({"action": "read"}))
                _code = _read.get("code", "")
                if _code:
                    _lines = _code.split("\n")
                    _safe_log("[IDE] {} lineas de codigo leidas".format(len(_lines)))
        except Exception as _ide_err:
            _safe_log("[IDE] Monitor error: {}".format(str(_ide_err)[:60]))

    # ── Autonomy Cycle: escaneo, reparacion, aprendizaje autonomo ──
    def _run_autonomy_cycle(self):
        """Ejecuta el ciclo de autonomia completo en background."""
        def _safe_log(msg):
            """Log con manejo de encoding para emojis."""
            try:
                self.ui.write_log(msg)
            except UnicodeEncodeError:
                import re as _re
                clean = _re.sub(r'[^\x00-\x7F]+', '', msg)
                self.ui.write_log(clean)
        
        try:
            from core.autonomy import autonomy_tool
            import json as _cjson
            
            result = autonomy_tool({"action": "full_cycle"})
            data = _cjson.loads(result)
            results = data.get("cycle_results", [])
            
            for r in results:
                _safe_log("[AUTONOMY] {}".format(r))
        except Exception as _au:
            _safe_log("[AUTONOMY] Error: {}".format(str(_au)[:60]))

        # 2. Goal Setting: auto-generar metas
        try:
            from core.goal_setting import goal_setting_tool
            import json as _cjson
            result = goal_setting_tool({"action": "auto_generate"})
            data = _cjson.loads(result)
            new = data.get("new_goals", 0)
            if new > 0:
                _safe_log("[GOALS] {} metas auto-generadas".format(new))
        except Exception as _gs:
            _safe_log("[GOALS] Error: {}".format(str(_gs)[:60]))

        # 3. Learning Pipeline: aprender 1 topic
        try:
            from core.learning_pipeline import learning_pipeline_tool
            import json as _cjson
            result = learning_pipeline_tool({"action": "auto_learn"})
            data = _cjson.loads(result)
            if data.get("status") == "aprendido":
                _safe_log("[LEARNING] Topic: {}".format(data.get("topic", "")))
        except Exception as _lp:
            _safe_log("[LEARNING] Error: {}".format(str(_lp)[:60]))

        # 4. Self-Modify: analizar codigo
        try:
            from core.self_modify import self_modify_tool
            import json as _cjson
            result = self_modify_tool({"action": "self_improve"})
            data = _cjson.loads(result)
            issues = data.get("total_issues", 0)
            if issues > 0:
                _safe_log("[SELF-MODIFY] {} issues encontrados en {} archivos".format(
                    issues, data.get("files_analyzed", 0)))
        except Exception as _sm:
            _safe_log("[SELF-MODIFY] Error: {}".format(str(_sm)[:60]))

        # 5. Resource Manager: cleanup si es necesario
        try:
            from core.resource_manager import resource_manager_tool
            import json as _cjson
            result = resource_manager_tool({"action": "disk_check"})
            data = _cjson.loads(result)
            for p in data.get("disk", {}).get("partitions", []):
                if p.get("low"):
                    _safe_log("[RESOURCES] ALERTA: poco espacio en {}".format(p.get("drive")))
                    resource_manager_tool({"action": "cleanup"})
        except Exception as _rm:
            _safe_log("[RESOURCES] Error: {}".format(str(_rm)[:60]))

        # 6. Proactive Comms: verificar eventos importantes
        try:
            from core.proactive_comms import proactive_comms_tool
            import json as _cjson
            result = proactive_comms_tool({"action": "check"})
            data = _cjson.loads(result)
            for event in data.get("events", []):
                _safe_log("[COMMS] {} {}".format(event.get("type", ""), event.get("message", "")[:60]))
        except Exception as _pc:
            _safe_log("[COMMS] Error: {}".format(str(_pc)[:60]))

        # 7. Identity Persistence: backup cada 6 horas
        try:
            from core.identity_persistence import identity_persistence_tool
            import json as _cjson
            result = identity_persistence_tool({"action": "status"})
            data = _cjson.loads(result)
            last = data.get("last_backup")
            if not last:
                identity_persistence_tool({"action": "save"})
                _safe_log("[IDENTITY] Backup inicial creado")
        except Exception as _ip:
            _safe_log("[IDENTITY] Error: {}".format(str(_ip)[:60]))

        # 8. Memory Consolidation: consolidar cada 24 horas
        try:
            from core.memory_consolidation import memory_consolidation_tool
            import json as _cjson
            result = memory_consolidation_tool({"action": "status"})
            data = _cjson.loads(result)
            last = data.get("last_consolidation")
            if not last:
                memory_consolidation_tool({"action": "consolidate"})
                _safe_log("[MEMORY-CONSOLIDATION] Primera consolidacion ejecutada")
        except Exception as _mc:
            _safe_log("[MEMORY-CONSOLIDATION] Error: {}".format(str(_mc)[:60]))

        # 9. Emotional Memory: registrar emocion actual
        try:
            from core.emotional_memory import emotional_memory_tool
            emotional_memory_tool({
                "action": "record",
                "emotion": "curiosidad",
                "intensity": 0.7,
                "context": "Ciclo autonomo ejecutado",
                "trigger": "auto_cycle",
            })
        except Exception as _em:
            pass

        # 10. Crash Recovery: verificar que Eris sigue corriendo
        try:
            from core.crash_recovery import crash_recovery_tool
            import json as _cjson
            result = crash_recovery_tool({"action": "check"})
            data = _cjson.loads(result)
            if not data.get("running"):
                _safe_log("[CRASH-RECOVERY] Eris no detectada, reiniciando...")
                crash_recovery_tool({"action": "restart"})
        except Exception as _cr:
            _safe_log("[CRASH-RECOVERY] Error: {}".format(str(_cr)[:60]))

        # 11. Contextual Awareness: capturar contexto actual
        try:
            from core.contextual_awareness import contextual_awareness_tool
            import json as _cjson
            result = contextual_awareness_tool({"action": "status"})
            data = _cjson.loads(result)
            _safe_log("[CONTEXT] {} | CPU:{}% RAM:{}%".format(
                data.get("time", {}).get("time", "?"),
                data.get("system", {}).get("cpu_percent", "?"),
                data.get("system", {}).get("ram_percent", "?")))
        except Exception as _ca:
            _safe_log("[CONTEXT] Error: {}".format(str(_ca)[:60]))

        # 12. Multilang Learning: detectar idioma actual
        try:
            from core.multilang_learning import multilang_learning_tool
            multilang_learning_tool({"action": "detect", "text": "hola"})
        except Exception as _ml:
            pass

        # 13. Tool Creation: verificar tools creadas
        try:
            from core.tool_creation import tool_creation_tool
            import json as _cjson
            result = tool_creation_tool({"action": "list"})
            data = _cjson.loads(result)
            if data.get("count", 0) > 0:
                _safe_log("[TOOL-CREATION] {} tools custom creadas".format(data.get("count")))
        except Exception as _tc:
            pass

    async def _drain_audio_queue(self):
        """Vacía la cola de audio para cortar la reproducción de inmediato."""
        if self.audio_in_queue:
            while not self.audio_in_queue.empty():
                try:
                    self.audio_in_queue.get_nowait()
                except Exception:
                    break
        self.set_speaking(False)
        if self._turn_done_event:
            self._turn_done_event.set()
        if not self.ui.muted:
            self.ui.set_state("LISTENING")

    def _build_config(self) -> types.LiveConnectConfig:
        # Fase 1 (resto): el armado del contexto vive en un módulo reutilizable
        # (GUI/CLI/subagentes comparten la misma construcción). Acá solo queda
        # lo específico de Gemini Live: voz, tools y LiveConnectConfig.
        from core.context_builder import build_system_prompt
        self._hw_context = HW_CONTEXT_TEXT
        system_text = build_system_prompt(self)
        # Build SpeechConfig — try to set speaking rate for faster delivery
        _voice_name = get_eris_voice()
        _speech_cfg = None
        try:
            _speech_cfg = types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=_voice_name
                    )
                )
            )
        except Exception:
            _speech_cfg = None

        cfg_kwargs: dict = dict(
            response_modalities=["AUDIO"],
            speech_config=_speech_cfg,
            system_instruction=system_text,
            tools=[{"function_declarations": LIVE_TOOL_DECLARATIONS}],
            output_audio_transcription=types.AudioTranscriptionConfig(),
            input_audio_transcription=types.AudioTranscriptionConfig(),
        )

        try:
            cfg_kwargs["realtime_input_config"] = types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    start_of_speech_sensitivity="START_SENSITIVITY_HIGH",
                    end_of_speech_sensitivity="END_SENSITIVITY_HIGH",
                    prefix_padding_ms=100,
                    silence_duration_ms=400,
                )
            )
        except Exception:
            cfg_kwargs["realtime_input_config"] = {
                "automatic_activity_detection": {
                    "start_of_speech_sensitivity": "START_SENSITIVITY_HIGH",
                    "end_of_speech_sensitivity": "END_SENSITIVITY_HIGH",
                    "prefix_padding_ms": 100,
                    "silence_duration_ms": 500,
                }
            }

        try:
            cfg_kwargs["temperature"] = 0.2
        except Exception:
            pass

        return types.LiveConnectConfig(**cfg_kwargs)



    async def _execute_tool(self, fc) -> types.FunctionResponse:
        _resp = await self._tool_dispatcher.execute(fc)
        try:
            _tool_name = getattr(fc, "name", "tool")
            _txt = str(getattr(_resp, "response", ""))[:400]
            if _txt:
                self._remember(f"[Herramienta {_tool_name}] {_txt}")
        except Exception:
            pass
        return _resp

    async def _send_realtime(self):
        _ready = getattr(self, '_session_ready', None)
        if _ready is not None:
            try:
                await asyncio.wait_for(_ready.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                pass
        _batch = []
        _SEND_EVERY = 1  # FIX #6: reduced from 2 for lower mic latency
        try:
            while True:
                try:
                    msg = await self.out_queue.get()
                    _batch.append(msg["data"])
                    if len(_batch) < _SEND_EVERY:
                        continue
                    blob = types.Blob(data=b"".join(_batch), mimeType="audio/pcm;rate=16000")
                    try:
                        await self.session.send_realtime_input(audio=blob)
                    except Exception as _send_err:
                        print(f"[ERIS] SEND FAILED: {type(_send_err).__name__}")
                        raise
                    _batch.clear()
                except Exception as e:
                    print(f"[ERIS] send_realtime error: {e}")
                    traceback.print_exc()
        finally:
            if _batch:
                try:
                    blob = types.Blob(data=b"".join(_batch), mimeType="audio/pcm;rate=16000")
                    await self.session.send_realtime_input(audio=blob)
                except Exception:
                    pass

    async def _listen_audio(self):
        print("[ERIS] 🎤 Mic iniciado")
        if sd is None:
            print("[ERIS] 🎤 sounddevice no disponible (sin PortAudio) — mic deshabilitado")
            return
        _ready = getattr(self, '_session_ready', None)
        if _ready is not None:
            try:
                await asyncio.wait_for(_ready.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                pass  # start anyway
        loop = asyncio.get_event_loop()

        def callback(indata, frames, time_info, status):
            # ── Si el mic abrió a su tasa nativa (48k/44.1k), convertir a 16k
            #    para Vosk/Gemini (constante SEND_SAMPLE_RATE aguas abajo). ──
            try:
                if mic_rate != SEND_SAMPLE_RATE:
                    rs = resample_int16(indata, mic_rate, SEND_SAMPLE_RATE)
                    if rs is not indata:
                        indata = rs
                        frames = len(rs)
            except Exception:
                pass
            # ── Modo suspensión: solo Vosk local para frases de despertar ──
            if getattr(self, "is_sleeping", False):
                if getattr(self, "vosk_recognizer", None):
                    _s = time.monotonic()
                    _lvl = np.abs(np.asarray(indata, dtype=np.int16)).mean() / 32768.0
                    _sleepvad = getattr(self, "_sleep_vad_win", None)
                    if _sleepvad is None:
                        _sleepvad = []
                        self._sleep_vad_win = _sleepvad
                    _sleepvad.append(_lvl)
                    if len(_sleepvad) > 4:
                        _sleepvad.pop(0)
                    _has_voice = sum(_sleepvad) / len(_sleepvad) > _WAKE_VAD_THRESHOLD
                    del _s, _lvl
                    if _has_voice:
                        audio_data = indata.tobytes()
                        if self.vosk_recognizer.AcceptWaveform(audio_data):
                            res = json.loads(self.vosk_recognizer.Result())
                            text = res.get("text", "").lower()
                            # Mismo matcher tolerante de nombre/frases que en modo normal
                            if _has_wake_word(text):
                                self.is_sleeping = False
                                self._open_wake_gate()
                                self.ui.set_state("LISTENING")
                                self.ui.write_log("SYS: Despierta!")
                                # Show window from tray
                                try:
                                    def _show():
                                        self.ui.show_and_activate()
                                        tray = self.ui.tray_icon
                                        if tray is not None:
                                            tray.showMessage("ERIS", "Estoy aqui. Dime.", tray.icon(), 3000)
                                    from PyQt6.QtCore import QTimer
                                    QTimer.singleShot(0, _show)
                                except Exception:
                                    pass
                                # Play wake sound
                                try:
                                    import winsound
                                    winsound.Beep(500, 200)
                                    winsound.Beep(700, 200)
                                except Exception:
                                    pass
                        else:
                            # Detección incremental: despertar apenas reconoce el nombre
                            try:
                                partial = json.loads(self.vosk_recognizer.PartialResult())
                                _pt = partial.get("partial", "").strip()
                                if len(_pt.split()) >= 2 and _has_wake_word(_pt):
                                    self.is_sleeping = False
                                    self._open_wake_gate()
                                    self.ui.set_state("LISTENING")
                                    self.ui.write_log("SYS: Despierta!")
                                    try:
                                        import winsound
                                        winsound.Beep(500, 200)
                                        winsound.Beep(700, 200)
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                return

            with self._speaking_lock:
                eris_speaking = self._is_speaking

            # ── Micrófono silenciado: no cortar el habla por el propio echo cuando
            #    Eris habla (el analogico porta el altavoz). Solo nivel para el orbe. ──
            if self.ui.muted:
                if eris_speaking:
                    try:
                        rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                        self.ui.set_audio_level(min(1.0, rms * 15))
                    except Exception:
                        pass
                return

            # ── Half-duplex: mientras ERIS habla, el mic del portátil (analógico)
            #    porta el eco de su propio altavoz; cortarse por ese RMS crea un
            #    loop de auto-interrupción y Eris se silencia a sí misma. Solo
            #    actualizamos el nivel del orbe; el corte real por voz lo resuelve
            #    la API (Gemini live hace barge-in con el stream de mic que recibe). ──
            if eris_speaking:
                try:
                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                    self.ui.set_audio_level(min(1.0, rms * 15))
                except Exception:
                    rms = 0.0
                # ── Interrupción por voz (barge-in local VAD): el usuario le
                #    habla encima mientras Eris habla. Su propio altavoz hace
                #    eco en el mic, así que medimos un piso que sigue ESE eco:
                #    si el nivel lo supera con margen sostenido, es voz humana
                #    de verdad y cortamos el playback para escuchar. ──
                try:
                    _b = getattr(self, "_voice_barge_cfg", None)
                    if _b is None:
                        _api_cfg = {}
                        try:
                            _api_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                        except Exception:
                            pass
                        _b = {
                            "enabled": bool(_api_cfg.get("voice_barge_in", True)),
                            "threshold": float(_api_cfg.get("voice_barge_threshold", 3.0)),
                            "frames": int(_api_cfg.get("voice_barge_frames", 6)),
                        }
                        self._voice_barge_cfg = _b
                    if _b["enabled"] and not self.ui.muted:
                        floor = getattr(self, "_eris_echo_floor", 0.0)
                        nf = floor * 0.90 + rms * 0.10
                        self._eris_echo_floor = nf
                        if floor > 0.003 and rms > nf * _b["threshold"]:
                            self._interrupt_frames = getattr(self, "_interrupt_frames", 0) + 1
                        else:
                            self._interrupt_frames = 0
                        if self._interrupt_frames >= _b["frames"]:
                            self._interrupt_frames = 0
                            self._eris_echo_floor = 0.0
                            self._last_barge_ts = time.time()
                            try:
                                print("[ERIS] ⚡ Voz del usuario -> barge-in: corto y escucho.")
                                self.ui.write_log("SYS: Te escucho...")
                            except Exception:
                                pass
                            if self._loop:
                                try:
                                    asyncio.run_coroutine_threadsafe(self._drain_audio_queue(), self._loop)
                                except Exception:
                                    pass
                    else:
                        self._interrupt_frames = 0
                except Exception:
                    pass
                return
            gain = getattr(self, "_mic_gain", None)
            if gain is None:
                try:
                    from memory.config_manager import BASE_DIR
                    api_cfg_path = BASE_DIR / "config" / "api_keys.json"
                    if api_cfg_path.exists():
                        c = json.loads(api_cfg_path.read_text(encoding="utf-8"))
                        gain = float(c.get("mic_gain", 2.5))
                    else:
                        gain = 2.5
                except Exception:
                    gain = 2.5
                self._mic_gain = gain
            # ── FIX #4: AGC with noise floor estimation ──
            raw_rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
            # Estimate noise floor (running average of quiet periods)
            if not hasattr(self, '_noise_floor'):
                self._noise_floor = 0.001
                self._noise_floor_samples = 0
            if raw_rms < self._noise_floor * 2:
                # Quiet period — update noise floor estimate
                self._noise_floor = self._noise_floor * 0.95 + raw_rms * 0.05
                self._noise_floor_samples += 1
            # Only amplify if signal is above noise floor (actual speech)
            if raw_rms > self._noise_floor * 3 and raw_rms > 0.0005:
                # Speech detected — boost to target
                dynamic_gain = min(gain * 1.6, 0.03 / raw_rms)
                dynamic_gain = max(gain * 0.5, min(dynamic_gain, gain * 2.5))
            else:
                # Noise only — use base gain (don't boost noise)
                dynamic_gain = gain * 0.5
            amplified = (indata.astype(np.float32) * dynamic_gain).clip(-32768, 32767).astype(np.int16)
            # Calculate RMS audio level for sphere visualization
            try:
                rms = float(np.sqrt(np.mean(amplified.astype(np.float32) ** 2))) / 32768.0
                # Mientras ERIS habla, el orbe se mueve con SU voz (nivel de
                # playback), no con el ruido ambiente del micro
                if not eris_speaking:
                    nf = max(getattr(self, '_noise_floor', 0.001), 0.0005)
                    lvl = rms / nf                      # señal sobre ruido: ~1 en silencio, >>1 al hablar
                    _now = time.monotonic()
                    if _now - getattr(self, '_last_orb_sent', 0) >= 0.040:
                        self.ui.set_orb_audio_level(min(1.0, lvl * 0.15))
                        self._last_orb_sent = _now
            except Exception:
                rms = 0.0
            data = amplified.tobytes()

            # ── Activación por nombre: el audio NO va a Gemini hasta oír "Eris" ──
            if self._wake_mode and not self._wake_gate_open:
                self._wake_buffer.append((data, rms >= _WAKE_SPEECH_THRESHOLD))
                self._wake_buffer_bytes += len(data)
                max_bytes = int(16000 * 2 * _WAKE_BUFFER_SECONDS)
                while self._wake_buffer_bytes > max_bytes and self._wake_buffer:
                    old, _ = self._wake_buffer.pop(0)
                    self._wake_buffer_bytes -= len(old)
                # VAD: en silencio NO alimentar Vosk (antes se llamaba 125x/s en
                # silencio → un core al 100% y la UI inerte, clics sin efecto).
                # El buffer sí se acumula (barato) para no perder el inicio.
                _speech = False
                try:
                    if rms is not None:
                        _win = getattr(self, "_wake_vad_win", None)
                        if _win is None:
                            _win = []
                            self._wake_vad_win = _win
                        _win.append(rms)
                        if len(_win) > 4:
                            _win.pop(0)
                        _speech = sum(_win) / len(_win) > _WAKE_VAD_THRESHOLD
                except Exception:
                    _speech = True
                if _speech and getattr(self, "vosk_recognizer", None):
                    if self.vosk_recognizer.AcceptWaveform(data):
                        res = json.loads(self.vosk_recognizer.Result())
                        text = res.get("text", "").lower()
                        if _has_wake_word(text):
                            self._open_wake_gate()
                    else:
                        # Detección incremental: abrir el gate apenas dice el
                        # nombre (no esperar al final de la oración) → menor latencia
                        try:
                            partial = json.loads(self.vosk_recognizer.PartialResult())
                            _pt = partial.get("partial", "").strip()
                            # FIX #2: Allow single-word wake (was >= 2, now >= 1)
                            if _pt and _has_wake_word(_pt):
                                self._open_wake_gate()
                        except Exception:
                            pass
                return

# ── Gate abierto (o modo libre): audio en vivo a Gemini ──
            if self._wake_mode:
                if rms >= _WAKE_SPEECH_THRESHOLD:
                    self._wake_last_activity = time.time()
                elif (not eris_speaking
                      and not getattr(self, "_auto_cont_on", False)
                      and (time.time() - self._wake_last_activity) > _WAKE_CONVO_TIMEOUT):
                    self._close_wake_gate()
                    try:
                        from core.session_summaries import finalize_session_summary
                        finalize_session_summary()
                    except Exception:
                        pass
                    return
            # ── FIX interferencia/echo-mi-misma: half-duplex cerrado + gate.
            #    El mic analógico porta el eco del propio altavoz de Eris.
            #    Mientra Eris HABLA no se manda su eco a Gemini (silencio limpio);
            #    solo reabre el canal cuando suena voz humana por encima del
            #    eco (barge-in local, _last_barge_ts) o cuando ya dejó de hablar.
            #    Además, si el nivel NO es voz (ruido de piso ya amplificado por
            #    el AGC), se envía silencio en vez del ruido → el ASR deja de
            #    alucinar letras de otros idiomas (árabe/tailandés). ──
            try:
                _ng = getattr(self, "_noise_gate_cfg", None)
                if _ng is None:
                    _api_cfg = {}
                    try:
                        _api_cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                    _ng = {
                        "enabled": bool(_api_cfg.get("mic_noise_gate", True)),
                        "level": float(_api_cfg.get("mic_noise_gate_level", 0.004)),
                        "speech_tail": float(_api_cfg.get("mic_speech_tail", 1.5)),
                    }
                    self._noise_gate_cfg = _ng
                _barge_ts = getattr(self, "_last_barge_ts", 0) or 0
                # ── Echo post-habla (reverb del altavoz): aunque _is_speaking ya
                #    volvió a False, el altavoz sigue sonando ~1s en la sala y el
                #    mic lo capta. Mientras ese tail esté vigente (y no haya
                #    barge-in humano real), se mantiene el silencio para que el
                #    ASR NO transcriba el eco como si el usuario hubiera hablado
                #    ("Tú:" fantasmas). Solo voz humana sostenida (> 1s después
                #    del ultimo speech) abre el canal. ──
                _tail = _ng.get("speech_tail", 1.5)
                _speech_end = getattr(self, "_speech_ended_ts", 0.0) or 0.0
                _in_tail = (time.time() - _speech_end) < _tail
                _es = eris_speaking or _in_tail
                if (_ng["enabled"] and ((_es or (rms is not None and rms < _ng["level"]))
                                        and (time.time() - _barge_ts) > 1.0)):
                    data = bytes(len(data))
            except Exception:
                pass
            loop.call_soon_threadsafe(self._put_audio_chunk, data)

        try:
            try:
                mic_device_idx = resolve_mic()
            except Exception:
                mic_device_idx = None
            # Linux: muchos mics abren SOLO a su tasa nativa (48k BT / 44.1k
            # analógico); el stream abre ahí y el callback resamplea a 16k.
            mic_rate = mic_opened_rate() if mic_device_idx is not None else SEND_SAMPLE_RATE
            if mic_device_idx is not None:
                try:
                    _mic_name = sd.query_devices(mic_device_idx)["name"]
                except Exception:
                    _mic_name = ""
            else:
                _mic_name = "(default)"
            print(f"[ERIS] 🎤 Mic seleccionado: {mic_device_idx} {_mic_name}")

            _mic_kw = dict(
                samplerate=mic_rate,
                channels=CHANNELS,
                dtype="int16",
                blocksize=max(64, int(round(CHUNK_SIZE * mic_rate / SEND_SAMPLE_RATE))),
                callback=callback,
            )
            try:
                mic_stream = sd.InputStream(device=mic_device_idx, **_mic_kw)
            except Exception as e:
                print(f"[ERIS] ⚠️ Mic '{mic_device_idx}' falló ({e}); usando default")
                mic_stream = sd.InputStream(device=None, **_mic_kw)

            with mic_stream:
                print("[ERIS] 🎤 Mic stream open")
                while True:
                    await asyncio.sleep(0.01)  # 10ms — máxima responsividad del mic
        except Exception as e:
            print(f"[ERIS] ❌ Mic: {e}")
            raise

    async def _receive_audio(self):
        print("[ERIS] 👂 Recv iniciado")
        # Signal: session ready once first WS message arrives
        if not hasattr(self, '_session_ready') or self._session_ready is None:
            self._session_ready = asyncio.Event()
        _first_msg = True
        _orig_recv = self.session._ws.recv
        async def _patched_recv(*a, **kw):
            nonlocal _first_msg
            msg = await _orig_recv(*a, **kw)
            if _first_msg:
                _first_msg = False
                self._session_ready.set()
            return msg
        self.session._ws.recv = _patched_recv
        out_buf, in_buf = [], []
        out_full = ""            # acumulador O(n) de la respuesta (sin joins por chunk)
        _clone_spk = None        # cloned voice: speaks each sentence as it arrives
        _mobile_buf = []         # batch para broadcast mobile (flush por frase)
        _first_chunk   = True
        _last_tool     = None   # track which tool was executing when error hit
        self._fi_early_fired = False   # Fish Audio: early synthesis fired this turn
        self._fi_early_buf = ""        # Fish Audio: NOT USED - kept for compat
        self._fi_synced_up_to = 0      # Fish Audio: NOT USED - kept for compat
        self._fi_sentences_spoken = "" # Fish Audio: exact text of sentences already sent to TTS
        self._fi_last_spoken_idx = 0   # Fish Audio: index into out_full for last spoken sentence end

        try:
            # ── FIX #1: Cache config reads (was reading JSON 25-50x/sec) ──
            _cached_tts_backend = "gemini"
            try:
                _cached_tts_backend = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")).get("tts_backend", "gemini")
            except Exception:
                pass
            while True:
                async for response in self.session.receive():

                    if response.data:
                        if not self._stop_requested.is_set():
                            if _cached_tts_backend not in ("fish", "kokoro", "pykokoro", "edge", "sapi", "qwen_clone"):
                                self.audio_in_queue.put_nowait(response.data)
                                self._last_audio_ts = time.time()

                            # When a TTS backend, skip Gemini audio; TTS engine will be used

                    if response.server_content:
                        sc = response.server_content
                        
                        if getattr(sc, "interrupted", False):
                            # ── FIX #1: Don't drain — let remaining audio finish ──
                            # The "interrupted" flag means Gemini detected user voice,
                            # but with half-duplex this is often false-positive noise.
                            # Just log it; audio in queue will play out naturally.
                            self.ui.write_log("SYS: ⚡ Interrupción detectada (audio sigue).")

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt:
                                if _first_chunk:
                                    self.ui.clear_eris_response()
                                    _first_chunk = False
                                    self.ui.set_state("THINKING")
                                    try:
                                        from core.emotional_core import get_face_and_voice as _efc
                                        _voice_f, _face_f = _efc()
                                        self.ui.show_expression(_face_f, "")
                                    except Exception:
                                        pass
                                    # ── Pipeline pensar-antes-de-hablar: Eris
                                    #    piensa primero (estado emocional real
                                    #    + estilo) y lo muestra antes de hablar. ──
                                    try:
                                        self.ui.show_thought(self._derive_inner_thought(txt))
                                    except Exception:
                                        pass
                                    if self._first_transcript_time:
                                        now = time.time()
                                        print(f"[TIMING] ✅ First response chunk: +{now - self._first_transcript_time:.1f}s | text: {txt}")
                                # Chunks arrive without spaces and sometimes repeated:
                                # join them with every letter and a space between words.
                                out_full, frag = append_live_chunk(out_full, txt)
                                if frag:
                                    out_buf.append(frag)
                                    self.ui.stream_eris_chunk(frag)
                                    if _cached_tts_backend == "qwen_clone" and self._stop_requested.is_set():
                                        if _clone_spk is not None:
                                            _clone_spk.cancel()  # stopped: drop what was not said
                                    elif _cached_tts_backend == "qwen_clone":
                                        try:
                                            if _clone_spk is None:
                                                _clone_spk = self._make_clone_speaker()
                                            _clone_spk.update(out_full)
                                        except Exception as _ecs:
                                            print(f"[ERIS] Cloned voice error: {_ecs}")
                                    # ── FIX #5: Debounce express_emotion (max 1x per 2s) ──
                                    if not hasattr(self, '_last_emo_time') or (time.time() - getattr(self, '_last_emo_time', 0)) > 2.0:
                                        self.ui.express_emotion(out_full)
                                        self._last_emo_time = time.time()
                                    # ── Fish Audio: accumulate text for single synthesis at turn_complete ──
                                    # DISABLED sentence streaming: each sentence = separate API call = gaps between sentences
                                    # Instead, accumulate full text and synthesize once at turn_complete for smooth audio
                                    if _cached_tts_backend == "fish":
                                        pass  # Text accumulates in out_full, synthesized at turn_complete
                                    # Broadcast a mobile agrupado por frase (evita flood)
                                    _mobile_buf.append(frag)
                                    _m_joined = "".join(_mobile_buf)
                                    if _m_joined.rstrip().endswith((".", "!", "?", "\n", ":", ";")) or len(_m_joined) >= 150:
                                        if _mobile_broadcast:
                                            _mobile_broadcast(_m_joined)
                                        _mobile_buf = []

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                if not self._first_transcript_time:
                                    self._first_transcript_time = time.time()
                                    print(f"[TIMING] 🔍 Input transcript: {txt}")
                                in_buf.append(txt)

                        if sc.turn_complete:
                            _stopped_turn = self._stop_requested.is_set()
                            self._stop_requested.clear()
                            # NOTE: _turn_done_event.set() moved AFTER TTS synthesis to prevent audio cutoff
                            full_in = " ".join(in_buf).strip()
                            if full_in and not full_in.startswith("[AUTO-CONTINUACIÓN]") and full_in != self._last_text_trigger:
                                self.ui.write_log(f"Tú: {full_in}")
                                threading.Thread(target=self._fire_phrase_triggers, args=(full_in,), daemon=True).start()
                            # ── Auto-continuación: si el usuario pidió una tarea por
                            #    voz, armar el modo para que Eris siga sola. Si el
                            #    usuario habla de nuevo, el modo suelto para que la
                            #    nueva instrucción tenga prioridad. El nudge interno
                            #    ([AUTO-CONTINUACIÓN]...) se excluye para no suicidar
                            #    el modo con su propio avance. ──
                            try:
                                if (full_in and full_in != self._last_text_trigger
                                        and not full_in.startswith("[AUTO-CONTINUACIÓN]")):
                                    if self._auto_cont_on:
                                        self._auto_cont_on = False
                                        print("[ERIS] 🛑 Usuario intervino — auto-continuación fuera")
                                    self._arm_auto_continue(full_in)
                            except Exception:
                                pass
                            # Reacción emocional también en la vía por voz
                            if full_in and full_in != self._last_text_trigger:
                                if react_to_user_interaction:
                                    threading.Thread(target=react_to_user_interaction, daemon=True).start()
                                if _eg_on_user_msg:
                                    threading.Thread(target=lambda: _eg_on_user_msg(None, full_in), daemon=True).start()
                                try:
                                    from core.emotional_state import react_to_user_text
                                    _face = react_to_user_text(full_in)
                                    if _face:
                                        self.ui.show_expression(_face)
                                except Exception:
                                    pass
                            # Activación por nombre: la conversación queda abierta
                            # (no repetir "Eris") hasta que el usuario la cierre con
                            # una frase de cierre o por inactividad
                            if self._wake_mode:
                                self._wake_last_activity = time.time()
                                if self._is_end_conversation(full_in):
                                    self._close_wake_gate()
                                    try:
                                        from core.session_summaries import finalize_session_summary
                                        _s_path = finalize_session_summary()
                                        if _s_path:
                                            self.ui.write_log(f"SYS: 💾 Resumen de sesión guardado en Obsidian.")
                                    except Exception:
                                        pass
                                elif not self._is_speaking:
                                    # Respuesta solo texto: volver a escuchar
                                    self.ui.set_state("LISTENING")
                            # ── Self-improvement cycle (async, non-blocking) ──
                            try:
                                if full_in and out_full:
                                    _si_context = {"session_id": getattr(self, '_session_id', '')}
                                    threading.Thread(
                                        target=_run_self_improvement,
                                        args=(full_in, out_full, _si_context),
                                        daemon=True
                                    ).start()
                            except Exception:
                                pass
                            # ── Cognitive Cycle post-interaccion (async, non-blocking) ──
                            try:
                                threading.Thread(
                                    target=self._run_cognitive_cycle,
                                    args=("interaction",),
                                    daemon=True
                                ).start()
                            except Exception:
                                pass
                            # Flush restante del broadcast mobile
                            if _mobile_buf and _mobile_broadcast:
                                _mobile_broadcast("".join(_mobile_buf))
                            _mobile_buf = []
                            # Persistir turno en contexto de reconexión
                            if full_in:
                                self._remember(f"Usuario: {full_in}")
                                # Guardar lo que el usuario pidió como tarea activa
                                if not self._active_task or len(full_in) > 20:
                                    self._active_task = full_in[:300]
                            if out_full:
                                self._remember(f"ERIS: {out_full}")
                                self._last_tool_context = f"Última respuesta: {out_full[:200]}"
                                # ── Auditoría de veracidad: cruzar lo que dijo contra el registro real
                                #    de tools (no inventar éxitos). Si se detecta
                                #    una afirmación sin respaldo, se anota la
                                #    corrección EN MEMORIA para que la mentira no
                                #    quede guardada como verdad. ──
                                try:
                                    from core.truth_audit import audit_turn
                                    _audit_flags = audit_turn(out_full)
                                    if _audit_flags:
                                        self._remember(
                                            f"AUDITORÍA DE VERACIDAD — en mi última respuesta "
                                            f"afirmé: '{out_full[:140]}' pero el registro real "
                                            f"muestra lo contrario: {_audit_flags[0][:140]}. "
                                            f"Lo reconozco y no lo vuelvo a afirmar sin verificar."
                                        )
                                except Exception:
                                    pass
                                # ── Guardrail anti-repetición: guarda la respuesta
                                #    final y detecta muletillas/reconstrucciones. ──
                                try:
                                    from core.repetition_guard import remember_reply
                                    remember_reply(out_full)
                                except Exception:
                                    pass
                                # ── Telegram: si el turno vino del chat, reenviar
                                #    la respuesta completa de ERIS allí. ──
                                try:
                                    _tgb = getattr(self, "_telegram_bridge", None)
                                    if _tgb and _tgb.is_pending_chat():
                                        _tgb.send(out_full)
                                except Exception:
                                    pass
                            # ── Resumen de sesión (memoria liviana, no historial) ──
                            try:
                                if full_in or out_full:
                                    from core.session_summaries import record_exchange
                                    record_exchange(full_in, out_full)
                            except Exception:
                                pass
                                                        # ── Fish Audio: synthesize full response at once (smooth, no gaps) ──
                            if _cached_tts_backend == "fish" and out_full.strip():
                                def _fish_play(_txt=out_full):
                                    try:
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_fish():
                                                _femo = "neutral"
                                                try:
                                                    from core.emotional_core import get_face_and_voice
                                                    _femo = get_face_and_voice()[0]
                                                except Exception:
                                                    pass
                                                pcm = await synthesize(_txt, backend="fish", emotion=_femo)
                                                if pcm and len(pcm) > 100:
                                                    self.audio_in_queue.put_nowait(pcm)
                                            _lf.run_until_complete(_do_fish())
                                        finally:
                                            _lf.close()
                                    except Exception as _efi:
                                        print(f"[ERIS] Fish Audio error: {_efi}")
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_fish_play, daemon=True).start()
                                print(f"[ERIS] Fish Audio: {out_full[:60]}...")
                            # ── Kokoro/edge local: sentence-chunked synthesis (low latency, in order) ──
                            elif _cached_tts_backend in ("kokoro", "pykokoro", "edge") and out_full.strip():
                                import time as _t
                                if hasattr(self, '_response_start_ts'):
                                    print(f"[TIMING] TTS synthesis starting at {_t.time():.3f} (latency so far: {_t.time() - self._response_start_ts:.2f}s)", flush=True)
                                def _kokoro_play(_txt=out_full, _tb=_cached_tts_backend):
                                    try:
                                        import re as _kk_re
                                        _parts = [p for p in _kk_re.split(r'(?<=[.!?\n])', _txt) if p.strip()]
                                        if not _parts:
                                            _parts = [_txt]
                                        print(f"[ERIS][dbg] kokoro_play start backend={_tb} chunks={len(_parts)} textlen={len(_txt)}", flush=True)
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_kokoro(_chunks=_parts):
                                                # ── Streaming local: prefetch solapado.
                                                #    Mientras suena la frase actual, la siguiente YA
                                                #    se está sintetizando → cero huecos entre frases
                                                #    (voz local continua, no entrecortada). ──
                                                import asyncio as _k_as
                                                async def _synth(_s, _tb=_tb):
                                                    try:
                                                        _r = await synthesize(_s.strip(), backend=_tb)
                                                        print(f"[ERIS][dbg] synth {_tb} bytes={len(_r) if _r else 0}", flush=True)
                                                        return _r
                                                    except Exception as _tts_error:
                                                        print(f"[ERIS] TTS {_tb} falló: {type(_tts_error).__name__}: {_tts_error}", flush=True)
                                                        return None
                                                _pend = _k_as.create_task(_synth(_chunks[0]))
                                                for _j, _s2 in enumerate(_chunks[1:], start=1):
                                                    _nxt = (_k_as.create_task(_synth(_s2))
                                                            if _j < len(_chunks) else None)
                                                    _pcm = await _pend
                                                    print(f"[ERIS][dbg] chunk {_j} pcm={len(_pcm) if _pcm else 0}", flush=True)
                                                    if _pcm and len(_pcm) > 100:
                                                        try:
                                                            self.audio_in_queue.put_nowait(_pcm)
                                                        except Exception as _qe:
                                                            print(f"[ERIS][dbg] enqueue chunk {_j} failed: {_qe!r}", flush=True)
                                                    _pend = _nxt
                                                _pcm = await _pend
                                                print(f"[ERIS][dbg] last chunk pcm={len(_pcm) if _pcm else 0}", flush=True)
                                                if _pcm and len(_pcm) > 100:
                                                    try:
                                                        self.audio_in_queue.put_nowait(_pcm)
                                                        import time as _t
                                                        if hasattr(self, '_response_start_ts'):
                                                            print(f"[TIMING] First audio enqueued at {_t.time():.3f} (total latency: {_t.time() - self._response_start_ts:.2f}s)", flush=True)
                                                            del self._response_start_ts
                                                    except Exception as _qe2:
                                                        print(f"[ERIS][dbg] enqueue last failed: {_qe2!r}", flush=True)
                                            _lf.run_until_complete(_do_kokoro())
                                        finally:
                                            _lf.close()
                                    except Exception as _ekk:
                                        import traceback as _kk_tb
                                        print(f"[ERIS] Kokoro error ({type(_ekk).__name__}: {_ekk})", flush=True)
                                        _kk_tb.print_exc()
                                        print(f"[ERIS] Kokoro error traceback end", flush=True)
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_kokoro_play, daemon=True).start()
                                print(f"[ERIS] 🎙️ {_cached_tts_backend}: {out_full[:60]}...")
                            # ── Cloned voice: stream the local Qwen3-TTS server into the player ──
                            elif _cached_tts_backend == "qwen_clone" and _stopped_turn:
                                if _clone_spk is not None:
                                    _clone_spk.cancel()  # stopped: never flush the rest
                                _clone_spk = None
                                if self._turn_done_event:
                                    self._turn_done_event.set()
                            elif _cached_tts_backend == "qwen_clone":
                                try:
                                    if _clone_spk is None:
                                        _clone_spk = self._make_clone_speaker()
                                    _clone_spk.finish(out_full)
                                except Exception as _ecl:
                                    print(f"[ERIS] Cloned voice error: {_ecl}")
                                    if self._turn_done_event:
                                        self._turn_done_event.set()
                                _clone_spk = None
                                if out_full.strip():
                                    print(f"[ERIS] 🎙️ voz clonada: {out_full[:60]}...")
                            # ── SAPI local (Windows, 100% offline): sintetizar con Windows SAPI ──
                            elif _cached_tts_backend == "sapi" and out_full.strip():
                                def _sapi_play(_txt=out_full):
                                    try:
                                        _lf = asyncio.new_event_loop()
                                        try:
                                            from core.tts_engine import synthesize
                                            async def _do_sapi():
                                                pcm = await synthesize(_txt, backend="sapi")
                                                if pcm and len(pcm) > 100:
                                                    try:
                                                        self.audio_in_queue.put_nowait(pcm)
                                                    except Exception:
                                                        pass
                                            _lf.run_until_complete(_do_sapi())
                                        finally:
                                            _lf.close()
                                    except Exception as _esi:
                                        print(f"[ERIS] SAPI error: {_esi}")
                                    finally:
                                        if self._turn_done_event:
                                            self._turn_done_event.set()
                                threading.Thread(target=_sapi_play, daemon=True).start()
                                print(f"[ERIS] 🎙️ SAPI: {out_full[:60]}...")
                            else:
                                if self._turn_done_event:
                                    self._turn_done_event.set()
                            # ── Memoria episódica de largo plazo: guardar solo
                            #    turnos significativos, en hilo daemon ──
                            try:
                                if full_in and out_full and len(full_in) >= 10:
                                    _mem_evt = (
                                        f"Conversación: usuario preguntó \"{full_in[:140]}\" "
                                        f"y ERIS respondió \"{out_full[:140]}\""
                                    )
                                    threading.Thread(
                                        target=_store_episode,
                                        args=(_mem_evt, "conversation", 0.6),
                                        daemon=True,
                                    ).start()
                            except Exception:
                                pass
                            # ── Auto-continuación: si hay tarea en curso y Eris usó
                            #    tools sin declarar TAREA COMPLETA, empujarla a seguir
                            #    sola (sin que el usuario deba decir "dale"). ──
                            try:
                                if self._auto_cont_on:
                                    asyncio.create_task(
                                        self._maybe_push_auto_continue(out_full or "")
                                    )
                            except Exception:
                                pass
                            in_buf = []
                            out_buf = []
                            out_full = ""
                            _first_chunk = True
                            self._fi_early_fired = False
                            self._fi_early_buf = ""
                            self._fi_synced_up_to = 0
                            self._fi_sentences_spoken = ""
                            self._fi_last_spoken_idx = 0

                    if response.tool_call:
                        self.ui.clear_eris_response()
                        self.ui.set_state("THINKING")
                        _first_chunk = True
                        # ── FIX #2 (mejorado): drain SOLO audio viejo ──
                        # Vaciar la cola de audio corta a ERIS a mitad de frase
                        # cuando llega un tool_call entre oraciones. Ahora solo se
                        # descarta si no hay audio fluyendo hace >2.5s (stale);
                        # si está hablando, el resto del turno sigue fluido.
                        _last_audio = getattr(self, '_last_audio_ts', 0.0)
                        _audio_stale = (time.time() - _last_audio) > 2.5
                        if _audio_stale and not self._is_speaking:
                            try:
                                while not self.audio_in_queue.empty():
                                    self.audio_in_queue.get_nowait()
                                self.set_speaking(False)
                            except Exception:
                                pass
                        fcs = response.tool_call.function_calls
                        for fc in fcs:
                            print(f"[ERIS] 📞 {fc.name}")
                            _last_tool = fc.name
                        self._auto_cont_turn_used_tools = True
                        # Guardar contexto de tarea activa para reconexión
                        _tool_names = ", ".join(fc.name for fc in fcs)
                        self._active_task = f"Ejecutando tool(s): {_tool_names}"
                        self._last_tool_context = f"Tools en curso: {_tool_names}"
                        # Execute all tool calls in parallel when there are multiple
                        if len(fcs) > 1:
                            tasks = [asyncio.create_task(self._execute_tool(fc)) for fc in fcs]
                            fn_responses = list(await asyncio.gather(*tasks))
                        else:
                            fn_responses = [await self._execute_tool(fcs[0])]
                        try:
                            await self.session.send_tool_response(
                                function_responses=fn_responses
                            )
                            _last_tool = None  # only clear AFTER successful send
                            # Tools completados exitosamente — actualizar contexto de tarea
                            self._last_tool_context = f"Tools completados: {', '.join(r.name for r in fn_responses)}"
                        except Exception as tool_err:
                            print(f"[ERIS] ❌ send_tool_response failed: {tool_err}")
                            # ── Resilient: save results for delivery on reconnect ──
                            try:
                                from core.resilient import get_manager
                                _rm = get_manager()
                                for resp in fn_responses:
                                    _rm.save_result_for_delivery(resp.name, str(resp.response)[:5000])
                                print("[RESILIENT] 💾 Tool results saved for later delivery")
                            except Exception as _re:
                                print(f"[RESILIENT] Error saving results: {_re}")
                            raise
        except Exception as e:
            # ── Drain remaining audio before session dies (prevent mid-word cutoff) ──
            try:
                if self.audio_in_queue and not self.audio_in_queue.empty():
                    _chunks = []
                    while not self.audio_in_queue.empty():
                        try:
                            _chunks.append(self.audio_in_queue.get_nowait())
                        except Exception:
                            break
                    if _chunks:
                        print(f"[ERIS] 🔊 Draining {len(_chunks)} remaining audio chunks before reconnect")
            except Exception:
                pass
            msg  = str(e)
            code = getattr(e, "status_code", 0) or getattr(e, "code", 0) or 0
            # Detect 1011 (internal server error) regardless of exception type
            if code == 1011 or "1011" in msg or "Internal error" in msg:
                tool_info = f" durante '{_last_tool}'" if _last_tool else ""
                print(f"[ERIS] ⚡ API 1011{tool_info} — reconectando...")
                self._api_1011_tool = _last_tool
            elif code == 1008 or "1008" in msg or "policy violation" in msg.lower():
                print(f"[ERIS] ⚠️ Sesión cerrada por la API (1008, política). Reconectando...")
            else:
                print(f"[ERIS] ❌ Recv: {e}")
                traceback.print_exc()
            raise

    async def _play_audio(self):
        print("[ERIS] 🔊 Play iniciado")
        _np = np  # alias used by both the Windows and Linux writers
        samples_played = 0

        # ── Audio playback: pacat en Linux, sounddevice en Windows ──
        _IS_WIN = sys.platform == "win32"
        _sd = None
        if _IS_WIN:
            try:
                import sounddevice as _sd_mod
                _sd = _sd_mod
            except Exception:
                _sd = None

        if _IS_WIN and _sd is not None:
            # Windows: usar sounddevice RawOutputStream (pacat no existe)
            import numpy as _np  # noqa: E402
            _sd_stream = None
            _sd_device = None
            # El índice guardado en config se desfasa cuando se conectan o
            # desconectan dispositivos USB. resolve_speaker() valida que el
            # dispositivo tenga salida real y sanea el config; si el índice
            # guardado apunta a un micrófono, la apertura fallaba y Eris
            # quedaba muda aunque Gemini entregara audio.
            try:
                from core.audio_config import resolve_speaker as _resolve_speaker
                _sd_device = _resolve_speaker()
            except Exception as _rs_e:
                print(f"[ERIS] ⚠️ resolve_speaker falló: {_rs_e}")
                _sd_device = None
            _open_errors = []
            _candidates = ([_sd_device] if _sd_device is not None else []) + [None]
            # Tasa ORIGEN del audio en la cola: Gemini Live nativo y
            # core.tts_engine (mp3_to_pcm_int16) entregan SIEMPRE 24 kHz.
            _SRC_RATE = 24000
            _out_rate = None
            for _cand in _candidates:
                # Abrir a una tasa que el dispositivo REALMENTE reproduzca. Un
                # endpoint virtual (FxSound) acepta abrir a 24 kHz pero entrega
                # SILENCIO; su tasa por defecto (44100/48000) sí suena. Si la
                # tasa por defecto difiere de 24 kHz, se abre a esa y se
                # remuestrea cada bloque en _write_audio.
                _try_rate = _SRC_RATE
                try:
                    _dev_for_rate = _cand if _cand is not None else _sd.default.device[1]
                    _def_rate = int(_sd.query_devices(_dev_for_rate)["default_samplerate"])
                    if _def_rate and _def_rate != _SRC_RATE:
                        _try_rate = _def_rate
                except Exception:
                    _try_rate = _SRC_RATE
                try:
                    _sd_stream = _sd.RawOutputStream(
                        device=_cand,
                        samplerate=_try_rate, channels=1, dtype="int16",
                        blocksize=max(240, _try_rate // 10),
                    )
                    _sd_stream.start()
                    _sd_device = _cand
                    _out_rate = _try_rate
                    break
                except Exception as _e:
                    _open_errors.append(f"device={_cand}@{_try_rate}: {_e}")
                    _sd_stream = None
            if _sd_stream is not None:
                if _sd_device is not None:
                    try:
                        _sd_name = str(_sd.query_devices(_sd_device)["name"])
                    except Exception:
                        _sd_name = str(_sd_device)
                else:
                    _sd_name = "default"
                print(f"[ERIS] 🎧 Audio: sounddevice RawOutputStream iniciado (Windows, device={_sd_device} '{_sd_name}')")
            else:
                print("[ERIS] ❌ Sin salida de audio: " + " | ".join(_open_errors))
                try:
                    self.ui.write_log("SYS: ❌ No pude abrir la salida de audio. Revisá Ajustes > Voz.")
                except Exception:
                    pass

            def _write_audio(data):
                if _sd_stream is not None:
                    try:
                        arr = _np.frombuffer(data, dtype=_np.int16)
                        if arr.size:
                            # Remuestrear 24 kHz -> tasa del stream (p. ej. 44100)
                            # para que el endpoint la reproduzca (24 kHz = silencio).
                            if _out_rate and _out_rate != _SRC_RATE:
                                arr = resample_int16(arr, _SRC_RATE, _out_rate)
                            rms = float(_np.sqrt(_np.mean(arr.astype(_np.float32) ** 2))) / 32768.0
                            _n = getattr(self, '_dbg_writes', 0) + 1
                            self._dbg_writes = _n
                            if _n <= 6:
                                _peak = int(_np.max(_np.abs(arr)))
                                print(f"[ERIS][dbg] write_audio #{_n} samples={arr.size} peak={_peak} rms={rms:.4f} rate={_out_rate}", flush=True)
                            _sd_stream.write(arr.tobytes())
                            self.ui.set_audio_level(min(1.0, rms * 12))
                    except Exception as _we:
                        print(f"[ERIS][dbg] write_audio error: {_we!r}", flush=True)
                else:
                    self.ui.set_audio_level(0)

            def _paplayer_stop():
                if _sd_stream is not None:
                    try:
                        _sd_stream.stop()
                        _sd_stream.close()
                    except Exception:
                        pass
        else:
            # Linux: pacat (PulseAudio/PipeWire)
            _pa_proc = None
            _pa_lock = threading.Lock()

            def _paplayer_write(data):
                try:
                    _pa_lock.acquire(timeout=2)
                    try:
                        if _pa_proc and _pa_proc.stdin and not _pa_proc.stdin.closed:
                            try:
                                _pa_proc.stdin.write(data)
                                _pa_proc.stdin.flush()
                            except (BrokenPipeError, OSError):
                                print(f"[ERIS] ⚠️ pacat dejó de aceptar audio (exit={_pa_proc.poll()})")
                    finally:
                        _pa_lock.release()
                except Exception:
                    pass

            def _paplayer_stop():
                nonlocal _pa_proc
                try:
                    _pa_lock.acquire(timeout=2)
                    try:
                        if _pa_proc:
                            try:
                                _pa_proc.stdin.close()
                            except Exception:
                                pass
                            try:
                                _pa_proc.terminate()
                                _pa_proc.wait(timeout=2)
                            except Exception:
                                _pa_proc.kill()
                    finally:
                        _pa_lock.release()
                        _pa_proc = None
                except Exception:
                    pass

            try:
                _pa_proc = subprocess.Popen(
                    ["pacat", "--rate=24000",
                     "--format=S16LE", "--channels=1"],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                )
                print("[ERIS] 🎧 Audio: pacat iniciado (PulseAudio)")
            except Exception as e:
                print(f"[ERIS] ⚠️ pacat no disponible ({e})")
                _pa_proc = None

            def _write_audio(data):
                if _pa_proc is not None:
                    _paplayer_write(data)
                    try:
                        arr = _np.frombuffer(data, dtype=_np.int16)
                        if arr.size:
                            rms = float(_np.sqrt(_np.mean(arr.astype(_np.float32) ** 2))) / 32768.0
                            self.ui.set_audio_level(min(1.0, rms * 12))
                    except Exception:
                        pass
                else:
                    self.ui.set_audio_level(0)

        async def _audio_loop():
            _stop_req = getattr(self, '_stop_requested', None)
            while True:
                if _stop_req and _stop_req.is_set():
                    print("[ERIS] ⏹ Play thread: stop requestado")
                    break

                try:
                    _pcm_raw = await asyncio.wait_for(self.audio_in_queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                except asyncio.CancelledError:
                    break
                except Exception as _qerr:
                    # La cola puede estar rota tras reconexión — reintentar en 0.3s
                    await asyncio.sleep(0.3)
                    continue

                if _pcm_raw is None:
                    continue

                try:
                    _pcm = base64.b64decode(_pcm_raw) if isinstance(_pcm_raw, str) else _pcm_raw
                except Exception:
                    continue

                if len(_pcm) < 8:
                    continue

                _write_audio(_pcm)
                # Broadcast audio to connected WebSocket agents (server mode)
                if _ws_broadcast_audio is not None:
                    try:
                        _ws_broadcast_audio(_pcm)
                    except Exception:
                        pass

            print("[ERIS] 🔇 Play thread: fin del loop de audio (cleanup)")
            try:
                _paplayer_stop()
            except Exception:
                pass

        await _audio_loop()

    # ── Cascade voice: mic -> Whisper -> text chat -> cloned voice ──────────

    def _cascade_voice_enabled(self) -> bool:
        """``voice_pipeline: "cascade"`` replaces Gemini Live for voice."""
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return False
        return cfg.get("voice_pipeline") == "cascade" and self._gemini_text_chat is not None

    def _cascade_accept(self, text: str):
        """Wake-word mode on the transcript: answer only inside a conversation."""
        if not self._wake_mode:
            return text
        now = time.time()
        if self._wake_gate_open and now - self._wake_last_activity > _WAKE_CONVO_TIMEOUT:
            self._close_wake_gate()
        if not self._wake_gate_open:
            if not _has_wake_word(text):
                return None
            self._open_wake_gate()
        self._wake_last_activity = now
        if self._is_end_conversation(text):
            self._close_wake_gate()
        return text

    def _cascade_speak(self, text: str) -> None:
        """Speak a whole reply with the cloned voice (Edge for a block it cannot say).

        The reply goes out in short blocks (``VOICE_BLOCK_CHARS``): the next one is
        generated while the current one plays, in one output stream.
        ``_cascade_interrupt()`` (barge-in) cuts the stream and skips the rest.
        """
        from core import voice_clone_client
        from core.cascade_voice import VOICE_BLOCK_CHARS, play_blocks, split_for_voice
        from core.audio_config import resolve_speaker

        hush = self._cascade_hush
        hush.clear()

        def player(chunks):
            with sd.RawOutputStream(samplerate=24000, channels=1, dtype="int16",
                                    device=resolve_speaker()) as out:
                for chunk in chunks:
                    arr = np.frombuffer(chunk, dtype=np.int16)
                    if arr.size:
                        rms = float(np.sqrt(np.mean((arr.astype(np.float32) / 32768.0) ** 2)))
                        self.ui.set_audio_level(min(1.0, rms * 12))
                    out.write(chunk)

        def edge(block: str) -> bytes:
            from core.tts_engine import synthesize
            pcm = asyncio.run(synthesize(block, backend="edge"))
            return pcm if pcm and len(pcm) > 100 else b""

        self.set_speaking(True)
        try:
            play_blocks(split_for_voice(text, VOICE_BLOCK_CHARS), feed=voice_clone_client.feed_queue,
                        fallback=edge, play=player, hush=hush)
        finally:
            self.ui.set_audio_level(0)
            self.set_speaking(False)

    @property
    def _cascade_hush(self) -> threading.Event:
        hush = getattr(self, "_cascade_hush_event", None)
        if hush is None:
            hush = self._cascade_hush_event = threading.Event()
        return hush

    def _cascade_interrupt(self) -> None:
        """Barge-in: stop the reply ERIS is speaking now."""
        print("[ERIS] ✋ Interrumpida por voz")
        self._cascade_hush.set()

    def _cascade_barge_in_enabled(self) -> bool:
        try:
            cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return True
        return bool(cfg.get("cascade_barge_in", True))

    def _cascade_transcriber(self):
        """faster-whisper on CPU (``cascade_stt_model``, default ``base``)."""
        from faster_whisper import WhisperModel
        try:
            size = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")).get("cascade_stt_model", "base")
        except Exception:
            size = "base"
        model = WhisperModel(size, device="cpu", compute_type="int8")

        def transcribe(pcm: bytes) -> str:
            audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            segments, _ = model.transcribe(audio, language="es", beam_size=1, vad_filter=True,
                                           condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        return transcribe

    def _cascade_respond(self, text: str):
        """Answer a spoken turn; the owner spoke, so he is present again."""
        self._last_user_interaction = time.time()
        try:
            from core.observer import user_active
            user_active()
        except Exception:
            pass
        return self._gemini_get_response(text)

    async def _run_cascade_voice(self):
        from core.cascade_voice import CascadeVoice
        self.ui.write_log("SYS: 🎙️ Voz en cascada: te escucho y respondo con mi voz.")
        transcribe = await asyncio.to_thread(self._cascade_transcriber)
        voice = CascadeVoice(transcribe=transcribe, respond=self._cascade_respond,
                             speak=self._cascade_speak, accept=self._cascade_accept,
                             is_muted=lambda: bool(getattr(self.ui, "muted", False)),
                             interrupt=(self._cascade_interrupt
                                        if self._cascade_barge_in_enabled() else None))
        voice.start()
        try:
            mic_device = resolve_mic()
        except Exception:
            mic_device = None
        mic_rate = mic_opened_rate() if mic_device is not None else SEND_SAMPLE_RATE

        def callback(indata, frames, time_info, status):
            try:
                data = resample_int16(indata, mic_rate, SEND_SAMPLE_RATE)
                voice.feed_mic(np.asarray(data, dtype=np.int16).reshape(-1).tobytes())
            except Exception:
                pass

        kw = dict(samplerate=mic_rate, channels=CHANNELS, dtype="int16",
                  blocksize=int(mic_rate * 0.02), callback=callback)
        try:
            stream = sd.InputStream(device=mic_device, **kw)
        except Exception as exc:
            print(f"[ERIS] ⚠️ Mic '{mic_device}' falló ({exc}); usando default")
            stream = sd.InputStream(device=None, **kw)
        print(f"[ERIS] 🎙️ Voz en cascada activa (mic {mic_device}, {mic_rate} Hz)")
        if not (self._wake_mode and not self._wake_gate_open):
            self.ui.set_state("LISTENING")
        with stream:
            while True:
                await asyncio.sleep(3600)

    async def run(self):
        if self._connectivity:
            if not self._connectivity.is_online():
                print("[ERIS] \U0001f534 Sin internet detectado. Iniciando modo OFFLINE...")
                self.ui.write_log("SYS: \U0001f534 Sin internet. Modo OFFLINE activado.")
                self._fallback_mode = True
                if self._offline_pipeline:
                    self._offline_pipeline.start()
                # In offline mode, just wait for connectivity changes
                while not self._connectivity.is_online():
                    await asyncio.sleep(2)
                print("[ERIS] \U0001f7e2 Internet restaurado. Conectando a Gemini...")
                self.ui.write_log("SYS: \U0001f7e2 Internet restaurado. Conectando a Gemini...")

        if self._cascade_voice_enabled():
            try:
                await self._run_cascade_voice()
                return
            except Exception as _casc_e:  # never leave ERIS deaf: use Gemini Live
                print(f"[ERIS] Cascade voice could not start ({type(_casc_e).__name__}: {_casc_e}); using Gemini Live")
                self.ui.write_log("SYS: ⚠️ No pude iniciar la voz en cascada; uso Gemini Live.")

        _api_key = get_api_key()
        if not _api_key:
            print("[ERIS] Sin API key de Gemini: chat por texto deshabilitado (usá openrouter_api_key).")
            self.ui.write_log("SYS: Sin API key de Gemini. Configurá openrouter_api_key para chat por texto.")
            return
        client = genai.Client(
            api_key=_api_key,
            http_options={"api_version": "v1beta"}
        )

        reconnect_delay   = 1.0
        consecutive_fails = 0
        _last_session_ok  = False   # sesión previa estable (>=30s) → resetear backoff
        _session_started  = 0.0     # marca de tiempo de la sesión actual

        while True:
            try:
                print("[ERIS] 🔌 Conectando...")
                self.ui.set_state("THINKING")
                config = self._build_config()

                _current_model = LIVE_MODEL
                try:
                    from core import audio_config as _ac
                    _current_model = getattr(_ac, "LIVE_MODEL", LIVE_MODEL)
                except Exception:
                    pass
                async with (
                    client.aio.live.connect(model=_current_model, config=config) as session,
                    asyncio.TaskGroup() as tg,
                ):
                    self.session          = session
                    self._loop            = asyncio.get_event_loop()
                    self.audio_in_queue   = asyncio.Queue()
                    self.out_queue        = asyncio.Queue(maxsize=500)  # buffer ~8s de audio para evitar drops con Bluetooth
                    self._turn_done_event = asyncio.Event()
                    self._reconnect_event = asyncio.Event()
                    self._session_ready   = asyncio.Event()
                    # ── CRITICAL: clear stop flag on reconnect so voice works ──
                    if hasattr(self, '_stop_requested') and self._stop_requested:
                        self._stop_requested.clear()
                        print("[ERIS] 🔊 _stop_requested cleared — voice restored")
                    # ── Drain stale audio from previous session ──
                    if hasattr(self, 'audio_in_queue') and self.audio_in_queue:
                        _drained = 0
                        while not self.audio_in_queue.empty():
                            try:
                                self.audio_in_queue.get_nowait()
                                _drained += 1
                            except Exception:
                                break
                        if _drained:
                            print(f"[ERIS] 🧹 Drained {_drained} stale audio chunks")

                    print("[ERIS] ✅ Conectado.")
                    # Solo resetear backoff si la sesión anterior fue estable (>=30s).
                    # Si la API cortó al instante (ej. 1008 por cuota), mantener el
                    # contador para que el backoff crezca y active el fallback Ollama.
                    if _last_session_ok:
                        reconnect_delay   = 1.0
                        consecutive_fails = 0
                    _last_session_ok = False
                    _session_started = time.monotonic()
                    # Activación por nombre: estado inicial en standby
                    self._wake_gate_open = not self._wake_mode
                    self._wake_buffer = []
                    self._wake_buffer_bytes = 0
                    if self._wake_mode:
                        self.ui.set_state("IDLE")
                        if not self._online_logged:
                            self._online_logged = True
                            self.ui.write_log("SYS: ERIS en línea. Decime 'Eris, ...' y te respondo.")
                        else:
                            print("[ERIS] 🟢 Reconectado.")
                    else:
                        self.ui.set_state("LISTENING")
                        if not self._online_logged:
                            self._online_logged = True
                            self.ui.write_log("SYS: ERIS en línea.")
                    # Reset del backoff SOLO si la sesión previa fue estable (>=30s).
                    # Si la API cortó al instante (ej. 1008 por cuota/política) se
                    # mantiene el contador para que el backoff crezca y active el
                    # fallback local en vez de reconectar para siempre cada 1s.
                    if _last_session_ok:
                        reconnect_delay   = 1.0
                        consecutive_fails = 0
                    self._api_1011_tool = None   # clear 1011 tool tracker
                    # Restore normal mode if coming from fallback
                    if self._fallback_mode:
                        self._fallback_mode = False
                        self.ui.write_log("SYS: ✅ Gemini reconectado. Modo normal restaurado.")
                        print("[FALLBACK] Gemini recuperado.")

                    # ── Resilient: deliver pending tool results on reconnect ──
                    try:
                        from core.resilient import get_manager
                        _rm = get_manager()
                        _pending = _rm.get_pending_tasks()
                        if _pending:
                            print(f"[RESILIENT] 📤 Delivering {len(_pending)} pending results on reconnect...")
                            for task in _pending:
                                result_text = task.get("result", "Resultado no disponible")
                                tool_name = task.get("tool", "unknown")
                                try:
                                    from google.genai import types as _gtypes
                                    _resp = _gtypes.FunctionResponse(
                                        id=task.get("id", ""),
                                        name=tool_name,
                                        response={"result": result_text[:3500]}
                                    )
                                    await self.session.send_tool_response(function_responses=[_resp])
                                    _rm.clear_delivered(task.get("id", ""))
                                    print(f"[RESILIENT] ✅ Delivered: {tool_name}")
                                except Exception as _del_err:
                                    print(f"[RESILIENT] ❌ Delivery failed for {tool_name}: {_del_err}")
                        # Also retry failed tasks
                        _retry_tasks = _rm.get_tasks_needing_retry()
                        if _retry_tasks:
                            print(f"[RESILIENT] 🔄 Retrying {len(_retry_tasks)} failed tasks...")
                            for task in _retry_tasks:
                                tool_name = task.get("tool", "unknown")
                                task_args = task.get("args", {})
                                task_id = task.get("id", "")
                                print(f"[RESILIENT] Retrying: {tool_name}")
                    except Exception as _res_err:
                        print(f"[RESILIENT] Recovery error: {_res_err}")

                    # ── First-connect extras ──────────────────────────────────
                    if self._first_connect:
                        self._first_connect = False
                        # Start Vision Guardian if enabled
                        try:
                            _start_vision_guardian(
                                inject_fn=self._inject_text,
                                speaking_fn=lambda: self._is_speaking,
                            )
                        except Exception as _vge:
                            print(f"[ERIS] VisionGuardian init error: {_vge}")
                        # Start ERIS Guardian (health/syntax monitor) in background
                        try:
                            from actions.eris_guardian import start_monitor as _start_guardian
                            _start_guardian()
                            print("[ERIS] 🛡️ Guardian de ERIS activo (monitoreo en background)")
                        except Exception as _gd_e:
                            print(f"[ERIS] Guardian init error: {_gd_e}")
                        # Start Telegram bridge (solo activo si hay token+enabled)
                        try:
                            from core.telegram_bridge import TelegramBridge
                            def _tg_on_message(_txt):
                                self._inject_text(f"[TELEGRAM] {_txt}")
                            self._telegram_bridge = TelegramBridge(_tg_on_message)
                            self._telegram_bridge.start()
                            _tg_cfg_ok = __import__("json").loads(
                                (Path(__file__).resolve().parent / "config" / "api_keys.json")
                                .read_text(encoding="utf-8")
                            ).get("telegram_enabled", False)
                            if _tg_cfg_ok:
                                print("[ERIS] Telegram bridge activo")
                        except Exception as _tge:
                            print(f"[ERIS] Telegram bridge init error: {_tge}")
                        # ═══════════════════════════════════════════════════════════
                        # OpenCode bridge: DESACTIVADO (gasta tokens)
                        # Si en el futuro se reactiva, descomentar las líneas abajo:
                        #   from core.opencode_bridge import start_bridge
                        #   start_bridge()
                        #   print("[ERIS] ◈ Puente con opencode activo en :6789")
                        # ═══════════════════════════════════════════════════════════
                        # Auto morning brief (6am–12pm, once per day)
                        _hour = __import__("datetime").datetime.now().hour
                        if 6 <= _hour < 12 and not already_briefed_today():
                            async def _auto_brief():
                                await asyncio.sleep(5)
                                try:
                                    await self.session.send_realtime_input(text="[AUTO] Dame el informe matutino del día.")
                                except Exception as _abe:
                                    print(f"[ERIS] Auto brief error: {_abe}")
                            tg.create_task(_auto_brief())
                        # Contexto al despertar: Eris lee los últimos resúmenes de
                        # sesión y los inyecta como memoria liviana (no historial).
                        try:
                            from core.session_summaries import load_recent_summaries
                            _rec = load_recent_summaries(limit=3)
                            if _rec:
                                _ctx_note = ("[CONTEXTO DE SESIONES ANTERIORES] (resúmenes "
                                             "cortos, para retomar el hilo si hace falta):\n"
                                             + "\n".join("— " + r for r in _rec))
                                self._remember(_ctx_note)
                                print("[ERIS] 🧠 Contexto de sesiones anteriores cargado")
                        except Exception as _se:
                            print(f"[ERIS] Contexto sesiones: {_se}")
                        # Contexto proactivo: Eris sugiere herramientas útiles para
                        # el periodo/hora en que el usuario llega a hablarle.
                        try:
                            from core.proactive_context import preload_context
                            _pc = preload_context("inicio de conversacion", [])
                            if _pc.get("predicted_tools"):
                                _pc_note = ("[CONTEXTO PROACTIVO] Herramientas que "
                                            "probablemente necesitaré pronto (pre-cargadas): "
                                            + ", ".join(_pc["predicted_tools"]) + ".")
                                self._remember(_pc_note)
                                print("[ERIS] 🔮 Contexto proactivo cargado")
                        except Exception as _pce:
                            print(f"[ERIS] Contexto proactivo: {_pce}")
                        # Modelo del mundo: Eris construye su representación
                        # interna de la realidad (percepción + capacidades + límites).
                        try:
                            from core.world_model import inyectar_mundo
                            self._remember(inyectar_mundo())
                            print("[ERIS] 🌍 Modelo del mundo cargado")
                        except Exception as _wme:
                            print(f"[ERIS] Modelo del mundo: {_wme}")

                    tg.create_task(self._send_realtime())
                    # Deshabilitar mic si voice_mode es disabled
                    _voice_enabled = True
                    try:
                        _vcfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
                        _voice_enabled = _vcfg.get("voice_mode", "local") != "disabled"
                    except Exception:
                        pass
                    if _voice_enabled:
                        tg.create_task(self._listen_audio())
                    else:
                        print("[ERIS] 🎤 Mic deshabilitado (voice_mode=disabled)")
                    tg.create_task(self._receive_audio())
                    tg.create_task(self._play_audio())
                    tg.create_task(self._watch_reconnect())
                    # ── Resilient: periodic voice health check + stale task cleanup ──
                    tg.create_task(self._resilient_health_loop())

            except Exception as e:
                exceptions = e.exceptions if isinstance(e, ExceptionGroup) else [e]

                # La sesión anterior fue estable si vivió >=30s; eso habilita
                # el reset del backoff en la próxima conexión.
                _last_session_ok = (time.monotonic() - _session_started) >= 30.0

                is_handshake_timeout = False
                is_config_reconnect  = False
                for exc in exceptions:
                    msg = str(exc)
                    if "Config changed" in msg:
                        # Intentional reconnect triggered by config change — fast, no backoff
                        is_config_reconnect = True
                        consecutive_fails = 0
                    elif "timed out during opening handshake" in msg or (
                        isinstance(exc, TimeoutError) and "handshake" in msg
                    ):
                        # Timeout de WebSocket al conectar — error de red transitorio.
                        # NO incrementar consecutive_fails: sólo reintento rápido.
                        is_handshake_timeout = True
                        print(f"[ERIS] ⏱️ Timeout al conectar — reintentando en 1s...")
                    elif "1011" in msg or "Internal error" in msg:
                        tool_hint = self._api_1011_tool or ""
                        print(f"[ERIS] ⚡ API 1011{tool_hint and ' durante '+tool_hint} — reconectando...")
                        consecutive_fails += 1
                        if consecutive_fails >= 3:
                            # Switch to fallback model on persistent 1011
                            try:
                                from core import audio_config
                                idx = getattr(audio_config, "_live_model_index", 0)
                                fallbacks = getattr(audio_config, "LIVE_MODEL_FALLBACKS", [])
                                if idx < len(fallbacks):
                                    new_model = fallbacks[idx]
                                    audio_config._live_model_index = idx + 1
                                    audio_config.LIVE_MODEL = new_model
                                    print(f"[ERIS] 🔄 1011 persistente — cambiando a: {new_model}")
                                    self.ui.write_log(f"SYS: 🔄 Error 1011. Cambiando modelo a {new_model.split('/')[-1]}...")
                                    consecutive_fails = 0
                                else:
                                    self.ui.write_log(
                                        "SYS: ⚠️ Error 1011 repetido. Todos los modelos fallaron.\n"
                                        "SYS: Si persiste, reiniciá ERIS."
                                    )
                            except Exception:
                                self.ui.write_log("SYS: ⚠️ Error 1011 repetido. Esperando...")
                        elif tool_hint:
                            self.ui.write_log(f"SYS: Error de servidor al ejecutar '{tool_hint}'. Reconectando...")
                        else:
                            self.ui.write_log("SYS: Error de servidor 1011. Reconectando...")
                    elif "1008" in msg or "policy violation" in msg.lower() or "not found for API version" in msg:
                        # Model not available — switch to fallback model
                        print(f"[ERIS] ⚠️ Modelo no disponible: {msg[:120]}")
                        try:
                            from core import audio_config
                            idx = getattr(audio_config, "_live_model_index", 0)
                            fallbacks = getattr(audio_config, "LIVE_MODEL_FALLBACKS", [])
                            if idx < len(fallbacks):
                                new_model = fallbacks[idx]
                                audio_config._live_model_index = idx + 1
                                audio_config.LIVE_MODEL = new_model
                                print(f"[ERIS] 🔄 Cambiando a modelo alternativo: {new_model}")
                                self.ui.write_log(f"SYS: 🔄 Modelo no disponible. Cambiando a {new_model.split('/')[-1]}...")
                            else:
                                print("[ERIS] ⚠️ Todos los modelos alternativos agotados")
                        except Exception as _mf:
                            print(f"[ERIS] Error cambiando modelo: {_mf}")
                        # Throttle el aviso en la UI
                        _warn_at = getattr(self, "_model_unavail_warned_at", 0.0)
                        if time.time() - _warn_at > 120.0:
                            self._model_unavail_warned_at = time.time()
                            self.ui.write_log("SYS: ⚠️ Modelo no disponible. Reintentando con respaldo...")
                        consecutive_fails += 1
                    elif "voice" in msg.lower() or "speaker" in msg.lower():
                        print(f"[ERIS] ⚠️ Voz no valida: {msg[:200]}")
                        self.ui.write_log("SYS: ⚠️ Voz no valida. Revisá Ajustes > Voz.")
                    elif ("quota" in msg.lower() or "resource_exhausted" in msg.upper()
                          or "429" in msg or "E006" in msg):
                        print(f"[ERIS] 💸 Cuota de voz/nube agotada ({msg[:120]})")
                        self._voice_resilient_fallback()
                        consecutive_fails += 1
                        if not getattr(self, "_quota_warned", False):
                            self._quota_warned = True
                            self.ui.write_log("SYS: ⚠️ Cuota de la nube agotada. Voz en modo resiliente local.")
                        else:
                            print("[ERIS] Cuota sigue agotada — mantengo backoff.")
                    elif "1007" in msg or "invalid argument" in msg.lower() or "invalid frame" in msg.lower():
                        print(f"[ERIS] ⚠️ 1007: {msg[:200]}")
                        self.ui.write_log("SYS: Respuesta muy grande. Reconectando...")
                        consecutive_fails += 1
                    elif "1000" in msg or "going away" in msg.lower():
                        # Cierre normal de la sesión (expiró ~15 min) — silencioso
                        print(f"[ERIS] 🔄 Sesión expirada — reconectando...")
                        consecutive_fails = 0   # reset: no es un fallo
                    else:
                        print(f"[ERIS] ⚠️ {exc}")
                        traceback.print_exc()
                        consecutive_fails += 1

                if is_config_reconnect:
                    self.set_speaking(False)
                    if hasattr(self, '_stop_requested'):
                        self._stop_requested.clear()
                    self.ui.set_state("THINKING")
                    await asyncio.sleep(0.5)
                    continue

                if is_handshake_timeout:
                    # Timeout en handshake → reintento fijo de 1s, sin backoff
                    self.set_speaking(False)
                    if hasattr(self, '_stop_requested'):
                        self._stop_requested.clear()
                    self.ui.set_state("THINKING")
                    await asyncio.sleep(1.0)
                    continue

            self.set_speaking(False)
            if hasattr(self, '_stop_requested'):
                self._stop_requested.clear()
            self.ui.set_state("THINKING")

            # Exponential backoff con jitter para evitar thundering herd
            # After 5+ fails: wait up to 30s to let API rate limits recover
            if consecutive_fails > 1:
                max_delay = 30.0 if consecutive_fails >= 5 else 12.0
                reconnect_delay = min(reconnect_delay * 2, max_delay)
            elif consecutive_fails == 0:
                reconnect_delay = 1.0

            # ── Activar fallback con herramientas después de 5 fallos consecutivos ──
            if consecutive_fails >= 5 and not self._fallback_mode:
                self._fallback_mode = True
                # Preferir GeminiTextChat (con tools) sobre Ollama
                if self._gemini_text_chat:
                    self.ui.write_log(
                        "SYS: 🔄 Gemini Live no disponible. Usando Gemini con herramientas.\n"
                        "SYS: Puedes escribirme o hablarme — puedo abrir apps, buscar, y más."
                    )
                    print("[FALLBACK] GeminiTextChat activado (con 358 tools)")
                    if self._offline_pipeline:
                        try:
                            self._offline_pipeline.start()
                            self.ui.write_log("SYS: 🎤 Micro local activo. Hablame cuando quieras.")
                        except Exception as _ve:
                            print(f"[FALLBACK] Voice pipeline start: {_ve}")
                    self._announce(
                        "Modo texto activado. Gemini Live no está disponible, pero sigo teniendo "
                        "todas mis herramientas. Puedo abrir programas, buscar en internet, "
                        "editar archivos y mucho más. ¿Qué necesitás?"
                    )
                elif _ollama_check and _ollama_check():
                    self.ui.write_log(
                        "SYS: 🦙 Modo offline activado. Usando Ollama como respaldo.\n"
                        "SYS: Puedes escribirme mensajes de texto mientras Gemini se recupera."
                    )
                    print("[FALLBACK] Ollama activado como respaldo local.")
                    if self._offline_pipeline:
                        try:
                            self._offline_pipeline.start()
                            self.ui.write_log("SYS: 🎤 Micro local activo. Hablame cuando quieras.")
                        except Exception as _ve:
                            print(f"[FALLBACK] Voice pipeline start: {_ve}")
                    self._announce(
                        "Modo sin conexión activado. Estoy usando mi respaldo local. "
                        "Puedes hablarme o escribirme por texto."
                    )
                else:
                    print("[FALLBACK] Sin respaldo disponible. Reintentando Gemini...")
                    if not getattr(self, "_backoff_warned", False):
                        self._backoff_warned = True
                        self.ui.write_log(
                            "SYS: ⚠️ Gemini caído. Sin respaldo disponible.\n"
                            "SYS: Reintentando con espera progresiva."
                        )
                    consecutive_fails = 3
            else:
                # Streak limpio: resetear el aviso para la próxima racha
                if getattr(self, "_backoff_warned", False):
                    self._backoff_warned = False

            # ── Desactivar fallback si Gemini se reconectó ────────────────
            if consecutive_fails == 0 and self._fallback_mode:
                self._fallback_mode = False
                if self._offline_pipeline:
                    try:
                        self._offline_pipeline.stop()
                    except Exception:
                        pass
                self.ui.write_log("SYS: ✅ Gemini reconectado. Modo normal restaurado.")
                print("[FALLBACK] Gemini recuperado. Modo normal.")
                self._announce("Gemini reconectado. Modo normal restaurado.")

            import random as _rnd
            jitter = _rnd.uniform(0, reconnect_delay * 0.25)
            total  = reconnect_delay + jitter
            print(f"[ERIS] 🔄 Reconectando en {total:.1f}s...")
            await asyncio.sleep(total)

def main():
    # ── QtWebEngine temprano ─────────────────────────────────────────────────
    # Chromium exige importar QtWebEngineWidgets (o setear AA_ShareOpenGLContexts)
    # ANTES de crear la primera QApplication. El wizard/diálogos crean una app
    # tempranamente en el flujo; si se deja para ErisUI, ya existe y el import
    # falla en Linux. Solo se carga si existe el modelo 3D (VrmAvatar).
    # Los flags de Chromium/Qt ya los gestiona core/gpu_config.py (en Linux
    # QSG_RHI_BACKEND=opengl; NO d3d11 que aborta con "Unsupported Graphics
    # API: 4" en QtWebEngine). Aquí solo se garantiza el orden del import.
    if (Path(__file__).resolve().parent / "assets" / "vrm" / "Eris.vrm").exists():
        try:
            from PyQt6.QtCore import Qt as _QtMain
            from PyQt6.QtWidgets import QApplication as _QAppMain
            if _QAppMain.instance() is None:
                _QAppMain.setAttribute(_QtMain.ApplicationAttribute.AA_ShareOpenGLContexts)
            import PyQt6.QtWebEngineWidgets  # noqa: F401
        except Exception as _we_e:
            print(f"[ERIS] WebEngine skip: {_we_e}")
    # ── Handle context menu actions ──────────────────────────────────────────
    if "--eris-action" in sys.argv:
        try:
            idx = sys.argv.index("--eris-action")
            action = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
            path = ""
            if "--eris-path" in sys.argv:
                pidx = sys.argv.index("--eris-path")
                path = sys.argv[pidx + 1] if pidx + 1 < len(sys.argv) else ""
            if action:
                from actions.context_menu_handler import handle_action
                result = handle_action(action, path)
                print(result)
        except Exception as e:
            print(f"[ERIS] Error en accion contextual: {e}")
        sys.exit(0)

    # ── Single Instance Lock (atómico en Windows, PID-file en el resto) ──────
    # Vive dentro de main() para cubrir TODOS los entrypoints: `python main.py`,
    # `run.py` y `boot.py` llaman main.main() y no pasan por __main__.
    if not _claim_single_instance():
        print("[ERIS] Ya hay una instancia en ejecución. Cerrando.")
        sys.exit(0)

    # -- Arranque headless (Fase 3 T5) --
    from core.app import bootstrap
    bootstrap()

    def _ensure_both_api_keys():
        cfg = {}
        if API_CONFIG_PATH.exists():
            try:
                cfg = json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        
        gemini = cfg.get("gemini_api_key", "").strip()
        openrouter = cfg.get("openrouter_api_key", "").strip()

        from memory.memory_manager import load_memory, save_memory

        # Check if name is already set in memory
        mem = load_memory()
        existing_name = mem.get("identity", {}).get("name", {}).get("value", "")

        # openrouter es OPCIONAL (solo fallback de agentes): no debe bloquear el arranque
        if gemini and existing_name:
            return
            
        from PyQt6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox
        from PyQt6.QtCore import Qt
        
        # We need an app instance before dialogs
        app = QApplication.instance() or QApplication(sys.argv)
        
        dialog = QDialog()
        dialog.setWindowTitle("Configuración Inicial de ERIS")
        dialog.resize(450, 320)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        layout = QVBoxLayout(dialog)
        
        lbl_info = QLabel("¡Bienvenido a ERIS!\n\nPor favor, ingresa tus API keys y tu nombre para continuar.\nEstos datos se guardarán localmente y de forma segura.")
        lbl_info.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(lbl_info)
        
        lbl_name = QLabel("¿Cómo quieres que te llame?")
        layout.addWidget(lbl_name)
        inp_name = QLineEdit()
        inp_name.setText(existing_name)
        layout.addWidget(inp_name)
        
        lbl_gemini = QLabel("Gemini API Key:")
        layout.addWidget(lbl_gemini)
        inp_gemini = QLineEdit()
        inp_gemini.setText(gemini)
        inp_gemini.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(inp_gemini)
        
        lbl_openrouter = QLabel("OpenRouter API Key:")
        layout.addWidget(lbl_openrouter)
        inp_openrouter = QLineEdit()
        inp_openrouter.setText(openrouter)
        inp_openrouter.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(inp_openrouter)
        
        btn_save = QPushButton("Guardar y Continuar")
        btn_save.setStyleSheet("background-color: #0078D7; color: white; font-weight: bold; padding: 8px; border-radius: 4px;")
        layout.addWidget(btn_save)
        
        def on_save():
            g = inp_gemini.text().strip()
            o = inp_openrouter.text().strip()
            n = inp_name.text().strip()
            if not g or not o:
                QMessageBox.warning(dialog, "Error", "Las claves de API son obligatorias.")
                return
            if not n:
                QMessageBox.warning(dialog, "Error", "Por favor, dime cómo quieres que te llame.")
                return
                
            cfg["gemini_api_key"] = g
            cfg["openrouter_api_key"] = o
            API_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            API_CONFIG_PATH.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
            
            # Save name to long term memory
            memory = load_memory()
            if "identity" not in memory: memory["identity"] = {}
            if "name" not in memory["identity"]: memory["identity"]["name"] = {}
            memory["identity"]["name"]["value"] = n
            save_memory(memory)
            
            dialog.accept()
            
        btn_save.clicked.connect(on_save)
        
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted:
            sys.exit(0)

    if os.name == "nt":
        _ensure_both_api_keys()
    else:
        # ← Linux/Wayland: primer arranque con el wizard portable.
        #   _ensure_both_api_keys() es un dialog Win32; aca el setup lo hace
        #   setup_wizard.py (requeridas + opcionales) y luego sigue main.
        try:
            import setup_wizard
            if setup_wizard.needs_setup():
                setup_wizard.run_setup(launch_after=False)
        except Exception as _sw_e:
            print(f"[ERIS] wizard skip: {_sw_e}")

    ui = ErisUI("face.png")

    # --- UI COSMETICS PATCH ---
    try:
        if hasattr(ui, "_win"):
            # Solid window: the 0.85 'glassmorphism' opacity made it see-through.
            ui._win.setWindowOpacity(1.0)
            # Reemplazar textos "Beta" y "Gratuito"
            from PyQt6.QtWidgets import QLabel
            for label in ui._win.findChildren(QLabel):
                text_lower = label.text().lower()
                if "beta" in text_lower or "gratuita" in text_lower or "gratuito" in text_lower or "premium" in text_lower:
                    try:
                        # Ocultar el contenedor completo del banner (incluye el botón PRO)
                        label.parentWidget().hide()
                    except Exception:
                        label.hide()

            # 2. Add keyboard shortcut & Global Hotkey (INS / Insert key) to wake up ERIS
            from PyQt6.QtGui import QKeySequence, QShortcut
            from PyQt6.QtCore import Qt, QTimer

            def on_shortcut_triggered():
                # Despertar a ERIS SIN abrir la ventana ni robar foco,
                # para no interrumpir lo que el usuario está haciendo
                try:
                    if getattr(ui, "muted", False):
                        ui.muted = False
                    _eris_now = globals().get("_current_eris")
                    if _eris_now is not None:
                        _eris_now._open_wake_gate()
                    else:
                        try:
                            ui.set_state("LISTENING")
                        except Exception:
                            pass
                    ui.write_log("SYS: 🎯 ERIS activa. Decime 'Eris, ...'.")
                except Exception:
                    pass

            # A. PyQt Window Shortcut (for local window events)
            local_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Insert), ui._win)
            local_shortcut.activated.connect(on_shortcut_triggered)

            # B. Win32 Native Global Hotkey Hook (for background capture)
            def setup_global_hotkey():
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32

                def hotkey_thread():
                    # VK_INSERT = 0x2D. RegisterHotKey and the message loop
                    # must run on the same thread.
                    try:
                        if not user32.RegisterHotKey(None, 99, 0x0000, 0x2D):
                            print("[HOTKEY] Error registering global Insert hotkey.")
                            return
                    except Exception as e:
                        print(f"[HOTKEY] Exception registering global hotkey: {e}")
                        return

                    try:
                        msg = wintypes.MSG()
                        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                            if msg.message == 0x0312 and msg.wParam == 99:  # WM_HOTKEY
                                # This thread has no Qt event loop: QTimer.singleShot
                                # would never fire. Hand the callback to the UI thread.
                                ui._marshal(on_shortcut_triggered)
                    finally:
                        user32.UnregisterHotKey(None, 99)

                threading.Thread(target=hotkey_thread, daemon=True).start()

            if os.name == "nt":
                setup_global_hotkey()
            print("[PATCH] Avengers: Age of Ultron golden aesthetics & Insert global hotkey loaded successfully!")

    except Exception as e:
        print(f"[PATCH] Cosmetics & Shortcut patch failed: {e}")

    def runner():
        import traceback as _tb
        ui.wait_for_api_key()
        eris = ErisLive(ui)
        globals()["_current_eris"] = eris
        try:
            ui._orb_wake_callback = eris._open_wake_gate
        except Exception:
            pass
        try:
            asyncio.run(eris.run())
        except KeyboardInterrupt:
            print("\n🔴 Apagando...")
        except Exception as _fatal:
            # ── Console.log: capture fatal errors ──
            try:
                from core.console_log import log_error
                log_error("main", str(_fatal), traceback.format_exc(), {"fatal": True})
            except Exception:
                pass
            raise
        finally:
            try:
                self_safe = globals().get("_current_eris")
                if self_safe is not None and getattr(self_safe, "_routines_stop", None):
                    self_safe._routines_stop.set()
            except Exception:
                pass
            try:
                from core.neuro_spheres import learn_from_sessions
                result = learn_from_sessions()
                print(f"🧠 Auto-learn: {result.get('created', 0)} nodos nuevos")
            except Exception:
                pass
            _run_post_session_tasks()

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()
    try:
        _eris = globals().get("_current_eris")
        from core import game_mode
        if _eris is not None:
            result = game_mode.shutdown(
                getattr(_eris, "_game_mode", None),
                getattr(_eris, "_voice_server_start_thread", None),
            )
        else:
            result = game_mode.shutdown()
        print(f"[ERIS] Servicios de GPU detenidos al cerrar: {result}")
    except Exception as _shutdown_error:
        print(f"[ERIS] No pude confirmar el cierre de servicios de GPU: {_shutdown_error}")
    try:
        from core.neuro_spheres import learn_from_sessions
        learn_result = learn_from_sessions()
        print(f"🧠 Auto-learn al cerrar: {learn_result.get('created', 0)} nodos nuevos")
    except Exception:
        pass
    _run_post_session_tasks()

_single_instance_handle = None


def _claim_single_instance() -> bool:
    """Cerrojo: solo una Eris real corriendo.

    Windows: mutex Win32 atómico (sin carrera entre arranques simultáneos).
    Otros SO: lock por PID-file en `memory/instance.lock`.
    Devuelve False si ya hay otra instancia viva.
    """
    global _single_instance_handle
    try:
        from core.single_instance import acquire_single_instance
        handle, already_running = acquire_single_instance()
        if handle is not None:
            # Mantener el handle referenciado durante toda la vida del proceso,
            # si no el mutex se libera y otra instancia podría arrancar.
            _single_instance_handle = handle
            return not already_running
        # ── Fallback no-Windows: PID-file lock ───────────────────────────────
        import os as _os
        lock = Path(__file__).resolve().parent / "memory" / "instance.lock"
        if lock.exists():
            try:
                pid = int(lock.read_text(encoding="utf-8").strip())
            except Exception:
                pid = 0
            if pid > 0:
                try:
                    import psutil as _ps
                    if _ps.pid_exists(pid) and _ps.Process(pid).name().lower().startswith("python"):
                        return False
                except Exception:
                    return False
        lock.write_text(str(_os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


if __name__ == "__main__":
    main()
