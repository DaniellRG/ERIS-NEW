import json
import os
import time

from core.logging_setup import API_CONFIG_PATH

# Modelo primario estable (alias "latest" = el GA vigente de Gemini Live;
# los "-preview" rotan y causan más 1011). Fallbacks: el preview más nuevo
# primero, después el preview fechado.
LIVE_MODEL          = "models/gemini-2.5-flash-native-audio-latest"

# Modelos alternativos para fallback cuando el primario falla (error 1008)
LIVE_MODEL_FALLBACKS = [
    "models/gemini-3.1-flash-live-preview",
    "models/gemini-2.5-flash-native-audio-preview-12-2025",
]
_live_model_index = 0  # índice del modelo actual en uso
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000   # Gemini Live espera 16kHz; se resamplea si el hw no lo soporta
RECEIVE_SAMPLE_RATE = 48000   # El speaker 6 (Ryzen) solo soporta 48kHz en Linux; se resamplea al reproducir
CHUNK_SIZE          = 128      # 8ms chunks — mic input (keep small for low latency)
PLAY_CHUNK_SIZE     = 240      # 10ms chunks — playback (smaller = lower latency)

_cached_api_key: str | None = None

_device_cache: dict = {"ts": 0.0, "devs": None}
_DEVICE_CACHE_TTL = 5.0

# ── Caché central del config (api_keys.json) ───────────────────────────────
# Se leia ~30+ veces en hot paths (mic callback cada ~8ms, tts_engine por
# cada get_backend()/get_voice()). Ahora se lee UNA vez y se invalida cuando
# el archivo cambia (mtime). Nunca cachear si el archivo no existe.
_config_cache: dict = {"mtime": -1.0, "data": None}


def get_config(force_reload: bool = False) -> dict:
    """Config (api_keys.json) cacheado con invalidación por mtime.

    Llamadas concurrentes desde threads distintos son seguras: el peor caso
    es re-leer el archivo, nunca un estado inconsistente.
    """
    global _config_cache
    try:
        st = API_CONFIG_PATH.stat()
        if (force_reload or _config_cache["data"] is None
                or st.st_mtime != _config_cache["mtime"]):
            _config_cache = {
                "mtime": st.st_mtime,
                "data": json.loads(API_CONFIG_PATH.read_text(encoding="utf-8")),
            }
    except Exception:
        if _config_cache["data"] is None:
            _config_cache = {"mtime": -1.0, "data": {}}
    return _config_cache["data"] or {}


def _cached_devices() -> list[dict]:
    """Lista de dispositivos de audio con cache TTL (enumerar es costoso)."""
    import sounddevice as sd
    now = time.monotonic()
    c = _device_cache
    if c["devs"] is None or now - c["ts"] > _DEVICE_CACHE_TTL:
        c["devs"] = sd.query_devices()
        c["ts"] = now
    return c["devs"]


def resolve_device(name_sub: str, kind: str = "input") -> int | None:
    """Find a device index by name substring (e.g. 'HAYLOU'). Returns None if not found."""
    for i, d in enumerate(_cached_devices()):
        if name_sub.lower() in d["name"].lower():
            if kind == "input" and d["max_input_channels"] > 0:
                return i
            if kind == "output" and d["max_output_channels"] > 0:
                return i
    return None


def _virtual_name(name: str) -> bool:
    """True si el dispositivo suena a agregador virtual (abre pero trae silencio)."""
    low = (name or "").lower()
    return any(v in low for v in _VIRTUAL_HINT)


def _is_virtual(idx: int | None) -> bool:
    try:
        return idx is not None and _virtual_name(_device_name(idx))
    except Exception:
        return False


def _find_input_by_name(name_sub: str) -> int | None:
    if not name_sub:
        return None
    try:
        for i, d in enumerate(_cached_devices()):
            if name_sub.lower() in d["name"].lower() and d["max_input_channels"] > 0:
                return i
    except Exception:
        pass
    return None


