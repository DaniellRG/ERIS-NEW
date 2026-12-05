# -*- coding: utf-8 -*-
"""
core/planner.py — Planner jerárquico (HTN) para ERIS.

Separa "planificar" de "ejecutar":
  - HierarchicalPlanner descompone un objetivo en sub-tareas con dependencias.
  - Cada sub-tarea se ejecuta con el agent_loop existente (ReAct) o con una tool
    directa, según la complejidad estimada.
  - Verificación post-acción: cada paso compara estado esperado vs. observado.

No reescribe agent_loop ni agent_architecture — los envuelve (S7).
"""
from __future__ import annotations

import json
import time
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Any

_BASE = Path(__file__).resolve().parent.parent
_PLANS_DIR = _BASE / "memory" / "htn_plans"
_PLANS_DIR.mkdir(parents=True, exist_ok=True)

# Máximos para evitar recursión infinita
_MAX_DEPTH = 4
_MAX_SUBTASKS = 12


# ── Tipos de datos ────────────────────────────────────────────────────────────

@dataclass
class SubTask:
    id: str
    description: str
    tool_hint: str = ""          # tool preferida para ejecutar esta sub-tarea
    depends_on: list[str] = field(default_factory=list)  # IDs de sub-tareas previas
    expected_outcome: str = ""   # qué se espera al terminar
    status: str = "pending"      # pending | running | done | failed
    result: str = ""
    error: str = ""
    duration: float = 0.0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "description": self.description,
            "tool_hint": self.tool_hint,
            "depends_on": self.depends_on,
            "expected_outcome": self.expected_outcome,
            "status": self.status,
            "result": self.result[:300] if self.result else "",
            "error": self.error[:200] if self.error else "",
            "duration": round(self.duration, 2),
        }


@dataclass
class Plan:
    id: str
    goal: str
    subtasks: list[SubTask] = field(default_factory=list)
    status: str = "pending"      # pending | running | done | partial | failed
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    finished_at: str = ""
    final_result: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "goal": self.goal,
            "subtasks": [t.to_dict() for t in self.subtasks],
            "status": self.status,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "final_result": self.final_result[:500] if self.final_result else "",
        }


# ── Descomposición jerárquica ─────────────────────────────────────────────────

def _decompose_with_llm(goal: str, context: str, llm_fn: Callable) -> list[dict]:
    """Pide al LLM que descomponga el goal en sub-tareas con dependencias."""
    prompt = (
        "Eres ERIS, una IA agéntica. Descompón este objetivo en sub-tareas concretas y ejecutables.\n"
        "Responde SOLO con un JSON array. Cada elemento:\n"
        '  {"id": "t1", "description": "...", "tool_hint": "nombre_tool_o_vacio", '
        '"depends_on": [], "expected_outcome": "qué resultado indica éxito"}\n'
        "Reglas: máximo 8 sub-tareas, dependencias como IDs de tareas previas, "
        "tool_hint = nombre exacto de una tool de ERIS (o vacío si es conversacional).\n"
        f"Objetivo: {goal}\n"
        f"Contexto: {context or 'ninguno'}"
    )
    try:
        response = llm_fn(prompt)
        import re
        match = re.search(r'\[.*\]', response, re.DOTALL)
        if match:
            tasks = json.loads(match.group())
            if isinstance(tasks, list) and tasks:
                return tasks[:_MAX_SUBTASKS]
    except Exception as e:
        print(f"[Planner] LLM decompose error: {e}")
    return []


