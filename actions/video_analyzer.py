# -*- coding: utf-8 -*-
"""
video_analyzer.py — Analizador de videos (YouTube, TikTok, X, Instagram, Vimeo,
cualquier link que yt-dlp soporte, o un archivo local).
Descarga videos, extrae subtítulos, transcribe audio con Whisper, mira
fotogramas con el modelo de visión y genera resúmenes. También hace research
web como fallback.
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
VIDEO_CACHE = DATA_DIR / "video_cache"
HISTORY_FILE = DATA_DIR / "video_history.json"

# Get ffmpeg/ffprobe path
try:
    import imageio_ffmpeg
    _FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
    _FFMPEG_DIR = os.path.dirname(_FFMPEG_EXE)
    FFMPEG_PATH = _FFMPEG_EXE
    _FFMPEG_LOCATION = _FFMPEG_DIR
    # No ffprobe is bundled; a copy of ffmpeg named ffprobe.exe would answer
    # probe calls with ffmpeg's behavior, so none is faked here.
except Exception:
    FFMPEG_PATH = "ffmpeg"
    _FFMPEG_LOCATION = None


def _log(msg):
    print(f"[video_analyzer] {msg}")


def _get_history() -> list:
    try:
        if HISTORY_FILE.exists():
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return []


def _save_history(entry: dict):
    history = _get_history()
    history.append(entry)
    VIDEO_CACHE.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(history[-100:], indent=2, ensure_ascii=False), encoding="utf-8")


def _extract_video_id(url: str) -> str:
    """Extract YouTube video ID from URL."""
    patterns = [
        r'(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/embed/|youtube\.com/v/|youtube\.com/shorts/)([a-zA-Z0-9_-]{11})',
        r'^([a-zA-Z0-9_-]{11})$',
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return ""


def _video_ref(url: str) -> tuple[str, str]:
    """(cache key, URL to fetch). YouTube keeps its canonical watch URL; any
    other http(s) link is used as given. ("", "") when it is not a link."""
    video_id = _extract_video_id(url)
    if video_id:
        return video_id, f"https://www.youtube.com/watch?v={video_id}"
    if not re.match(r"^https?://\S+$", url, re.IGNORECASE):
        return "", ""
    return "v" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12], url


def _get_video_info(url: str) -> dict:
    """Get video metadata without downloading."""
    try:
        import yt_dlp
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
            'extract_flat': False,
            'ffmpeg_location': _FFMPEG_LOCATION,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return {
                "title": info.get("title", ""),
                "description": info.get("description", "")[:2000],
                "duration": info.get("duration", 0),
                "uploader": info.get("uploader", ""),
                "upload_date": info.get("upload_date", ""),
                "view_count": info.get("view_count", 0),
                "like_count": info.get("like_count", 0),
                "thumbnail": info.get("thumbnail", ""),
                "categories": info.get("categories", []),
                "tags": info.get("tags", []),
                "subtitles": list(info.get("subtitles", {}).keys()),
                "auto_captions": list(info.get("automatic_captions", {}).keys()),
            }
    except Exception as e:
        return {"error": str(e)}


def _download_subtitles(url: str, video_id: str) -> str:
    """Try to download manual or auto-generated subtitles."""
    try:
        import yt_dlp
        subs_dir = VIDEO_CACHE / video_id
        subs_dir.mkdir(parents=True, exist_ok=True)

        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'skip_download': True,
            'writesubtitles': True,
            'writeautomaticsub': True,
            'subtitleslangs': ['es', 'en', 'pt', 'fr', 'de', 'auto'],
            'subtitlesformat': 'vtt/srt/best',
            'outtmpl': str(subs_dir / '%(id)s.%(ext)s'),
            'ffmpeg_location': _FFMPEG_LOCATION,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            ydl.download([url])

        # Find downloaded subtitle files
        for ext in ['vtt', 'srt', 'ass']:
            for f in subs_dir.glob(f"*.{ext}"):
                content = f.read_text(encoding="utf-8", errors="replace")
                # Clean subtitle formatting
                cleaned = _clean_subtitle(content)
                if len(cleaned.strip()) > 50:
                    return cleaned
        return ""
    except Exception as e:
        _log(f"Subtitle download failed: {e}")
        return ""


def _clean_subtitle(content: str) -> str:
    """Clean VTT/SRT subtitle formatting."""
    # Remove VTT headers and timestamps
    lines = content.split("\n")
    cleaned = []
    seen = set()
    for line in lines:
        line = line.strip()
        # Skip timestamps, headers, empty lines
        if not line or line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if re.match(r'^[\d:,.]+ --> [\d:,.]+', line):
            continue
        if re.match(r'^\d+$', line):
            continue
        # Remove HTML tags
        line = re.sub(r'<[^>]+>', '', line)
        line = re.sub(r'&amp;', '&', line)
        line = re.sub(r'&lt;', '<', line)
        line = re.sub(r'&gt;', '>', line)
        line = re.sub(r'&#39;', "'", line)
        line = re.sub(r'&quot;', '"', line)
        # Deduplicate consecutive lines
        if line and line not in seen:
            seen.add(line)
            cleaned.append(line)
    return " ".join(cleaned)


def _transcribe_audio(url: str, video_id: str) -> str:
    """Download audio and transcribe with faster-whisper."""
    try:
        import yt_dlp
        subs_dir = VIDEO_CACHE / video_id
        subs_dir.mkdir(parents=True, exist_ok=True)

        # Download best audio stream (raw, no postprocessing)
        _log("Downloading audio...")
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'format': 'bestaudio/best',
            'outtmpl': str(subs_dir / f'{video_id}.%(ext)s'),
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Find the downloaded audio file
        audio_path = None
        for f in subs_dir.glob(f"{video_id}.*"):
            if f.suffix in ['.mp3', '.wav', '.m4a', '.opus', '.webm', '.m4a']:
                audio_path = f
                break

        if not audio_path or not audio_path.exists():
            return "Error: Could not download audio"

        # Convert to mp3 with ffmpeg directly (avoids yt-dlp postprocessor ffprobe requirement)
        mp3_path = subs_dir / f"{video_id}.mp3"
        if audio_path.suffix != '.mp3':
            _log(f"Converting {audio_path.suffix} to mp3...")
            try:
                import subprocess
                subprocess.run(
                    [FFMPEG_PATH, '-i', str(audio_path), '-vn', '-acodec', 'libmp3lame',
                     '-ar', '16000', '-ac', '1', '-y', str(mp3_path)],
                    capture_output=True, timeout=300,
                )
                if mp3_path.exists():
                    audio_path = mp3_path
            except Exception as conv_e:
                _log(f"Conversion failed, using original: {conv_e}")

        if not audio_path.exists():
            return "Error: Audio file missing after download"

        _log(f"Audio: {audio_path.name} ({audio_path.stat().st_size / 1024 / 1024:.1f} MB)")

        # Transcribe with faster-whisper
        _log("Transcribing with Whisper...")
        from faster_whisper import WhisperModel

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, info = model.transcribe(
            str(audio_path),
            beam_size=3,
            language=None,
            vad_filter=True,
        )

        _log(f"Detected language: {info.language} (prob: {info.language_probability:.2f})")

        transcript_parts = [segment.text.strip() for segment in segments]
        transcript = " ".join(transcript_parts)

        # Clean up audio files
        try:
            audio_path.unlink()
            if mp3_path and mp3_path.exists() and mp3_path != audio_path:
                mp3_path.unlink()
        except Exception:
            pass

        return transcript if transcript else "Error: Transcription empty"
    except Exception as e:
        _log(f"Transcription failed: {e}")
        return f"Error: {e}"


def _generate_summary(transcript: str, info: dict) -> str:
    """Generate a structured summary from transcript."""
    title = info.get("title", "Unknown")
    uploader = info.get("uploader", "Unknown")
    duration = int(info.get("duration") or 0)
    mins = duration // 60
    secs = duration % 60

    summary = f"# Resumen: {title}\n\n"
    summary += f"**Canal:** {uploader}\n"
    summary += f"**Duración:** {mins}:{secs:02d}\n\n"

    if info.get("description"):
        desc = info["description"][:500]
        summary += f"**Descripción:** {desc}\n\n"

    if len(transcript) < 100:
        summary += f"**Transcripción:** {transcript}\n"
        return summary

    # Split into chunks for analysis
    words = transcript.split()
    chunk_size = 800
    chunks = []
    for i in range(0, len(words), chunk_size):
        chunks.append(" ".join(words[i:i + chunk_size]))

    summary += f"**Transcripción completa:** ({len(words)} palabras)\n\n"

    # Key points extraction
    summary += "## Puntos clave\n\n"
    for i, chunk in enumerate(chunks[:10]):
        sentences = re.split(r'[.!?]+', chunk)
        key_sentences = [s.strip() for s in sentences if len(s.strip()) > 30][:3]
        for s in key_sentences:
            summary += f"- {s}.\n"
        summary += "\n"

    return summary


def _get_local_metadata(file_path: str) -> dict:
    import cv2
    cap = cv2.VideoCapture(file_path)
    if not cap.isOpened():
        return {"error": "Could not open video file"}
    info = {
        "file": os.path.basename(file_path),
        "size_bytes": os.path.getsize(file_path),
        "fps": round(cap.get(cv2.CAP_PROP_FPS), 2),
        "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "duration_sec": round(cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1), 2),
    }
    fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
    if fourcc:
        codec = chr(fourcc & 0xFF) + chr((fourcc >> 8) & 0xFF) + chr((fourcc >> 16) & 0xFF) + chr((fourcc >> 24) & 0xFF)
        info["codec"] = codec.strip()
    cap.release()
    return info


def _extract_keyframes(file_path: str, max_frames: int = 8) -> list:
    import cv2
    import base64
    import io
    from PIL import Image

    cap = cv2.VideoCapture(file_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        cap.release()
        return []
    step = max(total // max_frames, 1)
    frames_b64 = []
    for i in range(0, total, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ret, frame = cap.read()
        if not ret:
            continue
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(frame_rgb)
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=85)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        frames_b64.append(b64)
        if len(frames_b64) >= max_frames:
            break
    cap.release()
    return frames_b64


def _analyze_local_video(file_path: str, prompt: str = "") -> str:
    meta = _get_local_metadata(file_path)
    if "error" in meta:
        return f"Error: {meta['error']}"

    lines = [
        f"**Video Analysis: {meta['file']}**",
        "=" * 60,
        f"Size: {meta['size_bytes'] / 1024 / 1024:.1f} MB",
        f"Resolution: {meta['width']}x{meta['height']}",
        f"FPS: {meta['fps']}",
        f"Duration: {int(meta['duration_sec'] // 60)}:{int(meta['duration_sec'] % 60):02d}",
        f"Frames: {meta['frame_count']}",
    ]
    if meta.get("codec"):
        lines.append(f"Codec: {meta['codec']}")
    lines.append("")

    frames_b64 = _extract_keyframes(file_path)
    if not frames_b64:
        lines.append("Could not extract frames from video.")
        return "\n".join(lines)

    lines.append(f"Extracted {len(frames_b64)} keyframes for AI analysis.")
    lines.append("")

    user_prompt = prompt.strip() or (
            "Analiza este video frame por frame. Describe: "
            "1) Qué tipo de contenido es (tutorial, gameplay, entrevista, etc.) "
            "2) Escenas principales detectadas "
            "3) Texto visible importante "
            "4) Acciones o eventos clave "
        "Da un resumen completo en español."
    )
    parts = [{"text": user_prompt}]
    for b64 in frames_b64:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
    ai_text, error = _gemini_vision(parts)
    if ai_text:
        lines.append("**AI Analysis:**")
        lines.append(ai_text)
    # The messages this action always gave, kept for whoever reads them
    # (judged on Gemini's reason, before the local model's one).
    elif (gemini := error.split("; visión local", 1)[0]) == _VISION_NO_KEY:
        lines.append("Gemini API key not configured. Showing frames only.")
    elif gemini.startswith(_VISION_NO_MODULES):
        lines.append("Could not import Gemini modules. Frame extraction only.")
    elif gemini.startswith(_VISION_NO_CANDIDATES):
        lines.append("Gemini error: " + gemini[len(_VISION_NO_CANDIDATES):])
    elif gemini.endswith(_VISION_EMPTY):
        lines.append("Gemini returned empty response.")
    else:
        lines.append(f"Gemini analysis error: {error}")
    return "\n".join(lines)


_VISION_NO_KEY = "Gemini API key no configurada"
_VISION_NO_MODULES = "no se pudieron importar los módulos de Gemini"
_VISION_NO_CANDIDATES = "Gemini sin candidatos: "
_VISION_EMPTY = "no devolvió texto"


def _gemini_vision(parts: list) -> tuple[str | None, str | None]:
    """Ask about text + images: the Gemini vision chain, then the local model on this PC
    (core.local_vision) when every Gemini model failed. (answer, None) or (None, why)."""
    from core import local_vision
    return local_vision.with_fallback(_gemini_vision_remote, parts)


def _gemini_vision_remote(parts: list) -> tuple[str | None, str | None]:
    """Ask the Gemini vision model about text + images. (answer, None) or (None, why)."""
    try:
        from memory.config_manager import get_gemini_key
        import requests
    except ImportError as e:
        return None, f"{_VISION_NO_MODULES} ({e})"
    api_key = get_gemini_key()
    if not api_key:
        return None, _VISION_NO_KEY
    try:
        from core.model_config import chain
        models = list(chain("vision")) or ["gemini-flash-latest"]
    except Exception:
        models = ["gemini-flash-latest"]
    payload = {"contents": [{"parts": parts}],
               "generationConfig": {"temperature": 0.3, "maxOutputTokens": 4096}}
    tried = []
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            # The key goes in a header so it never lands in a URL or a log line.
            resp = requests.post(url, json=payload, timeout=180,
                                 headers={"x-goog-api-key": api_key})
        except Exception as e:
            return None, f"error llamando a Gemini ({model}): {type(e).__name__}"
        if resp.status_code in _VISION_NEXT_MODEL:
            tried.append(f"{model} HTTP {resp.status_code}")
            continue  # busy, out of quota or missing: the next model may answer
        if resp.status_code != 200:
            return None, f"Gemini ({model}) respondió HTTP {resp.status_code}"
        try:
            data = resp.json()
        except Exception:
            return None, f"Gemini ({model}) devolvió una respuesta ilegible"
        candidates = data.get("candidates") or []
        if not candidates:
            return None, _VISION_NO_CANDIDATES + json.dumps(data, indent=2)[:500]
        texts = [p.get("text", "") for p in (candidates[0].get("content") or {}).get("parts", [])
                 if "text" in p and not p.get("thought")]
        answer = " ".join(t for t in texts if t).strip()
        return (answer, None) if answer else (None, f"Gemini ({model}) {_VISION_EMPTY}")
    return None, "ningún modelo de visión respondió: " + ", ".join(tried)


# HTTP statuses after which another vision model is worth trying.
_VISION_NEXT_MODEL = (404, 429, 500, 503)


# ── watch: hear (transcript with times) and see (frames + vision) ─────────────

WATCH_MAX_FRAMES = 12


def _mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _frame_times(duration: float, max_frames: int = WATCH_MAX_FRAMES) -> list[float]:
    """Moments to look at: one every ~3 s or more, at most `max_frames`, centred in each slice."""
    if not duration or duration <= 0:
        return [0.0]
    count = max(1, min(max_frames, int(duration // 3)))
    slice_len = duration / count
    return [round(slice_len * i + slice_len / 2, 2) for i in range(count)]


SCENE_THRESHOLD = 0.3   # ffmpeg scene score that counts as a cut
CUT_OFFSET = 0.3        # look a bit after the cut, once the new shot settled
MIN_GAP = 1.5           # two frames closer than this show the same thing


def _scene_cuts(video: Path, threshold: float = SCENE_THRESHOLD) -> list[float]:
    """Times (s) where the picture changes shot, from ffmpeg's scene filter."""
    try:
        res = subprocess.run([FFMPEG_PATH, "-hide_banner", "-i", str(video), "-an",
                              "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=180, check=False)
    except Exception as e:
        _log(f"scene detection failed: {e}")
        return []
    cuts = []
    for m in re.finditer(r"pts_time:([0-9.]+)", res.stderr or ""):
        try:
            cuts.append(float(m.group(1)))
        except ValueError:
            pass
    return sorted(set(cuts))


def _spread(items: list[float], count: int) -> list[float]:
    if len(items) <= count:
        return list(items)
    step = (len(items) - 1) / (count - 1) if count > 1 else 0
    return [items[round(i * step)] for i in range(count)]


def _pick_times(duration: float, cuts: list[float], max_frames: int = WATCH_MAX_FRAMES) -> list[float]:
    """A frame just after each scene cut, filled with evenly spread ones; at most max_frames."""
    base = _frame_times(duration, max_frames)
    after = [round(c + CUT_OFFSET, 2) for c in cuts if 0 < c and (not duration or c + CUT_OFFSET < duration)]
    chosen = _spread(after, max_frames)
    for t in base:
        if len(chosen) >= max_frames:
            break
        if all(abs(t - c) >= MIN_GAP for c in chosen):
            chosen.append(t)
    chosen.sort()
    kept: list[float] = []
    for t in chosen:
        if not kept or t - kept[-1] >= MIN_GAP:
            kept.append(t)
    return kept


def _ocr_frame(path: Path) -> str:
    """Text visible in a frame (Windows' own OCR through actions.ocr_reader), or ''."""
    try:
        from actions.ocr_reader import _ocr_image
        text = (_ocr_image(str(path)) or {}).get("text", "")
    except Exception:
        return ""
    return " ".join(str(text or "").split())


def _download_video(url: str, workdir: Path):
    """Download the video (up to 720p) into workdir. Path, or an 'Error: ...' string."""
    try:
        import yt_dlp
    except ImportError:
        return "Error: yt-dlp no está instalado (pip install yt-dlp)"
    opts = {
        "quiet": True, "no_warnings": True,
        "format": "b[height<=720]/bv*[height<=720]+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(workdir / "video.%(ext)s"),
    }
    if os.path.isabs(FFMPEG_PATH):
        opts["ffmpeg_location"] = FFMPEG_PATH
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as e:
        return f"Error: no se pudo descargar el video ({str(e)[:300]})"
    found = [p for p in workdir.glob("video.*") if p.suffix not in (".part", ".ytdl")]
    return found[0] if found else "Error: la descarga no dejó ningún archivo de video"


def _transcribe_segments(media: Path, model_size: str = "small"):
    """Local Whisper on CPU: [{start, end, text}], or an 'Error: ...' string."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return "Error: faster-whisper no está instalado (pip install faster-whisper \"av<18\")"
    try:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(media), vad_filter=True,
                                           condition_on_previous_text=False)
        return [{"start": s.start, "end": s.end, "text": s.text.strip()}
                for s in segments if s.text.strip()]
    except Exception as e:
        return f"Error: la transcripción falló ({type(e).__name__}: {str(e)[:200]})"


def _extract_frames(video: Path, out_dir: Path, times: list[float]) -> list[tuple[float, Path]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for i, t in enumerate(times, 1):
        path = out_dir / f"frame-{i:02d}-{_mmss(t).replace(':', 'm')}s.jpg"
        try:
            subprocess.run([FFMPEG_PATH, "-v", "error", "-ss", str(t), "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "3", "-y", str(path)],
                           capture_output=True, timeout=60, check=False)
        except Exception as e:
            _log(f"frame at {t}s failed: {e}")
        if path.exists():
            frames.append((t, path))
    return frames


_WATCH_PROMPT = (
    "Estás mirando y escuchando un video. Abajo tenés la transcripción con tiempos y "
    "después los fotogramas, cada uno con su tiempo. Respondé en español:\n"
    "1) De qué trata, en 2-3 frases.\n"
    "2) Momentos clave con su tiempo [mm:ss], uniendo lo que se ve con lo que se dice.\n"
    "3) Texto importante que aparece en pantalla.\n"
    "4) Ideas, pasos o instrucciones concretas que deja el video.\n"
    "No inventes: si algo no se ve ni se escucha, no lo afirmes."
)


def _watch(url: str, file_path: str, params: dict) -> str:
    if file_path:
        if not os.path.exists(file_path):
            return f"Error: File not found: {file_path}"
        source = Path(file_path)
        key = "f" + hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:12]
        info = {"title": source.name, "uploader": "archivo local", "duration": 0}
        fetch_url = ""
    else:
        key, fetch_url = _video_ref(url)
        if not key:
            return f"Error: link no válido: {url} (usá un link http(s) de YouTube, TikTok, X, Instagram, Vimeo...)"
        info = _get_video_info(fetch_url)
        if "error" in info:
            return f"Error: {info['error']}"
    workdir = VIDEO_CACHE / key / "watch"
    workdir.mkdir(parents=True, exist_ok=True)
    if not file_path:
        # A failed earlier download can leave fragments that would be mistaken for the video.
        for leftover in workdir.glob("video.*"):
            try:
                leftover.unlink()
            except OSError:
                pass

    video = source if file_path else _download_video(fetch_url, workdir)
    if isinstance(video, str):
        return video
    try:
        segments = _transcribe_segments(video, str(params.get("whisper_model") or "small"))
        if isinstance(segments, str):
            return segments
        transcript = "\n".join(f"[{_mmss(s['start'])}] {s['text']}" for s in segments)
        (workdir / "transcript.txt").write_text(transcript + "\n", encoding="utf-8")

        duration = float(info.get("duration") or 0)
        if not duration:
            try:
                duration = float(_get_local_metadata(str(video)).get("duration_sec") or 0)
            except Exception:
                duration = 0.0
        cuts = _scene_cuts(video)
        frames = _extract_frames(video, workdir / "frames", _pick_times(duration, cuts))
        want_ocr = str(params.get("ocr", True)).strip().lower() not in ("false", "0", "no", "off")
        screen_text: list[tuple[float, str]] = []
        if want_ocr:
            last = ""
            for t, path in frames:
                text = _ocr_frame(path)
                if text and text != last:
                    screen_text.append((t, text[:400]))
                last = text or last

        prompt = _WATCH_PROMPT
        if str(params.get("prompt") or "").strip():
            prompt += "\n\nAdemás, el usuario pide: " + str(params["prompt"]).strip()
        parts = [{"text": f"{prompt}\n\nTítulo: {info.get('title', '')}\n\n"
                          f"TRANSCRIPCIÓN:\n{transcript or '(sin voz)'}"}]
        if screen_text:
            parts[0]["text"] += "\n\nTEXTO EN PANTALLA (OCR, puede tener errores):\n" + "\n".join(
                f"[{_mmss(t)}] {s}" for t, s in screen_text)
        for t, path in frames:
            parts.append({"text": f"Fotograma [{_mmss(t)}]"})
            parts.append({"inline_data": {"mime_type": "image/jpeg",
                                          "data": base64.b64encode(path.read_bytes()).decode("ascii")}})
        seen, why = _gemini_vision(parts) if frames else (None, "no se pudieron extraer fotogramas")
    finally:
        keep = params.get("keep_video")
        keep = keep is True or str(keep).strip().lower() in ("true", "1", "si", "sí", "yes", "y", "on")
        if not file_path and not keep:
            try:
                Path(video).unlink()
            except Exception:
                pass

    lines = [f"**Video: {info.get('title', '?')}** — {info.get('uploader', '?')}, {_mmss(duration)}",
             "", f"## Lo que se escucha ({len(segments)} frases)",
             (transcript[:4000] + ("\n..." if len(transcript) > 4000 else "")) or "(sin voz)",
             "", f"## Lo que se ve ({len(frames)} fotogramas)"]
    lines.append(seen if seen else f"Visión no disponible: {why}. Fotogramas en: {workdir / 'frames'}")
    if screen_text:
        lines += ["", f"## Texto en pantalla ({len(screen_text)})"]
        lines += [f"[{_mmss(t)}] {s}" for t, s in screen_text]
    lines += ["", f"Archivos: {workdir}"]
    result = "\n".join(lines)
    (workdir / "summary.md").write_text(result + "\n", encoding="utf-8")
    _save_history({"time": datetime.now().isoformat(), "title": info.get("title", ""),
                   "video_id": key, "method": "watch", "frames": len(frames),
                   "seen": bool(seen)})
    return result


def video_analyzer(parameters: dict, player=None) -> str:
    """
    Analizador de videos de YouTube y archivos locales.

    Acciones:
      - info: Info del video de YouTube. Parametros: url
      - subtitles: Extraer subtítulos del video. Parametros: url
      - transcribe: Descargar audio y transcribir con Whisper. Parametros: url
      - summarize: Resumen completo (subtítulos o transcripción). Parametros: url
      - research: Research web sobre el tema del video. Parametros: url
      - full: Análisis completo: info + subtítulos/transcripción + resumen. Parametros: url
      - local: Analizar video local (.mp4, .avi, .mov, .mkv). Parametros: file, prompt (opcional)
      - local_audio: Extraer y transcribir audio de video local. Parametros: file
      - watch: Ver y escuchar un video: transcripción con tiempos + fotogramas
        mirados por el modelo de visión. Parametros: url (cualquier link) o file,
        prompt (opcional), whisper_model (default small), keep_video (opcional)
      - history: Historial de videos analizados
    """
    action = parameters.get("action", "info").lower()

    if action == "history":
        history = _get_history()
        if not history:
            return "No videos analyzed yet."
        result = "**Video Analysis History**\n\n"
        for h in history[-10:]:
            result += f"  [{h.get('time', '?')[:16]}] {h.get('title', '?')} ({h.get('method', '?')})\n"
        return result

    if action == "watch":
        return _watch(str(parameters.get("url") or "").strip(),
                      str(parameters.get("file") or "").strip(), parameters)

    if action in ("local", "local_audio"):
        file_path = parameters.get("file", "")
        if not file_path:
            return "Error: Se requiere 'file' con la ruta del video local"
        if not os.path.exists(file_path):
            return f"Error: File not found: {file_path}"
        ext = Path(file_path).suffix.lower()
        if ext not in (".mp4", ".avi", ".mov", ".mkv", ".webm", ".flv", ".wmv", ".m4v", ".mpg", ".mpeg"):
            return f"Error: Unsupported video format '{ext}'. Supported: .mp4, .avi, .mov, .mkv, .webm, .flv, .wmv, .m4v"

        if action == "local":
            result = _analyze_local_video(file_path, parameters.get("prompt", ""))
            _save_history({
                "time": datetime.now().isoformat(),
                "title": os.path.basename(file_path),
                "video_id": file_path,
                "method": "local_vision",
            })
            return result

        elif action == "local_audio":
            result = "**Transcribing audio from local video...**\n"
            try:
                from faster_whisper import WhisperModel
                import subprocess
                import tempfile

                # Extract audio to temp file using ffmpeg
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                    audio_path = tmp.name
                _log("Extracting audio with ffmpeg...")
                subprocess.run(
                    [FFMPEG_PATH, "-i", file_path, "-vn", "-acodec", "libmp3lame", "-ar", "16000",
                     "-ac", "1", "-y", audio_path],
                    capture_output=True, timeout=600,
                )

                if not os.path.exists(audio_path):
                    return result + "Error: Could not extract audio"

                result += f"**Audio extracted:** {os.path.getsize(audio_path) / 1024:.1f} KB\n\n"
                _log("Transcribing with Whisper...")
                model = WhisperModel("base", device="cpu", compute_type="int8")
                segments, info = model.transcribe(audio_path, beam_size=3, language=None, vad_filter=True)
                transcript = " ".join(s.text.strip() for s in segments)
                try:
                    os.unlink(audio_path)
                except Exception:
                    pass
                result += f"**Transcript:** ({len(transcript)} chars, lang: {info.language})\n\n"
                result += transcript[:5000]
                if len(transcript) > 5000:
                    result += f"\n\n... (truncated, {len(transcript)} total chars)"
                return result
            except ImportError:
                return result + "Error: faster-whisper not installed"
            except Exception as e:
                return result + f"Error: {e}"

    url = parameters.get("url", "").strip()
    if not url:
        return "Error: Se requiere 'url' del video o 'file' para video local.\nActions: info, subtitles, transcribe, summarize, research, full, watch, local, local_audio, history"

    video_id, full_url = _video_ref(url)
    if not video_id:
        return f"Error: link no válido: {url} (usá un link http(s) de YouTube, TikTok, X, Instagram, Vimeo...)"

    if action == "info":
        result = "**Video Info**\n\n"
        result += "Fetching metadata...\n"
        info = _get_video_info(full_url)
        if "error" in info:
            return f"Error: {info['error']}"
        result += f"**Title:** {info.get('title', '?')}\n"
        result += f"**Channel:** {info.get('uploader', '?')}\n"
        duration = int(info.get('duration') or 0)
        result += f"**Duration:** {duration // 60}:{duration % 60:02d}\n"
        result += f"**Views:** {info.get('view_count', 0):,}\n"
        result += f"**Upload date:** {info.get('upload_date', '?')}\n"
        result += f"**Categories:** {', '.join(info.get('categories', []))}\n"
        result += f"**Tags:** {', '.join(info.get('tags', [])[:10])}\n"
        result += f"**Subtitles available:** {', '.join(info.get('subtitles', []))}\n"
        result += f"**Auto-captions:** {', '.join(info.get('auto_captions', [])[:5])}\n"
        if info.get('description'):
            result += f"\n**Description:**\n{info['description'][:800]}\n"
        return result

    elif action == "subtitles":
        result = "**Extracting subtitles...**\n\n"
        info = _get_video_info(full_url)
        subs = _download_subtitles(full_url, video_id)
        if subs:
            result += f"**Subtitles found!** ({len(subs)} chars)\n\n"
            result += subs[:5000]
            if len(subs) > 5000:
                result += f"\n\n... ({len(subs) - 5000} more chars)"
            _save_history({
                "time": datetime.now().isoformat(),
                "title": info.get("title", ""),
                "video_id": video_id,
                "method": "subtitles",
                "chars": len(subs),
            })
        else:
            result += "No subtitles found. Try `action=transcribe` for audio transcription."
        return result

    elif action == "transcribe":
        result = "**Transcribing audio with Whisper...**\n\n"
        result += "(This may take a while for long videos)\n\n"
        info = _get_video_info(full_url)
        transcript = _transcribe_audio(full_url, video_id)
        if transcript.startswith("Error"):
            return transcript
        result += f"**Transcript:** ({len(transcript)} chars)\n\n"
        result += transcript[:5000]
        if len(transcript) > 5000:
            result += f"\n\n... ({len(transcript) - 5000} more chars)"
        _save_history({
            "time": datetime.now().isoformat(),
            "title": info.get("title", ""),
            "video_id": video_id,
            "method": "whisper",
            "chars": len(transcript),
        })
        return result

    elif action == "summarize":
        result = "**Generating summary...**\n\n"
        info = _get_video_info(full_url)
        if "error" in info:
            return f"Error getting info: {info['error']}"

        # Try subtitles first
        _log("Trying subtitles...")
        transcript = _download_subtitles(full_url, video_id)
        method = "subtitles"

        if not transcript or len(transcript) < 100:
            _log("No subtitles, falling back to Whisper transcription...")
            transcript = _transcribe_audio(full_url, video_id)
            method = "whisper"

        if transcript.startswith("Error"):
            return f"Could not get transcript: {transcript}\n\nTry `action=research` for web-based analysis."

        summary = _generate_summary(transcript, info)
        _save_history({
            "time": datetime.now().isoformat(),
            "title": info.get("title", ""),
            "video_id": video_id,
            "method": method,
            "chars": len(transcript),
        })
        return summary

    elif action == "research":
        result = "**Web Research about this video**\n\n"
        info = _get_video_info(full_url)
        if "error" in info:
            return f"Error: {info['error']}"

        title = info.get("title", "")
        desc = info.get("description", "")[:300]
        result += f"**Title:** {title}\n"
        result += f"**Channel:** {info.get('uploader', '?')}\n"
        result += f"**Duration:** {int(info.get('duration') or 0) // 60}:{int(info.get('duration') or 0) % 60:02d}\n\n"

        result += "**Description:**\n"
        result += f"{desc}\n\n"

        # Try subtitles as context
        subs = _download_subtitles(full_url, video_id)
        if subs and len(subs) > 100:
            result += "**Subtitles/Transcript:**\n"
            result += subs[:3000]
            if len(subs) > 3000:
                result += f"\n... ({len(subs) - 3000} more chars)"
        else:
            result += "**Note:** No subtitles available. "
            result += "Use `action=summarize` or `action=transcribe` for full audio analysis.\n"

        _save_history({
            "time": datetime.now().isoformat(),
            "title": title,
            "video_id": video_id,
            "method": "research",
        })
        return result

    elif action == "full":
        result = "**Full Video Analysis**\n\n"
        info = _get_video_info(full_url)
        if "error" in info:
            return f"Error: {info['error']}"

        # Video info
        result += "## Video Info\n"
        result += f"**Title:** {info.get('title', '?')}\n"
        result += f"**Channel:** {info.get('uploader', '?')}\n"
        duration = int(info.get('duration') or 0)
        result += f"**Duration:** {duration // 60}:{duration % 60:02d}\n"
        result += f"**Views:** {info.get('view_count', 0):,}\n\n"

        # Try to get transcript
        _log("Trying subtitles...")
        transcript = _download_subtitles(full_url, video_id)
        method = "subtitles"

        if not transcript or len(transcript) < 100:
            _log("No subtitles, trying Whisper...")
            transcript = _transcribe_audio(full_url, video_id)
            method = "whisper"

        if not transcript.startswith("Error") and len(transcript) > 100:
            # Generate summary
            summary = _generate_summary(transcript, info)
            result += summary
        else:
            result += "## No transcript available\n"
            result += "Could not get subtitles or transcribe audio.\n"
            result += "The video may be too long or have no audio.\n"

        _save_history({
            "time": datetime.now().isoformat(),
            "title": info.get("title", ""),
            "video_id": video_id,
            "method": method,
            "chars": len(transcript) if not transcript.startswith("Error") else 0,
        })
        return result

    available = "info | subtitles | transcribe | summarize | research | full | watch | local | local_audio | history"
    return f"Action '{action}' not found. Available: {available}"
