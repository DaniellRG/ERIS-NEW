# -*- coding: utf-8 -*-
"""
core/auto_corrector.py — Auto-corrección + aprendizaje para ERIS (T7).

Cierra el ciclo Jarvis: fallo -> diagnóstico -> regla -> nunca repetir.

Integración:
  - AutoCorrector.record_failure()   — llama quien detecta el error
  - AutoCorrector.learn_from_failure() — crea regla "nunca más"
  - AutoCorrector.check_before_act()  — HierarchicalPlanner lo consulta antes de ejecutar
  - AutoCorrector.on_subtask_failed() — callback del planner; retorna alternativa si existe
  - HierarchicalPlanner acepta auto_corrector= en su constructor

No depende de LLM: todo es heurístico + JSON.
"""
from __future__ import annotations

import json
import time
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

_BASE = Path(__file__).resolve().parent.parent
_DEFAULT_DATA_DIR = _BASE / "data" / "auto_corrector"


# ── Tipos de datos ────────────────────────────────────────────────────────────

@dataclass
class FailureEntry:
    id: str
    tool: str
    error: str
    context: dict = field(default_factory=dict)
    resolved: bool = False
    solution: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CorrectionRule:
    rule_id: str
    trigger_tool: str
    pattern_fragment: str          # fragmento del mensaje de error que activa la regla
    solution: str
    preferred_alternative: str = ""
    times_applied: int = 0
    created_at: float = field(default_factory=time.time)

    def matches(self, tool: str, error: str) -> bool:
        """True si la regla aplica a este fallo.

        Coincide si el fragment está en el error O el error contiene el
        tipo de excepción que originó el fragment.
        """
        if tool != self.trigger_tool:
            return False
        frag_lc = self.pattern_fragment.lower()
        err_lc = error.lower()
        return frag_lc in err_lc or err_lc in frag_lc or type(error).__name__.lower() == frag_lc

    def to_dict(self) -> dict:
        return asdict(self)


# ── AutoCorrector ─────────────────────────────────────────────────────────────

