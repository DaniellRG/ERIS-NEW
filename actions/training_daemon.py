"""
actions/training_daemon.py -- Lanza el loop de entrenamiento en background (P4).

La tool 'training_start' del registry apunta acá: arranca el loop de
actions.training_loop en un hilo daemon y devuelve de inmediato, con el
informe de progreso yendo al log de ERIS ('eris.training').
"""
from __future__ import annotations

import logging
import threading

from actions import training_loop

_LOG = logging.getLogger("eris.training")

_thread: threading.Thread | None = None


def is_running() -> bool:
    """True si hay un loop de entrenamiento corriendo en background."""
    return _thread is not None and _thread.is_alive()


def training_start_bg(parameters: dict, player=None) -> dict:
    """
    Arranca el entrenamiento en un hilo daemon. Retorna inmediatamente.
    group_id: grupo a practicar; sin él, el siguiente sin dominar.
    """
    global _thread

    if is_running():
        status = training_loop.training_status({})
        return {
            "message": "El entrenamiento ya está corriendo en background.",
            "status": status,
        }

    group_id = (parameters or {}).get("group_id")
    params = {"group_id": group_id} if group_id else {}

    def _run():
        try:
            result = training_loop.training_start(params, player=player)
            _LOG.info("training_daemon: resultado %s", result)
        except Exception as exc:  # el hilo nunca debe tumbar el proceso
            _LOG.exception("training_daemon: el loop falló: %s", exc)
        finally:
            training_loop._current_state["running"] = False

    _thread = threading.Thread(
        target=_run, name="eris-training", daemon=True
    )
    _thread.start()
    _LOG.info("training_daemon: hilo iniciado (grupo=%s)", group_id or "auto")

    return {
        "started": True,
        "group": group_id or "auto",
        "detail": "El entrenamiento corre en background; el progreso va al log (eris.training).",
    }