def _decompose_heuristic(goal: str) -> list[dict]:
    """Fallback heurístico sin LLM: 2-3 pasos genéricos."""
    g = goal.lower()
    steps = [{"id": "t1", "description": f"Analizar: {goal}", "tool_hint": "",
               "depends_on": [], "expected_outcome": "análisis completado"}]

    is_web = any(w in g for w in ["busca", "navega", "web", "url", "http", "descarga"])
    is_file = any(w in g for w in ["archivo", "crea", "guarda", "escribe", "lee"])
    is_code = any(w in g for w in ["código", "script", "programa", "git", "refactor"])

    if is_web:
        steps.append({"id": "t2", "description": f"Navegar y obtener información: {goal}",
                      "tool_hint": "web_search", "depends_on": ["t1"],
                      "expected_outcome": "información obtenida"})
    elif is_file:
        steps.append({"id": "t2", "description": f"Crear/editar archivo: {goal}",
                      "tool_hint": "file_manager", "depends_on": ["t1"],
                      "expected_outcome": "archivo creado/editado"})
    elif is_code:
        steps.append({"id": "t2", "description": f"Escribir/modificar código: {goal}",
                      "tool_hint": "code_engineer", "depends_on": ["t1"],
                      "expected_outcome": "código listo"})
    else:
        steps.append({"id": "t2", "description": f"Ejecutar: {goal}",
                      "tool_hint": "", "depends_on": ["t1"],
                      "expected_outcome": "tarea completada"})

    steps.append({"id": "t3", "description": f"Verificar que el objetivo fue cumplido: {goal}",
                  "tool_hint": "", "depends_on": ["t2"],
                  "expected_outcome": "objetivo confirmado"})
    return steps


# ── Verificación post-acción ──────────────────────────────────────────────────

def _verify_outcome(subtask: SubTask, llm_fn: Optional[Callable]) -> bool:
    """Verifica si el resultado cumple el expected_outcome."""
    if not subtask.expected_outcome or not subtask.result:
        # Sin criterio explícito, acepta si no hubo error
        return not subtask.error

    if llm_fn is None:
        # Heurística: busca señales de éxito/fallo en el resultado
        result_lc = subtask.result.lower()
        fail_signals = ["error", "failed", "traceback", "exception", "no encontrado", "not found"]
        ok_signals = ["ok", "listo", "creado", "guardado", "encontrado", "exitoso", "done", "✅"]
        if any(s in result_lc for s in fail_signals):
            return False
        if any(s in result_lc for s in ok_signals):
            return True
        return True  # neutro → aceptar

    try:
        prompt = (
            f"Sub-tarea: {subtask.description}\n"
            f"Resultado obtenido: {subtask.result[:400]}\n"
            f"Resultado esperado: {subtask.expected_outcome}\n"
            "¿Se cumplió el objetivo? Responde SOLO: SI o NO"
        )
        answer = llm_fn(prompt).strip().upper()
        return answer.startswith("S")
    except Exception:
        return True  # ante duda, continuar


# ── Executor de sub-tarea ─────────────────────────────────────────────────────

def _execute_subtask(
    subtask: SubTask,
    tool_dispatcher,
    llm_fn: Optional[Callable],
    on_step: Optional[Callable],
    auto_corrector=None,
) -> None:
    """Ejecuta una sub-tarea y actualiza su estado."""
    start = time.time()
    subtask.status = "running"
    if on_step:
        try:
            on_step(subtask.id, "running", subtask.description)
        except Exception:
            pass

    try:
        if subtask.tool_hint and tool_dispatcher:
            # Ejecutar tool directa
            tool_to_use = subtask.tool_hint
            try:
                result = tool_dispatcher.execute(tool_to_use, {"goal": subtask.description})
            except Exception as _tool_exc:
                # Consultar auto_corrector para alternativa
                if auto_corrector is not None:
                    # Incluir el tipo de excepción en el error string para matching
                    _exc_full = f"{type(_tool_exc).__name__}: {_tool_exc}"
                    suggestion = auto_corrector.on_subtask_failed(
                        tool=tool_to_use,
                        error=_exc_full,
                        subtask_description=subtask.description,
                    )
                    if suggestion and suggestion.get("alternative"):
                        alt = suggestion["alternative"]
                        result = tool_dispatcher.execute(alt, {"goal": subtask.description})
                    else:
                        raise
                else:
                    raise
            subtask.result = str(result)[:2000]
        elif llm_fn:
            # Ejecutar con ReAct (agent_loop)
            try:
                from core.agent_architecture import agent_loop
                raw = agent_loop({"action": "run", "goal": subtask.description,
                                  "max_steps": 5}, player=None)
                subtask.result = str(raw)[:2000]
            except Exception as e:
                subtask.result = f"agent_loop: {e}"
        else:
            subtask.result = f"[Planner] Sub-tarea informacional: {subtask.description}"

        # Verificar outcome
        success = _verify_outcome(subtask, llm_fn)
        subtask.status = "done" if success else "failed"
        if not success:
            subtask.error = "Verificación post-acción: no cumplió el expected_outcome"

    except Exception as e:
        subtask.status = "failed"
        subtask.error = str(e)[:300]

    subtask.duration = time.time() - start
    if on_step:
        try:
            on_step(subtask.id, subtask.status, subtask.result[:100])
        except Exception:
            pass


