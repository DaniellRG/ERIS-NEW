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

from core.runtime.hardware import (  # noqa: F401  (T4: moved verbatim)
    HardwareProfiler, build_hardware_context, HW_PROFILE, _gpu_info, HW_CONTEXT_TEXT,
)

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


from core.runtime.helpers import _warnings_watchdog  # noqa: E402,F401  (T4: moved verbatim)


from core.runtime.sound import sd  # noqa: E402  (T4: moved verbatim)
from google import genai
from google.genai import types
from ui import ErisUI


from core.runtime.deps import (  # noqa: F401  (T4: moved verbatim, re-exported)
    convo_log,
    already_briefed_today,
    check_phrase_triggers,
    start_rules_runner,
    _rules_run_action,
    start_runner,
    react_to_user_interaction,
    get_plugin_manager,
    _mobile_start,
    _mobile_broadcast,
    _api_server,
    _dashboard_web,
    _ollama_check,
    _ollama_chat,
    _eg_on_user_msg,
    _eg_on_tool_result,
    _start_vision_guardian,
    eye_tracking,
    micro_movement,
    task_simplify,
    routine_gamify,
)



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

from core.runtime.helpers import (  # noqa: F401  (T4: moved verbatim, re-exported)
    _CTRL_RE,
    _GATE_WAKE_PHRASES,
    _GATE_WAKE_PHRASES_MULTI,
    _WAKE_BUFFER_SECONDS,
    _WAKE_SPEECH_THRESHOLD,
    _WAKE_VAD_THRESHOLD,
    _WAKE_SILENCE_RUN_SECONDS,
    _WAKE_CONVO_TIMEOUT,
    _END_CONVERSATION_PHRASES,
    _AUTO_CONT_DONE_MARKER,
    _AUTO_CONT_MAX_STEPS,
    _AUTO_CONT_COOLDOWN_S,
    _AUTO_CONT_INTENT_MARKERS,
    _AUTO_CONT_TASK_VERBS,
    _normalize_name,
    _edit_distance,
    _is_name_variation,
    _has_wake_word,
    _EXEC_STEMS,
    _TOOL_RESULT_MAX_CHARS,
    _looks_like_action_request,
    _QUERY_CUES,
    _QUERY_STARTS,
    _looks_like_domain_query,
    _clean_transcript,
    _SELF_IMPROV_LOCK,
    _SELF_IMPROV_LAST,
    _SELF_IMPROV_INTERVAL,
    _run_self_improvement,
    _generate_daily_digest,
    _run_post_session_tasks,
    _STORE_EPISODE_LOCK,
    _STORE_EPISODE_DAY,
    _STORE_EPISODE_COUNT,
    _STORE_EPISODE_CAP,
    _store_episode,
    _build_agent_router,
)



from core.live_transcript import append_chunk as append_live_chunk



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




from core.runtime.text_router import TextRouterMixin  # noqa: E402  (T4)


from core.runtime.proactive_loops import ProactiveMixin  # noqa: E402  (T4)


from core.runtime.routines import RoutinesMixin  # noqa: E402  (T4)


from core.runtime.live_audio import LiveAudioMixin  # noqa: E402  (T4)


from core.runtime.cascade import CascadeMixin  # noqa: E402  (T4)


from core.runtime.speech import SpeechMixin  # noqa: E402  (T4)


from core.runtime.wake_gate import WakeGateMixin  # noqa: E402  (T4)


from core.runtime.run_loop import RunLoopMixin  # noqa: E402  (T4)


from core.runtime.session import SessionMixin  # noqa: E402  (T4)


from core.runtime.startup import StartupMixin  # noqa: E402  (T4)


class ErisLive(
    StartupMixin,
    SessionMixin,
    RunLoopMixin,
    WakeGateMixin,
    SpeechMixin,
    CascadeMixin,
    LiveAudioMixin,
    RoutinesMixin,
    ProactiveMixin,
    TextRouterMixin,
):
    """The ERIS runtime: the GUI app and main_server.py both drive it.

    Its code was moved verbatim into the core/runtime/ mixins (T4); this class
    only joins them, so ``ErisLive(ui)``, its methods and its attributes are unchanged.
    """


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
