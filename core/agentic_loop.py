"""
core/agentic_loop.py — Loop agéntico cerrado para ERIS.

Implementa el ciclo completo:
  observe  → recibir tarea y contexto actual
  plan     → descomponer en pasos con LLM
  act      → ejecutar tool call
  verify   → ¿se cumplió el objetivo parcial?
  loop     → si no: replanificar; si sí: siguiente paso
  complete → evaluar completitud final y reportar
"""
from __future__ import annotations

import json
import re
import time
import threading
from pathlib import Path
from typing import Callable, Optional, Any

_BASE = Path(__file__).resolve().parent.parent
_LOOP_STATE_FILE = _BASE / "memory" / "agentic_loop_state.json"

# Límites para evitar loops infinitos
_MAX_ITERATIONS = 12
_MAX_REPLANS = 3


# ── Completion Evaluator ──────────────────────────────────────────────────────

class CompletionEvaluator:
    """Evalúa si una tarea fue completada. Tres veredictos: done, partial, failed."""

    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"

    def evaluate(self, goal: str, results: list[dict]) -> dict:
        """Evalúa heurísticamente los resultados contra el goal."""
        if not results:
            return {"status": self.FAILED, "confidence": 0.0, "reason": "Sin resultados"}

        successes = [r for r in results if not r.get("error") and r.get("result")]
        errors = [r for r in results if r.get("error")]
        ratio = len(successes) / max(len(results), 1)

        result_texts = " ".join(str(r.get("result", "")) for r in results).lower()
        success_signals = [
            "completado", "exitoso", "listo", "creado", "guardado",
            "encontrado", "done", "success", "ok", "✅",
        ]
        fail_signals = [
            "error", "falló", "failed", "no encontrado", "no existe",
            "permission denied", "traceback",
        ]

        has_success = any(s in result_texts for s in success_signals)
        has_fail = any(s in result_texts for s in fail_signals)

        if ratio >= 0.8 and not has_fail:
            return {
                "status": self.DONE,
                "confidence": ratio,
                "reason": f"{len(successes)}/{len(results)} pasos exitosos",
            }
        elif ratio >= 0.4 or has_success:
            return {
                "status": self.PARTIAL,
                "confidence": ratio,
                "reason": f"{len(successes)}/{len(results)} pasos, {len(errors)} errores",
            }
        else:
            return {
                "status": self.FAILED,
                "confidence": 1 - ratio,
                "reason": f"Mayoría fallaron: {len(errors)} errores",
            }

    def evaluate_with_llm(self, goal: str, results: list[dict], llm_fn: Callable) -> dict:
        """Versión semántica: usa el LLM para evaluar completitud."""
        try:
            results_summary = json.dumps(
                [
                    {
                        "step": r.get("step"),
                        "result": str(r.get("result", ""))[:200],
                        "error": r.get("error"),
                    }
                    for r in results
                ],
                ensure_ascii=False,
            )
            prompt = (
                f"Evalúa si esta tarea fue completada exitosamente.\n"
                f"Tarea: {goal}\n"
                f"Resultados: {results_summary}\n"
                f'Responde SOLO con JSON: {{"status": "done|partial|failed", '
                f'"confidence": 0.0-1.0, "reason": "motivo breve"}}'
            )
            response = llm_fn(prompt)
            match = re.search(r'\{[^}]+\}', response)
            if match:
                data = json.loads(match.group())
                if data.get("status") in (self.DONE, self.PARTIAL, self.FAILED):
                    return data
        except Exception:
            pass
        # Fallback a evaluación heurística
        return self.evaluate(goal, results)


# ── Agentic Loop ──────────────────────────────────────────────────────────────

