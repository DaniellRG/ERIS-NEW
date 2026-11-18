"""
agents/deep_research.py — Agente de investigación profunda (Deep Research) para ERIS.

Modelo: OpenJarvis agents/deep_research.py. Realiza investigación autónoma de
múltiples pasos sobre un tema:

  1. Descompone la pregunta en subpreguntas / pasos de búsqueda
  2. Ejecuta búsquedas web y de archivos para cada paso
  3. Recopila y resume fuentes
  4. Sintetiza una respuesta narrativa vía LLM
  5. Autoevalúa la calidad y opcionalmente regenera con retroalimentación

Uso típico:
    from agents.deep_research import deep_research

    resultado = deep_research("¿Cuáles son los beneficios del ejercicio para la salud mental?",
                              player=player)
    print(resultado)
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Optional

logger = logging.getLogger(__name__)

_MAX_STEPS = 6
_MAX_RESULTS_PER_STEP = 5
_MIN_QUALITY_SCORE = 7.0


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\sáéíóúñü]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_think_tags(text: str) -> str:
    """Elimina bloques <think>...</think> de la salida del modelo."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _build_subquestions(topic: str) -> list[str]:
    """Descompone el tema en subpreguntas de búsqueda."""
    topic_norm = _normalize(topic)
    base = [
        f"qué es {topic_norm}",
        f"beneficios de {topic_norm}",
        f"cómo funciona {topic_norm}",
        f"ejemplos de {topic_norm}",
        f"opiniones expertos sobre {topic_norm}",
    ]
    return base[:_MAX_STEPS]


def _search_web(query: str, player: Any = None) -> str:
    """Ejecuta una búsqueda web usando la herramienta web_search de Eris."""
    try:
        from actions.web_search import web_search as web_search_action
        result = web_search_action(parameters={"query": query})
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        logger.warning("Búsqueda web falló para '%s': %s", query, e)
        return f"[Búsqueda falló: {e}]"


def _search_files(query: str, player: Any = None) -> str:
    """Ejecuta una búsqueda de archivos usando super_search de Eris."""
    try:
        from actions.super_search import super_search as super_search_action
        result = super_search_action(parameters={"query": query})
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        logger.warning("Búsqueda de archivos falló para '%s': %s", query, e)
        return f"[Búsqueda de archivos falló: {e}]"


def _synthesize_with_llm(
    topic: str,
    collected_data: str,
    player: Any = None,
) -> str:
    """Sintetiza una respuesta narrativa usando el motor de inferencia de Eris."""
    try:
        from core.controller import get_controller
        controller = get_controller()
        system_prompt = (
            "Eres un investigador experto. Sintetiza una respuesta clara, "
            "estructurada y basada únicamente en los datos recopilados a "
            "continuación. No inventes información. Cita las fuentes cuando "
            "sea posible. Escribe en español. Máximo 400 palabras.\n\n"
            f"TEMA: {topic}\n\nDATOS RECOPILADOS:\n{collected_data[:6000]}"
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Responde sobre: {topic}"},
        ]
        # Intentar usar el motor de inferencia del controller si está disponible
        if hasattr(controller, "generate"):
            result = controller.generate(messages, model="qwen3:8b", temperature=0.5)
            if isinstance(result, dict):
                return _strip_think_tags(result.get("content", ""))
            return _strip_think_tags(str(result))
    except Exception as e:
        logger.warning("Síntesis LLM falló: %s", e)

    # Fallback: respuesta basada en datos crudos
    return f"Resumen de investigación sobre '{topic}':\n\n{collected_data[:1500]}..."


def _evaluate_quality(
    topic: str,
    collected_data: str,
    narrative: str,
    player: Any = None,
) -> tuple[float, str]:
    """Autoevalúa la calidad de la síntesis (0-10) y devuelve retroalimentación."""
    score = 5.0
    feedback = []

    # Verificar longitud mínima
    if len(narrative) < 200:
        score -= 2.0
        feedback.append("La respuesta es demasiado breve; necesita más detalle.")

    # Verificar que mencione el tema
    if _normalize(topic) not in _normalize(narrative):
        score -= 1.5
        feedback.append("No menciona explícitamente el tema principal.")

    # Verificar que use datos recopilados
    if len(collected_data) > 100 and len(narrative) < 100:
        score -= 1.0
        feedback.append("No parece usar los datos recopilados.")

    # Verificar estructura (párrafos o viñetas)
    if "\n" not in narrative and len(narrative) > 100:
        score -= 0.5
        feedback.append("Falta estructura (párrafos o secciones).")

    score = max(0.0, min(10.0, score))
    feedback_str = "; ".join(feedback) if feedback else "Calidad aceptable."
    return score, feedback_str