class AutoCorrector:
    """Registra fallos, aprende reglas, consulta antes de actuar."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        persist: bool = False,
        episodic_writer: Optional[Callable] = None,
        procedural_writer: Optional[Callable] = None,
    ):
        self._dir = Path(data_dir) if data_dir else _DEFAULT_DATA_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self._failures_path = self._dir / "failures.json"
        self._rules_path = self._dir / "rules.json"
        self._failures: list[FailureEntry] = self._load_failures()
        self._rules: list[CorrectionRule] = self._load_rules()
        # Persistencia a la memoria unificada (S6). Desactivada por defecto para
        # que los tests sean herméticos; el singleton de producción la activa.
        self._persist = bool(persist)
        self._episodic_writer = episodic_writer
        self._procedural_writer = procedural_writer

    # ── Persistencia ──────────────────────────────────────────────────────────

    def _load_failures(self) -> list[FailureEntry]:
        try:
            if self._failures_path.exists():
                raw = json.loads(self._failures_path.read_text(encoding="utf-8"))
                return [FailureEntry(**e) for e in raw]
        except Exception:
            pass
        return []

    def _save_failures(self) -> None:
        try:
            self._failures_path.write_text(
                json.dumps([f.to_dict() for f in self._failures[-500:]],
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load_rules(self) -> list[CorrectionRule]:
        try:
            if self._rules_path.exists():
                raw = json.loads(self._rules_path.read_text(encoding="utf-8"))
                return [CorrectionRule(**r) for r in raw]
        except Exception:
            pass
        return []

    def _save_rules(self) -> None:
        try:
            self._rules_path.write_text(
                json.dumps([r.to_dict() for r in self._rules[-200:]],
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    # ── Persistencia a memoria unificada (S6) ─────────────────────────────────

    def _write_episodic(
        self,
        event: str,
        category: str = "auto_correction",
        context: str = "",
        importance: float = 0.4,
    ) -> None:
        """Registra el fallo en memoria episódica (best-effort, nunca lanza)."""
        if not self._persist or self._episodic_writer is None:
            return
        try:
            self._episodic_writer(
                event=event,
                category=category,
                context=context,
                importance=importance,
            )
        except Exception:
            pass

    def _write_procedural(
        self,
        nombre: str,
        descripcion: str = "",
        pasos: list | None = None,
        intencion: str = "",
        origen: str = "auto_correction",
    ) -> None:
        """Guarda un procedimiento reutilizable (best-effort, nunca lanza)."""
        if not self._persist or self._procedural_writer is None or not pasos:
            return
        try:
            self._procedural_writer(
                nombre=nombre,
                descripcion=descripcion,
                pasos=pasos,
                intencion=intencion,
                origen=origen,
            )
        except Exception:
            pass

    def _emit_correction_procedure(self, tool: str, solution: str, alternative: str) -> None:
        """Convierte un fallo + alternativa en un procedimiento reutilizable."""
        if not alternative:
            return
        self._write_procedural(
            nombre=f"correccion_{tool}",
            descripcion=str(solution)[:300],
            pasos=[{"tool": alternative, "motivo": str(solution)[:120]}],
            intencion=f"si falla {tool}",
        )

    # ── API pública ───────────────────────────────────────────────────────────

    def record_failure(
        self,
        tool: str,
        error: str,
        context: dict | None = None,
    ) -> dict:
        """Registra un fallo. Retorna la entrada creada."""
        entry = FailureEntry(
            id=f"fail_{int(time.time() * 1000)}",
            tool=tool,
            error=str(error)[:500],
            context=context or {},
        )
        self._failures.append(entry)
        self._save_failures()
        self._write_episodic(
            event=f"Fallo en {tool}: {str(error)[:180]}",
            context=str((context or {}).get("desc", ""))[:300],
            importance=0.4,
        )
        return entry.to_dict()

    def learn_from_failure(
        self,
        tool: str,
        error: str,
        solution: str,
        alternative: str = "",
    ) -> dict:
        """Aprende del fallo: crea regla 'nunca más' con fragment del error.

        El fragment es el primer token significativo del error (class:message).
        Si no se pasa alternative, intenta extraerla del texto de la solución.
        """
        # Extraer fragmento relevante: primer ErrorClass o primeras 60 chars
        m = re.match(r'([A-Za-z]+(?:Error|Exception|Fault|Warning))', error)
        fragment = m.group(1) if m else error[:60].strip()

        # Inferir alternativa del texto de la solución si no se da explícita
        if not alternative:
            # Busca "usar X" / "use X" / "X como alternativa"
            for pat in [r'[Uu]sar?\s+(\w+)', r'[Uu]se\s+(\w+)',
                        r'(\w+)\s+como\s+alternativa']:
                am = re.search(pat, solution)
                if am:
                    candidate = am.group(1).lower()
                    # Solo acepta si parece nombre de tool (no palabras comunes)
                    skip = {"con", "de", "la", "el", "en", "un", "una", "para",
                            "que", "y", "o", "a", "al", "del", "lo", "se", "si"}
                    if candidate not in skip and len(candidate) >= 3:
                        alternative = candidate
                        break

        # Si ya existe regla para este tool+fragment, actualizar
        for rule in self._rules:
            if rule.trigger_tool == tool and rule.pattern_fragment.lower() == fragment.lower():
                rule.solution = solution
                if alternative:
                    rule.preferred_alternative = alternative
                self._save_rules()
                self._emit_correction_procedure(tool, solution, rule.preferred_alternative)
                return rule.to_dict()

        rule = CorrectionRule(
            rule_id=f"rule_{int(time.time() * 1000)}",
            trigger_tool=tool,
            pattern_fragment=fragment,
            solution=solution,
            preferred_alternative=alternative,
        )
        self._rules.append(rule)
        self._save_rules()
        self._emit_correction_procedure(tool, solution, rule.preferred_alternative)
        return rule.to_dict()

    def check_before_act(self, tool: str, description: str) -> list[dict]:
        """Retorna reglas activas que aplican a tool+descripcion.

        Coincide si:
          - tool coincide Y (fragment en description, o description en fragment)
          - tool coincide Y la regla tiene alternativa conocida (advertencia proactiva)
        """
        warnings = []
        desc_lc = description.lower()
        for rule in self._rules:
            if rule.trigger_tool != tool:
                continue
            frag_lc = rule.pattern_fragment.lower()
            if frag_lc in desc_lc or desc_lc in frag_lc or rule.preferred_alternative:
                warnings.append(rule.to_dict())
        return warnings

    def on_subtask_failed(
        self,
        tool: str,
        error: str,
        subtask_description: str = "",
    ) -> dict | None:
        """Callback: se llama cuando una sub-tarea falla.

        Registra el fallo y busca una regla con alternativa.
        Retorna dict con 'alternative' si hay una regla aplicable, else None.
        """
        self.record_failure(tool=tool, error=error, context={"desc": subtask_description})

        for rule in self._rules:
            if rule.matches(tool, error) and rule.preferred_alternative:
                rule.times_applied += 1
                self._save_rules()
                return {
                    "rule_id": rule.rule_id,
                    "alternative": rule.preferred_alternative,
                    "solution": rule.solution,
                }
        return None

    def failure_count(self) -> int:
        """Total de fallos registrados (recarga desde disco para ser multi-instancia)."""
        self._failures = self._load_failures()
        return len(self._failures)

    def get_stats(self) -> dict:
        """Estadísticas de fallos y reglas."""
        from collections import Counter
        by_tool = Counter(f.tool for f in self._failures)
        return {
            "total_failures": len(self._failures),
            "total_rules": len(self._rules),
            "by_tool": dict(by_tool.most_common(10)),
            "rules_with_alternative": sum(
                1 for r in self._rules if r.preferred_alternative
            ),
        }


# ── Singleton ─────────────────────────────────────────────────────────────────

_instance: AutoCorrector | None = None


def _default_episodic_writer(**kwargs) -> None:
    """Escribe en la memoria episódica real (SQLite). Best-effort."""
    try:
        from actions import eris_db
        eris_db.episodic_add(**kwargs)
    except Exception:
        pass


def _default_procedural_writer(**kwargs) -> None:
    """Escribe en la memoria procedimental real. Best-effort."""
    try:
        from core import procedimientos
        procedimientos.guardar_procedimiento(**kwargs)
    except Exception:
        pass


def get_auto_corrector(data_dir: Path | None = None) -> AutoCorrector:
    global _instance
    if _instance is None or data_dir is not None:
        _instance = AutoCorrector(
            data_dir=data_dir or _DEFAULT_DATA_DIR,
            persist=True,
            episodic_writer=_default_episodic_writer,
            procedural_writer=_default_procedural_writer,
        )
    return _instance


# ── Tool entry point ───────────────────────────────────────────────────────────

def auto_corrector_tool(parameters: dict = None, player=None) -> str:
    """Tool: Auto-corrección + aprendizaje para ERIS.

    Registra fallos de tools, aprende reglas 'nunca más' y sugiere alternativas.

    Acciones:
      record  — registrar un fallo (tool, error, context)
      learn   — crear regla desde fallo (tool, error, solution, [alternative])
      check   — consultar reglas antes de actuar (tool, description)
      suggest — qué alternativa usar ante un fallo (tool, error)
      stats   — estadísticas de fallos y reglas
    """
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()

    if not action:
        return json.dumps({"error": "Falta 'action'. Opciones: record, learn, check, suggest, stats"},
                          ensure_ascii=False)

    ac = get_auto_corrector()

    if action == "record":
        tool = str(params.get("tool", "unknown"))
        error = str(params.get("error", ""))
        context = params.get("context", {})
        entry = ac.record_failure(tool=tool, error=error, context=context)
        return json.dumps({"status": "recorded", **entry}, ensure_ascii=False)

    if action == "learn":
        tool = str(params.get("tool", ""))
        error = str(params.get("error", ""))
        solution = str(params.get("solution", ""))
        alternative = str(params.get("alternative", ""))
        if not tool or not error or not solution:
            return json.dumps({"error": "Faltan campos: tool, error, solution"}, ensure_ascii=False)
        rule = ac.learn_from_failure(tool=tool, error=error, solution=solution,
                                     alternative=alternative)
        return json.dumps(rule, ensure_ascii=False)

    if action == "check":
        tool = str(params.get("tool", ""))
        description = str(params.get("description", ""))
        warnings = ac.check_before_act(tool=tool, description=description)
        return json.dumps({"warnings": warnings, "count": len(warnings)}, ensure_ascii=False)

    if action == "suggest":
        tool = str(params.get("tool", ""))
        error = str(params.get("error", ""))
        suggestion = ac.on_subtask_failed(tool=tool, error=error)
        if suggestion:
            return json.dumps(suggestion, ensure_ascii=False)
        return json.dumps({"alternative": None, "message": "Sin regla para este fallo"},
                          ensure_ascii=False)

    if action == "stats":
        return json.dumps(ac.get_stats(), ensure_ascii=False)

    return json.dumps({"error": f"Acción '{action}' no reconocida. Opciones: record, learn, check, suggest, stats"},
                      ensure_ascii=False)

