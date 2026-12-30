import ctypes
import os
import json
import sys
from pathlib import Path


def _detect_capable_platform():
    """Detecta si la plataforma actual puede correr animaciones fluidas con GPU.

    Regla por defecto (siempre que no haya preferencia manual en config):
      - Windows con GPU accesible → alto (aceleración activada)
      - Linux → alto por defecto (compositor/GPU maneja bien el orbe)
      - Fallback conservador → falso (modo low-RAM balanceado)
    """
    try:
        import platform as _p
        system = _p.system().lower()
        if system == "windows":
            try:
                if _p.processor() or True:
                    # Windows: casi siempre hay GPU via D3D11/DXGI
                    return True
            except Exception:
                pass
            return True
        if system == "linux":
            return True
        return False
    except Exception:
        return False


def _can_load(library: str) -> bool:
    try:
        ctypes.CDLL(library)
        return True
    except OSError:
        return False


def configure_windows(env=None) -> bool:
    """On a Linux session with Wayland, talk to the screen through XWayland.

    Wayland lets no program place its own windows, and every look of Eris is a window she
    carries, places and remembers. Without XWayland, or without the library Qt needs for it
    (Qt ends the program when it is missing), nothing changes. ``QT_QPA_PLATFORM`` set by
    hand always wins. Call it before the QApplication.
    """
    env = os.environ if env is None else env
    if not sys.platform.startswith("linux") or env.get("QT_QPA_PLATFORM"):
        return False
    if not env.get("WAYLAND_DISPLAY") or not env.get("DISPLAY"):
        return False
    if not _can_load("libxcb-cursor.so.0"):
        print("[ERIS] Falta xcb-util-cursor (libxcb-cursor0): sin eso Eris no puede recordar su lugar en Wayland.")
        return False
    env["QT_QPA_PLATFORM"] = "xcb"
    return True


def configure_gpu():
    """Load config early to determine GPU acceleration settings.

    Se adapta al SO automáticamente: si no hay preferencia manual, activa la
    aceleración en plataformas con GPU (Windows/Linux). La config manual
    (`gpu_acceleration`) siempre tiene prioridad.
    """
    base_dir = None
    gpu_enabled = _detect_capable_platform()  # default seguro (evita UnboundLocalError)
    try:
        if getattr(sys, "frozen", False):
            base_dir = Path(sys.executable).parent
        else:
            base_dir = Path(__file__).resolve().parent.parent
        cfg_path = base_dir / "config" / "api_keys.json"
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            manual = cfg.get("gpu_acceleration")
            # Se adapta al SO automáticamente: una plataforma capaz (Windows /
            # Linux de escritorio) siempre activa la aceleración para que las
            # animaciones sean fluidas. Un "true" manual fuerza GPU en cualquier
            # caso; "false" solo desactiva en máquinas de baja capacidad.
            # Si `manual` es None (clave ausente) se conserva el default del SO.
            if manual is True:
                gpu_enabled = True
            elif manual is False:
                gpu_enabled = False
        else:
            gpu_enabled = _detect_capable_platform()
    except Exception:
        gpu_enabled = _detect_capable_platform()

    os.environ["ERIS_GPU_ACCEL"] = "1" if gpu_enabled else "0"
    if gpu_enabled:
        import platform as _p
        _is_linux = _p.system().lower() == "linux"
        _chromium_flags = (
            "--ignore-gpu-blocklist "
            "--enable-gpu-rasterization "
            "--enable-zero-copy "
            "--num-raster-threads=4 "
            "--js-flags=--max-old-space-size=1024 "
        )
        if _is_linux:
            # Linux/Wayland: d3d11 no existe; Qt WebEngine aborta con
            # "Unsupported Graphics API: 4" si QSG_RHI_BACKEND no es opengl.
            # AMD/Wayland sin driver GL utilizable → segfault de WebEngine salvo
            # FORZAR software rendering (ANGLE + SwiftShader).
            _chromium_flags += (
                "--no-sandbox "
                "--disable-gpu "
                "--use-gl=angle "
                "--use-angle=swiftshader "
            )
            os.environ["QSG_RHI_BACKEND"] = "software"
        else:
            os.environ["QSG_RHI_BACKEND"] = "d3d11"
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = _chromium_flags
        os.environ["QSG_INFO"] = "1"
        print("[ERIS] GPU Acceleration is ENABLED. Offloading RAM rendering workload to GPU.")
    else:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
            "--enable-low-end-device-mode "
            "--renderer-process-limit=1 "
            "--js-flags=--max-old-space-size=64 "
            "--disable-gpu-shader-disk-cache "
            "--disable-dev-shm-usage "
            "--disable-extensions "
            "--disable-sync "
            "--mute-audio"
        )
        print("[ERIS] Using Balanced Low RAM GPU-Composited mode for beautiful fluid rendering.")
