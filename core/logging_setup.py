import sys
import os
from pathlib import Path


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"
PROMPT_COMPACT_PATH = BASE_DIR / "core" / "prompt_compact.txt"
LOG_PATH        = BASE_DIR / "eris.log"

# ── Rastreador de errores para el buffer en memoria ──────────────────────────
# `setup_logging` enruta stderr a un _TeeStream; este rastreador recoge las
# líneas con pinta de error real y las deja en core/error_buffer.py, de donde
# diagnostico / auto_salud / la UI pueden mostrarlas sin leer el archivo.
_ERROR_MARKERS = (
    "Traceback", "Error:", "ERROR ", "ERROR:", "CRITICAL", "FATAL",
    "Exception", "UnicodeEncodeError", "KeyError", "TypeError",
    "ValueError", "NameError", "AttributeError", "PermissionError",
    "RuntimeError", "ImportError", "ModuleNotFoundError", "RecursionError",
)


class _ErrorTracer:
    """Junta fragmentos hasta la línea completa y captura los bloques de error."""

    __slots__ = ("_pending", "_tb_remaining", "_last", "_last_ts", "_count")

    def __init__(self):
        self._pending = ""
        self._tb_remaining = 0
        self._last = ""
        self._last_ts = 0.0
        self._count = 0

    def push(self, data: str) -> None:
        try:
            self._pending += data
            while "\n" in self._pending:
                line, self._pending = self._pending.split("\n", 1)
                self._consume(line)
        except Exception:
            pass  # rastrear errores nunca debe romper nada

    def _record(self, text: str) -> None:
        import time as _t
        from core.error_buffer import record_error
        # Anti-spam: el mismo error repetido seguido se registra una sola vez
        # (los loops imprimen miles de veces la misma línea).
        now = _t.time()
        if text == self._last and now - self._last_ts < 5:
            self._count += 1
            if self._count == 100:
                record_error(f"(la línea anterior se repitió muchas veces)")
            return
        self._last = text
        self._last_ts = now
        self._count = 0
        record_error(text, source="stderr")

    def _consume(self, line: str) -> None:
        s = line.strip()
        if not s:
            self._tb_remaining = 0
            return
        if "Traceback (most recent call last):" in s:
            self._tb_remaining = 6
            self._record(s)
            return
        if self._tb_remaining > 0:
            self._record(s)
            self._tb_remaining -= 1
            return
        if any(m in s for m in _ERROR_MARKERS):
            self._record(s)


_tracer_stderr = _ErrorTracer()


