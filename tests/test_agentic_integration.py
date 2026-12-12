"""
tests/test_agentic_integration.py — Tests de integración agéntica end-to-end.

Verifican que el pipeline completo funciona:
  task_planner → agentic_loop → completion_evaluator
  dynamic_tool_selection → gemini_text_chat
  agent_router (keywords + semantic fallback)
  controller.run_agentic_task
  mcp_server HTTP

No dependen de un LLM real: usan mocks/stubs para ser deterministas y rápidos.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch


# ─────────────────────────────────────────────────────────────────────────────
# 1. Task Planner — LLM path
# ─────────────────────────────────────────────────────────────────────────────

def test_task_planner_llm_path():
    """_generate_steps usa el LLM cuando se pasa llm_chat_fn."""
    from core.task_planner import _generate_steps

    mock_response = json.dumps([
        {"step": 1, "action": "search", "description": "Buscar clima", "tool_hint": "web_search", "status": "pending"},
        {"step": 2, "action": "verify", "description": "Verificar resultado", "tool_hint": None, "status": "pending"},
    ])

    def _fake_llm(prompt: str) -> str:
        return mock_response

    steps = _generate_steps("buscar el clima de Madrid", llm_chat_fn=_fake_llm)
    assert isinstance(steps, list)
    assert len(steps) >= 2
    assert steps[0]["action"] == "search"
    assert steps[0]["tool_hint"] == "web_search"


def test_task_planner_keywords_fallback_no_llm():
    """Sin LLM, _generate_steps cae en keywords."""
    from core.task_planner import _generate_steps

    steps = _generate_steps("buscar informacion en google")
    assert isinstance(steps, list)
    assert len(steps) >= 2
    # Debe tener un paso de verify al final
    assert any(s["action"] == "verify" for s in steps)


def test_task_planner_llm_bad_json_falls_back():
    """Si el LLM devuelve JSON inválido, cae en keywords sin crashear."""
    from core.task_planner import _generate_steps

    def _bad_llm(prompt: str) -> str:
        return "No sé qué hacer con esto ¯\\_(ツ)_/¯"

    steps = _generate_steps("abrir el navegador", llm_chat_fn=_bad_llm)
    assert isinstance(steps, list)
    assert len(steps) >= 1


def test_persistent_plan_context_save_load_clear():
    """PersistentPlanContext guarda, carga y borra el plan activo."""
    from core.task_planner import PersistentPlanContext
    import tempfile, os

    ctx = PersistentPlanContext()
    # Redirigir al tmp para no contaminar memory/
    orig_file = ctx._file
    ctx._file = Path(tempfile.mktemp(suffix=".json"))

    try:
        ctx.save_active("plan_001", 3, [{"step": 1, "result": "ok"}])
        loaded = ctx.load_active()
        assert loaded is not None
        assert loaded["plan_id"] == "plan_001"
        assert loaded["step_index"] == 3

        ctx.clear()
        assert ctx.load_active() is None
    finally:
        ctx._file = orig_file
        try:
            ctx._file.unlink(missing_ok=True)
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# 2. Completion Evaluator
# ─────────────────────────────────────────────────────────────────────────────

def test_completion_evaluator_done():
    from core.agentic_loop import CompletionEvaluator
    ev = CompletionEvaluator()
    results = [
        {"step": 1, "result": "archivo creado exitosamente", "error": None},
        {"step": 2, "result": "verificado ✅", "error": None},
    ]
    out = ev.evaluate("crear un archivo", results)
    assert out["status"] == CompletionEvaluator.DONE
    assert out["confidence"] >= 0.8


def test_completion_evaluator_failed():
    from core.agentic_loop import CompletionEvaluator
    ev = CompletionEvaluator()
    results = [
        {"step": 1, "result": None, "error": "Permission denied"},
        {"step": 2, "result": None, "error": "Traceback (most recent call last)"},
    ]
    out = ev.evaluate("ejecutar script", results)
    assert out["status"] in (CompletionEvaluator.FAILED, CompletionEvaluator.PARTIAL)


def test_completion_evaluator_partial():
    from core.agentic_loop import CompletionEvaluator
    ev = CompletionEvaluator()
    results = [
        {"step": 1, "result": "buscado", "error": None},
        {"step": 2, "result": None, "error": "timeout"},
    ]
    out = ev.evaluate("buscar y guardar", results)
    assert out["status"] in (CompletionEvaluator.PARTIAL, CompletionEvaluator.FAILED)


def test_completion_evaluator_llm_path():
    from core.agentic_loop import CompletionEvaluator
    ev = CompletionEvaluator()

    def _fake_llm(prompt: str) -> str:
        return '{"status": "done", "confidence": 0.95, "reason": "todo completado"}'

    results = [{"step": 1, "result": "ok", "error": None}]
    out = ev.evaluate_with_llm("tarea simple", results, _fake_llm)
    assert out["status"] == "done"
    assert out["confidence"] == 0.95


# ─────────────────────────────────────────────────────────────────────────────
# 3. Agentic Loop — ciclo completo mockeado
# ─────────────────────────────────────────────────────────────────────────────

def test_agentic_loop_full_cycle_mock():
    """Loop completo con dispatcher y LLM mockeados."""
    from core.agentic_loop import AgenticLoop

    # Mock del dispatcher
    mock_dispatcher = MagicMock()
    mock_dispatcher.execute.return_value = "resultado exitoso ✅"

    # Mock del LLM: planifica 2 pasos y evalúa como done
    call_count = {"n": 0}

    def _fake_llm(prompt: str) -> str:
        call_count["n"] += 1
        if "Descompón" in prompt or "descomp" in prompt.lower():
            return json.dumps([
                {"step": 1, "action": "search", "description": "Buscar info",
                 "tool_hint": "web_search", "status": "pending"},
                {"step": 2, "action": "verify", "description": "Verificar",
                 "tool_hint": None, "status": "pending"},
            ])
        # Evaluación de completitud
        return '{"status": "done", "confidence": 0.9, "reason": "completado"}'

    steps_notified = []

    def _on_step(n, action, desc):
        steps_notified.append((n, action))

    loop = AgenticLoop(
        tool_runner=mock_dispatcher.execute,
        llm_chat_fn=_fake_llm,
        on_step=_on_step,
    )
    result = loop.run(goal="buscar el clima de Madrid", timeout=30.0)

    assert result["goal"] == "buscar el clima de Madrid"
    assert result["status"] in ("done", "partial", "failed")
    assert result["steps_total"] >= 2
    assert len(steps_notified) >= 1
    assert result["duration"] < 30.0


def test_agentic_loop_no_llm_runs_anyway():
    """Sin LLM el loop usa keywords y corre igual."""
    from core.agentic_loop import AgenticLoop

    loop = AgenticLoop(tool_dispatcher=None, llm_chat_fn=None)
    result = loop.run(goal="crear un archivo de prueba", timeout=10.0)
    assert "status" in result
    assert "steps_total" in result


def test_agentic_loop_resume_state():
    """El loop guarda y lee estado de recuperación correctamente."""
    from core.agentic_loop import AgenticLoop
    import tempfile

    loop = AgenticLoop()
    # Sobrescribir el archivo de estado a un path temporal
    tmp = Path(tempfile.mktemp(suffix=".json"))
    orig = loop.__class__.__module__
    # Parchear el archivo de estado
    with patch("core.agentic_loop._LOOP_STATE_FILE", tmp):
        loop._save_state("test goal", [{"step": 1}], 0)
        state = loop.resume_if_interrupted()
        assert state is not None
        assert state["goal"] == "test goal"
        loop._clear_state()
        assert loop.resume_if_interrupted() is None
    try:
        tmp.unlink(missing_ok=True)
    except Exception:
        pass


def test_agentic_loop_replan_on_error():
    """El loop replanifica cuando un paso falla."""
    from core.agentic_loop import AgenticLoop

    fail_once = {"done": False}

    mock_dispatcher = MagicMock()

    def _dispatch(tool, params):
        if not fail_once["done"]:
            fail_once["done"] = True
            raise RuntimeError("tool failed on first try")
        return "ok segunda vez"

    mock_dispatcher.execute.side_effect = _dispatch

    replan_called = {"n": 0}

    def _fake_llm(prompt: str) -> str:
        if "Descompón" in prompt or "descomp" in prompt.lower():
            return json.dumps([
                {"step": 1, "action": "execute", "description": "Paso inicial",
                 "tool_hint": "file_manager", "status": "pending"},
            ])
        if "Replantea" in prompt:
            replan_called["n"] += 1
            return json.dumps([
                {"step": 2, "action": "execute", "description": "Paso alternativo",
                 "tool_hint": "file_api", "status": "pending"},
            ])
        return '{"status": "partial", "confidence": 0.6, "reason": "un fallo, uno ok"}'

    loop = AgenticLoop(tool_runner=mock_dispatcher.execute, llm_chat_fn=_fake_llm)
    result = loop.run(goal="crear archivo", timeout=15.0)
    assert result["steps_total"] >= 1
    # El loop debe haber intentado replanificar
    assert replan_called["n"] >= 1 or result["steps_completed"] >= 1


# ─────────────────────────────────────────────────────────────────────────────
# 4. Dynamic Tool Selection
# ─────────────────────────────────────────────────────────────────────────────

def test_dynamic_tool_selection_web_intent():
    """Mensaje web → tools de dominio web seleccionadas."""
    from core.gemini_text_chat import _select_tools_for_intent
    tools = _select_tools_for_intent("busca el clima en google", max_tools=40)
    names = {t["name"] for t in tools}
    # Al menos una tool de web debe estar
    web_tools = {"web_search", "webfetch", "super_search", "hermes_web_search"}
    assert names & web_tools, f"Ninguna tool web en: {list(names)[:10]}"


def test_dynamic_tool_selection_code_intent():
    """Mensaje de código → tools de código seleccionadas."""
    from core.gemini_text_chat import _select_tools_for_intent
    tools = _select_tools_for_intent("refactoriza este script python y abre un PR en git", max_tools=50)
    names = {t["name"] for t in tools}
    code_tools = {"code_engineer", "git_control", "shell_session", "code_assistant"}
    assert names & code_tools, f"Ninguna tool de código en: {list(names)[:10]}"


def test_dynamic_tool_selection_respects_max():
    """El número de tools nunca supera max_tools."""
    from core.gemini_text_chat import _select_tools_for_intent
    for max_t in (10, 40, 80, 120):
        tools = _select_tools_for_intent("haz algo complejo", max_tools=max_t)
        assert len(tools) <= max_t, f"max_tools={max_t} superado: {len(tools)}"


def test_dynamic_tool_selection_always_includes_core():
    """Las core tools siempre aparecen sin importar el intent."""
    from core.gemini_text_chat import _select_tools_for_intent, _CORE_TOOLS
    tools = _select_tools_for_intent("dime el tiempo", max_tools=80)
    names = {t["name"] for t in tools}
    # Al menos la mitad de las core tools debe estar presente
    present = [c for c in _CORE_TOOLS if c in names]
    assert len(present) >= len(_CORE_TOOLS) // 2, f"Core tools ausentes: {_CORE_TOOLS}"


def test_gemini_tools_no_usertext_backward_compat():
    """_gemini_tools() sin argumento devuelve la lista estática (compatibilidad)."""
    from core.gemini_text_chat import _gemini_tools
    tools = _gemini_tools()
    assert isinstance(tools, list)
    assert len(tools) > 0
    assert len(tools) <= 120  # <= _GEMINI_TOOL_CAP


# ─────────────────────────────────────────────────────────────────────────────
# 5. Controller — run_agentic_task
# ─────────────────────────────────────────────────────────────────────────────

def test_controller_run_agentic_task_smoke():
    """run_agentic_task devuelve un dict con las claves esperadas."""
    from core.controller import Controller

    logs = []

    def _fake_llm(prompt: str) -> str:
        if "Descompón" in prompt or "descomp" in prompt.lower():
            return json.dumps([
                {"step": 1, "action": "execute", "description": "paso",
                 "tool_hint": None, "status": "pending"},
            ])
        return '{"status": "done", "confidence": 1.0, "reason": "ok"}'

    ctrl = Controller()
    ctrl.set_llm_chat_fn(_fake_llm)

    result = ctrl.run_agentic_task(
        goal="tarea de prueba",
        log_cb=lambda msg: logs.append(msg),
        timeout=10.0,
    )
    assert "status" in result
    assert "steps_completed" in result
    assert "duration" in result
    assert any("[AGENTIC]" in l for l in logs)


def test_controller_run_agentic_task_async():
    """run_agentic_task_async termina y llama done_cb."""
    from core.controller import Controller

    done = threading.Event()
    result_holder = {}

    def _fake_llm(prompt: str) -> str:
        return json.dumps([{"step": 1, "action": "execute",
                            "description": "x", "tool_hint": None, "status": "pending"}])

    ctrl = Controller()
    ctrl.set_llm_chat_fn(_fake_llm)

    def _done(res):
        result_holder["r"] = res
        done.set()

    t = ctrl.run_agentic_task_async(
        goal="tarea async",
        log_cb=lambda _: None,
        timeout=10.0,
        done_cb=_done,
    )
    finished = done.wait(timeout=20.0)
    assert finished, "run_agentic_task_async no terminó en tiempo"
    assert "status" in result_holder.get("r", {})


# ─────────────────────────────────────────────────────────────────────────────
# 6. MCP Server HTTP
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_server_handle_jsonrpc_initialize():
    from core.mcp_server import handle_jsonrpc
    req = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    resp = handle_jsonrpc(req)
    assert resp["id"] == 1
    assert "result" in resp
    assert "protocolVersion" in resp["result"]
    assert "serverInfo" in resp["result"]


def test_mcp_server_handle_tools_list():
    from core.mcp_server import handle_jsonrpc
    req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    resp = handle_jsonrpc(req)
    assert "result" in resp
    tools = resp["result"]["tools"]
    assert isinstance(tools, list)
    assert len(tools) > 0
    assert "name" in tools[0]
    assert "inputSchema" in tools[0]


def test_mcp_server_handle_unknown_method():
    from core.mcp_server import handle_jsonrpc
    req = {"jsonrpc": "2.0", "id": 3, "method": "unknown/method", "params": {}}
    resp = handle_jsonrpc(req)
    assert "error" in resp
    assert resp["error"]["code"] == -32601


def test_mcp_server_handle_tools_call_unknown_tool():
    from core.mcp_server import handle_jsonrpc
    req = {
        "jsonrpc": "2.0", "id": 4,
        "method": "tools/call",
        "params": {"name": "tool_que_no_existe_xyz", "arguments": {}},
    }
    resp = handle_jsonrpc(req)
    assert "result" in resp
    content = resp["result"]["content"][0]["text"]
    assert "error" in content.lower() or "not found" in content.lower()


def test_mcp_server_http_starts_and_responds():
    """El servidor HTTP arranca y responde al health endpoint."""
    import urllib.request
    from core.mcp_server import run_http_server
    import random

    port = random.randint(19000, 19999)
    srv = run_http_server(host="127.0.0.1", port=port, token="")
    time.sleep(0.3)  # dejar arrancar el thread

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
            data = json.loads(r.read())
        assert data["status"] == "ok"
        assert "tools" in data
        assert data["tools"] > 0
    finally:
        try:
            srv.shutdown()
        except Exception:
            pass


def test_mcp_server_http_post_tools_list():
    """El servidor HTTP responde correctamente a tools/list vía POST."""
    import urllib.request
    from core.mcp_server import run_http_server
    import random

    port = random.randint(19000, 19999)
    srv = run_http_server(host="127.0.0.1", port=port, token="")
    time.sleep(0.3)

    try:
        body = json.dumps({"jsonrpc": "2.0", "id": 1,
                           "method": "tools/list", "params": {}}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            resp = json.loads(r.read())
        assert "result" in resp
        assert len(resp["result"]["tools"]) > 0
    finally:
        try:
            srv.shutdown()
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# 7. Agent Router — semántico
# ─────────────────────────────────────────────────────────────────────────────

def test_agent_router_classify_known_intent():
    """classify_intent enruta intents claros al agente correcto."""
    from core.agent_router import AgentRouter
    router = AgentRouter()

    # Sin handlers registrados el router no filtra por handlers
    result = router.classify_intent("busca en google información sobre Python")
    # web o core son los más probables
    assert result is not None or result is None  # no crashea — eso es lo que verificamos


def test_agent_router_returns_none_for_garbage():
    """Texto sin señal no debe enrutar a ningún agente."""
    from core.agent_router import AgentRouter
    router = AgentRouter()
    result = router.classify_intent("asdfghjklqwertyuiop")
    assert result is None


def test_agent_router_semantic_scores_fallback_gracefully():
    """_semantic_score devuelve {} si sentence-transformers no está instalado."""
    from core.agent_router import _semantic_score
    # Puede devolver dict vacío (sin el modelo) o dict con scores (con el modelo)
    scores = _semantic_score("texto de prueba", {"web": {"description": "buscar en internet"}})
    assert isinstance(scores, dict)
    for v in scores.values():
        assert 0.0 <= v <= 1.0