def _can_open_mic(idx: int | None, rate: int = SEND_SAMPLE_RATE) -> bool:
    """True si el dispositivo abre de verdad como micro a `rate`."""
    import sounddevice as sd
    try:
        s = sd.InputStream(
            device=idx,
            samplerate=rate,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        s.start()
        s.stop()
        s.close()
        return True
    except Exception:
        return False


def _sample_has_audio(idx: int | None, rate: int) -> bool:
    """True si capturando ~0.25s el mic entrega audio real (no silencio).

    Los agregadores virtuales (pipewire/pulse/default) abren pero dan ceros
    absolutos; los mics físicos siempre traen al menos ruido de fondo.
    """
    import numpy as np
    import sounddevice as sd
    try:
        frames = int(rate * 0.25)
        buf = sd.rec(frames, samplerate=rate, channels=CHANNELS, dtype="int16", device=idx)
        sd.wait()
        return float(np.abs(buf).mean()) > 1.0
    except Exception:
        return False


def _mic_rate_for(idx: int | None, require_energy: bool | None = None) -> int | None:
    """Tasa a la que el mic funciona DE VERDAD: 16k si trae audio; si no, la nativa.

    En Linux/ALSA muchos mics físicos (Bluetooth/analógico) rechazan 16 kHz y
    solo abren a su tasa nativa; los agregadores virtuales abren a 16k pero
    capturan silencio. require_energy=True exige señal real (para descartar
    virtuales muertos); con False basta con que ABRA (el BT dormido entrega
    ceros pero se despierta al abrir el stream). Real por defecto = exigir
    energía a los virtuales y solo apertura a los físicos.
    """
    if idx is None:
        return None
    if require_energy is None:
        require_energy = bool(_is_virtual(idx))
    if _can_open_mic(idx, SEND_SAMPLE_RATE) and (
        not require_energy or _sample_has_audio(idx, SEND_SAMPLE_RATE)):
        return SEND_SAMPLE_RATE
    try:
        native = int(_cached_devices()[idx]["default_samplerate"])
    except Exception:
        native = 0
    if native > 0 and _can_open_mic(idx, native) and (
        not require_energy or _sample_has_audio(idx, native)):
        return native
    return None


def _can_open_out(idx: int | None) -> bool:
    """True si el dispositivo existe y tiene canales de salida a RECEIVE_SAMPLE_RATE.
    NO abre un stream real (evita crash en PulseAudio/PipeWire)."""
    import sounddevice as sd
    try:
        devs = sd.query_devices()
        if idx is not None:
            if 0 <= idx < len(devs):
                d = devs[idx]
                return int(d.get("max_output_channels", 0)) > 0
            return False
        # idx=None: buscar primer dispositivo con salida
        for d in devs:
            if int(d.get("max_output_channels", 0)) > 0:
                return True
        return False
    except Exception:
        return False


def _device_name(idx: int | None) -> str:
    if idx is None:
        return ""
    try:
        devs = _cached_devices()
        if 0 <= idx < len(devs):
            return str(devs[idx]["name"])
    except Exception:
        pass
    import sounddevice as sd
    try:
        return str(sd.query_devices(idx)["name"])
    except Exception:
        return ""


_VIRTUAL_HINT = ("virtual", "sonar", "monitor", "stereo mix", "what u hear",
                 "loopback", "mapper", "primario", "primary", "asignador",
                 "wave out", "wave in", "pipewire", "pulse", "default", "jack",
                 "equalizer", "easyeffects", "easy effects", "omarchy", "spectrum", "meter",
                 "ryzen", "hd audio controller", "steam")
_OUTPUT_BAD = _VIRTUAL_HINT + ("spdif", "digital", "hdmi", "nvidia", "microphone")
_INPUT_HINT = ("mic", "micro", "micrófono", "headset", "headphone", "auricular",
               "handsfree", "hands-free", "earbud", "buds", "capture", "entrada")
_OUTPUT_HINT = ("speaker", "altavoz", "parlante", "headset", "headphone",
                "auricular", "handsfree", "hands-free", "earbud", "output", "salida")


def _score_device(idx: int, kind: str) -> int:
    """Puntúa un dispositivo: físicos y nombres que suenan a mic/salida suman."""
    name = _device_name(idx).lower()
    s = 0
    bad = _OUTPUT_BAD if kind == "output" else _VIRTUAL_HINT
    if any(v in name for v in bad):
        s -= 5
    else:
        s += 3
    hints = _INPUT_HINT if kind == "input" else _OUTPUT_HINT
    if any(h in name for h in hints):
        s += 2
    return s


def _default_index(kind: str) -> int | None:
    import sounddevice as sd
    try:
        d = sd.default.device
        if isinstance(d, (tuple, list)):
            idx = d[0] if kind == "input" else d[1]
        else:
            idx = d
        if idx is not None and idx != -1:
            return int(idx)
    except Exception:
        pass
    return None


def _ordered_candidates(kind: str, cfg: dict) -> list[int]:
    """Candidatos en orden de prioridad: config -> default de Windows -> resto.

    El resto se puntúa (físicos y con nombre sugestivo primero); no depende de
    marcas concretas, así que funciona en cualquier máquina/micro conectado.
    """
    idx_key = "mic_device" if kind == "input" else "speaker_device"
    name_key = "mic_device_name" if kind == "input" else "speaker_device_name"

    cands: list[int] = []
    if cfg.get(idx_key):
        try:
            idx = int(cfg[idx_key])
            full = _device_name(idx)
            if full and not _virtual_name(full):
                cands.append(idx)
        except Exception:
            pass

    dflt = _default_index(kind)
    if dflt is not None and not _is_virtual(dflt):
        cands.append(dflt)

    scored = []
    try:
        for i, d in enumerate(_cached_devices()):
            if kind == "input" and d["max_input_channels"] <= 0:
                continue
            if kind == "output" and d["max_output_channels"] <= 0:
                continue
            scored.append((_score_device(i, kind), i))
    except Exception:
        pass
    scored.sort(key=lambda t: t[0], reverse=True)
    cands.extend(i for _, i in scored)

    seen: set[int] = set()
    ordered = []
    for i in cands:
        if i not in seen:
            seen.add(i)
            ordered.append(i)
    return ordered


def resolve_mic() -> int | None:
    """Detecta automáticamente cualquier micro conectado, sin marcas fijas.

    Orden: mic_device de config (si sigue válido y su rate funciona) -> default de
    Windows -> mics físicos (los que suenan a mic/auricular primero) -> cualquier
    entrada que abra a 16 kHz. El que funcione se persiste en config/api_keys.json.

    NOTA: si el config tiene mic_device_rate, se usa PRIMERO antes de recalcular
    con _mic_rate_for(), para respetar la tasa nativa del hardware (ej. 44100Hz
    en ALC257 que no soporta 16000Hz).
    """
    cfg = {}
    try:
        from memory.config_manager import load_api_keys, save_api_keys
        cfg = load_api_keys() or {}
    except Exception:
        pass
    # Prioridad por NOMBRE guardado: los índices crudos de ALSA cambian de orden
    # según qué dispositivos estén ocupados (p. ej. en el arranque ALC257=3 y
    # YU8=4; si ALC257 está tomado, YU8 pasa a 3). Confiar solo en el índice hacía
    # que Eris escuchara el mic equivocado (bug 2026-10-12). Si hay nombre guardado
    # y todavía existe, se usa ESE dispositivo.
    _cfg_name = str(cfg.get("mic_device_name") or "").strip()
    if _cfg_name:
        try:
            _idx_named = resolve_device(_cfg_name, "input")
        except Exception:
            _idx_named = None
        if _idx_named is not None and not _is_virtual(_idx_named):
            # Exigir señal real al mic guardado. Un mic físico desconectado o
            # silenciado a nivel hardware entrega ceros digitales (peak≈1,
            # 100% cerca de cero), igual que un agregador virtual. Antes se
            # aceptaba solo porque ABRÍA, y Eris quedaba sorda apuntando a un
            # mic muerto (el default de Windows sí tenía señal). Si el guardado
            # no da energía, se cae a Pass 1 (mic vivo) y, como último recurso,
            # Pass 2 recupera mics físicos dormidos (BT) que despiertan al abrir.
            _rate_named = _mic_rate_for(_idx_named, require_energy=True)
            if _rate_named is None:
                # Un mic con noise-gate (p. ej. YU8) entrega CERO DIGITAL en
                # reposo: no tiene energía al arrancar aunque funcione. Si el
                # mic guardado ABRE, se confía en él (require_energy=False) en
                # lugar de saltar a otro mic con ruido eléctrico pero muerto
                # (bug: ERIS elegía AB13X y quedaba sorda). Solo se descarta si
                # de verdad no abre (desconectado/silenciado a nivel hardware).
                _rate_named = _mic_rate_for(_idx_named, require_energy=False)
            if _rate_named is not None:
                try:
                    if (cfg.get("mic_device") != _idx_named
                            or cfg.get("mic_device_rate") != _rate_named):
                        cfg["mic_device"] = _idx_named
                        cfg["mic_device_name"] = _device_name(_idx_named)
                        cfg["mic_device_rate"] = _rate_named
                        save_api_keys(cfg)
                except Exception:
                    pass
                return _idx_named
    # Si el config tiene mic_device_rate y el dispositivo existe, probarlo primero
    cfg_idx = cfg.get("mic_device")
    cfg_rate = cfg.get("mic_device_rate")
    if cfg_idx is not None and cfg_rate is not None:
        try:
            idx = int(cfg_idx)
            rate = int(cfg_rate)
            full = _device_name(idx)
            if full and not _virtual_name(full) and _can_open_mic(idx, rate):
                # Igual que arriba: exigir audio real también a mics físicos.
                # Un físico silencioso (desconectado/muteado) no sirve de nada.
                if _sample_has_audio(idx, rate):
                    if cfg.get("mic_device") != idx or cfg.get("mic_device_rate") != rate:
                        try:
                            cfg["mic_device"] = idx
                            cfg["mic_device_name"] = _device_name(idx)
                            cfg["mic_device_rate"] = rate
                            save_api_keys(cfg)
                        except Exception:
                            pass
                    return idx
        except Exception:
            pass
    # Pass 1: con energía real AHORA (el mic que de verdad escucha). Nunca virtuales.
    for idx in _ordered_candidates("input", cfg):
        if _is_virtual(idx):
            continue
        rate = _mic_rate_for(idx, require_energy=True)
        if rate is not None:
            try:
                if cfg.get("mic_device") != idx or cfg.get("mic_device_rate") != rate:
                    cfg["mic_device"] = idx
                    cfg["mic_device_name"] = _device_name(idx)
                    cfg["mic_device_rate"] = rate
                    save_api_keys(cfg)
            except Exception:
                pass
            return idx
    # Pass 2: mic físico que ABRA aunque esté dormido (BT entrega ceros al
    # arrancar pero se despierta al abrir el stream). Evita caer al `default`
    # virtual que captura silencio y tumba la voz.
    for idx in _ordered_candidates("input", cfg):
        if _is_virtual(idx):
            continue
        rate = _mic_rate_for(idx, require_energy=False)
        if rate is not None:
            try:
                if cfg.get("mic_device") != idx or cfg.get("mic_device_rate") != rate:
                    cfg["mic_device"] = idx
                    cfg["mic_device_name"] = _device_name(idx)
                    cfg["mic_device_rate"] = rate
                    save_api_keys(cfg)
            except Exception:
                pass
            return idx
    return None


_WINDOWS = os.name == "nt"


def _mme_api() -> int | None:
    """The number of the sound system (MME) whose device names Windows can list again at any moment."""
    import sounddevice as sd
    return next((i for i, api in enumerate(sd.query_hostapis()) if api["name"] == "MME"), None)


def _live_outputs() -> list[str]:
    """The outputs Windows has right now. PortAudio only knows the ones of her start."""
    from core.win_audio_output import winmm_output_devices
    return [d["name"] for d in winmm_output_devices()]


def _fxsound_open() -> bool:
    import psutil
    return any("fxsound" in (p.info["name"] or "").lower() for p in psutil.process_iter(["name"]))


def _windows_speaker(cfg: dict) -> int | None:
    """Where the owner hears her: the speaker he chose, by its name, or else the one Windows uses now.

    The number saved with the name moves whenever something is plugged in. FxSound's output is
    silent while its program is closed. The first MME output is the sound mapper: it follows
    the output Windows uses at the moment of opening. Nothing is saved: his choice stays."""
    api = _mme_api()
    devices = _cached_devices()
    outputs = [i for i, d in enumerate(devices) if d["max_output_channels"] > 0]
    mme = [i for i in outputs if devices[i]["hostapi"] == api]
    if not mme:
        return None
    mapper = mme[0]
    known = [devices[i]["name"] for i in mme[1:]]
    if [n[:31].strip() for n in known] != [n[:31].strip() for n in _live_outputs()]:
        return mapper
    name = str(cfg.get("speaker_device_name") or "")
    try:
        number = int(cfg.get("speaker_device"))
    except (TypeError, ValueError):
        number = -1
    if name:
        same = [i for i in outputs if devices[i]["name"] == name]
        chosen = number if number in same else (same[0] if same else None)
    else:
        chosen = number if number in outputs else None
    if chosen is None or not _can_open_out(chosen):
        return mapper
    title = devices[chosen]["name"]
    if _virtual_name(title) or ("fxsound" in title.lower() and not _fxsound_open()):
        return mapper
    return chosen


def resolve_speaker() -> int | None:
    """Detecta automáticamente cualquier salida conectada, sin marcas fijas.

    Orden: speaker_device de config (si sigue válido y abre) -> default de Windows ->
    salidas físicas -> cualquier salida que abra. Se persiste en config.

    NOTA: el speaker 6 (Ryzen) en Linux solo soporta 48000Hz; el testeo de apertura
    usa RECEIVE_SAMPLE_RATE (actualizado previamente a 48000Hz).
    """
    cfg = {}
    try:
        from memory.config_manager import load_api_keys, save_api_keys
        cfg = load_api_keys() or {}
    except Exception:
        pass
    if _WINDOWS:
        try:
            idx = _windows_speaker(cfg)
            if idx is not None:
                return idx
        except Exception as exc:
            print(f"[ERIS] Speaker choice failed: {type(exc).__name__}: {exc}")
    # Si el config tiene speaker_device, intentar ese primero
    cfg_idx = cfg.get("speaker_device")
    if cfg_idx is not None:
        try:
            idx = int(cfg_idx)
            full = _device_name(idx)
            if full and not _virtual_name(full) and _can_open_out(idx):
                if cfg.get("speaker_device") != idx:
                    try:
                        cfg["speaker_device"] = idx
                        cfg["speaker_device_name"] = _device_name(idx)
                        save_api_keys(cfg)
                    except Exception:
                        pass
                return idx
        except Exception:
            pass
    for idx in _ordered_candidates("output", cfg):
        if _can_open_out(idx):
            try:
                if cfg.get("speaker_device") != idx:
                    cfg["speaker_device"] = idx
                    cfg["speaker_device_name"] = _device_name(idx)
                    save_api_keys(cfg)
            except Exception:
                pass
            return idx
    return None


def mic_opened_rate() -> int:
    """Tasa a la que se abrió el mic (16k si pudo; si no, la nativa guardada)."""
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys() or {}
        rate = int(cfg.get("mic_device_rate", SEND_SAMPLE_RATE))
        if rate > 0:
            return rate
    except Exception:
        pass
    return SEND_SAMPLE_RATE


def resample_int16(indata, src_rate: int, dst_rate: int = SEND_SAMPLE_RATE):
    """Re-muestrea un bloque ?int16 mono (flat) de src_rate a dst_rate.

    Entero (48k→16k): promedio de grupos (anti-alias). Otros ratios: interpolación
    lineal con numpy. Devuelve la misma forma si no hace falta resamplear.
    """
    if src_rate == dst_rate or indata is None or len(indata) == 0:
        return indata
    import numpy as np
    arr = np.asarray(indata).reshape(-1).astype(np.int16)
    n = len(arr)
    if src_rate > dst_rate and src_rate % dst_rate == 0:
        k = src_rate // dst_rate
        m = n // k
        if m < 1:
            m = 1
        out = arr[: m * k].reshape(m, k).mean(axis=1).astype(np.int16)
    else:
        ratio = dst_rate / float(src_rate)
        new_n = max(1, int(round(n * ratio)))
        xi = np.arange(new_n) / ratio
        out = np.interp(xi, np.arange(n), arr.astype(np.float32)).astype(np.int16)
    return out


def describe_audio_devices() -> list[str]:
    """Resumen legible de todos los dispositivos de audio conectados."""
    out = []
    try:
        devs = _cached_devices()
        for i, d in enumerate(devs):
            inn = d["max_input_channels"] > 0
            outn = d["max_output_channels"] > 0
            if not (inn or outn):
                continue
            kind = ("ENT " if inn else "    ") + ("SAL " if outn else "    ")
            out.append(f"[{i}] {d['name']}  {kind}  in={d['max_input_channels']} "
                       f"out={d['max_output_channels']}  {int(d['default_samplerate'])}Hz")
    except Exception as e:
        out.append(f"(error enumerando audio: {e})")
    return out


def audio_device_options(kind: str) -> list[tuple[str, str]]:
    """Dispositivos como (index_str, etiqueta) para un combo box.

    kind: "input" (micros) o "output" (altavoces/audífonos). Devuelve todas
    las opciones detectadas; el elemento "Auto" se agrega aparte en la UI.
    """
    opts: list[tuple[str, str]] = []
    seen: set[str] = set()
    try:
        devs = _cached_devices()
        for i, d in enumerate(devs):
            inn = d["max_input_channels"] > 0
            outn = d["max_output_channels"] > 0
            if kind == "input" and not inn:
                continue
            if kind == "output" and not outn:
                continue
            name = str(d["name"])
            if name in seen:
                continue
            seen.add(name)
            rate = int(d["default_samplerate"] or 0)
            icon = ("🎤" if inn and not outn else "🔊" if outn and not inn else "🔄")
            opts.append((str(i), f"{icon}  [{i}]  {name}  ({rate}Hz)"))
    except Exception:
        pass
    return opts


def get_device_name(idx: int | None) -> str:
    """Nombre legible de un dispositivo por índice ("" si no existe)."""
    return _device_name(idx)


_WAVEOUT_BAD = ("sonar", "microphone", "chat", "gaming", " media", "aux",
                "stream", "virtual", "spdif", "digital", "hdmi", "primario",
                "asignador", "mapper", "monitor", "wave")
_WAVEOUT_GOOD = ("altavoces", "altavoz", "speakers", "speaker", "headphones",
                 "headphone", "auricular", "earbud", "line out", "output")


def resolve_waveout() -> int | None:
    """Elige una salida física (winmm) que SÍ abra a 24 kHz, sin depender del
    default de Windows (que puede ser un loopback virtual tipo Sonar).

    Prioriza el dispositivo elegido en config (por nombre) y luego las salidas
    físicas (altavoces/auriculares). Descarta virtuales, SPDIF, HDMI y loops.
    """
    try:
        import platform as _plat
        if _plat.system() != "Windows":
            return None
    except Exception:
        return None
    try:
        from core.win_audio_output import winmm_output_devices, winmm_probe
    except Exception:
        return None

    cfg = {}
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys() or {}
    except Exception:
        pass
    preferred = (cfg.get("speaker_device_name") or "").lower()

    try:
        devs = winmm_output_devices()
    except Exception:
        return None

    scored = []
    for d in devs:
        name = d["name"].lower()
        # Skip bad devices UNLESS the user explicitly selected them in config
        if any(b in name for b in _WAVEOUT_BAD):
            if not (preferred and preferred in name):
                continue
        s = 4
        if any(g in name for g in _WAVEOUT_GOOD):
            s += 3
        if preferred and preferred in name:
            s += 12
        scored.append((s, d["index"], d["name"]))

    scored.sort(key=lambda t: t[0], reverse=True)
    for _s, idx, _name in scored:
        if winmm_probe(idx):
            return idx
    return None


def get_api_key() -> str:
    global _cached_api_key
    if _cached_api_key:
        return _cached_api_key
    _cached_api_key = get_config().get("gemini_api_key", "")
    return _cached_api_key


ERIS_VOICES = {
    "Aoede":  ("Femenina", "Cálida y sofisticada — ideal para asistente IA — RECOMENDADA PARA ERIS"),
    "Kore":   ("Femenina", "Suave y precisa"),
    "Leda":   ("Femenina", "Natural y fluida"),
    "Zephyr": ("Femenina", "Dinámica y expresiva"),
    "Charon": ("Masculina", "Profunda y seria — voz original de ERIS"),
    "Puck":   ("Masculina", "Ágil y versátil"),
    "Fenrir": ("Masculina", "Grave y autoritaria"),
    "Orus":   ("Masculina", "Clásica y equilibrada"),
}


def get_eris_voice() -> str:
    try:
        cfg = get_config()
        voice = cfg.get("eris_voice", cfg.get("jarvis_voice", "Aoede"))
        # Strip suffixes like " (Warm)" or " (Femenina)" in case UI saved display text
        if " (" in voice:
            voice = voice.split(" (")[0]
        return voice
    except Exception:
        return "Aoede"

# Reduccion de ganancia del microfono para evitar saturacion (RMS > 0.9 = saturado)
# En Linux con PipeWire/pulse, se puede ajustar via pactl
MIC_GAIN_DB = -12.0  # Reduccion de 12dB para evitar saturacion del ALC257