# ── HierarchicalPlanner ───────────────────────────────────────────────────────

class HierarchicalPlanner:
    """Planner HTN: descompone goals, respeta dependencias, verifica cada paso."""

    def __init__(
        self,
        tool_dispatcher=None,
        llm_fn: Optional[Callable] = None,
        on_step: Optional[Callable] = None,
        auto_corrector=None,
    ):
        self._dispatcher = tool_dispatcher
        self._llm = llm_fn
        self._on_step = on_step
        self._auto_corrector = auto_corrector
        self._lock = threading.Lock()

    def decompose(self, goal: str, context: str = "") -> Plan:
        """Descompone el goal en sub-tareas. Usa LLM si disponible."""
        plan_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        if self._llm:
            raw_tasks = _decompose_with_llm(goal, context, self._llm)
        else:
            raw_tasks = []

        if not raw_tasks:
            raw_tasks = _decompose_heuristic(goal)

        subtasks = [
            SubTask(
                id=t.get("id", f"t{i+1}"),
                description=t.get("description", ""),
                tool_hint=t.get("tool_hint", ""),
                depends_on=t.get("depends_on", []),
                expected_outcome=t.get("expected_outcome", ""),
            )
            for i, t in enumerate(raw_tasks)
        ]
        return Plan(id=plan_id, goal=goal, subtasks=subtasks)

    def execute(self, plan: Plan, timeout: float = 300.0) -> Plan:
        """Ejecuta el plan respetando dependencias entre sub-tareas."""
        plan.status = "running"
        start = time.time()
        completed_ids: set[str] = set()

        # Guardar estado inicial
        self._save(plan)

        for subtask in plan.subtasks:
            if time.time() - start > timeout:
                plan.status = "timeout"
                break

            # Esperar dependencias
            deps_ok = all(dep in completed_ids for dep in subtask.depends_on)
            if not deps_ok:
                # Buscar si alguna dep falló
                failed_deps = [
                    s for s in plan.subtasks
                    if s.id in subtask.depends_on and s.status == "failed"
                ]
                if failed_deps:
                    subtask.status = "failed"
                    subtask.error = f"Dep fallida: {failed_deps[0].id}"
                    continue
                # Si todavía running, esperar (simple: ya que es serial aquí)
                subtask.status = "failed"
                subtask.error = "Dependencia no completada"
                continue

            _execute_subtask(subtask, self._dispatcher, self._llm, self._on_step, self._auto_corrector)
            if subtask.status == "done":
                completed_ids.add(subtask.id)

            # Guardar progreso
            self._save(plan)

        # Estado final
        done = sum(1 for t in plan.subtasks if t.status == "done")
        total = len(plan.subtasks)
        if plan.status != "timeout":
            if done == total:
                plan.status = "done"
            elif done > 0:
                plan.status = "partial"
            else:
                plan.status = "failed"

        plan.finished_at = datetime.now().isoformat()
        plan.final_result = (
            f"{done}/{total} sub-tareas completadas. "
            + (plan.subtasks[-1].result[:200] if plan.subtasks else "")
        )
        self._save(plan)
        return plan

    def run(self, goal: str, context: str = "", timeout: float = 300.0) -> Plan:
        """Shorthand: descompone y ejecuta en una llamada."""
        plan = self.decompose(goal, context)
        return self.execute(plan, timeout)

    def _save(self, plan: Plan) -> None:
        try:
            path = _PLANS_DIR / f"{plan.id}.json"
            path.write_text(json.dumps(plan.to_dict(), indent=2, ensure_ascii=False), "utf-8")
        except Exception:
            pass

    @staticmethod
    def load(plan_id: str) -> Optional[dict]:
        try:
            path = _PLANS_DIR / f"{plan_id}.json"
            if path.exists():
                return json.loads(path.read_text("utf-8"))
        except Exception:
            pass
        return None