class AgenticLoop:
    """
    Loop agéntico principal de ERIS.

    Uso básico:
        loop = AgenticLoop(tool_dispatcher=dispatcher, llm_chat_fn=chat_fn)
        result = loop.run(goal="busca el clima de Madrid y guárdalo en un archivo")

    Resultado:
        {
            "goal": str,
            "status": "done" | "partial" | "failed" | "timeout",
            "steps_completed": int,
            "steps_total": int,
            "results": list[dict],
            "evaluation": dict,
            "duration": float,
        }
    """

    def __init__(
        self,
        tool_dispatcher: Optional[Any] = None,
        llm_chat_fn: Optional[Callable] = None,
        on_step: Optional[Callable] = None,
        auto_corrector: Optional[Any] = None,
        persist: bool = False,
        tool_runner: Optional[Callable[[str, dict], Any]] = None,
    ):
        # Tools run through `tool_runner` (default: the gated
        # core.agent_architecture._run_tool). `tool_dispatcher` only enables
        # tool execution; its async execute(fc) is never called here.
        self._dispatcher = tool_dispatcher
        self._tool_runner = tool_runner
        self._llm = llm_chat_fn
        self._on_step = on_step  # callback(step_num, action, description)
        self._auto_corrector = auto_corrector  # S6: reintento por alternativa
        self._persist = bool(persist)          # S6: escribir a memoria unificada
        self._evaluator = CompletionEvaluator()
        self._lock = threading.Lock()

    def _notify(self, step: int, action: str, description: str):
        if self._on_step:
            try:
                self._on_step(step, action, description)
            except Exception:
                pass

    def _call_tool(self, tool_name: str, params: dict) -> dict:
        """Ejecuta una tool y devuelve {result, error, duration}."""
        start = time.time()
        try:
            runner = self._tool_runner
            if runner is None:
                from core.agent_architecture import _run_tool
                runner = _run_tool
            result = runner(tool_name, {} if params is None else params)
        except Exception as e:
            return {"result": None, "error": str(e), "duration": time.time() - start}
        if isinstance(result, str) and result.startswith(("[ERROR]", "[PERMISO DENEGADO]")):
            return {"result": None, "error": result, "duration": time.time() - start}
        return {"result": result, "error": None, "duration": time.time() - start}

    def _try_correction(self, tool: str, error: str, description: str) -> Optional[str]:
        """Consulta el auto-corrector y devuelve una tool alternativa, si existe."""
        if self._auto_corrector is None:
            return None
        try:
            suggestion = self._auto_corrector.on_subtask_failed(
                tool=tool,
                error=error,
                subtask_description=description,
            )
        except Exception:
            return None
        if isinstance(suggestion, dict):
            return suggestion.get("alternative") or None
        return None

    def _reflection_critique(
        self,
        goal: str,
        results: list[dict],
        evaluation: dict,
    ) -> Optional[dict]:
        """Crítica por objetivo con reflection() (S6). Best-effort."""
        if not self._llm:
            return None
        try:
            from core.reflection import reflect
            summary = (
                f"Estado: {evaluation.get('status')}. "
                f"Motivo: {evaluation.get('reason', '')}. "
                f"Pasos ejecutados: {len(results)}."
            )
            critique = reflect(goal, summary, max_retries=0)
            return critique if isinstance(critique, dict) else None
        except Exception:
            return None

    def _learn(self, goal: str, results: list[dict], evaluation: dict) -> None:
        """Escribe el resultado a memoria episódica/procedimental (S6).

        Gated por ``persist`` para no tocar stores reales en tests.
        """
        if not self._persist:
            return
        status = evaluation.get("status", "unknown")

        # Episódica: siempre (éxito o fallo).
        try:
            from actions import eris_db
            eris_db.episodic_add(
                event=f"Agente: {goal} → {status}",
                category="agentic",
                context=str(evaluation.get("reason", ""))[:300],
                importance=0.6 if status == "done" else 0.4,
            )
        except Exception:
            pass

        # Procedimental: solo en éxito con 2+ tools (receta reutilizable).
        if status == "done":
            tools = [r.get("tool") for r in results if r.get("tool")]
            if len(tools) >= 2:
                try:
                    from core import procedimientos
                    procedimientos.guardar_procedimiento(
                        nombre=f"agentic_{goal[:30]}",
                        descripcion=f"Flujo agéntico: {goal[:80]}",
                        pasos=[{"tool": t} for t in tools],
                        intencion=goal[:120],
                        origen="agentic",
                    )
                except Exception:
                    pass

    def _plan_steps(self, goal: str) -> list[dict]:
        """Pide al LLM que descomponga el goal en pasos."""
        try:
            from core.task_planner import _generate_steps
            return _generate_steps(goal, llm_chat_fn=self._llm)
        except Exception:
            return [
                {
                    "step": 1,
                    "action": "execute",
                    "description": goal,
                    "tool_hint": None,
                    "status": "pending",
                }
            ]

    def _replan(
        self,
        goal: str,
        completed_steps: list[dict],
        failed_step: dict,
        error_context: str,
    ) -> list[dict]:
        """Replantea los pasos restantes tras un fallo."""
        if not self._llm:
            return []
        try:
            prompt = (
                f"Una tarea falló. Replantea los pasos restantes.\n"
                f"Tarea original: {goal}\n"
                f"Pasos completados: {len(completed_steps)}\n"
                f"Paso fallido: {failed_step.get('description')}\n"
                f"Error: {error_context}\n"
                f"Genera nuevos pasos para completar la tarea. "
                f"Responde SOLO con JSON array: "
                f'[{{"step": N, "action": "tipo", "description": "desc", '
                f'"tool_hint": "tool_name_o_null", "status": "pending"}}]'
            )
            response = self._llm(prompt)
            match = re.search(r'\[.*?\]', response, re.DOTALL)
            if match:
                new_steps = json.loads(match.group())
                offset = len(completed_steps)
                for i, s in enumerate(new_steps):
                    s["step"] = offset + i + 1
                    s["status"] = "pending"
                return new_steps
        except Exception:
            pass
        return []

    def run(self, goal: str, timeout: float = 300.0) -> dict:
        """Ejecuta el loop agéntico completo para un goal."""
        start_time = time.time()
        completed_results: list[dict] = []
        replans = 0

        # ── Fase 1: Plan ──
        self._notify(0, "plan", f"Planificando: {goal}")
        steps = self._plan_steps(goal)
        total_steps = len(steps)
        self._save_state(goal, steps, 0)

        step_idx = 0
        iterations = 0

        while step_idx < len(steps) and iterations < _MAX_ITERATIONS:
            if time.time() - start_time > timeout:
                return self._build_result(
                    goal, "timeout", completed_results, total_steps, start_time
                )

            step = steps[step_idx]
            iterations += 1

            self._notify(
                step_idx + 1,
                step.get("action", "execute"),
                step.get("description", ""),
            )

            # ── Fase 2: Act ──
            tool_name = step.get("tool_hint")
            tool_params = step.get("params", {})

            if tool_name and (self._dispatcher or self._tool_runner):
                result = self._call_tool(tool_name, tool_params)
                result["tool"] = tool_name
                # S6: ante un fallo, consultar el auto-corrector y reintentar
                # con su alternativa (aprendizaje aplicado, no solo registrado).
                if result.get("error"):
                    alternative = self._try_correction(
                        tool_name,
                        result["error"],
                        step.get("description", ""),
                    )
                    if alternative:
                        alt_result = self._call_tool(alternative, tool_params)
                        alt_result["tool"] = alternative
                        if not alt_result.get("error"):
                            alt_result["corrected_from"] = tool_name
                            result = alt_result
            else:
                result = {
                    "result": f"Paso informacional: {step.get('description')}",
                    "error": None,
                    "duration": 0.0,
                }

            result["step"] = step.get("step", step_idx + 1)
            result["description"] = step.get("description", "")
            completed_results.append(result)

            # ── Fase 3: Verify → Replan si falla ──
            if result.get("error") and replans < _MAX_REPLANS:
                replans += 1
                remaining = self._replan(goal, completed_results, step, result["error"])
                if remaining:
                    steps = steps[: step_idx + 1] + remaining
                    print(
                        f"[AgenticLoop] Replanificado tras fallo (intento {replans}): "
                        f"{len(remaining)} nuevos pasos"
                    )

            self._save_state(goal, steps, step_idx)
            step_idx += 1

        # ── Fase 4: Evaluar completitud ──
        self._notify(step_idx, "verify", "Evaluando completitud...")
        if self._llm:
            evaluation = self._evaluator.evaluate_with_llm(goal, completed_results, self._llm)
        else:
            evaluation = self._evaluator.evaluate(goal, completed_results)

        # S6: crítica por objetivo con reflection() + aprendizaje persistente.
        critique = self._reflection_critique(goal, completed_results, evaluation)
        if critique:
            evaluation["reflection"] = critique
        self._learn(goal, completed_results, evaluation)

        self._clear_state()

        return self._build_result(
            goal,
            evaluation["status"],
            completed_results,
            total_steps,
            start_time,
            evaluation=evaluation,
        )

    def _build_result(
        self,
        goal: str,
        status: str,
        results: list,
        total: int,
        start_time: float,
        evaluation: dict | None = None,
    ) -> dict:
        return {
            "goal": goal,
            "status": status,
            "steps_completed": len(results),
            "steps_total": total,
            "results": results,
            "evaluation": evaluation or {},
            "duration": time.time() - start_time,
        }

    def _save_state(self, goal: str, steps: list, current_step: int):
        """Persiste el estado del loop para recuperación tras crash."""
        try:
            _LOOP_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            state = {
                "goal": goal,
                "steps": steps,
                "current_step": current_step,
                "saved_at": time.time(),
            }
            _LOOP_STATE_FILE.write_text(
                json.dumps(state, indent=2, ensure_ascii=False), "utf-8"
            )
        except Exception:
            pass

    def _clear_state(self):
        try:
            _LOOP_STATE_FILE.unlink(missing_ok=True)
        except Exception:
            pass

    def resume_if_interrupted(self) -> dict | None:
        """Si hay un loop interrumpido (< 1h), devuelve su estado para reanudarlo."""
        try:
            if _LOOP_STATE_FILE.exists():
                state = json.loads(_LOOP_STATE_FILE.read_text("utf-8"))
                age = time.time() - state.get("saved_at", 0)
                if age < 3600:
                    return state
                self._clear_state()
        except Exception:
            pass
        return None


# ── Singleton global ──────────────────────────────────────────────────────────

_loop_instance: AgenticLoop | None = None


def get_agentic_loop(
    tool_dispatcher=None,
    llm_chat_fn=None,
    on_step=None,
    auto_corrector=None,
    persist: bool = False,
) -> AgenticLoop:
    """Retorna (o crea) el singleton del loop agéntico de ERIS."""
    global _loop_instance
    if _loop_instance is None:
        _loop_instance = AgenticLoop(
            tool_dispatcher=tool_dispatcher,
            llm_chat_fn=llm_chat_fn,
            on_step=on_step,
            auto_corrector=auto_corrector,
            persist=persist,
        )
    else:
        if tool_dispatcher is not None:
            _loop_instance._dispatcher = tool_dispatcher
        if llm_chat_fn is not None:
            _loop_instance._llm = llm_chat_fn
        if on_step is not None:
            _loop_instance._on_step = on_step
        if auto_corrector is not None:
            _loop_instance._auto_corrector = auto_corrector
        if persist:
            _loop_instance._persist = True
    return _loop_instance
