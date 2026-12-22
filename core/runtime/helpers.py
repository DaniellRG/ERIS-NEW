"""Module-level helpers of the ERIS runtime, moved verbatim from ``main.py`` (T4 slice 1).

Wake-word matching, request classification, transcript cleanup, the throttled
self-improvement and episodic-memory hooks, and the multi-agent router builder.
``main`` re-exports every name, so ``main._has_wake_word`` and friends still work.
State such as ``_SELF_IMPROV_LAST`` now lives here.
"""
import re
import threading
import time
import warnings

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
        from core import owner
        appraise_milestone(f"un día completo con {owner.owner_label()}")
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