# ── Tool entry point ──────────────────────────────────────────────────────────

_planner_instance: Optional[HierarchicalPlanner] = None


def get_planner(tool_dispatcher=None, llm_fn=None) -> HierarchicalPlanner:
    global _planner_instance
    if _planner_instance is None:
        auto_corrector = None
        try:
            from core.auto_corrector import get_auto_corrector
            auto_corrector = get_auto_corrector()
        except Exception:
            pass
        _planner_instance = HierarchicalPlanner(
            tool_dispatcher=tool_dispatcher,
            llm_fn=llm_fn,
            auto_corrector=auto_corrector,
        )
    else:
        if tool_dispatcher is not None:
            _planner_instance._dispatcher = tool_dispatcher
        if llm_fn is not None:
            _planner_instance._llm = llm_fn
    return _planner_instance


def htn_planner(parameters: dict = None, player=None) -> str:
    """Tool: Planner jerárquico HTN.

    Descompone un objetivo complejo en sub-tareas con dependencias, las ejecuta
    en orden y verifica cada una. Envuelve el ReAct loop existente.

    Acciones:
      plan    — descomponer el goal (sin ejecutar)
      run     — descomponer + ejecutar + verificar
      status  — estado del último plan o de un plan_id dado
    """
    params = parameters or {}
    action = str(params.get("action", "run")).lower()
    goal = str(params.get("goal", "")).strip()
    context = str(params.get("context", ""))
    plan_id = str(params.get("plan_id", ""))
    timeout = float(params.get("timeout", 180))

    planner = get_planner()

    if action == "status":
        if plan_id:
            data = HierarchicalPlanner.load(plan_id)
            if data:
                return json.dumps(data, ensure_ascii=False, indent=2)
            return json.dumps({"error": f"Plan '{plan_id}' no encontrado"}, ensure_ascii=False)
        # Último plan
        try:
            plans = sorted(_PLANS_DIR.glob("*.json"))
            if not plans:
                return json.dumps({"status": "sin_planes"}, ensure_ascii=False)
            last = json.loads(plans[-1].read_text("utf-8"))
            return json.dumps(last, ensure_ascii=False, indent=2)
        except Exception as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)

    if not goal:
        return json.dumps({"error": "Falta 'goal'"}, ensure_ascii=False)

    if action == "plan":
        plan = planner.decompose(goal, context)
        result = {
            "plan_id": plan.id,
            "goal": plan.goal,
            "subtasks": [t.to_dict() for t in plan.subtasks],
            "count": len(plan.subtasks),
        }
        return json.dumps(result, ensure_ascii=False, indent=2)

    if action == "run":
        plan = planner.run(goal, context, timeout)
        return json.dumps(plan.to_dict(), ensure_ascii=False, indent=2)

    return json.dumps({"error": f"Acción '{action}' no reconocida. Usa: plan, run, status"},
                      ensure_ascii=False)


