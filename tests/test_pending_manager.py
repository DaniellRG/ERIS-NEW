"""
Tests for actions/pending_manager.py y la integración con context_bridge.
"""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch


def _make_pending_module(tmp_path: Path):
    """Parchea _PENDING_FILE para usar un archivo temporal."""
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")
    return pm, fake_file


def test_add_and_list(tmp_path):
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")

    with patch.object(pm, "_PENDING_FILE", fake_file):
        result = pm.pending_add({"task": "Terminar el informe", "context": "Falta la sección 3"})
        assert "Tarea guardada" in result

        listing = pm.pending_list({})
        assert "Terminar el informe" in listing
        assert "1." in listing


def test_delete_by_index(tmp_path):
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")

    with patch.object(pm, "_PENDING_FILE", fake_file):
        pm.pending_add({"task": "Comprar leche"})
        pm.pending_add({"task": "Llamar al banco"})

        result = pm.pending_delete({"index": 1})
        assert "Comprar leche" in result or "completada" in result.lower()

        listing = pm.pending_list({})
        assert "Comprar leche" not in listing
        assert "Llamar al banco" in listing


def test_resume_returns_context(tmp_path):
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")

    with patch.object(pm, "_PENDING_FILE", fake_file):
        pm.pending_add({
            "task": "Refactorizar el módulo X",
            "context": "Íbamos por la función parse_input, faltaba agregar validación",
        })

        result = pm.pending_resume({"index": 1})
        assert "Refactorizar el módulo X" in result
        assert "parse_input" in result or "validación" in result or "faltaba" in result


def test_list_empty(tmp_path):
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")

    with patch.object(pm, "_PENDING_FILE", fake_file):
        result = pm.pending_list({})
        assert "No tenés tareas pendientes" in result


def test_pending_notice_in_bridge(tmp_path):
    import actions.pending_manager as pm
    fake_file = tmp_path / "pending_tasks.json"
    fake_file.write_text("[]", encoding="utf-8")

    with patch.object(pm, "_PENDING_FILE", fake_file):
        # Agregar una tarea pendiente
        pm.pending_add({"task": "Revisar el PR de producción"})

        # Parchear el import dentro de context_bridge para usar nuestro módulo ya parcheado
        import core.context_bridge as cb
        with patch("core.context_bridge._load_bridge", return_value={
            "active_contexts": [],
            "pending_intentions": [],
            "unfinished_tasks": [],
            "unanswered_questions": [],
            "session_links": [],
        }):
            context = cb.resume_session_context()

        assert "pending_notice" in context
        assert "1" in context["pending_notice"]
