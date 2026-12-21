"""
core/tool_dispatcher.py — Refactored tool dispatcher.
Uses tool_registry.get_tool() as primary dispatch. Only special-case tools get manual handling.
"""
import asyncio
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the SDK is imported lazily at call time (~430 ms)
    from google.genai import types
import importlib
import inspect
import json
import os
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

try:
    import sys_platform as _plat
except ImportError:
    import platform as _plat

_IS_WIN = _plat.system() == "Windows"
if not _IS_WIN:
    class _Noop:
        def __call__(self, *a, **kw): return 0
        def __getitem__(self, k): return _Noop()
        def __getattr__(self, n): return _Noop()
    _WIN32 = _Noop()
    _KERNEL32 = _Noop()
    _SHELL32 = _Noop()
    _WINMM = _Noop()
else:
    import ctypes as _ctypes
    _WIN32 = _ctypes.windll.user32
    _KERNEL32 = _ctypes.windll.kernel32
    _SHELL32 = _ctypes.windll.shell32
    _WINMM = _ctypes.windll.winmm

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
# PERF (2026-10-16): google.genai se importa LAZY dentro de execute() — antes se
# pagaban ~430 ms en CADA arranque aunque Eris use Ollama (Gemini es fallback).

# PERF (2026-10-16): importar directo de actions.emotional_growth en vez de
# core.action_imports — así el arranque NO carga los ~296 action modules del
# registro central (se ahorran ~460 ms). Si falla, queda None (igual que antes).
try:
    from actions.emotional_growth import on_tool_result as _eg_on_tool_result
except Exception:
    _eg_on_tool_result = None

from core.logging_setup import BASE_DIR

from core.tool_registry import get_tool
from core.resilient import get_manager, generate_task_id

# Ventana rodante de últimas tools usadas (para secuencias de contexto proactivo)
from collections import deque as _deque

from core.platform_compat import run_flags
_RECENT_TOOLS = _deque(maxlen=4)

TOOL_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="eris-tool")

# Executor limitado para hooks post-dispatch (record-keeping). Evita la
# explosion de ~12 threads OS por llamada de tool que agotaba la memoria.
_HOOK_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="eris-hook")

# ── Politica de permisos: si el permission_gate EXCEPCIONA, estas tools NO se
# ejecutan (fail-closed) y el resto si, para no tumbar el flujo normal.
# Antes el bloque iba en `except Exception: pass` = fail-open: cualquier error
# del gate dejaba correr hasta `terminal_agent rm -rf /`.
_RISKY_TOOLS = frozenset({
    "terminal_agent", "shell_session", "elevated", "shell_execute",
    "pc_control", "process_manager", "git_control", "file_api",
    "shutdown_eris", "clean", "force_push",
})

# Referencia al timer de apagado (mantiene vivo el hilo y permite cancelarlo).
_SHUTDOWN_TIMER: threading.Timer | None = None
_SHUTDOWN_DELAY_S = 8  # paridad con el `timeout /t 8` de la rama Windows

# ── Throttle de auto-aprendizaje: evita registrar cada fallo como lección ──
_LEARN_LOCK = threading.Lock()
_LEARN_LOG: dict[str, float] = {}      # "tool:error_prefix" -> last learn timestamp
_LEARN_WINDOW = 15 * 60                 # una leccion por tool+error cada 15 min


def _should_learn(name: str, result: str) -> bool:
    """Devuelve True solo si este fallo no se aprendio recientemente."""
    sig = "{}:{}".format(name, str(result)[:80])
    now = time.time()
    with _LEARN_LOCK:
        last = _LEARN_LOG.get(sig, 0.0)
        if now - last < _LEARN_WINDOW:
            return False
        _LEARN_LOG[sig] = now
        if len(_LEARN_LOG) > 500:
            _LEARN_LOG.clear()
        return True

# ── Tools that need special handling (not just parameters=, player=) ──
_SPECIAL_TOOLS = frozenset({
    "shutdown_eris", "save_memory", "sleep_mode", "eris_ui_control",
    "agent_task", "db_memory", "db_knowledge", "db_tasks",
    "plugin_manage", "openrouter_agent", "computer_settings",
    "screen_recorder", "translator", "meeting_transcriber",
    "network_monitor", "quick_actions", "pdf_editor", "context_menu",
    "sms", "dashboard", "emotional_state", "ask_opencode",
    "system_reader", "episodic_log", "conversation_search",
    "curiosity_joke", "curiosity_fact", "curiosity_fun", "curiosity_trending",
})


_FAIL_PREFIXES = ("error", "no configurado", "no encontrado", "not found",
                  "unknown action", "unknown tool", "no devolvio", "no devolvió",
                  "excedió el timeout", "excedio el timeout", "no se pudo",
                  "no se puede", "falló", "fallo", "se canceló",
                  "operación abortada", "operacion abortada", "timeout", "fail")
_EMPTY_HINT = "no devolvió ningún resultado"


def _result_status(result) -> str:
    """Clasifica el resultado de una tool de forma HONESTA → 'ok' | 'error' | 'vacío'.

    No es un simple startswith('error'): los módulos fallan con {'error':...},
    'No configurado…', 'Not found…', 'Unknown action…', etc. Si se marca un fallo
    como éxito, Eris 'siente' éxito, aprende la lección equivocada y lo narra
    como logro (invención).

    B11 [FIX 2026-10-12]: las claves booleanas `ok`/`success` mandan ANTES que
    cualquier heurística. Antes, `{"ok": false, ...}` caía en el `return "ok"`
    final (nada lo detectaba) y la cadena de aprendizaje
    (proactive_context, skill_auto_creator, training_pipeline, truth_audit,
    procedimientos) anotaba éxito de un fallo. Ese estado aprendido quedó
    corrompido y se purga con `purge_learned_state()`.
    """
    try:
        if result is None:
            return "vacío"
        if isinstance(result, dict):
            # ── 1. Claves booleanas explícitas: la señal más honesta. ──
            if "ok" in result:
                _v = result["ok"]
                if isinstance(_v, bool):
                    return "ok" if _v else "error"
            if "success" in result:
                _v = result["success"]
                if isinstance(_v, bool):
                    return "ok" if _v else "error"
            # ── 2. Clave de error textual / anidada. ──
            if result.get("error") not in (None, "", False):
                return "error"
            if "result" in result:
                return _result_status(result.get("result"))
            if "error" in result:
                return "error"
            return "ok"
        text = str(result).strip()
        if not text:
            return "vacío"
        lower = text.lower()
        if lower.startswith(_FAIL_PREFIXES):
            return "error"
        if _EMPTY_HINT in lower:
            return "vacío"
        signal = lower[:120]
        if any(w in signal for w in ("error", "timeout", "abortada",
                                     "no configurado", "not found", "fail")):
            return "error"
    except Exception:
        pass
    return "ok"


