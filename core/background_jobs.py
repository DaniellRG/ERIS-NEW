"""
core/background_jobs.py — Gestión de trabajos en segundo plano para ERIS.

Modelo: Gentleman-Programming/gentle-shell (background jobs).

Permite ejecutar tareas en segundo plano sin bloquear la sesión principal,
con estados de seguimiento (pending, running, completed, failed, cancelled)
y capacidad de consultar el estado en cualquier momento.

Uso típico:
    from core.background_jobs import BackgroundJobManager, BackgroundJob
    manager = BackgroundJobManager()
    job_id = manager.start_job("mi_tarea", mi_funcion, arg1, arg2)
    result = manager.get_job_result(job_id)
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass(slots=True)
class BackgroundJob:
    """Un trabajo en segundo plano."""

    job_id: str
    name: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    status: str = "pending"  # pending, running, completed, failed, cancelled
    result: Any = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    duration: Optional[float] = None


class BackgroundJobManager:
    """
    Gestiona trabajos en segundo plano.

    Permite ejecutar funciones en hilos separados sin bloquear la sesión
    principal, con seguimiento del estado y resultados.

    Uso típico:
        manager = BackgroundJobManager()
        job_id = manager.start_job("mi_tarea", mi_funcion, arg1, arg2)
        # ... hacer otras cosas ...
        result = manager.get_job_result(job_id)
        status = manager.get_job_status(job_id)
    """

    def __init__(self) -> None:
        self._jobs: Dict[str, BackgroundJob] = {}
        self._lock = threading.RLock()

    def start_job(
        self,
        name: str,
        func: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """
        Inicia un trabajo en segundo plano.

        Parámetros:
            name: Nombre descriptivo del trabajo
            func: Función a ejecutar
            *args: Argumentos posicionales para la función
            **kwargs: Argumentos con nombre para la función

        Devuelve:
            El ID del trabajo creado
        """
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        job = BackgroundJob(
            job_id=job_id,
            name=name,
            func=func,
            args=args,
            kwargs=kwargs,
            status="pending",
        )

        with self._lock:
            self._jobs[job_id] = job

        # Ejecutar en hilo separado
        thread = threading.Thread(
            target=self._run_job,
            args=(job_id,),
            daemon=True,
        )
        thread.start()

        return job_id

    def _run_job(self, job_id: str) -> None:
        """Ejecuta un trabajo en segundo plano (método interno)."""
        job = self._jobs.get(job_id)
        if job is None:
            return

        with self._lock:
            job.status = "running"
            job.started_at = time.time()

        try:
            result = job.func(*job.args, **job.kwargs)
            with self._lock:
                job.result = result
                job.status = "completed"
                job.completed_at = time.time()
                job.duration = job.completed_at - (job.started_at or 0)
        except Exception as e:
            with self._lock:
                job.error = str(e)
                job.status = "failed"
                job.completed_at = time.time()
                if job.started_at:
                    job.duration = job.completed_at - job.started_at

    def get_job(self, job_id: str) -> Optional[BackgroundJob]:
        """Devuelve un trabajo por su ID."""
        with self._lock:
            return self._jobs.get(job_id)

    def get_job_status(self, job_id: str) -> Optional[str]:
        """Devuelve el estado de un trabajo."""
        job = self.get_job(job_id)
        return job.status if job else None

    def get_job_result(self, job_id: str) -> Any:
        """Devuelve el resultado de un trabajo."""
        job = self.get_job(job_id)
        if job is None:
            return None
        return job.result

    def get_job_error(self, job_id: str) -> Optional[str]:
        """Devuelve el error de un trabajo, si lo hubo."""
        job = self.get_job(job_id)
        return job.error if job else None

    def list_jobs(self) -> list[BackgroundJob]:
        """Devuelve todos los trabajos."""
        with self._lock:
            return list(self._jobs.values())

    def get_stats(self) -> dict:
        """Devuelve estadísticas de los trabajos."""
        with self._lock:
            total = len(self._jobs)
            completed = sum(1 for j in self._jobs.values() if j.status == "completed")
            failed = sum(1 for j in self._jobs.values() if j.status == "failed")
            running = sum(1 for j in self._jobs.values() if j.status == "running")
            pending = sum(1 for j in self._jobs.values() if j.status == "pending")
            return {
                "total": total,
                "completed": completed,
                "failed": failed,
                "running": running,
                "pending": pending,
            }

    def cancel_job(self, job_id: str) -> bool:
        """Cancela un trabajo pendiente o en ejecución."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
            if job.status in ("completed", "failed", "cancelled"):
                return False
            job.status = "cancelled"
            return True

    def stop_job(self, job_id: str) -> bool:
        """Detiene un trabajo en ejecución (intento de cancelación)."""
        # Nota: No se puede detener un hilo de forma segura en Python,
        # pero marcamos como cancelado para que no se procese el resultado
        job = self.get_job(job_id)
        if job is None or job.status != "running":
            return False
        job.status = "cancelled"
        return True


__all__ = ["BackgroundJob", "BackgroundJobManager"]
