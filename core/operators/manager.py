"""
core/operators/manager.py — Gestor de operadores autónomos para ERIS.

Gestiona el ciclo de vida de operadores: registro, activación, desactivación,
pausa, reanudación, ejecución única y recolección de métricas.

Modelo: OpenJarvis core/operators/manager.py.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Union

from core.operators.loader import load_operator
from core.operators.types import OperatorManifest
from pathlib import Path

logger = logging.getLogger(__name__)

# Prompt de tick por defecto enviado al agente operador
_TICK_PROMPT = "[OPERATOR TICK] Ejecutar el protocolo operativo del agente."


class OperatorManager:
    """Gestor de operadores autónomos.

    Gestiona el ciclo de vida de operadores: registro, activación,
    desactivación, pausa, reanudación, ejecución única y recolección de
    métricas.

    Parámetros:
        system: El sistema Eris (proporciona acceso a scheduler,
                session_store, memory_backend y system.ask()).
    """

    def __init__(self, system: Any) -> None:
        self._system = system
        self._manifests: Dict[str, OperatorManifest] = {}

    # -- Registro ----------------------------------------------------------

    def register(self, manifest: OperatorManifest) -> None:
        """Registra un manifiesto de operador."""
        self._manifests[manifest.id] = manifest
        logger.info("Operador registrado: %s", manifest.id)

    def discover(self, directory: Union[str, Path]) -> List[OperatorManifest]:
        """Descubre y registra manifiestos de operador desde un directorio.

        Escanea archivos *.toml en el directorio y los carga como
        manifiestos de operador.
        """
        directory = Path(directory).expanduser()
        found: List[OperatorManifest] = []
        if not directory.is_dir():
            return found
        for toml_path in sorted(directory.glob("*.toml")):
            try:
                manifest = load_operator(toml_path)
                self.register(manifest)
                found.append(manifest)
            except Exception:
                logger.warning("No se pudo cargar operador desde %s", toml_path)
        return found

    # -- Ciclo de vida -----------------------------------------------------

    def activate(self, operator_id: str) -> str:
        """Activa un operador creando una tarea programada.

        Devuelve el ID de la tarea del programador (determinista:
        ``operator:{id}``).
        Lanza KeyError si el operador no está registrado, o RuntimeError
        si el scheduler no está disponible.
        """
        manifest = self._manifests.get(operator_id)
        if manifest is None:
            raise KeyError(f"Operador no registrado: {operator_id}")

        scheduler = self._system.scheduler
        if scheduler is None:
            raise RuntimeError(
                "TaskScheduler no disponible. Habilite [scheduler] en la config."
            )

        task_id = f"operator:{operator_id}"

        # Verificar si ya está activo
        try:
            existing = scheduler.list_tasks()
            for t in existing:
                if t.id == task_id and t.status == "active":
                    logger.info("Operador %s ya activo", operator_id)
                    return task_id
        except Exception:
            pass

        tools_str = ",".join(manifest.tools) if manifest.tools else ""
        metadata: Dict[str, Any] = {
            "operator_id": operator_id,
            "system_prompt": manifest.system_prompt,
            "temperature": manifest.temperature,
            "max_turns": manifest.max_turns,
            "metrics": manifest.metrics,
        }

        task = scheduler.create_task(
            prompt=_TICK_PROMPT,
            schedule_type=manifest.schedule_type,
            schedule_value=manifest.schedule_value,
            agent="operative",
            tools=tools_str,
            metadata=metadata,
        )

        # Sobrescribir el ID aleatorio con el ID determinista
        task_dict = task.to_dict()
        task_dict["id"] = task_id
        scheduler._store.save_task(task_dict)
        logger.info("Operador %s activado (task_id=%s)", operator_id, task_id)
        return task_id

    def deactivate(self, operator_id: str) -> None:
        """Desactiva un operador cancelando su tarea programada."""
        scheduler = self._system.scheduler
        if scheduler is None:
            raise RuntimeError("TaskScheduler no disponible.")
        task_id = f"operator:{operator_id}"
        try:
            scheduler.cancel_task(task_id)
            logger.info("Operador %s desactivado", operator_id)
        except KeyError:
            logger.warning("No hay tarea activa para el operador %s", operator_id)

    def pause(self, operator_id: str) -> None:
        """Pausa un operador activo."""
        scheduler = self._system.scheduler
        if scheduler is None:
            raise RuntimeError("TaskScheduler no disponible.")
        scheduler.pause_task(f"operator:{operator_id}")
        logger.info("Operador %s pausado", operator_id)

    def resume(self, operator_id: str) -> None:
        """Reanuda un operador pausado."""
        scheduler = self._system.scheduler
        if scheduler is None:
            raise RuntimeError("TaskScheduler no disponible.")
        scheduler.resume_task(f"operator:{operator_id}")
        logger.info("Operador %s reanudado", operator_id)

    def status(self) -> List[Dict[str, Any]]:
        """Devuelve el estado de todos los operadores registrados.

        Combina la información del manifiesto con el estado de la tarea
        del programador.
        """
        results: List[Dict[str, Any]] = []
        scheduler = self._system.scheduler
        for op_id, manifest in self._manifests.items():
            info: Dict[str, Any] = {
                "id": op_id,
                "name": manifest.name,
                "description": manifest.description,
                "schedule_type": manifest.schedule_type,
                "schedule_value": manifest.schedule_value,
                "tools": manifest.tools,
                "metrics": manifest.metrics,
                "status": "registered",
                "next_run": None,
                "last_run": None,
            }
            if scheduler is not None:
                task_id = f"operator:{op_id}"
                try:
                    tasks = scheduler.list_tasks()
                    for t in tasks:
                        if t.id == task_id:
                            info["status"] = t.status
                            info["next_run"] = t.next_run
                            info["last_run"] = t.last_run
                            break
                except Exception:
                    pass
            results.append(info)
        return results

    def run_once(self, operator_id: str) -> str:
        """Ejecuta una sola pasada de un operador inmediatamente.

        Útil para desarrollo y pruebas. Devuelve la respuesta del agente.
        """
        manifest = self._manifests.get(operator_id)
        if manifest is None:
            raise KeyError(f"Operador no registrado: {operator_id}")

        tools_list = manifest.tools if manifest.tools else None
        result = self._system.ask(
            _TICK_PROMPT,
            agent="operative",
            tools=tools_list,
            system_prompt=manifest.system_prompt,
            operator_id=operator_id,
            temperature=manifest.temperature,
        )
        if isinstance(result, dict):
            return result.get("content", str(result))
        return str(result)

    # -- Métricas ----------------------------------------------------------

    def collect_metrics(
        self,
        operator_id: str,
        *,
        since: Optional[float] = None,
        until: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Recolecta métricas declaradas en el manifiesto del operador.

        Lee la lista de ``metrics`` del manifiesto y consulta el
        TelemetryAggregator del sistema para las estadísticas que
        coincidan.

        Parámetros:
            operator_id: ID del operador registrado.
            since: Marca de tiempo Unix opcional; restringe a registros
                   después de este tiempo.
            until: Marca de tiempo Unix opcional; restringe a registros
                   antes de este tiempo.

        Devuelve:
            Dict[str, Any]: Mapeo de {nombre_metrica: valor} para cada
            métrica declarada en el manifiesto que pudo resolverse.
        """
        manifest = self._manifests.get(operator_id)
        if manifest is None:
            raise KeyError(f"Operador no registrado: {operator_id}")

        if not manifest.metrics:
            logger.debug(
                "El operador %s no declara métricas; devolviendo vacío.",
                operator_id,
            )
            return {}

        aggregator = getattr(self._system, "telemetry", None)
        if aggregator is None:
            logger.warning(
                "TelemetryAggregator no disponible en el sistema; "
                "no se pueden recolectar métricas para el operador %s.",
                operator_id,
            )
            return {}

        try:
            summary = aggregator.summary(since=since, until=until)
        except Exception as exc:
            logger.error(
                "Error al consultar telemetría para el operador %s: %s",
                operator_id,
                exc,
            )
            return {}

        # Construir un índice plano de todas las estadísticas disponibles
        available: Dict[str, Any] = {
            "total_calls": summary.total_calls,
            "total_tokens": summary.total_tokens,
            "total_cost": summary.total_cost,
            "total_latency": summary.total_latency,
            "total_energy_joules": summary.total_energy_joules,
            "avg_throughput_tok_per_sec": summary.avg_throughput_tok_per_sec,
            "avg_gpu_utilization_pct": summary.avg_gpu_utilization_pct,
            "avg_energy_per_output_token_joules": summary.avg_energy_per_output_token_joules,
            "avg_throughput_per_watt": summary.avg_throughput_per_watt,
            "total_prefill_energy_joules": summary.total_prefill_energy_joules,
            "total_decode_energy_joules": summary.total_decode_energy_joules,
            "avg_mean_itl_ms": summary.avg_mean_itl_ms,
            "avg_median_itl_ms": summary.avg_median_itl_ms,
            "avg_p95_itl_ms": summary.avg_p95_itl_ms,
        }

        collected: Dict[str, Any] = {}
        for metric in manifest.metrics:
            if metric in available:
                collected[metric] = available[metric]
            else:
                logger.debug(
                    "El operador %s solicitó la métrica desconocida '%s'; omitiendo.",
                    operator_id,
                    metric,
                )

        logger.info(
            "Recolectadas %d/%d métricas para el operador %s.",
            len(collected),
            len(manifest.metrics),
            operator_id,
        )
        return collected

    def get_manifest(self, operator_id: str) -> Optional[OperatorManifest]:
        """Devuelve el manifiesto de un operador, o None si no existe."""
        return self._manifests.get(operator_id)

    @property
    def manifests(self) -> Dict[str, OperatorManifest]:
        """Todos los manifiestos registrados."""
        return dict(self._manifests)


__all__ = ["OperatorManager"]