def deep_research(
    topic: str,
    *,
    player: Any = None,
    max_steps: int = _MAX_STEPS,
    min_quality: float = _MIN_QUALITY_SCORE,
) -> dict[str, Any]:
    """
    Ejecuta una investigación profunda sobre *topic*.

    Devuelve un dict con:
        - topic: tema investigado
        - narrative: respuesta sintetizada
        - steps: pasos ejecutados
        - sources: datos recopilados por paso
        - quality_score: puntuación de calidad (0-10)
        - quality_feedback: retroalimentación de autoevaluación
        - regenerated: True si se regeneró por baja calidad
    """
    tracer = None
    try:
        from core.tracer import get_tracer
        tracer = get_tracer()
    except Exception:
        pass

    t0 = time.perf_counter()
    steps: list[dict[str, Any]] = []
    sources: list[str] = []
    regenerated = False

    # Paso 1: descomponer en subpreguntas
    subquestions = _build_subquestions(topic)[:max_steps]
    logger.info("Deep research: %d subpreguntas para '%s'", len(subquestions), topic)

    # Paso 2: ejecutar búsquedas por cada subpregunta
    for i, subq in enumerate(subquestions, 1):
        step_result: dict[str, Any] = {
            "step": i,
            "subquestion": subq,
            "web": "",
            "files": "",
        }

        web_data = _search_web(subq, player)
        step_result["web"] = web_data
        if web_data and not web_data.startswith("[Búsqueda falló"):
            sources.append(f"[Paso {i}] Web: {web_data[:300]}")

        file_data = _search_files(subq, player)
        step_result["files"] = file_data
        if file_data and not file_data.startswith("[Búsqueda de archivos falló"):
            sources.append(f"[Paso {i}] Archivos: {file_data[:300]}")

        steps.append(step_result)

    collected_data = "\n\n".join(sources) if sources else "No se encontraron fuentes."

    # Paso 3: sintetizar narrativa
    narrative = _synthesize_with_llm(topic, collected_data, player)

    # Paso 4: autoevaluar y regenerar si es necesario
    quality_score, quality_feedback = _evaluate_quality(topic, collected_data, narrative, player)

    if quality_score < min_quality:
        logger.info("Calidad baja (%.1f), regenerando...", quality_score)
        regenerated = True
        # Regenerar con retroalimentación
        try:
            from core.controller import get_controller
            controller = get_controller()
            system_prompt = (
                "Eres un investigador experto. Tu respuesta anterior tuvo "
                f"puntuación {quality_score:.1f}/10. Retroalimentación: "
                f"{quality_feedback}\n\n"
                "Regenera la respuesta corrigiendo los problemas mencionados. "
                "Usa únicamente los datos recopilados. Escribe en español. "
                "Máximo 400 palabras.\n\n"
                f"TEMA: {topic}\n\nDATOS:\n{collected_data[:6000]}"
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Regenera la respuesta sobre: {topic}"},
            ]
            if hasattr(controller, "generate"):
                result = controller.generate(messages, model="qwen3:8b", temperature=0.5)
                if isinstance(result, dict):
                    narrative = _strip_think_tags(result.get("content", narrative))
                else:
                    narrative = _strip_think_tags(str(result))
        except Exception as e:
            logger.warning("Regeneración falló: %s", e)
        quality_score, quality_feedback = _evaluate_quality(topic, collected_data, narrative, player)

    elapsed = time.perf_counter() - t0

    if tracer:
        try:
            tracer.trace_handoff("deep_research", topic, narrative, elapsed,
                                 success=quality_score >= min_quality,
                                 metadata={"quality": quality_score, "steps": len(steps)})
        except Exception:
            pass

    return {
        "topic": topic,
        "narrative": narrative,
        "steps": steps,
        "sources": sources,
        "quality_score": quality_score,
        "quality_feedback": quality_feedback,
        "regenerated": regenerated,
        "elapsed_seconds": round(elapsed, 2),
    }


__all__ = [
    "deep_research",
    "_MAX_STEPS",
    "_MIN_QUALITY_SCORE",
]