#: Estado aprendido bajo el `_result_status` equivocado (B11). Todos son JSON
#: regenerables: se borran para que Eris reaprenda desde estados honestos.
_B11_LEARNED_FILES = (
    "data/proactive_patterns.json",      # core/proactive_context
    "data/repetitive_patterns.json",     # core/skill_auto_creator
    "memory/training_log.json",          # core/training_pipeline
    "memory/capability_scores.json",     # core/training_pipeline
    "memory/lessons_learned.json",       # core/training_pipeline
    "memory/procedimientos.json",        # core/procedimientos
)


def purge_learned_state(force: bool = False) -> list[str]:
    """Elimina el estado aprendido bajo el clasificador B11 con fallo.

    Se ejecuta una sola vez por instalación (marcador
    `data/.purge_b11_learned_state`). Si algo falla, nunca revienta la
    ejecución: deja el/loga y sigue.

    Devuelve la lista de archivos borrados.
    """
    from pathlib import Path as _Path
    _base = _Path(__file__).resolve().parent.parent
    _marker = _base / "data" / ".purge_b11_learned_state"
    if not force and _marker.exists():
        return []
    removed = []
    for _rel in _B11_LEARNED_FILES:
        _p = _base / _rel
        try:
            if _p.exists():
                _p.unlink(missing_ok=True)
                removed.append(_rel)
        except Exception:
            pass
    try:
        _marker.parent.mkdir(parents=True, exist_ok=True)
        _marker.write_text("purged by _result_status B11 fix 2026-10-12\n",
                           encoding="utf-8")
    except Exception:
        pass
    return removed


