"""
agents/morning_digest.py — Agente de resumen matutino (Morning Digest) para ERIS.

Modelo: OpenJarvis agents/morning_digest.py. Genera un briefing diario con
información de fuentes conectadas (email, calendario, noticias, clima, etc.),
sintetiza una narrativa hablada vía LLM, opcionalmente genera audio TTS y
guarda el artefacto.

Uso típico:
    from agents.morning_digest import morning_digest

    resultado = morning_digest(player=player)
    print(resultado["narrative"])
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
import time

logger = logging.getLogger(__name__)

_DIGEST_DIR = Path(__file__).resolve().parent.parent / "data" / "digests"
_MAX_WORDS = 200


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\sáéíóúñü]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _collect_calendar_data(player: Any = None) -> str:
    """Intenta recopilar eventos del calendario si hay un conector disponible."""
    try:
        from core.connectors.calendar import CalendarConnector
        # Intentar usar un conector existente si hay uno configurado
        cal = CalendarConnector(
            client_id="",
            client_secret="",
            redirect_uri="",
        )
        if cal.is_authenticated():
            events = cal.list_events(max_results=5)
            if events:
                lines = []
                for ev in events:
                    start = ev.get("start", {}).get("dateTime", ev.get("start", {}).get("date", ""))
                    title = ev.get("summary", "Sin título")
                    lines.append(f"- {start}: {title}")
                return "\n".join(lines)
    except Exception:
        pass
    return ""


def _collect_email_data(player: Any = None) -> str:
    """Intenta recopilar emails recientes si hay un conector de Gmail disponible."""
    try:
        from core.connectors.gmail import GmailConnector
        gmail = GmailConnector(
            client_id="",
            client_secret="",
            redirect_uri="",
        )
        if gmail.is_authenticated():
            messages = gmail.list_messages(max_results=5)
            if messages:
                lines = []
                for m in messages:
                    detail = gmail.get_message(m["id"])
                    snippet = detail.get("snippet", "")
                    lines.append(f"- {snippet[:120]}")
                return "\n".join(lines)
    except Exception:
        pass
    return ""


def _collect_knowledge_data(player: Any = None) -> str:
    """Recopila datos relevantes de la base de conocimiento de Eris."""
    kb_dir = Path(__file__).resolve().parent.parent / "data" / "knowledge"
    if not kb_dir.exists():
        return ""
    try:
        files = list(kb_dir.glob("*.md"))[:5]
        if not files:
            return ""
        lines = ["Base de conocimiento:"]
        for f in files:
            try:
                content = f.read_text(encoding="utf-8")[:200]
                lines.append(f"- {f.name}: {content}")
            except Exception:
                pass
        return "\n".join(lines)
    except Exception:
        return ""


def _synthesize_briefing(
    topic: str,
    collected_data: str,
    player: Any = None,
) -> str:
    """Sintetiza el briefing matutino usando el LLM de Eris."""
    try:
        from core.controller import get_controller
        controller = get_controller()
        system_prompt = (
            "Eres un asistente personal. Redacta un briefing matutino breve, "
            "claro y hablado (para voz), basado únicamente en los datos "
            "recopilados a continuación. No inventes información. Escribe en "
            "español, tono amable pero profesional. Máximo 200 palabras. "
            "Sin markdown, sin viñetas, sin encabezados.\n\n"
            f"FECHA: {datetime.now().strftime('%A, %d de %B de %Y')}\n\n"
            f"DATOS RECOPILADOS:\n{collected_data[:4000]}"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Redacta el briefing matutino para: {topic}"},
        ]
        if hasattr(controller, "generate"):
            result = controller.generate(messages, model="qwen3:8b", temperature=0.5)
            if isinstance(result, dict):
                return _strip_think_tags(result.get("content", ""))
            return _strip_think_tags(str(result))
    except Exception as e:
        logger.warning("Síntesis LLM para morning digest falló: %s", e)

    # Fallback: respuesta simple basada en datos
    return f"Buenos días. Aquí tienes tu resumen matutino: {collected_data[:500]}"


def _generate_tts(text: str, player: Any = None) -> Optional[str]:
    """Intenta generar audio TTS para el briefing."""
    try:
        from core.tts_engine import synthesize
        import asyncio
        pcm = asyncio.run(synthesize(text, backend="kokoro"))
        if pcm:
            _DIGEST_DIR.mkdir(parents=True, exist_ok=True)
            audio_path = _DIGEST_DIR / f"digest_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pcm"
            audio_path.write_bytes(pcm)
            return str(audio_path)
    except Exception as e:
        logger.warning("TTS para morning digest falló: %s", e)
    return None


def _save_artifact(
    topic: str,
    narrative: str,
    audio_path: Optional[str],
    sources: list[str],
) -> str:
    """Guarda el artefacto del digest en data/digests/."""
    _DIGEST_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    artifact_path = _DIGEST_DIR / f"digest_{timestamp}.json"
    artifact = {
        "topic": topic,
        "date": datetime.now().isoformat(),
        "narrative": narrative,
        "audio_path": audio_path,
        "sources": sources,
        "word_count": len(_normalize(narrative).split()),
    }
    artifact_path.write_text(json.dumps(artifact, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(artifact_path)


def morning_digest(
    *,
    player: Any = None,
    include_calendar: bool = True,
    include_email: bool = True,
    include_knowledge: bool = True,
    generate_audio: bool = False,
) -> dict[str, Any]:
    """
    Genera un briefing matutino.

    Devuelve un dict con:
        - topic: tema del digest
        - narrative: texto del briefing
        - audio_path: ruta al audio si se generó
        - artifact_path: ruta al archivo JSON guardado
        - sources: lista de fuentes usadas
        - word_count: número de palabras
    """
    tracer = None
    try:
        from core.tracer import get_tracer
        tracer = get_tracer()
    except Exception:
        pass

    t0 = time.perf_counter()
    sources: list[str] = []

    # Paso 1: recolectar datos de fuentes disponibles
    collected_parts: list[str] = []

    if include_calendar:
        cal_data = _collect_calendar_data(player)
        if cal_data:
            collected_parts.append(f"CALENDARIO:\n{cal_data}")
            sources.append("calendario")

    if include_email:
        email_data = _collect_email_data(player)
        if email_data:
            collected_parts.append(f"EMAIL:\n{email_data}")
            sources.append("email")

    if include_knowledge:
        kb_data = _collect_knowledge_data(player)
        if kb_data:
            collected_parts.append(kb_data)
            sources.append("base_conocimiento")

    collected_data = "\n\n".join(collected_parts) if collected_parts else "No hay datos disponibles hoy."

    # Paso 2: sintetizar briefing
    topic = f"Briefing matutino {datetime.now().strftime('%d/%m/%Y')}"
    narrative = _synthesize_briefing(topic, collected_data, player)

    # Limitar a ~200 palabras
    words = narrative.split()
    if len(words) > _MAX_WORDS:
        narrative = " ".join(words[:_MAX_WORDS]) + "..."

    # Paso 3: generar audio TTS (opcional)
    audio_path = None
    if generate_audio:
        audio_path = _generate_tts(narrative, player)

    # Paso 4: guardar artefacto
    artifact_path = _save_artifact(topic, narrative, audio_path, sources)

    elapsed = time.perf_counter() - t0

    if tracer:
        try:
            tracer.trace_handoff("morning_digest", topic, narrative, elapsed,
                                 success=True,
                                 metadata={"sources": sources, "audio": bool(audio_path)})
        except Exception:
            pass

    return {
        "topic": topic,
        "narrative": narrative,
        "audio_path": audio_path,
        "artifact_path": artifact_path,
        "sources": sources,
        "word_count": len(_normalize(narrative).split()),
        "elapsed_seconds": round(elapsed, 2),
    }


__all__ = [
    "morning_digest",
    "_MAX_WORDS",
]
