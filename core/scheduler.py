"""
core/scheduler.py — Scheduler de tareas general para ERIS.

Modelo: OpenJarvis scheduler/. Permite programar tareas para ejecutarse
en intervalos regulares o en momentos específicos. Útil para flujos como
morning-digest (revisar email y calendario cada mañana), monitoreo
periódico, respaldos automáticos, etc.

Uso típico:
    from core.scheduler import scheduler, every, at

    def revisar_email():
        print("Revisando email...")

    # Ejecutar cada 30 minutos
    scheduler.schedule("revisar_email", revisar_email, interval_seconds=1800)

    # Ejecutar todos los días a las 8:00 AM
    scheduler.schedule("digest_matutino", mi_funcion, cron="0 8 * * *")

    scheduler.start()
    # ... más tarde ...
    scheduler.stop()
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ScheduledTask:
    """Una tarea programada."""

    task_id: str
    name: str
    func: Callable
    interval_seconds: float | None = None
    cron: str | None = None
    args: tuple = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    last_run: float | None = None
    next_run: float | None = None
    run_count: int = 0
    error_count: int = 0


class Scheduler:
    """Scheduler de tareas en background (threading).

    Las tareas se ejecutan en un hilo separado. Se soportan dos modos:
    - interval_seconds: ejecutar cada N segundos
    - cron: expresión cron simplificada (solo minuto, hora, día, mes, día_semana)
    """

    def __init__(self, check_interval: float = 5.0) -> None:
        self.check_interval = check_interval
        self._tasks: dict[str, ScheduledTask] = {}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def schedule(
        self,
        name: str,
        func: Callable,
        *,
        interval_seconds: float | None = None,
        cron: str | None = None,
        args: tuple = (),
        kwargs: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> str:
        """Programa una tarea y devuelve su ID."""
        tid = task_id or str(uuid.uuid4())
        with self._lock:
            self._tasks[tid] = ScheduledTask(
                task_id=tid,
                name=name,
                func=func,
                interval_seconds=interval_seconds,
                cron=cron,
                args=args,
                kwargs=kwargs or {},
            )
        return tid

    def cancel(self, task_id: str) -> bool:
        """Cancela una tarea programada."""
        with self._lock:
            if task_id in self._tasks:
                del self._tasks[task_id]
                return True
        return False

    def pause(self, task_id: str) -> bool:
        """Pausa una tarea (no se ejecutará hasta reanudarse)."""
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].enabled = False
                return True
        return False

    def resume(self, task_id: str) -> bool:
        """Reanuda una tarea pausada."""
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].enabled = True
                return True
        return False

    def list_tasks(self) -> list[dict[str, Any]]:
        """Lista todas las tareas programadas con su estado."""
        with self._lock:
            return [
                {
                    "task_id": t.task_id,
                    "name": t.name,
                    "enabled": t.enabled,
                    "interval_seconds": t.interval_seconds,
                    "cron": t.cron,
                    "last_run": t.last_run,
                    "next_run": t.next_run,
                    "run_count": t.run_count,
                    "error_count": t.error_count,
                }
                for t in self._tasks.values()
            ]

    def start(self) -> None:
        """Inicia el hilo del scheduler."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Detiene el scheduler."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5.0)
            self._thread = None

    # -- Internal ----------------------------------------------------------

    def _run_loop(self) -> None:
        """Bucle principal: verifica y ejecuta tareas vencidas."""
        while not self._stop_event.is_set():
            self._stop_event.wait(self.check_interval)
            self._tick()

    def _tick(self) -> None:
        now = time.time()
        due: list[ScheduledTask] = []
        with self._lock:
            for task in self._tasks.values():
                if not task.enabled:
                    continue
                if task.next_run is None:
                    # Primera ejecución
                    if task.interval_seconds:
                        task.next_run = now + task.interval_seconds
                    elif task.cron:
                        task.next_run = self._next_cron(now, task.cron)
                    else:
                        continue
                if task.next_run <= now:
                    due.append(task)

        for task in due:
            self._execute_task(task)

    def _execute_task(self, task: ScheduledTask) -> None:
        """Ejecuta una tarea y actualiza su estado."""
        try:
            task.func(*task.args, **task.kwargs)
            task.run_count += 1
            task.last_run = time.time()
            # Programar siguiente ejecución
            if task.interval_seconds:
                task.next_run = time.time() + task.interval_seconds
            elif task.cron:
                task.next_run = self._next_cron(time.time(), task.cron)
        except Exception as e:
            task.error_count += 1
            task.last_run = time.time()
            # Reintentar en el siguiente ciclo
            if task.interval_seconds:
                task.next_run = time.time() + task.interval_seconds
            elif task.cron:
                task.next_run = self._next_cron(time.time(), task.cron)

    @staticmethod
    def _next_cron(now: float, cron_expr: str) -> float:
        """Calcula el próximo tiempo de ejecución para una expresión cron simplificada.

        Formato: minuto hora día mes día_semana (0-6, donde 0=domingo).
        * = cualquier valor.
        """
        import datetime

        parts = cron_expr.split()
        if len(parts) != 5:
            return now + 60  # fallback: 1 minuto

        cron_min, cron_hour, cron_day, cron_month, cron_dow = parts

        dt = datetime.datetime.fromtimestamp(now)
        # Avanzar al menos 1 minuto para no ejecutar el mismo minuto dos veces
        dt = dt.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)

        # Buscar el próximo match (máximo 365 días hacia adelante)
        for _ in range(365 * 24 * 60):
            if (
                _match_field(cron_min, dt.minute)
                and _match_field(cron_hour, dt.hour)
                and _match_field(cron_day, dt.day)
                and _match_field(cron_month, dt.month)
                and _match_field(cron_dow, dt.weekday() + 1 if dt.weekday() == 6 else dt.weekday() + 1)
            ):
                # Ajustar día de semana: Python 0=lunes, cron 0=domingo
                cron_dow_val = dt.weekday() + 1  # 1=lunes...7=domingo
                if cron_dow_val == 7:
                    cron_dow_val = 0  # domingo
                if _match_field(cron_dow, cron_dow_val):
                    return dt.timestamp()
            dt += datetime.timedelta(minutes=1)

        return now + 3600  # fallback: 1 hora


def _match_field(field_expr: str, value: int) -> bool:
    """Verifica si un valor coincide con un campo cron."""
    if field_expr == "*":
        return True
    if "/" in field_expr:
        base, step = field_expr.split("/")
        step = int(step)
        if base == "*":
            return value % step == 0
        return False
    if "," in field_expr:
        return value in [int(x.strip()) for x in field_expr.split(",")]
    if "-" in field_expr:
        start, end = field_expr.split("-")
        return int(start) <= value <= int(end)
    return value == int(field_expr)


# --- Convenience helpers ---

def every(seconds: float):
    """Decorator/helper para programar una tarea cada N segundos."""
    def decorator(func):
        func._scheduler_interval = seconds
        return func
    return decorator


def at(cron_expr: str):
    """Decorator/helper para programar una tarea con expresión cron."""
    def decorator(func):
        func._scheduler_cron = cron_expr
        return func
    return decorator


# Singleton global
_scheduler: Scheduler | None = None


def get_scheduler() -> Scheduler:
    """Devuelve el scheduler singleton."""
    global _scheduler
    if _scheduler is None:
        _scheduler = Scheduler()
    return _scheduler


scheduler = get_scheduler()


__all__ = [
    "ScheduledTask",
    "Scheduler",
    "get_scheduler",
    "scheduler",
    "every",
    "at",
]