class ToolDispatcher:
    """Dispatches tool calls from the Gemini live session to the appropriate action."""

    def __init__(self, eris):
        self._eris = eris

    @property
    def ui(self):
        return self._eris.ui

    async def execute(self, fc) -> "types.FunctionResponse":
        from google.genai import types  # lazy: evita ~430 ms de arranque del SDK
        name = fc.name
        args = dict(fc.args or {})
        # Old name of a merged tool -> the tool that really runs (gate included).
        from core.tool_aliases import resolve as resolve_alias
        name, args = resolve_alias(name, args)
        task_id = generate_task_id(name, args)
        resilient = get_manager()
        # Loop de evento para run_in_executor (usado por gate, dispatch, hooks)
        loop = asyncio.get_event_loop()

        pass  # silenciado (owner WIP: print → pass)
        self.ui.set_state("THINKING")

        # ── Command Deck: registrar intent que se va a ejecutar ──
        try:
            from core.command_deck import log_intent
            log_intent(name, args, status="running")
        except Exception:
            pass

        # ── Terminal panel: log tool start ──
        try:
            from core.ui_panels import get_terminal_panel
            _tp = get_terminal_panel()
            if _tp:
                _tp.log_tool_start(name, args)
        except Exception:
            pass

        # ── Register task for resilience (survives crashes) ──
        resilient.register_task(task_id, name, args)

        # ── Permission gate: check for dangerous operations ──
        # Fail-closed: si el gate revienta, las tools de riesgo NO corren.
        # P3(f) FIX: gate.check() puede llamar a ui.ask (input() en CLI) que
        # bloquea el event loop. Ejecutarlo en run_in_executor para no bloquear.
        try:
            from core.permission_gate import get_permission_gate
            gate = get_permission_gate()
            # ask_user_enabled=false is handled inside gate.check (risk-aware
            # autonomy for every entry point), never as a blanket trust.
            # A remote channel (gate_global=False) asks its own owner for
            # this call and never takes over the desktop's dialog.
            ask = getattr(self.ui, 'ask', None)
            if ask is not None and getattr(self.ui, 'gate_global', True):
                gate.set_ui_callback(ask)
            perm = await loop.run_in_executor(
                None, lambda: gate.check(name, args, ask=ask))
            if not perm.allowed:
                resilient.task_completed(task_id, f"Permiso denegado: {perm.reason}")
                return types.FunctionResponse(
                    id=fc.id, name=name,
                    response={"result": f"Permiso denegado por el usuario para '{name}': {perm.reason}"}
                )
        except Exception as _ge:
            if name in _RISKY_TOOLS:
                _why = (f"Permission gate fallo ({type(_ge).__name__}: {_ge}) y "
                        f"'{name}' es una tool de riesgo: NO se ejecuto nada.")
                resilient.task_completed(task_id, f"Permiso denegado: {_why}")
                self.ui.write_log(f"DENY: {_why}")
                return types.FunctionResponse(
                    id=fc.id, name=name,
                    response={"result": f"Permiso denegado: {_why}"}
                )
            # Riesgo bajo: se ejecuta igual (no romper el flujo normal), pero
            # el fallo del gate queda visible en logs.
            print(f"[ERIS] ⚠️ permission_gate fallo en '{name}': {type(_ge).__name__}: {_ge}")

        # ── UNDO hook (patrón /undo de opencode): snapshot previo de archivos ──
        # Antes de ejecutar, respaldamos el estado de los archivos que la tool
        # va a modificar. La tool `undo` restaura el más reciente.
        try:
            from core.file_undo import snapshot
            _snaps = snapshot(name, args)
            if _snaps:
                print(f"[ERIS] 🔙 Undo snapshot creado ({len(_snaps)} archivo(s))")
        except Exception:
            pass

        # ── Special: shutdown ──
        # Multiplataforma. La version anterior solo armaba el cmd de Windows:
        # en Linux `creationflags` lanzaba ValueError, ese bloque NO estaba en
        # ningun `try` y la excepcion subia hasta tumbar la sesion entera en
        # vez de apagarse. Ahora hay rama por SO + try, y SIEMPRE se devuelve
        # FunctionResponse (exito o error) para que el LLM vea el resultado.
        if name == "shutdown_eris":
            self.ui.write_log("SYS: Apagando ERIS...")
            try:
                my_pid = os.getpid()
                if os.name == "nt":
                    import subprocess
                    cmd = f'start /b timeout /t {_SHUTDOWN_DELAY_S} /nobreak >nul & taskkill /F /PID {my_pid}'
                    subprocess.Popen(["cmd", "/c", cmd], creationflags=run_flags(detached=True))
                else:
                    # Timer daemon: la respuesta se manda ANTES de morir,
                    # igual que el `timeout /t 8` de Windows.
                    import signal
                    global _SHUTDOWN_TIMER
                    _SHUTDOWN_TIMER = threading.Timer(
                        _SHUTDOWN_DELAY_S, os.kill, args=(my_pid, signal.SIGTERM))
                    _SHUTDOWN_TIMER.daemon = True
                    _SHUTDOWN_TIMER.start()
                resilient.task_completed(task_id, "Apagando ERIS.")
                return types.FunctionResponse(
                    id=fc.id, name=name,
                    response={"result": "Apagando ERIS. ¡Hasta luego, señor! Me apago ahora."}
                )
            except Exception as _se:
                _msg = (f"No pude apagarme ({type(_se).__name__}: {_se}). "
                        "Cerra la sesion a mano.")
                resilient.task_completed(task_id, f"Shutdown falló: {_se}")
                return types.FunctionResponse(
                    id=fc.id, name=name,
                    response={"result": _msg}
                )

        # ── Special: save_memory ──
        if name == "save_memory":
            category = args.get("category", "notes")
            key = args.get("key", "")
            value = args.get("value", "")
            if key and value:
                from memory.memory_manager import update_memory
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
            if not self.ui.muted:
                # Still in a text/voice turn: keep the busy animation going.
                self.ui.set_state("THINKING" if getattr(self._eris, "_turn_busy", False)
                                  else "LISTENING")
            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": "Memory saved."}
            )

        # ── Special: sleep_mode ──
        if name == "sleep_mode":
            self._eris.is_sleeping = True
            self.ui.write_log("SYS: Modo suspenso. Te escucho. Di 'Eris' para despertarme.")
            self.ui.set_state("MUTED")
            try:
                def _notify():
                    if hasattr(self.ui, 'tray_icon') and self.ui.tray_icon.isVisible():
                        self.ui.tray_icon.showMessage("ERIS", "Estoy en segundo plano. Di Eris y despierto.", self.ui.tray_icon.icon(), 3000)
                QTimer.singleShot(0, _notify)
            except Exception: pass
            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": "Modo suspenso activado. Di 'Eris' para despertarme."}
            )

        loop = asyncio.get_event_loop()
        result = "Done."
        try:
            # ── Special: eris_ui_control ──
            if name == "eris_ui_control":
                result = self._handle_ui_control(args)

            # ── Browser automation (browser-use) ──
            elif name == "browser_navigate":
                try:
                    from actions.browser_tools import browse_url_sync
                    url = args.get("url", "")
                    task = args.get("task", "")
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: browse_url_sync(url, task))
                    return r if r else f"Navegación completada: {url}"
                except Exception as e:
                    return f"Error en browser_navigate: {e}"
            elif name == "browser_search":
                try:
                    from actions.browser_tools import search_web_sync
                    query = args.get("query", "")
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: search_web_sync(query))
                    return r if r else f"Búsqueda completada: {query}"
                except Exception as e:
                    return f"Error en browser_search: {e}"

            # ── STT (Speech-to-Text via faster-whisper) ──
            elif name == "stt_transcribe":
                try:
                    from core.stt_engine import transcribe_file
                    action = args.get("action", "transcribe_file")
                    lang = args.get("language", "es")
                    if action == "transcribe_file":
                        path = args.get("audio_path", "")
                        r = await transcribe_file(path, language=lang)
                        return r if r else "No se pudo transcribir el audio"
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en stt_transcribe: {e}"

            # ── Desktop companion (inspired by capri-desktop) ──
            elif name == "desktop_companion":
                try:
                    from actions.desktop_companion import hologram_toggle, keep_awake, auto_start, draw_on_screen, head_pat, save_file_drop
                    action = args.get("action", "")
                    if action == "hologram":
                        return hologram_toggle(args.get("enable", True))
                    elif action == "keep_awake":
                        return keep_awake(args.get("enable", True))
                    elif action == "auto_start":
                        return auto_start(args.get("enable", True))
                    elif action == "draw":
                        return draw_on_screen(args.get("text", ""), args.get("x", 100), args.get("y", 100), args.get("color", "red"))
                    elif action == "head_pat":
                        return head_pat()
                    elif action == "save_file":
                        return save_file_drop(args.get("file_path", ""))
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en desktop_companion: {e}"

            # ── Live reactions (capri-desktop inspired) ──
            elif name == "live_reactions":
                try:
                    from actions.live_reactions import show_reaction, live_reactions_toggle, watch_along_toggle, watch_along_react
                    action = args.get("action", "")
                    if action == "toggle":
                        return live_reactions_toggle(args.get("enable", True))
                    elif action == "react":
                        return show_reaction(args.get("text", ""), args.get("context", "game"))
                    elif action == "watch_along":
                        return watch_along_toggle(args.get("enable", True))
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en live_reactions: {e}"
            # ── Call mode (capri-desktop inspired) ──
            elif name == "call_mode":
                try:
                    from actions.call_mode import call_mode_status, call_cover, call_join, call_mode_toggle
                    action = args.get("action", "")
                    if action == "status":
                        return call_mode_status()
                    elif action == "cover":
                        return call_cover(args.get("excuse", ""), args.get("game", ""))
                    elif action == "join":
                        return call_join(args.get("app", "auto"))
                    elif action == "toggle":
                        return call_mode_toggle(args.get("enable", True))
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en call_mode: {e}"

            # ── Pipecat voice pipeline ──
            elif name == "pipecat_voice":
                try:
                    from core.pipecat_pipeline import ErisPipecatPipeline
                    action = args.get("action", "")
                    if action == "start":
                        pipeline = ErisPipecatPipeline(
                            stt_model=args.get("stt_model", "tiny"),
                            tts_voice=args.get("tts_voice", "es_ES-sharvard-medium"),
                            llm_model=args.get("llm_model", "llama3.2"),
                        )
                        await pipeline.run()
                        return "Pipecat pipeline iniciado"
                    elif action == "stop":
                        return "Pipecat pipeline detenido"
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en pipecat_voice: {e}"

            # ── Screen companion (capri-desktop inspired) ──
            elif name == "screen_companion":
                try:
                    from actions.screen_companion import screenshot_analyze, teach_game_controls, get_game_controls, stealth_mode, start_clip, stop_clip, save_clip
                    action = args.get("action", "")
                    if action == "analyze":
                        return screenshot_analyze(args.get("prompt", "Describe what you see on screen"))
                    elif action == "teach_controls":
                        return teach_game_controls(args.get("game_name", ""), args.get("controls", ""))
                    elif action == "get_controls":
                        return get_game_controls(args.get("game_name", ""))
                    elif action == "stealth":
                        return stealth_mode(args.get("enable", True))
                    elif action == "start_clip":
                        return start_clip(args.get("duration", 30))
                    elif action == "stop_clip":
                        return stop_clip()
                    elif action == "save_clip":
                        return save_clip(args.get("output_path", ""))
                    return "Acción no soportada: " + action
                except Exception as e:
                    return f"Error en screen_companion: {e}"

            # ── Special: show_expression (la cara de ERIS) ──
            elif name == "show_expression":
                result = self._handle_show_expression(args)

            # ── Special: agent_task ──
            elif name == "agent_task":
                from agent.task_queue import get_queue, TaskPriority
                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}
                priority = priority_map.get(args.get("priority", "normal").lower(), TaskPriority.NORMAL)
                task_id = get_queue().submit(goal=args.get("goal", ""), priority=priority, speak=self._eris.speak)
                result = f"Task started (ID: {task_id})."

            # ── Special: db_memory ──
            elif name == "db_memory":
                result = await self._handle_db_memory(args, loop)

            # ── Special: db_knowledge ──
            elif name == "db_knowledge":
                result = await self._handle_db_knowledge(args, loop)

            # ── Special: db_tasks ──
            elif name == "db_tasks":
                result = await self._handle_db_tasks(args, loop)

            # ── Special: plugin_manage ──
            elif name == "plugin_manage":
                result = await self._handle_plugin_manage(args, loop)

            # ── Special: openrouter_agent ──
            elif name == "openrouter_agent":
                from core.action_imports import openrouter_agent
                if openrouter_agent:
                    self.ui.write_log("🤖 Delegando tarea a OpenRouter...")
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: openrouter_agent(
                        query=args.get("query", ""), model=args.get("model", "google/gemini-2.5-flash")
                    ))
                    result = r or "Error al procesar con OpenRouter."
                else:
                    result = "Módulo openrouter_agent no encontrado."

            # ── Special: emotional_state ──
            elif name == "emotional_state":
                from core.emotional_state import emotional_state_tool
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: emotional_state_tool(args) if emotional_state_tool else "emotional_state no disponible")
                result = r or "Estado emocional consultado."

            # ── Special: ask_opencode ──
            elif name == "ask_opencode":
                from core.action_imports import opencode_task
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: opencode_task(
                    args.get("question", ""), str(BASE_DIR), None, self.ui
                ) if opencode_task else "opencode no disponible. Instala opencode CLI.")
                result = r or "Consulta enviada a opencode."

            # ── Special: system_reader ──
            elif name == "system_reader":
                from core.action_imports import system_reader
                action = args.get("action", "status")
                detail = args.get("detail", "normal")
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: system_reader(action, detail) if system_reader else "system_reader no disponible")
                result = r or "Sistema leido."

            # ── Special: episodic_log ──
            elif name == "episodic_log":
                from core.action_imports import episodic_add, episodic_count
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: episodic_add(
                    args.get("event", ""), args.get("category", "general"),
                    args.get("context", ""), args.get("importance", 0.5)
                ) if episodic_add else None)
                result = f"Evento registrado (total: {episodic_count() if episodic_count else '?'})" if r else "episodic_log no disponible"

            # ── Special: conversation_search ──
            elif name == "conversation_search":
                from core.action_imports import convo_search, convo_recent
                act = args.get("action", "recent")
                if act == "search" and convo_search:
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: convo_search(args.get("query", ""), args.get("limit", 10)))
                    result = json.dumps(r, ensure_ascii=False) if r else "No encontre nada."
                elif convo_recent:
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: convo_recent(args.get("limit", 10)))
                    result = json.dumps(r, ensure_ascii=False) if r else "No hay conversaciones aun."
                else:
                    result = "conversation_search no disponible"

            # ── Special: curiosity_* ──
            elif name in ("curiosity_joke", "curiosity_fact", "curiosity_fun", "curiosity_trending"):
                from core.action_imports import curiosity_tell_joke, curiosity_tell_fact, curiosity_suggest_fun, curiosity_trending as ct
                if name == "curiosity_joke":
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: curiosity_tell_joke(player=self.ui) if curiosity_tell_joke else "jajaja")
                elif name == "curiosity_fact":
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: curiosity_tell_fact(args.get("topic"), player=self.ui) if curiosity_tell_fact else "Dato curioso.")
                elif name == "curiosity_fun":
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: curiosity_suggest_fun(player=self.ui) if curiosity_suggest_fun else "Buscar videos graciosos")
                else:
                    r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: ct(player=self.ui) if ct else "tendencias")
                result = r

            # ── Special: computer_settings (volume + window control) ──
            elif name == "computer_settings":
                result = await self._handle_computer_settings(args, loop)

            # ── Special: screen_recorder ──
            elif name == "screen_recorder":
                result = await self._handle_screen_recorder(args, loop)

            # ── Special: translator ──
            elif name == "translator":
                result = await self._handle_translator(args, loop)

            # ── Special: meeting_transcriber ──
            elif name == "meeting_transcriber":
                result = await self._handle_meeting_transcriber(args, loop)

            # ── Special: network_monitor ──
            elif name == "network_monitor":
                result = await self._handle_network_monitor(args, loop)

            # ── Special: quick_actions ──
            elif name == "quick_actions":
                result = await self._handle_quick_actions(args, loop)

            # ── Special: pdf_editor ──
            elif name == "pdf_editor":
                result = await self._handle_pdf_editor(args, loop)

            # ── Special: context_menu ──
            elif name == "context_menu":
                result = await self._handle_context_menu(args, loop)

            # ── Special: sms ──
            elif name == "sms":
                result = await self._handle_sms(args, loop)

            # ── Special: dashboard ──
            elif name == "dashboard":
                result = await self._handle_dashboard(args, loop)

            # ── Special: context7 (async, needs await + action as positional arg) ──
            elif name == "context7":
                from actions.context7 import handle_context7
                action = args.get("action", "search")
                r = await handle_context7(action, **{k: v for k, v in args.items() if k != "action"})
                result = r or "Context7 ejecutado."

            # ── Special: ide_integration ──
            elif name == "ide_integration":
                from actions.ide_integration import ide_integration as _ide_tool
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: _ide_tool(args))
                result = r

            # ── Special: code_assistant ──
            elif name == "code_assistant":
                from actions.code_assistant import full_scan, format_report
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: full_scan())
                result = format_report(r) if isinstance(r, dict) else str(r)

            # ── Generic dispatch via tool_registry ──
            else:
                result = await self._generic_dispatch(name, args, loop)

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            self._eris.speak_error(name, e)
            # ── Console.log: register error ──
            try:
                from core.console_log import log_error, log_tool_call
                tb_str = traceback.format_exc()
                log_error("tool_dispatcher", str(e), tb_str, {"tool": name, "args": str(args)[:300]})
                log_tool_call(name, args, 0, False, str(e)[:500])
            except Exception:
                pass
            # ── Resilient: queue for retry on failure ──
            resilient.task_failed(task_id, str(e)[:200])
            # ── Error pattern DB: registrar error conocido ──
            try:
                from core.error_pattern_db import record_error
                record_error(str(e)[:500], tool=name, context=str(args)[:200])
            except Exception:
                pass

        # ── Post-dispatch hooks ──
        # P2 FIX: try/finally garantiza cierre del task_id aunque un hook
        # post-dispatch falle. Evita pending eternas en pending_tasks.json.
        try:
            # ── Post-dispatch hooks ──
            try:
                from core.action_imports import record_action, db_tool_log, react_to_success, react_to_failure
            except ImportError:
                record_action = db_tool_log = react_to_success = react_to_failure = None

            _ok = _result_status(result) in ("ok",)
            _HOOKS = []

            # ── Pedido REAL del usuario: contexto honesto para aprender ──
            _pedido = ""
            try:
                for _it in reversed(getattr(self._eris, "_convo_ctx", None) or []):
                    _s = str(_it)
                    if _s.startswith("Usuario: "):
                        _pedido = _s[len("Usuario: "):]
                        break
                    if not _s.startswith("ERIS: "):
                        _pedido = _s
                        break
            except Exception:
                pass

            # ── Evitar repetir acciones innecesarias ──
            try:
                from core.action_repeat_guard import record_action as _rag_record
                if _ok:
                    _rag_record(name, args, query=_pedido, result_summary=str(result)[:200])
            except Exception:
                pass

            # ── Aprendizaje problema → solución ──
            try:
                from core.aprendizaje_errores import record_failure, record_success
                if _ok:
                    record_success(name, args, str(result)[:500], contexto=_pedido)
                else:
                    record_failure(name, args, str(result)[:500], contexto=_pedido)
            except Exception:
                pass

            if record_action:
                _HOOKS.append(lambda: record_action(name, args))

            if db_tool_log:
                _HOOKS.append(lambda: db_tool_log(
                    name, args, _ok, str(result)[:200], 0, self._eris._session_id
                ))

            if react_to_success and react_to_failure:
                _HOOKS.append(lambda: react_to_success(name) if _ok else react_to_failure(str(result)[:100]))

            if _eg_on_tool_result:
                _HOOKS.append(lambda: _eg_on_tool_result(None, name, _ok))

            # ── Intent classifier + metrics: registrar intención y uso ──
            try:
                from core.intent_classifier import classify_intent
                intent = classify_intent(str(result)[:200])
            except Exception:
                intent = None
            try:
                from core.metrics_dashboard import record_tool_usage as _mu
                _mu(name, _result_status(result) == "ok", 0)
            except Exception:
                pass
            try:
                from core.capability_self_assessment import record_tool_usage as _ca
                _ca(name, _result_status(result) == "ok", 0)
            except Exception:
                pass
            try:
                from core.proactive_suggestions import record_user_pattern
                record_user_pattern(name, "tool:%s" % name)
            except Exception:
                pass
            # ── Aprendizaje procedural: registrar la tool dentro de la intención ──
            if _ok:
                try:
                    from core.procedimientos import registrar_paso
                    _HOOKS.append(lambda: registrar_paso(
                        name, intencion=str(_pedido or intent or "")))
                except Exception:
                    pass
                # ── Patrón repetitivo (auto-fábrica): secuencias 2/3 de tools ──
                try:
                    from core.skill_auto_creator import register_tool_stream
                    _HOOKS.append(lambda: register_tool_stream(name, context=str(intent or "")))
                except Exception:
                    pass
                # ── Contexto proactivo: aprender secuencias de tools ──
                try:
                    from core.proactive_context import record_tool_sequence as _pcs
                    _seq_now = list(_RECENT_TOOLS) + [name]
                    _RECENT_TOOLS.append(name)
                    _HOOKS.append(lambda s=list(_seq_now): _pcs(s) if len(s) >= 2 else None)
                except Exception:
                    pass
            # ── Smart file organizer: track file access ──
            try:
                from core.smart_file_organizer import record_file_access
                fp = args.get("path") or args.get("file_path") or args.get("filename") or ""
                if fp and isinstance(fp, str) and "/" in fp or "\\" in fp:
                    _HOOKS.append(lambda: record_file_access(fp))
            except Exception:
                pass
            # ── Backup prioritizer: track file modifications ──
            try:
                if name in ("file_write", "file_edit") and args.get("path"):
                    from core.backup_prioritizer import mark_backed_up
            except Exception:
                pass

            # ── Training pipeline: track tool success/failure ──
            try:
                from core.training_pipeline import evaluate_tool_usage, learn_from_failure
                _dur = 0.0
                if not _ok:
                    if _should_learn(name, str(result)):
                        _HOOKS.append(lambda: evaluate_tool_usage(name, args, str(result)[:200], _dur))
                        _HOOKS.append(lambda: learn_from_failure(name, str(result)[:200], "Auto-registered from tool error"))
            except Exception:
                pass

            # ── Self-learning: learn from mistakes ──
            try:
                if not _ok and _should_learn(name, str(result)):
                    from actions.self_learning import learn_from_mistake
                    _HOOKS.append(lambda: learn_from_mistake({"error": f"{name}: {str(result)[:200]}", "lesson": "Revisar parametros o conexion"}))
            except Exception:
                pass

            # ── NeuroSpheres: crear nodos COMPLETOS con errores, soluciones, y actividad ──
            try:
                from core.neuro_spheres import neuro_spheres as _ns_tool
                _ns_result = str(result)[:1000]
                _ns_success = _result_status(result) == "ok"

                # --- NODO DE ACTIVIDAD (siempre que la tool funcione) ---
                _NS_MAP = {
                    "ide_integration": ("codigo", "habilidad"),
                    "code_assistant": ("codigo", "habilidad"),
                    "code_helper": ("codigo", "habilidad"),
                    "terminal_agent": ("ejecucion", "habilidad"),
                    "git_control": ("codigo", "habilidad"),
                    "web_search": ("investigacion", "aprendizaje"),
                    "browser_navigate": ("investigacion", "aprendizaje"),
                    "file_read": ("codigo", "memoria"),
                    "file_write": ("codigo", "habilidad"),
                    "file_edit": ("codigo", "habilidad"),
                    "file_manager": ("codigo", "memoria"),
                    "test_runner": ("codigo", "habilidad"),
                    "gmail_control": ("aprendizaje", "habilidad"),
                    "google_calendar": ("aprendizaje", "habilidad"),
                    "youtube_video": ("investigacion", "aprendizaje"),
                    "memory_store": ("memoria", "memoria"),
                    "memory_retrieve": ("memoria", "memoria"),
                }

                if _ns_success and name in _NS_MAP:
                    _sphere, _type = _NS_MAP[name]
                    _title = f"{name}: {_ns_result[:80]}"
                    _content = f"Tool: {name}. Resultado: {_ns_result[:300]}"
                    _HOOKS.append(lambda: _ns_tool({
                        "action": "add",
                        "sphere": _sphere,
                        "type": _type,
                        "title": _title[:100],
                        "content": _content,
                        "connections": [],
                        "force": 3
                    }))

                # --- NODO DE ERROR (si la tool fallo) ---
                if not _ns_success:
                    _error_text = _ns_result[:500]
                    # Clasificar tipo de error
                    _error_type = "desconocido"
                    if "syntax" in _error_text.lower() or "parse" in _error_text.lower():
                        _error_type = "sintaxis"
                    elif "null" in _error_text.lower() or "reference" in _error_text.lower():
                        _error_type = "null_reference"
                    elif "timeout" in _error_text.lower():
                        _error_type = "timeout"
                    elif "connection" in _error_text.lower() or "connect" in _error_text.lower():
                        _error_type = "conexion"
                    elif "permission" in _error_text.lower() or "access" in _error_text.lower():
                        _error_type = "permisos"
                    elif "not found" in _error_text.lower() or "no such" in _error_text.lower():
                        _error_type = "no_encontrado"
                    elif "import" in _error_text.lower() or "module" in _error_text.lower():
                        _error_type = "importacion"
                    elif "type" in _error_text.lower() or "argument" in _error_text.lower():
                        _error_type = "tipos"

                    _error_content = (
                        f"ERROR en tool '{name}':\n"
                        f"Tipo: {_error_type}\n"
                        f"Error: {_error_text}\n"
                        f"Parametros: {str(args)[:200]}\n"
                        f"Que busco para solucionar: buscar documentacion, stackoverflow, "
                        f"revisar parametros, verificar conexion, revisar sintaxis"
                    )

                    _HOOKS.append(lambda: _ns_tool({
                        "action": "add",
                        "sphere": "error",
                        "type": "error",
                        "title": f"Error {name}: {_error_type}",
                        "content": _error_content,
                        "connections": [],
                        "force": 4
                    }))

                    # --- NODO DE DIAGNOSTICO (que busco para resolver) ---
                    _search_queries = []
                    if _error_type == "sintaxis":
                        _search_queries = [f"{name} syntax error", f"corregir error sintaxis {name}"]
                    elif _error_type == "null_reference":
                        _search_queries = [f"null reference exception {name}", "como manejar null en csharp"]
                    elif _error_type == "timeout":
                        _search_queries = [f"{name} timeout solucion", "aumentar timeout api"]
                    elif _error_type == "conexion":
                        _search_queries = [f"{name} connection error", "verificar conexion internet"]
                    elif _error_type == "permisos":
                        _search_queries = [f"{name} permission denied", "ejecutar como administrador"]
                    elif _error_type == "no_encontrado":
                        _search_queries = [f"{name} file not found", "verificar ruta archivo"]
                    elif _error_type == "importacion":
                        _search_queries = [f"{name} import error", "instalar modulo faltante"]
                    elif _error_type == "tipos":
                        _search_queries = [f"{name} type error", "verificar tipos de datos"]
                    else:
                        _search_queries = [f"{name} error solution", f"como resolver {name}"]

                    _diag_content = (
                        f"DIAGNOSTICO del error en '{name}':\n"
                        f"Tipo de error: {_error_type}\n"
                        f"Que busque para resolver: {', '.join(_search_queries)}\n"
                        f"Soluciones posibles:\n"
                        f"1. Revisar documentacion de {name}\n"
                        f"2. Buscar en stackoverflow\n"
                        f"3. Verificar parametros de entrada\n"
                        f"4. Revisar logs del sistema\n"
                        f"5. Probar con parametros diferentes\n"
                        f"Error original: {_error_text[:200]}"
                    )

                    _HOOKS.append(lambda: _ns_tool({
                        "action": "add",
                        "sphere": "diagnostico",
                        "type": "diagnostico",
                        "title": f"Diagnostico: {name} - {_error_type}",
                        "content": _diag_content,
                        "connections": [],
                        "force": 4
                    }))

                # --- NODO DE SOLUCION (si una tool de edicion funciono despues de un error) ---
                if _ns_success and name in ("ide_integration", "code_helper", "file_edit", "file_write"):
                    _sol_content = (
                        f"SOLUCION aplicada con '{name}':\n"
                        f"Resultado: {_ns_result[:300]}\n"
                        f"Que hice: Edite/cree archivo exitosamente\n"
                        f"Que funciono: La edicion se aplico correctamente\n"
                        f"Para recordar: Esta solucion funciono para este tipo de problema"
                    )
                    _HOOKS.append(lambda: _ns_tool({
                        "action": "add",
                        "sphere": "solucion",
                        "type": "solucion",
                        "title": f"Solucion: {name} exitoso",
                        "content": _sol_content,
                        "connections": [],
                        "force": 3
                    }))

            except Exception:
                pass

            # Ejecutar todos los hooks en el executor acotado (2 workers max)
            for _hook in _HOOKS:
                try:
                    _HOOK_EXECUTOR.submit(_hook)
                except Exception:
                    pass

            if not self.ui.muted:
                # Still in a text/voice turn: keep the busy animation going.
                self.ui.set_state("THINKING" if getattr(self._eris, "_turn_busy", False)
                                  else "LISTENING")

            pass  # silenciado (owner WIP: print → pass)

            try:
                from core.truth_audit import record_tool
                record_tool(name, _result_status(result), str(result)[:160])
            except Exception:
                pass

            # ── Command Deck: marcar intent como terminado ──
            try:
                from core.command_deck import log_intent
                _ok = _result_status(result) in ("ok",)
                log_intent(name, args, status=("done" if _ok else "error"),
                           result=str(result)[:120])
            except Exception:
                pass

            # ── Núcleo emocional sentiente: éxito/fracaso alimentan el ánimo ──
            try:
                from core.emotional_core import appraise_success, appraise_failure
                if _ok:
                    appraise_success(name)
                else:
                    appraise_failure(name)
            except Exception:
                pass

            # ── Terminal panel: log tool result ──
            try:
                from core.ui_panels import get_terminal_panel
                _tp = get_terminal_panel()
                if _tp:
                    _ok = _result_status(result) in ("ok",)
                    _tp.log_tool_result(name, str(result), ok=_ok)
            except Exception:
                pass

            # ── Cap response size to prevent Gemini 1007 crash ──
            result_str = str(result)
            # ── Token saver: comprime antes de enviar (ANSI, repetidos, 60/40) ──
            try:
                from core.token_saver import compress_tool_output as _cs_out
                if len(result_str) > 800:
                    result_str = _cs_out(result_str)
            except Exception:
                pass
            _MAX_RESPONSE = 3500
            if len(result_str) > _MAX_RESPONSE:
                result_str = result_str[:_MAX_RESPONSE] + "\n\n[Respuesta truncada — {} chars totales]".format(len(str(result)))

            # ── Resilient: mark task as completed ──
            resilient.task_completed(task_id, result_str)

            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": result_str}
            )
        finally:
            # Si algo del post-hook fallo y task_completed no corrió,
            # close_orphan marca la task como failed.
            try:
                if resilient.is_pending(task_id):
                    resilient.close_orphan(task_id, reason="post-hook exception")
            except Exception:
                pass

    # ── Generic dispatch: tool_registry.get_tool() ──
    async def _generic_dispatch(self, name, args, loop):
        _TOOL_TIMEOUT = 60.0
        func = get_tool(name)
        if func is not None:
            try:
                kwargs = self._build_kwargs(func, args)
                try:
                    fut = loop.run_in_executor(TOOL_EXECUTOR, lambda: func(**kwargs))
                    r = await asyncio.wait_for(fut, _TOOL_TIMEOUT)
                    if r is None or (isinstance(r, (str, list, dict)) and len(str(r)) == 0):
                        return f"Herramienta {name} no devolvió ningún resultado (se ejecutó, pero sin datos que CONFIRMEN que hizo algo — decilo con honestidad, no inventes el éxito)."
                    return r
                except asyncio.TimeoutError:
                    return f"Herramienta {name} excedió el timeout de {_TOOL_TIMEOUT}s (operación pesada abortada)."
            except Exception as e:
                return f"Error en {name}: {e}"

        # Fallback: dynamic import from actions.*
        try:
            module = importlib.import_module(f"actions.{name}")
            func = getattr(module, name, None)
            if func is None:
                # Try common function name patterns
                for attr_name in dir(module):
                    if callable(getattr(module, attr_name)) and not attr_name.startswith("_"):
                        func = getattr(module, attr_name)
                        break
            if func:
                kwargs = self._build_kwargs(func, args)
                try:
                    fut = loop.run_in_executor(TOOL_EXECUTOR, lambda: func(**kwargs))
                    r = await asyncio.wait_for(fut, _TOOL_TIMEOUT)
                    if r is None or (isinstance(r, (str, list, dict)) and len(str(r)) == 0):
                        return f"Herramienta {name} no devolvió ningún resultado (se ejecutó, pero sin datos que CONFIRMEN que hizo algo — decilo con honestidad, no inventes el éxito)."
                    return r
                except asyncio.TimeoutError:
                    return f"Herramienta {name} excedió el timeout de {_TOOL_TIMEOUT}s (operación pesada abortada)."
        except Exception as dyn_e:
            pass

        return f"Unknown tool: {name}. No se encontró en tool_registry ni en actions."

    def _build_kwargs(self, func, args: dict) -> dict:
        """Construye los kwargs correctos para una tool según su FIRMA real.

        La mayoría de las tools reciben `parameters=<dict>` (476), pero algunas
        (file_api, file_system, mission, network_manager, terminal_commands,
        opencode_bridge) reciben `params=<dict>`. Otras reciben
        un primer argumento con otro nombre. Sin esta adaptación, esas tools
        fallan con `got an unexpected keyword argument 'parameters'`.
        """
        try:
            sig = inspect.signature(func)
        except (TypeError, ValueError):
            return {"parameters": args, "player": self.ui}
        params = list(sig.parameters)
        if not params:
            return {}
        first = params[0]
        # Nombre del primer parámetro posicional: aceptar el nombre real
        if first == "parameters":
            kwargs = {"parameters": args}
        elif first == "params":
            kwargs = {"params": args}
        else:
            kwargs = {first: args}
        # player/speak opcionales, solo si la firma los declara
        if "player" in sig.parameters:
            kwargs["player"] = self.ui
        if "speak" in sig.parameters:
            kwargs["speak"] = self._eris.speak

        # Tools con VARIOS parámetros nombrados (ej. safe_edit(filepath, old_text,
        # new_text)): el primer param se llenó con el dict entero, lo cual está mal.
        # Si el primer param NO se llama parameters/params y la firma declara más
        # de un argumento requerido, mapear cada nombre desde el dict de args.
        _named = [p for p in params if p not in ("player", "speak", "self")]
        if first not in ("parameters", "params") and len(_named) > 1 and isinstance(args, dict):
            required = [
                p for p in _named
                if sig.parameters[p].default is inspect.Parameter.empty
                and sig.parameters[p].kind in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                )
            ]
            if len(required) > 1:
                mapped = {}
                for p in _named:
                    if p in args:
                        mapped[p] = args[p]
                    elif p == first and not args:
                        mapped[p] = ""
                if "player" in sig.parameters:
                    mapped["player"] = self.ui
                if "speak" in sig.parameters:
                    mapped["speak"] = self._eris.speak
                # Solo usar el mapeo si cubre todos los requeridos.
                if all(p in mapped for p in required):
                    return mapped
        return kwargs

    # ── Special handlers ──

    def _handle_show_expression(self, args):
        expr = (args.get("expression") or "").strip().lower()
        text = (args.get("text") or "").strip()
        try:
            mode = self.ui.visual_mode()
        except Exception:
            mode = "face"
        try:
            if hasattr(self.ui, "show_expression"):
                self.ui.show_expression(expr, text)
        except Exception as e:
            return f"No pude mostrar la expresión: {e}"
        if mode == "face":
            return f"Listo: mostré '{expr}' en mi cara. {text}".strip()
        return f"Ahora estoy en forma de orbe de partículas; mi expresión se refleja en la energía del orbe. {text}".strip()

    def _handle_ui_control(self, args):
        action_ui = args.get("action", "").lower()
        widget_name = args.get("widget", "").lower()

        if action_ui == "minimize":
            try:
                if hasattr(self.ui, "_win") and hasattr(self.ui._win, "showMinimized"):
                    QTimer.singleShot(0, self.ui._win.showMinimized)
                elif hasattr(self.ui, "root") and hasattr(self.ui.root, "iconify"):
                    self.ui.root.after(0, self.ui.root.iconify)
                return "Interfaz de usuario minimizada."
            except Exception as e:
                return f"Error al minimizar: {e}"

        elif action_ui == "restore":
            try:
                if hasattr(self.ui, "_win") and hasattr(self.ui._win, "showNormal"):
                    QTimer.singleShot(0, self.ui._win.showNormal)
                    QTimer.singleShot(0, self.ui._win.activateWindow)
                elif hasattr(self.ui, "root") and hasattr(self.ui.root, "deiconify"):
                    def _restore():
                        self.ui.root.deiconify()
                        self.ui.root.attributes("-topmost", True)
                        self.ui.root.attributes("-topmost", False)
                    self.ui.root.after(0, _restore)
                return "Interfaz de usuario restaurada."
            except Exception as e:
                return f"Error al restaurar: {e}"

        elif action_ui == "hide_all":
            self.ui.write_log("__hide__")
            return "Todos los widgets ocultados."

        elif action_ui in ("show", "hide", "toggle"):
            if widget_name == "main_window" or not widget_name:
                if action_ui == "show":
                    try:
                        if hasattr(self.ui, "_win") and hasattr(self.ui._win, "showNormal"):
                            QTimer.singleShot(0, self.ui._win.showNormal)
                            QTimer.singleShot(0, self.ui._win.activateWindow)
                        return "Interfaz de usuario restaurada."
                    except Exception as e:
                        return f"Error al restaurar: {e}"
                else:
                    self.ui.write_log("__hide__")
                    return "Todos los widgets ocultados."
            else:
                cmd = "__widget_show__" if action_ui in ("show", "toggle") else "__widget_close__"
                self.ui.write_log(f"{cmd}:{widget_name}")
                return f"Widget '{widget_name}' {'mostrado' if 'show' in cmd else 'ocultado'}."

        return f"Acción de UI desconocida: {action_ui}"

    async def _handle_computer_settings(self, args, loop):
        from core.action_imports import computer_settings
        action = args.get("action", "")

        if action == "volume":
            val = args.get("value", "")
            try:
                try:
                    import pyautogui
                except Exception:
                    pyautogui = None  # type: ignore[assignment]  # sin X11 (Wayland) no abre display
                if str(val).isdigit():
                    target = int(val)
                    try:
                        from ctypes import cast, POINTER
                        from comtypes import CoInitialize, CoUninitialize
                        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                        CoInitialize()
                        devices = AudioUtilities.GetSpeakers()
                        interface = devices.Activate(IAudioEndpointVolume._iid_, 1, None)
                        volume_ctrl = cast(interface, POINTER(IAudioEndpointVolume))
                        scalar_vol = max(0.0, min(1.0, target / 100.0))
                        volume_ctrl.SetMasterVolumeLevelScalar(scalar_vol, None)
                        CoUninitialize()
                        return f"Volumen ajustado al {target}%."
                    except Exception as e:
                        return f"Error ajustando volumen absoluto: {e}"
                else:
                    if "up" in val.lower() or "subir" in val.lower():
                        pyautogui.press("volumeup", presses=5)
                        return "Volumen subido."
                    elif "down" in val.lower() or "bajar" in val.lower():
                        pyautogui.press("volumedown", presses=5)
                        return "Volumen bajado."
                    elif "mute" in val.lower() or "silenciar" in val.lower():
                        pyautogui.press("volumemute")
                        return "Volumen silenciado."
                    return f"Acción de volumen no reconocida: {val}"
            except Exception as ve:
                return f"Error en control de volumen: {ve}"

        if action in ("window_minimize", "minimize"):
            try:
                import ctypes
                hwnd = _WIN32.GetForegroundWindow()
                if hwnd:
                    _WIN32.ShowWindow(hwnd, 6)
                    return "Ventana activa minimizada."
                return "No se encontró ninguna ventana activa."
            except Exception as e:
                return f"Error al minimizar: {e}"

        if action in ("window_maximize", "maximize"):
            try:
                import ctypes
                hwnd = _WIN32.GetForegroundWindow()
                if hwnd:
                    _WIN32.ShowWindow(hwnd, 3)
                    return "Ventana activa maximizada."
                return "No se encontró ninguna ventana activa."
            except Exception as e:
                return f"Error al maximizar: {e}"

        r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: computer_settings(parameters=args, response=None, player=self.ui))
        return r or "Done."

    async def _handle_db_memory(self, args, loop):
        from core.action_imports import memory_set, memory_delete, memory_all
        act = args.get("action", "recall")
        if act == "save":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: memory_set(args.get("key", ""), args.get("value", ""), args.get("category", "general"), args.get("importance", 0.5)))
            return f"Guardado: {args.get('key')}"
        elif act == "delete":
            await loop.run_in_executor(TOOL_EXECUTOR, lambda: memory_delete(args.get("key", "")))
            return f"Borrado: {args.get('key')}"
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: memory_all(20))
            return json.dumps(r, ensure_ascii=False)

    async def _handle_db_knowledge(self, args, loop):
        from core.action_imports import know_add, know_by_topic, know_search
        act = args.get("action", "search")
        if act == "add":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: know_add(args.get("topic", ""), args.get("fact", ""), args.get("source", "eris"), args.get("confidence", 0.5), args.get("tags")))
            return f"Conocimiento guardado: {args.get('topic')}"
        elif act == "topic":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: know_by_topic(args.get("topic", ""), 20))
            return json.dumps(r, ensure_ascii=False)
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: know_search(args.get("query", ""), 10))
            return json.dumps(r, ensure_ascii=False)

    async def _handle_db_tasks(self, args, loop):
        from core.action_imports import task_add, task_update, task_delete, task_list
        act = args.get("action", "list")
        if act == "add":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: task_add(args.get("title", ""), args.get("description", ""), args.get("priority", "medium")))
            return f"Tarea creada: {args.get('title')}"
        elif act == "done":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: task_update(args.get("task_id", 0), status="done"))
            return f"Tarea #{args.get('task_id')} completada."
        elif act == "delete":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: task_delete(args.get("task_id", 0)))
            return f"Tarea #{args.get('task_id')} eliminada."
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: task_list(args.get("status"), 30))
            return json.dumps(r, ensure_ascii=False)

    async def _handle_plugin_manage(self, args, loop):
        from core.action_imports import get_plugin_manager
        act = args.get("action", "list")
        if not get_plugin_manager:
            return "plugin_manager no disponible"

        pm = get_plugin_manager()
        if act == "list":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: pm.list_plugins())
            return json.dumps(r, ensure_ascii=False) if r else "No hay plugins cargados."
        elif act == "reload":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: pm.reload())
            return f"Plugins recargados: {r[0]} OK, {len(r[1])} errores."
        elif act == "run":
            pname = args.get("plugin_name", "")
            paction = args.get("plugin_action", "run")
            pparams = args.get("params", "{}")
            try: pparams = json.loads(pparams) if isinstance(pparams, str) else pparams
            except (json.JSONDecodeError, ValueError): pparams = {}
            plugin = pm.get_plugin(pname)
            if plugin:
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: plugin.execute(paction, pparams))
                return r or "Plugin ejecutado."
            return f"Plugin '{pname}' no encontrado."
        return f"Accion '{act}' no reconocida. Usa: list, reload, run."

    async def _handle_screen_recorder(self, args, loop):
        from core.action_imports import start_recording, stop_recording, recording_status
        a = args.get("action", "status")
        if a == "start":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: start_recording(args, self.ui))
        elif a == "stop":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: stop_recording(args, self.ui))
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: recording_status(args, self.ui))
        return r or "Done."

    async def _handle_translator(self, args, loop):
        # La herramienta `translator` resuelve sus acciones internamente (translate/languages/batch).
        # Despachar por sub-funciones legacy (translate_text/start_monitoring/...) ya no aplica.
        return await self._generic_dispatch("translator", args, loop)

    async def _handle_meeting_transcriber(self, args, loop):
        return await self._generic_dispatch("meeting_transcriber", args, loop)

    async def _handle_network_monitor(self, args, loop):
        return await self._generic_dispatch("network_monitor", args, loop)

    async def _handle_quick_actions(self, args, loop):
        # quick_actions se registra como `run` en el registry; también resuelve sus acciones internas.
        return await self._generic_dispatch("quick_actions", args, loop)

    async def _handle_pdf_editor(self, args, loop):
        # Las sub-funciones del módulo viven en actions/pdf_editor.py; la tool resuelve a la misma.
        return await self._generic_dispatch("pdf_editor", args, loop)

    async def _handle_context_menu(self, args, loop):
        from core.action_imports import ctx_install, ctx_uninstall, ctx_status
        a = args.get("action", "status")
        if a == "install":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: ctx_install(args, self.ui))
        elif a == "uninstall":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: ctx_uninstall(args, self.ui))
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: ctx_status(args, self.ui))
        return r or "Done."

    async def _handle_sms(self, args, loop):
        from core.action_imports import send_sms, sms_history, sms_status
        a = args.get("action", "status")
        if a == "send":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: send_sms(args, self.ui))
        elif a == "history":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: sms_history(args, self.ui))
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: sms_status(args, self.ui))
        return r or "Done."

    async def _handle_dashboard(self, args, loop):
        from core.action_imports import start_dashboard, stop_dashboard, dashboard_status
        a = args.get("action", "status")
        if a == "start":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: start_dashboard(args, self.ui))
        elif a == "stop":
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: stop_dashboard(args, self.ui))
        else:
            r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: dashboard_status(args, self.ui))
        return r or "Done."