def get_obsidian_vault() -> Path:
    """Devuelve la ruta al vault de Obsidian (memoria persistente de ERIS).

    Resuelve de forma portable (funciona en Windows y Linux): primero busca
    la variable de entorno ERIS_OBSIDIAN_VAULT; si no está, usa la carpeta
    hermana 'Eris_NEW/BaseDatosObsidian/BaseObsiEris' junto a BASE_DIR; y
    como último recurso, una carpeta local 'obsidian_vault' dentro del repo
    para que el sistema nunca dependa de una ruta absoluta hardcodeada.
    """
    env = os.environ.get("ERIS_OBSIDIAN_VAULT")
    if env:
        _p = Path(env)
        if _p.is_dir():
            return _p
    candidates = [
        BASE_DIR.parent / "Eris_NEW" / "BaseDatosObsidian" / "BaseObsiEris",
        BASE_DIR / "obsidian_vault",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return candidates[0]


_ERIS_ENTRIES = {"run.py", "main.py", "boot.py", "eris_cli.py"}


def _is_eris_entry() -> bool:
    """True when this process was started as ERIS (run.py, main.py, boot.py,
    eris_cli.py), not when pytest or test_all.py merely import main."""
    try:
        return os.path.basename(sys.argv[0] or "").lower() in _ERIS_ENTRIES
    except Exception:
        return False


class _StampedFile:
    """Writes to the log file with the time at the start of every line."""

    def __init__(self, fh):
        self._fh = fh
        self._line_start = True

    def write(self, data):
        if not data:
            return
        import time as _t
        stamp = _t.strftime("%H:%M:%S ")
        out = []
        for piece in data.splitlines(keepends=True):
            if self._line_start:
                out.append(stamp)
            out.append(piece)
            self._line_start = piece.endswith("\n")
        self._fh.write("".join(out))

    def flush(self):
        self._fh.flush()

    def fileno(self):
        return self._fh.fileno()


def setup_logging(log_path=None):
    """Redirect stdout/stderr to the log file and suppress subprocess console windows.

    With no ``log_path`` the default ``eris.log`` is used, and only when this
    process is ERIS itself: pytest and test_all.py import main and used to
    erase the running ERIS's log. The log is appended to (a header marks each
    session; it rotates at 2 MB) and every line starts with the time.
    """
    import logging as _logging

    _logging.basicConfig(level=_logging.WARNING, force=True)
    if log_path is None and not _is_eris_entry():
        return
    _target = Path(log_path) if log_path is not None else LOG_PATH

    _ALSA_STDERR_RESTORED = None
    
    # ── Suppress ALSA/sounddevice stderr spam on Linux ────────────────────
    _ALSA_STDERR_RESTORED = None

    if sys.platform != "win32":
        try:
            _null_fd = os.open("/dev/null", os.O_WRONLY)
            _dup_stderr = os.dup(2)
            os.dup2(_null_fd, 2)
            os.close(_null_fd)
            _ALSA_STDERR_RESTORED = _dup_stderr
        except Exception:
            _ALSA_STDERR_RESTORED = None

    _MAX_LOG_MB = 2
    _rotate_msg = None

    # ── Dueño del log (fix 2026-10-21) ─────────────────────────────────────
    # Si ya hay una instancia Eris VIVA, este proceso es un import
    # secundario (test_all, pytest, eris_cli de prueba, segunda instancia).
    # Antes ejecutaba open(LOG_PATH, "w") y TRUNCABA el log vivo de la
    # instancia real (historial perdido cada vez que algo importaba main).
    # Ahora el secundario no toca el archivo ni el tee: la viva es dueña.
    # En Windows no hay /proc → se comporta como primario (como siempre).
    _pid_file = BASE_DIR / "data" / "eris.pid"
    try:
        _owner = int(_pid_file.read_text().strip() or "0") if _pid_file.exists() else 0
    except Exception:
        _owner = 0
    if _owner and _owner != os.getpid() and os.path.exists("/proc/{}".format(_owner)):
        if _ALSA_STDERR_RESTORED is not None:
            try:
                os.dup2(_ALSA_STDERR_RESTORED, 2)
                os.close(_ALSA_STDERR_RESTORED)
            except Exception:
                pass
        return

    try:
        # Purge any stale backup files beyond eris.log.2
        _log_dir = _target.parent
        for _stale in sorted(_log_dir.glob(_target.name + ".*"), reverse=True):
            try:
                _idx = int(_stale.suffix.split(".")[-1])
                if _idx > 2:
                    _stale.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass

        if _target.exists() and _target.stat().st_size > _MAX_LOG_MB * 1024 * 1024:
            _old2 = _target.with_name(_target.name + ".2")
            _old1 = _target.with_name(_target.name + ".1")
            if _old2.exists():
                _old2.unlink(missing_ok=True)
            if _old1.exists():
                _old1.rename(_old2)
            _target.rename(_old1)
            _rotate_msg = f"[ERIS] Log rotated: eris.log >{_MAX_LOG_MB}MB -> eris.log.1"
    except Exception:
        pass

    # ── Redirect output to log file (pythonw.exe has no console) ─
    try:
        import io as _io
        _log_fh = open(_target, "a", encoding="utf-8", buffering=1)
        import time as _time
        _log_fh.write("\n===== ERIS session {} (pid {}) =====\n".format(
            _time.strftime("%Y-%m-%d %H:%M:%S"), os.getpid()))
        _log_stream = _StampedFile(_log_fh)

        class _TeeStream:
            """Escribe a N streams a la vez (pantalla + archivo de log).

            BUG ARREGLADO 2026-10-12: `fileno()` lanzaba
            `io.UnsupportedOperation`, y TODO código que preguntaba por el fd
            de sys.stdout/sys.stderr (logging, os.dup, subprocess con
            stdout=sys.stdout, argparse) reventaba en silencio. Ahora devuelve
            el fd del primer stream real, y como último recurso un fd a
            /dev/null abierto una sola vez (no gotea descriptores).
            """

            def __init__(self, *streams, tag: str = ""):
                self._streams = [s for s in streams if s is not None]
                self._tag = tag
                self._fallback_fd = None

            def write(self, data):
                if self._tag == "stderr":
                    _tracer_stderr.push(data)
                for s in self._streams:
                    try:
                        s.write(data)
                    except Exception:
                        pass

            def flush(self):
                for s in self._streams:
                    try:
                        s.flush()
                    except Exception:
                        pass

            @property
            def encoding(self):
                return "utf-8"

            @property
            def errors(self):
                return "replace"

            def fileno(self):
                for s in self._streams:
                    try:
                        return s.fileno()
                    except Exception:
                        continue
                if self._fallback_fd is None:
                    import os as _os
                    self._fallback_fd = _os.open(
                        getattr(_os, "devnull", "/dev/null"), _os.O_RDWR)
                return self._fallback_fd

            def isatty(self):
                return False

            def writable(self):
                return True

            def readable(self):
                return False

            def seekable(self):
                return False

            def write_through(self):
                return True

        sys.stdout = _TeeStream(sys.stdout, _log_stream, tag="stdout")
        sys.stderr = _TeeStream(sys.stderr, _log_stream, tag="stderr")
        # basicConfig bound its handler to the old sys.stderr, which is None
        # under pythonw: every warning raised "NoneType has no attribute write".
        _logging.basicConfig(level=_logging.WARNING, force=True)
        if log_path is None:
            try:
                _pid_file.parent.mkdir(parents=True, exist_ok=True)
                _pid_file.write_text(str(os.getpid()), encoding="utf-8")
            except Exception:
                pass
        if _rotate_msg:
            print(_rotate_msg)
    except Exception:
        pass
    finally:
        # Restaurar stderr de ALSA si fue redirigido
        if _ALSA_STDERR_RESTORED is not None:
            try:
                os.dup2(_ALSA_STDERR_RESTORED, 2)
                os.close(_ALSA_STDERR_RESTORED)
            except Exception:
                pass

    # ── Suppress console windows from all child subprocesses ─────────────────
    if sys.platform == "win32":
        try:
            import subprocess as _sp
            import os as _os
            _CREATE_NO_WINDOW = 0x08000000

            # STARTUPINFO con SW_HIDE por si creationflags no basta.
            # Python 3.14 movió/quita STARTUPINFO de ctypes.wintypes: si falla,
            # NO debe abortar el parche (CREATE_NO_WINDOW sigue activo).
            import ctypes as _ctypes
            _si = None
            try:
                _startup_cls = getattr(_ctypes.wintypes, "STARTUPINFO", None)
                if _startup_cls is None:
                    _startup_cls = getattr(_ctypes, "STARTUPINFOW", None)
                if _startup_cls is not None:
                    _si = _startup_cls()
                    _si.dwFlags = 0x00000001  # STARTF_USESHOWWINDOW
                    _si.wShowWindow = 0        # SW_HIDE
            except Exception:
                _si = None

            _orig_Popen = _sp.Popen
            class _NoCmdPopen(_orig_Popen):
                def __init__(self, *args, **kwargs):
                    kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
                    if _si is not None and kwargs.get("startupinfo") is None and kwargs.get("shell") is False:
                        try:
                            kwargs["startupinfo"] = _si
                        except Exception:
                            pass
                    super().__init__(*args, **kwargs)
            _sp.Popen = _NoCmdPopen

            # Rebind helpers internos que referencian Popen (run, call, check_*)
            for _name in ("run", "call", "check_call", "check_output"):
                _fn = getattr(_sp, _name, None)
                if _fn is not None and hasattr(_fn, "__func__"):
                    try:
                        _fn.__func__.__globals__["Popen"] = _NoCmdPopen
                    except Exception:
                        pass

            # os.system / os.popen sin consola visible
            _orig_system = _os.system
            def _hidden_system(cmd):
                try:
                    _p = _sp.Popen(cmd, shell=True, creationflags=_CREATE_NO_WINDOW)
                    return _p.wait()
                except Exception:
                    return _orig_system(cmd)
            _os.system = _hidden_system
            if hasattr(_os, "popen"):
                _orig_popen = _os.popen
                def _hidden_popen(cmd, mode="r", buffering=-1):
                    try:
                        return _sp.Popen(cmd, shell=True, creationflags=_CREATE_NO_WINDOW,
                                         stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True).stdout
                    except Exception:
                        return _orig_popen(cmd, mode, buffering)
                _os.popen = _hidden_popen

            # ── Also patch asyncio subprocess to hide console windows ──
            try:
                import asyncio as _asyncio
                _orig_cse = _asyncio.create_subprocess_exec
                def _hidden_cse(*args, **kwargs):
                    kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
                    return _orig_cse(*args, **kwargs)
                _asyncio.create_subprocess_exec = _hidden_cse

                _orig_css = _asyncio.create_subprocess_shell
                def _hidden_css(*args, **kwargs):
                    kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
                    return _orig_css(*args, **kwargs)
                _asyncio.create_subprocess_shell = _hidden_css
            except Exception:
                pass

            print("[ERIS] subprocess.Popen patched: CREATE_NO_WINDOW active")
        except Exception as _e:
            print(f"[ERIS] Could not patch subprocess: {_e}")


# ═════════════════════════════════════════════════════════════════════════════
# Función safe_print para impresión segura de caracteres especiales
# ════════════════════════════════════════════════════════════════════════════

def safe_print(*args, **kwargs):
    """
    Imprime texto de forma segura, manejando errores de codificación.
    Reemplaza caracteres no imprimibles con '?' para evitar errores de codificación
    en consolas Windows (cp1252).
    """
    try:
        print(*args, **kwargs)
    except (UnicodeEncodeError, UnicodeDecodeError):
        # Reemplazar caracteres problemáticos
        safe_args = []
        for arg in args:
            if isinstance(arg, str):
                safe_args.append(arg.encode("ascii", errors="replace").decode("ascii"))
            else:
                safe_args.append(arg)
        print(*safe_args, **kwargs)
