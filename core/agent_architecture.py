# -*- coding: utf-8 -*-
"""
core/agent_architecture.py — Motor de Agente Autónomo de ERIS.

Implementa el bucle completo que ERIS no tenía:
    PLANIFICAR → EJECUTAR → VERIFICAR → CORREGIR → REPETIR

Un goal en lenguaje natural se descompone en pasos concretos, cada paso se
ejecuta mediante tool-calling (el LLM decide qué herramienta llamar con qué
argumentos), el resultado se verifica y, si falla, se intenta corregir con el
error como contexto.

Proveedores de razonamiento (en orden):
  1. OpenRouter (cloud, tool-calling nativo OpenAI) — si hay openrouter_api_key
  2. Ollama     (local, tool-calling nativo)          — si está corriendo
  3. Gemini     (ERIS key, solo planificación/verificación textual)
Sin ningún LLM disponible cae a task_planner/auto_agent (fallback heurístico).

El tool queda registrado como "agent_loop" para que Gemini Live pueda
invocarlo, igual que cualquier otra herramienta de ERIS.
"""
from __future__ import annotations

import json
import contextlib
import logging
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from core.token_saver import compress_tool_output, compress_for_log

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG = BASE_DIR / "config" / "api_keys.json"
LOOPS_FILE = BASE_DIR / "memory" / "agent_loops.json"

DEFAULT_MAX_STEPS = 15
DEFAULT_MAX_ATTEMPTS = 3
# Rounds of plan -> run -> check when a done criterion is given (S3).
DEFAULT_ROUNDS_WITH_CRITERION = 3
MAX_ROUNDS = 5
TOOL_TIMEOUT = 60.0

# ── Subconjunto curado de herramientas que el agente puede invocar ────────────
AGENT_TOOL_NAMES = [
    # Información / sistema
    "system_reader", "system_monitor", "res_monitor", "weather_report",
    "webfetch", "web_search", "search_background", "calculator",
    # Archivos
    "file_controller", "file_manager", "document_creator", "document_handler",
    "document_generator", "text_summarizer", "save_everywhere",
    # Código / dev
    "code_helper", "code_analyzer", "codebase", "git_control", "sandbox_execution",
    "code_generator", "dev_agent", "file_api", "run_checks", "code_graph",
    # Productividad
    "task_planner", "task_queue", "reminder", "notifications", "db_tasks",
    # Comunicación
    "send_message", "telegram_bot",
    # Control
    "open_app", "program_manager", "process_manager", "browser_control",
    "smart_browser", "screen_vision", "image_analyzer",
    # Memoria
    "knowledge_base", "db_memory", "save_memory", "episodic_log",
]


# ── Helpers de persistencia ───────────────────────────────────────────────────

# Serializes read-modify-write of LOOPS_FILE (runs can overlap: the
# dispatcher times out at 60 s while the worker thread keeps going).
_LOOPS_LOCK = threading.RLock()
MAX_LOOP_RECORDS = 50
_REPLACE_RETRIES = 5
_log = logging.getLogger(__name__)


def _load_loops() -> dict:
    with _LOOPS_LOCK:
        try:
            if LOOPS_FILE.exists():
                return json.loads(LOOPS_FILE.read_text("utf-8"))
        except Exception:
            pass
        return {}


def _replace_with_retry(src: str, dst: Path):
    """os.replace, retried: on Windows it fails while another process
    (a reader, an antivirus scan) holds the target open."""
    for attempt in range(_REPLACE_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _REPLACE_RETRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _save_loops(loops: dict):
    """Write the loops file atomically (temp file in the same dir + replace)."""
    with _LOOPS_LOCK:
        tmp = None
        try:
            LOOPS_FILE.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=LOOPS_FILE.name + ".", suffix=".tmp",
                                       dir=str(LOOPS_FILE.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(loops, fh, indent=2, ensure_ascii=False)
            _replace_with_retry(tmp, LOOPS_FILE)
            tmp = None
        except Exception as e:
            _log.warning("agent_loops: could not save %s (%s: %s)", LOOPS_FILE, type(e).__name__, e)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass


def _store_loop_record(record: dict):
    """Insert or update one task record (keyed by task_id), keeping the newest."""
    with _LOOPS_LOCK:
        loops = _load_loops()
        loops.pop(record["task_id"], None)
        loops[record["task_id"]] = record
        if len(loops) > MAX_LOOP_RECORDS:
            loops = dict(list(loops.items())[-MAX_LOOP_RECORDS:])
        _save_loops(json.loads(json.dumps(loops, ensure_ascii=False, default=str)))


# ── Config / proveedores ──────────────────────────────────────────────────────

def _read_config() -> dict:
    try:
        if CONFIG.exists():
            return json.loads(CONFIG.read_text("utf-8"))
    except Exception:
        pass
    return {}


def _openrouter_key() -> str:
    return _read_config().get("openrouter_api_key", "")


def _gemini_key() -> str:
    return _read_config().get("gemini_api_key", "")


_AGENT_WORK = threading.local()


@contextlib.contextmanager
def agent_work():
    """Mark this thread as agent work: only here may the paid GPT brain run.

    Tools a conversation calls (verify, search, review...) also use ``_chat``;
    outside this block they keep the free providers.
    """
    previous = getattr(_AGENT_WORK, "on", False)
    _AGENT_WORK.on = True
    try:
        yield
    finally:
        _AGENT_WORK.on = previous


def _agent_work() -> bool:
    return bool(getattr(_AGENT_WORK, "on", False))


def _openai_key() -> str:
    return _read_config().get("openai_api_key", "")


def _openai_model() -> str:
    return _read_config().get("openai_agent_model", "")


def _ollama_cfg() -> dict:
    cfg = _read_config()
    return {
        "base_url": cfg.get("ollama_base_url", "http://localhost:11434").rstrip("/"),
        "model": cfg.get("local_brain_model", "") or cfg.get("ollama_model", "qwen3:8b"),
        "cloud_model": cfg.get("cloud_brain_model", "") or cfg.get("openrouter_model", "") or "meta-llama/llama-3.3-70b-instruct",
    }


def _ollama_available() -> bool:
    try:
        req = urllib.request.Request(f"{_ollama_cfg()['base_url']}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


# ── Conversión de declaraciones a formato OpenAI (tool-calling) ───────────────

_TYPE_MAP = {
    "STRING": "string", "string": "string",
    "INTEGER": "integer", "integer": "integer",
    "NUMBER": "number", "number": "number",
    "BOOLEAN": "boolean", "boolean": "boolean",
    "OBJECT": "object", "object": "object",
    "ARRAY": "array", "array": "array",
}


def _to_openai_tool(decl: dict) -> dict:
    """Convierte una declaración Gemini (type OBJECT + properties) a formato
    OpenAI function-calling: {type: function, function: {name, description, parameters}}."""
    params = decl.get("parameters", {})
    props = params.get("properties", {})
    oa_props = {}
    for key, spec in props.items():
        t = _TYPE_MAP.get(str(spec.get("type", "STRING")).upper(), "string")
        entry = {"type": t, "description": spec.get("description", "")}
        if "items" in spec:
            item_type = _TYPE_MAP.get(str(spec["items"].get("type", "STRING")).upper(), "string")
            entry["items"] = {"type": item_type}
        oa_props[key] = entry
    return {
        "type": "function",
        "function": {
            "name": decl["name"],
            "description": decl.get("description", ""),
            "parameters": {
                "type": "object",
                "properties": oa_props,
                "required": params.get("required", []),
            },
        },
    }


def _agent_tools() -> list[dict]:
    """Tools del subconjunto curado, en formato OpenAI, construidas desde
    TOOL_DECLARATIONS (fuente única de verdad)."""
    from core.tool_declarations import TOOL_DECLARATIONS
    by_name = {d["name"]: d for d in TOOL_DECLARATIONS}
    out = []
    for name in AGENT_TOOL_NAMES:
        decl = by_name.get(name)
        if decl:
            try:
                out.append(_to_openai_tool(decl))
            except Exception:
                continue
    return out


# ── Chat multi-proveedor (con tool-calling) ───────────────────────────────────

def _chat(messages: list, tools: list[dict] | None = None, max_tokens: int = 2048) -> dict:
    """Llama al mejor proveedor disponible. Devuelve
    {"content": str, "tool_calls": [{"id","name","arguments"(dict)}], "provider": str}
    o {"error": "..."}.
    Incluye: optimización de contexto, cost tracking, y manejo de errores con retry."""
    # Optimizar mensajes si exceden el budget
    try:
        from core.context_window_optimizer import optimize_messages, calculate_budget
        provider = ("gemini" if _gemini_key() else
                    "openrouter" if _openrouter_key() else "ollama")
        budget = calculate_budget(provider, num_tools=len(tools or []), history_messages=len(messages))
        max_ctx = budget.get("available_for_context", 4000)
        if sum(len(str(m.get("content", ""))) // 4 for m in messages) > max_ctx:
            messages = optimize_messages(messages, max_ctx)
    except Exception:
        pass

    chat_start = time.time()
    # GPT first when the owner set it up (paid, agent work only), then the
    # text chat's order: Gemini (tool calling included), OpenRouter, Ollama.
    if _agent_work() and _openai_key() and _openai_model():
        plain = [{**m, "tool_calls": [{k: v for k, v in tc.items() if k != "thought_signature"}
                                      for tc in m["tool_calls"]]} if m.get("tool_calls") else m
                 for m in messages]
        r = _chat_openai(plain, tools, max_tokens)
        if r is not None:
            _track_chat_cost("openai", r, time.time() - chat_start, max_tokens)
            return r
    if _gemini_key():
        r = _chat_gemini(messages, max_tokens, tools)
        if r is not None:
            _track_chat_cost("gemini", r, time.time() - chat_start, max_tokens)
            return r
    # Gemini thought signatures mean nothing to the other providers.
    messages = [{**m, "tool_calls": [{k: v for k, v in tc.items() if k != "thought_signature"}
                                     for tc in m["tool_calls"]]} if m.get("tool_calls") else m
                for m in messages]
    if _openrouter_key():
        r = _chat_openrouter(messages, tools, max_tokens)
        if r is not None:
            _track_chat_cost("openrouter", r, time.time() - chat_start, max_tokens)
            return r
    if _ollama_available():
        r = _chat_ollama(messages, tools, max_tokens)
        if r is not None:
            _track_chat_cost("ollama", r, time.time() - chat_start, max_tokens)
            return r
    return {"error": "No hay proveedor de IA disponible (OpenRouter/Ollama/Gemini)."}


def _track_chat_cost(provider: str, resp: dict, duration: float, max_tokens: int):
    """Registra costo de una llamada LLM en cost_tracker y metrics_dashboard."""
    try:
        from core.cost_tracker import record_llm_call
        model = resp.get("model", "") or _ollama_cfg().get("cloud_model", provider)
        input_tokens = resp.get("usage", {}).get("prompt_tokens", max_tokens // 4)
        output_tokens = resp.get("usage", {}).get("completion_tokens", max_tokens // 8)
        record_llm_call(provider, model, input_tokens, output_tokens, duration)
    except Exception:
        pass
    try:
        from core.metrics_dashboard import record_llm_usage
        record_llm_usage(provider, duration, resp.get("error") is not None)
    except Exception:
        pass


def _chat_openrouter(messages: list, tools: list[dict] | None, max_tokens: int) -> dict | None:
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {_openrouter_key()}",
        "HTTP-Referer": "https://github.com/eris-beta",
        "X-Title": "ERIS Agent",
        "Content-Type": "application/json",
    }
    payload = {"model": _ollama_cfg()["cloud_model"], "max_tokens": max_tokens, "messages": messages}
    if tools:
        payload["tools"] = tools
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        msg = data["choices"][0]["message"]
        return _normalize_openai_message(msg, "openrouter")
    except Exception:
        return None


def _chat_openai(messages: list, tools: list[dict] | None, max_tokens: int) -> dict | None:
    """GPT through OpenAI's chat/completions. None on any failure (next provider)."""
    from core import openai_brain as brain
    if brain.resting():
        return None
    model = _openai_model()
    payload = {"model": model, "max_completion_tokens": max(max_tokens, brain.ANSWER_TOKENS), "messages": messages}
    if tools:
        payload["tools"] = tools
    req = urllib.request.Request(
        f"{brain.API}/chat/completions", data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {_openai_key()}", "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        r = _normalize_openai_message(data["choices"][0]["message"], "openai")
        r["model"] = model
        r["usage"] = data.get("usage") or {}
        brain.worked()
        return r
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        brain.failed(e.code, detail)
        detail = detail[:200]
        key = _openai_key()
        if key:
            detail = detail.replace(key, "<key>")
        print(f"[ERIS] OpenAI {model}: HTTP {e.code} {detail} -> next provider")
    except Exception as e:
        print(f"[ERIS] OpenAI {model}: {type(e).__name__} -> next provider")
    return None


def _chat_ollama(messages: list, tools: list[dict] | None, max_tokens: int) -> dict | None:
    cfg = _ollama_cfg()
    # Ollama no acepta tool_calls con arguments como string JSON anidado en
    # "function" (formato OpenAI). Se aplanan: {id, type, name, arguments}.
    def _flatten_tool_calls(msg: dict) -> dict:
        tcs = msg.get("tool_calls")
        if not tcs:
            return msg
        flat = []
        for tc in tcs:
            fn = tc.get("function") or {}
            flat.append({
                "id": tc.get("id", ""),
                "type": tc.get("type", "function"),
                "name": fn.get("name", tc.get("name", "tool")),
                "arguments": fn.get("arguments", tc.get("arguments", "{}")),
            })
        return {**msg, "tool_calls": flat}

    msgs = [_flatten_tool_calls(m) for m in messages]
    payload = {"model": cfg["model"], "messages": msgs, "stream": False,
               "options": {"num_predict": max_tokens, "temperature": 0.3}}
    if tools:
        payload["tools"] = tools
    try:
        req = urllib.request.Request(
            f"{cfg['base_url']}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        msg = data.get("message", {})
        return _normalize_openai_message(msg, "ollama")
    except Exception:
        return None


def _normalize_openai_message(msg: dict, provider: str) -> dict:
    """Normaliza un mensaje de chat/completions (OpenRouter) o /api/chat (Ollama)
    al formato común {content, tool_calls:[{id,name,arguments:dict}]}."""
    content = msg.get("content") or ""
    tcs = msg.get("tool_calls") or []
    tool_calls = []
    for tc in tcs:
        fn = tc.get("function", {})
        raw = fn.get("arguments") or {}
        if isinstance(raw, str):
            try:
                args = json.loads(raw)
            except Exception:
                args = {}
        elif isinstance(raw, dict):
            args = raw
        else:
            args = {}
        tool_calls.append({
            "id": tc.get("id") or f"call_{int(time.time() * 1000)}",
            "name": fn.get("name", ""),
            "arguments": args if isinstance(args, dict) else {},
        })
    return {"content": content, "tool_calls": tool_calls, "provider": provider}


def _gemini_schema(schema: dict) -> dict:
    """OpenAI JSON schema → Gemini schema (upper-case types, supported keys only)."""
    out = {}
    kind = schema.get("type")
    if isinstance(kind, list):  # ["string", "null"] → the real type
        kind = next((k for k in kind if str(k).lower() != "null"), "string")
    if kind:
        out["type"] = str(kind).upper()
    for key in ("description", "enum", "required"):
        if schema.get(key):
            out[key] = schema[key]
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {k: _gemini_schema(v) for k, v in schema["properties"].items()
                             if isinstance(v, dict)}
    if isinstance(schema.get("items"), dict):
        out["items"] = _gemini_schema(schema["items"])
    return out


def _gemini_tools(tools: list[dict]) -> list[dict]:
    decls = []
    for t in tools or []:
        fn = t.get("function") or {}
        if not fn.get("name"):
            continue
        decl = {"name": fn["name"], "description": fn.get("description", "")}
        params = fn.get("parameters") or {}
        if params.get("properties"):
            decl["parameters"] = _gemini_schema(params)
        decls.append(decl)
    return [{"functionDeclarations": decls}] if decls else []


def _gemini_contents(messages: list) -> tuple[list, str]:
    """Chat messages → (Gemini contents, system text).

    Consecutive turns of the same role are merged, so the results of parallel
    tool calls answer in one turn; a model function call keeps its thought
    signature (Gemini 3 rejects a multi-turn call without it).
    """
    contents, system, call_names = [], [], {}
    for m in messages:
        for tc in m.get("tool_calls") or []:
            call_names[tc.get("id")] = (tc.get("function") or {}).get("name") or tc.get("name")
    for m in messages:
        role = m.get("role")
        if role == "system":
            if m.get("content"):
                system.append(m["content"])
            continue
        parts = []
        if role == "tool":
            name = m.get("name") or call_names.get(m.get("tool_call_id")) or "tool"
            parts.append({"functionResponse": {"name": name,
                                               "response": {"result": m.get("content", "")}}})
        elif m.get("content"):
            parts.append({"text": m["content"]})
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function")
            fname = (fn or {}).get("name") if fn else tc.get("name")
            fargs = (fn or {}).get("arguments") if fn else tc.get("arguments")
            if isinstance(fargs, str):
                try:
                    fargs = json.loads(fargs)
                except ValueError:
                    fargs = {}
            part = {"functionCall": {"name": fname or "tool",
                                     "args": fargs if isinstance(fargs, dict) else {}}}
            if tc.get("thought_signature"):
                part["thoughtSignature"] = tc["thought_signature"]
            parts.append(part)
        if not parts:
            continue
        g_role = "model" if role == "assistant" else "user"
        if contents and contents[-1]["role"] == g_role:
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": g_role, "parts": parts})
    return contents, "\n\n".join(system)


# model -> time until which it is skipped (not available). A model out of quota rests
# in core.gemini_quota.
_GEMINI_COOLDOWN: dict[str, float] = {}
_GEMINI_SKIP_SECONDS = {404: 86400}
_QUOTA_WAIT = 70.0  # a job waits this long for the limit per minute, never for the day's


def _gemini_models() -> list[str]:
    try:
        from core.model_config import chain
        models = list(chain("agent"))
    except Exception:
        models = []
    return models or ["gemini-flash-latest", "gemini-flash-lite-latest"]


def _chat_gemini(messages: list, max_tokens: int, tools: list[dict] | None = None) -> dict | None:
    """Gemini generateContent with function calling (same shape as the other providers).

    Tries the `agent` model chain in order; a model that answers 429 (free-tier
    quota) or 404 is skipped for a while instead of spending a request each call.
    When every model is only over its limit per minute, it waits for the first one.
    """
    from core import gemini_quota
    key = _gemini_key()
    if not key:
        return None

    def back_in(model: str) -> float:
        return max(_GEMINI_COOLDOWN.get(model, 0), gemini_quota.until(model)) - time.time()

    for waited in (False, True):
        models = _gemini_models()
        for model in [m for m in models if back_in(m) <= 0]:
            result = _gemini_generate(model, key, messages, max_tokens, tools)
            if not isinstance(result, int):
                return result
            if result in _GEMINI_SKIP_SECONDS:
                _GEMINI_COOLDOWN[model] = time.time() + _GEMINI_SKIP_SECONDS[result]
            elif result == 429 and not gemini_quota.resting(model):
                gemini_quota.spent(model)
        left = min(map(back_in, models), default=0)
        if waited or not 0 < left <= _QUOTA_WAIT:
            return None
        print(f"[agent] Tope por minuto de Gemini: espero {left:.0f} s")
        if not gemini_quota.wait(left):
            return None
    return None


def _gemini_generate(model: str, key: str, messages: list, max_tokens: int,
                     tools: list[dict] | None) -> dict | int | None:
    """One generateContent call: the normalized reply, the HTTP error code, or None."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    contents, system = _gemini_contents(messages)
    payload = {
        "contents": contents,
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.3},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    declared = _gemini_tools(tools)
    if declared:
        payload["tools"] = declared
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            from core import gemini_quota
            try:
                why = e.read().decode("utf-8", "replace")
            except Exception:
                why = ""
            gemini_quota.spent(model, why)
        return e.code
    except Exception:
        return None
    try:
        parts = data["candidates"][0]["content"].get("parts") or []
    except (KeyError, IndexError, TypeError, AttributeError):
        return 0  # no usable candidate (safety block, empty): try the next model
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    tool_calls = []
    for i, p in enumerate(parts):
        call = p.get("functionCall")
        if not call or not call.get("name"):
            continue
        args = call.get("args")
        tc = {"id": f"call_{int(time.time() * 1000)}_{i}", "name": call["name"],
              "arguments": args if isinstance(args, dict) else {}}
        if p.get("thoughtSignature"):
            tc["thought_signature"] = p["thoughtSignature"]
        tool_calls.append(tc)
    return {"content": text, "tool_calls": tool_calls, "provider": "gemini"}


# ── Ejecución de herramientas ─────────────────────────────────────────────────

def _permission_denied(name: str, args: dict) -> str | None:
    """Ask the permission gate (same policy as ToolDispatcher); fail-closed.

    Non-dict params are refused: assessing them as an empty call would not
    describe what the tool actually receives.
    """
    if not isinstance(args, dict):
        return f"[PERMISO DENEGADO] {name}: parámetros inválidos ({type(args).__name__}, se esperaba dict)"
    try:
        from core.permission_gate import get_permission_gate
        perm = get_permission_gate().check(name, args)
    except Exception as e:
        return f"[PERMISO DENEGADO] {name}: permission gate no disponible ({type(e).__name__})"
    if not perm.allowed:
        return f"[PERMISO DENEGADO] {name}: {perm.reason}"
    return None


def _run_tool(name: str, args: dict, player=None, *, gated: bool = True) -> str:
    """Ejecuta una herramienta registrada (mismo contrato que el dispatcher).

    Pasa por el permission gate salvo `gated=False`, reservado a llamadores
    que ya consultaron el gate para esta misma llamada.
    """
    if args is None:
        args = {}
    # Old name of a merged tool -> the tool that really runs, before the gate.
    from core.tool_aliases import resolve as resolve_alias
    name, args = resolve_alias(name, args)
    # "~/Desktop" -> the Desktop the owner really sees (OneDrive), before the gate.
    from core.user_folders import redirect_args
    args = redirect_args(args, name)
    from core.known_actions import KNOWN
    from core.tool_registry import get_tool
    if name not in KNOWN and get_tool(name) is None:
        # Nothing would run: do not ask the owner about a tool that does not exist.
        return f"[ERROR] Herramienta '{name}' no disponible."
    if gated:
        # Gate exactly what the tool will receive (no `or {}`: falsy
        # non-dict params would be assessed as an empty call).
        denied = _permission_denied(name, args)
        if denied:
            return denied
    try:
        func = get_tool(name)
        if func is None:
            return f"[ERROR] Herramienta '{name}' no disponible."
        if player:
            try:
                player.write_log(f"[Agente] Tool: {name} {json.dumps(args, ensure_ascii=False)[:200]}")
            except Exception:
                pass
        # The same rule as the chat dispatcher (core.tool_args).
        from core.tool_args import build_kwargs
        result = func(**build_kwargs(func, args, player=player))
        return str(result)[:4000]
    except Exception as e:
        return f"[ERROR] {name}: {e}"


# ── Task record: outcome of each tool call and files it changed ──────────────

_WRITE_ACTIONS = {"write", "create", "edit", "append", "save", "move", "copy",
                  "rename", "delete", "remove", "patch", "replace", "generate",
                  "mkdir", "new"}
_PATH_KEYS = ("path", "file_path", "filepath", "save_path", "output_path",
              "destination", "dest", "filename", "file", "dst", "target")
# Actions that only read: never a changed file, never a write to guard.
_READ_ONLY_ACTIONS = {"read", "list", "grep", "glob", "info", "backups", "undo_list",
                      "list_undo", "historial_undo", "status", "search", "find",
                      "exists", "stat"}
# Tools that take the whole `workspace` as their target: agent_loop fills it in
# and denies one outside the task workspace.
_WORKSPACE_TOOLS = ("run_checks", "code_graph")
# Undo rewrites paths recorded earlier, which the workspace guard cannot see.
_UNDO_ACTIONS = {"deshacer", "undo", "restore_undo"}


# Failures that tools report in their own words instead of the `[ERROR]` prefix
# (devops_pipeline, code_validator, git_control, sandbox_execution, shell_session,
# file_controller). Anchored at the start of the result, except the compile
# warning that file editors append after a successful write.
_TOOL_FAILURE_START = re.compile(
    r"^(?:\[check\] kind=\w+ passed=false\b|tests fallaron\b|fall[oó] \(exit code|fallo persistente\b|error git:|"
    r"python error \(code|timeout:|comando denegado\b|error\b|"
    # file_api (core/file_api.py) failure messages
    r"(?:archivo|directorio|backup) no existe:|no es directorio:|archivo muy grande:|"
    r"texto no encontrado\b|patr[oó]n '(?:before|after)' no encontrado|"
    r"(?:el edit genera|los edits generan) syntax error|edit \d+: texto|"
    r"el texto aparece \d+ veces|acci[oó]n desconocida\b|no pude deshacer\b)", re.IGNORECASE)
_TOOL_FAILURE_ANYWHERE = re.compile(r"\[PY_COMPILE\][^\n]*ERROR DE SINTAXIS")


def _parse_check_result(result) -> dict | None:
    """Header of a `run_checks` result (kind, command, returncode, passed, timed_out)."""
    try:
        from actions.run_checks import parse_check_result
    except Exception:
        return None
    return parse_check_result(result)


def _tool_outcome(result: str) -> str:
    """ok | error | denied, from the result contract of `_run_tool` and the
    failure wording of the tools themselves."""
    text = str(result or "")
    if text.startswith("[PERMISO DENEGADO]"):
        return "denied"
    if text.startswith("[ERROR]"):
        return "error"
    if _TOOL_FAILURE_START.match(text.lstrip()) or _TOOL_FAILURE_ANYWHERE.search(text):
        return "error"
    return "ok"


def _changed_paths(name: str, args) -> list[str]:
    """Paths a successful call wrote: write-like action or mutation tool + path params."""
    if not isinstance(args, dict):
        return []
    action = str(args.get("action") or "").lower()
    try:
        from core.truth_audit import _MUTATION_TOOLS
    except Exception:
        _MUTATION_TOOLS = ()
    if action in _READ_ONLY_ACTIONS:
        return []
    mutating = action in _WRITE_ACTIONS or any(m in name.lower() for m in _MUTATION_TOOLS)
    if not mutating:
        return []
    return [str(args[k]) for k in _PATH_KEYS if isinstance(args.get(k), str) and args[k].strip()]


def _outside_workspace(name: str, args, workspace: str) -> list[str]:
    """Paths a write-like call names that resolve outside `workspace`.

    Relative paths are read against the workspace. Only calls that
    `_changed_paths` sees as writes are checked: a shell command that writes
    a file is not covered here (the permission gate still judges it).
    """
    if not workspace or not isinstance(args, dict):
        return []
    root = Path(workspace)

    def resolve(raw: str, base: Path) -> Path:
        target = Path(raw).expanduser()
        return target if target.is_absolute() else base / target

    def escapes(target: Path) -> bool:
        try:
            target.resolve().relative_to(root)
            return False
        except (OSError, ValueError):
            return True

    action = str(args.get("action") or "").lower()
    if action in _UNDO_ACTIONS:
        return [f"{action} (restaura rutas fuera de control del workspace)"]
    if name in _WORKSPACE_TOOLS:
        raw = args.get("workspace")
        return [str(raw)] if isinstance(raw, str) and raw.strip() \
            and escapes(resolve(raw, root)) else []
    paths = _changed_paths(name, args)
    outside = [raw for raw in paths if escapes(resolve(raw, root))]
    new_name = args.get("new_name")
    if paths and isinstance(new_name, str) and new_name.strip():
        renamed = resolve(paths[0], root).parent / new_name
        if escapes(renamed):
            outside.append(new_name)
    return outside


# Keys that always name a filesystem path. Other _PATH_KEYS (`target`, `file`,
# `filename`, ...) are paths only in a write: elsewhere they can be an app, an
# IP, a language or text to find.
_READ_PATH_KEYS = ("path", "file_path", "filepath")


def _in_workspace_args(name: str, args, workspace: str):
    """Call args with relative paths made absolute under `workspace`: tools
    resolve against ERIS's cwd, so a read of `calc.py` would look in the wrong
    folder and a write would land where the guard did not look. URLs are kept."""
    if not workspace or not isinstance(args, dict):
        return args
    fixed = dict(args)
    keys = _PATH_KEYS if _changed_paths(name, args) else _READ_PATH_KEYS
    for key in keys:
        value = fixed.get(key)
        if (isinstance(value, str) and value.strip() and "://" not in value
                and not Path(value).expanduser().is_absolute()):
            fixed[key] = str(Path(workspace) / value)
    return fixed


def _git_out(workspace: str, *args) -> str | None:
    """stdout of a read-only git command in `workspace`, or None."""
    try:
        proc = subprocess.run(["git", *args], cwd=workspace, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.rstrip() if proc.returncode == 0 else None


def _workspace_head(workspace: str) -> str | None:
    return _git_out(workspace, "rev-parse", "HEAD") if workspace else None


def _workspace_diff(workspace: str, head_before: str | None) -> dict | None:
    """Final state of a git workspace: HEAD before/after, status and diff stat
    against the HEAD the run started from."""
    if not workspace or _git_out(workspace, "rev-parse", "--is-inside-work-tree") != "true":
        return None
    stat = _git_out(workspace, "diff", "--stat", head_before) if head_before \
        else _git_out(workspace, "diff", "--stat")
    return {"head_before": head_before, "head_after": _workspace_head(workspace),
            "status": (_git_out(workspace, "status", "--short") or "")[:4000],
            "stat": (stat or "")[:4000]}


_CHECK_ACTIONS = {"verify", "test", "check", "validate", "read", "exists", "stat", "lint"}
_REMOVE_ACTIONS = {"delete", "remove"}


def _is_check_call(name: str, args) -> bool:
    """A call that inspects results: verification tool name or a read/verify action."""
    action = str(args.get("action") or "").lower() if isinstance(args, dict) else ""
    if action in _CHECK_ACTIONS:
        return True
    try:
        from core.truth_audit import _VERIFY_TOOLS
    except Exception:
        _VERIFY_TOOLS = ()
    return any(v in name.lower() for v in _VERIFY_TOOLS) and action not in _WRITE_ACTIONS


def _arg_strings(value) -> list[str]:
    """Every string inside a tool's params (nested dicts/lists included)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _arg_strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _arg_strings(v)]
    return []


CHECK_KINDS = ("test", "lint", "compile")
_CODE_SUFFIXES = {".py", ".pyw", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java",
                  ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".rb", ".php", ".sh",
                  ".ps1", ".kt", ".swift"}


def _is_code_path(path: str) -> bool:
    return Path(str(path)).suffix.lower() in _CODE_SUFFIXES


def _check_runs(record: dict) -> list[dict]:
    return [c for c in record["checks"] if c.get("check") == "run_checks"]


def _last_runs(record: dict) -> dict:
    """Last `run_checks` result per kind."""
    last = {}
    for run in _check_runs(record):
        last[run["kind"]] = run
    return last


def _final_state(record: dict, steps: list, removed: set, verified: bool,
                 checked: set = frozenset(), last_code_write: int = -1,
                 require_tests: bool = False) -> tuple[str, list[str]]:
    """Evidence-based final state (S2) and the list of what was not verified.

    The model's verdict can only downgrade: `completed` needs every step
    finished, a successful tool call, no failed step and every changed
    file either checked by a call naming it after its last write
    (`checked`), removed on purpose, or present after the run.
    """
    calls = record["tools_called"]
    unverified = []
    unfinished = [s["step"] for s in steps if s.get("status") != "completed"]
    steps_ok = not unfinished
    if not steps_ok:
        unverified.append(f"pasos sin completar: {unfinished}")
    # A sub-agent's answer is a claim, not ERIS's own evidence.
    tool_ok = any(c["outcome"] == "ok" and not c.get("delegated") for c in calls)
    if not tool_ok:
        unverified.append("ninguna herramienta propia se ejecutó con éxito "
                          "(solo texto del modelo o respuestas delegadas)")
    for d in record.get("delegations", []):
        if d["status"] == "ok":
            unverified.append(f"respuesta de {d['agent']} (paso {d['step']}) no verificada por ERIS")
        elif d["status"] == "timeout":
            unverified.append(f"{d['agent']} (paso {d['step']}) sigue corriendo tras el timeout: "
                              "lo que cambie después no queda registrado")
    artifacts = record["artifacts_changed"]
    if not artifacts:
        artifacts_ok = True
    else:
        missing = [a for a in artifacts if a not in removed and a not in checked
                   and not Path(a).expanduser().exists()]
        artifacts_ok = not missing
        if missing:
            unverified.append("archivos no encontrados tras la ejecución: " + ", ".join(missing))
    failed_checks = [r for r in _last_runs(record).values() if not r["passed"]]
    for run in failed_checks:
        why = "timeout" if run["timed_out"] else f"returncode {run['returncode']}"
        unverified.append(f"verificación {run['kind']} falló ({why})")
    checks_ok = not failed_checks
    if last_code_write >= 0 and not any(r.get("call", -1) > last_code_write
                                        for r in _check_runs(record)):
        checks_ok = False
        unverified.append("código cambiado sin pruebas posteriores: verificaciones no ejecutadas")
    if require_tests:
        last_test = _last_runs(record).get("test")
        if not (last_test and last_test["passed"] and last_test.get("call", -1) > last_code_write):
            checks_ok = False
            unverified.append("el criterio pide pruebas que pasen y no hay una ejecución de "
                              "pruebas que pasó después del último cambio")
    if not verified:
        unverified.append("el verificador del modelo no confirmó el objetivo")
    record["checks"].extend([
        {"check": "steps_finished", "passed": steps_ok},
        {"check": "tool_succeeded", "passed": tool_ok},
        {"check": "artifacts_verified", "passed": artifacts_ok},
        {"check": "checks_passed", "passed": checks_ok},
    ])
    pending = record.get("pending_decisions") or []
    if pending:
        unverified.append(f"{len(pending)} acción(es) pendiente(s) de tu OK")
    for alt in record.get("alternatives", []):
        if alt["choice"] is None:
            unverified.append(f"paso {alt['step']}: acción pendiente sin alternativa segura registrada")
    if steps_ok and tool_ok and artifacts_ok and checks_ok and verified and not pending:
        return "completed", unverified
    if failed_checks:
        return "failed", unverified
    if pending:
        return "waiting_for_user", unverified
    failed_steps = {s["step"] for s in steps if s.get("status") == "failed"}
    if any(d["step"] in failed_steps for d in record["permission_decisions"]):
        return "blocked", unverified
    return "failed", unverified


def _evidence_summary(record: dict, state: str, unverified: list[str]) -> str:
    ok_tools = sorted({c["tool"] for c in record["tools_called"]
                       if c["outcome"] == "ok" and not c.get("delegated")})
    skills = [s["name"] for s in record.get("skills_used", [])]
    lines = [f"Estado final: {state.upper()}",
             "Skills aplicadas: " + ", ".join(skills) if skills
             else "Skills: ninguna (flujo genérico)",
             "Evidencia:"]
    lines.append("  herramientas con éxito: " + (", ".join(ok_tools) or "ninguna"))
    if record["artifacts_changed"]:
        lines.append("  archivos cambiados: " + ", ".join(record["artifacts_changed"]))
    last = _last_runs(record)
    code_changed = any(_is_code_path(a) for a in record["artifacts_changed"])
    if last or code_changed:
        parts = []
        for kind in CHECK_KINDS:
            run = last.get(kind)
            if run is None:
                parts.append(f"{kind}: no ejecutado")
            elif run["passed"]:
                parts.append(f"{kind}: pasó")
            elif run["timed_out"]:
                parts.append(f"{kind}: falló (timeout)")
            else:
                parts.append(f"{kind}: falló (returncode {run['returncode']})")
        lines.append("  verificaciones: " + "; ".join(parts))
    checks = [c for c in record["tools_called"] if c.get("check")]
    if checks:
        lines.append("  comprobaciones: " + ", ".join(f"{c['tool']}={c['outcome']}" for c in checks))
    for d in record.get("delegations", []):
        lines.append(f"  delegado (paso {d['step']}) a {d['agent']}: {d['status']} "
                     f"en {d['elapsed']} s — resultado no verificado por ERIS: {d['result'][:160]}")
    for alt in record.get("alternatives", []):
        if alt["choice"]:
            lines.append(f"  alternativa elegida (paso {alt['step']}): {alt['choice']}")
    pending_ids = {p["step"] for p in record.get("pending_decisions", [])}
    for p in record.get("pending_decisions", []):
        lines.append(f"  pendiente de tu OK (paso {p['step']}, id {p['id']}): "
                     f"{p['tool']} {p['params']} — {p['reason']}")
    for d in record["permission_decisions"]:
        if d["step"] in pending_ids and record.get("unattended"):
            continue
        lines.append(f"  permiso denegado (paso {d['step']}): {d['reason']}")
    diff = record.get("diff")
    if diff:
        before = (diff["head_before"] or "-")[:8]
        after = (diff["head_after"] or "-")[:8]
        status = diff["status"].splitlines()
        lines.append(f"  diff del workspace ({record['workspace']}): HEAD {before} -> {after}, "
                     f"{len(status)} entradas en git status")
        lines.extend(f"    {line}" for line in status[:20])
        if len(status) > 20:
            lines.append(f"    ... y {len(status) - 20} más")
        stat = diff["stat"].splitlines()
        if stat:
            lines.append(f"    {stat[-1].strip()}")
    lines.append("Sin verificar: " + ("; ".join(unverified) if unverified else "nada"))
    return "\n".join(lines)


# ── Token saver: compresión de resultados de herramientas ─────────────────────
# Inspirado en RTK/Caveman de OmniRoute: comprimir resultados largos antes
# de enviarlos al LLM para reducir consumo de tokens.

def _compress(result: str, source_tool: str = "") -> str:
    """Aplica compresión al resultado de un tool antes de que el LLM lo reciba.
    Mantiene la información útil, elimina ruido repetitivo y espacios."""
    return compress_tool_output(result)


def _verify_tool_output(result: str, tool_name: str = "") -> str:
    """Verifica y corrige outputs de tools usando verification_layer.

    Can strip the `[ERROR]` marker: classify the outcome before calling it.
    """
    try:
        from core.verification_layer import maybe_fix_output, verify_tool_output
        return maybe_fix_output(tool_name, result, verify_tool_output(tool_name, result))
    except Exception:
        return result


def _try_error_recovery(error_text: str, tool_name: str, args: dict) -> str | None:
    """Intenta recuperación automática ante un error de tool."""
    try:
        from core.error_recovery import diagnose, try_recovery
        diag = diagnose(error_text)
        recovery = try_recovery(tool_name, error_text, args)
        if recovery.get("success"):
            return recovery.get("result", "")
    except Exception:
        pass
    return None


def _get_evolved_rules() -> str:
    """Obtiene reglas auto-evolucionadas para inyectar en system prompts."""
    try:
        from core.self_evolving_prompts import build_evolved_prompt_suffix
        suffix = build_evolved_prompt_suffix()
        return "\n\nREGLAS APRENDIDAS (auto-generadas):\n" + suffix if suffix else ""
    except Exception:
        return ""


# ── Skills: selección por objetivo e inyección orientativa ───────────────────

SKILL_MIN_SCORE = 5.0      # lexical score from core.skill_recommender; < 5 is noise
SKILL_MAX = 2
SKILL_GUIDANCE_CHARS = 1200


def _skill_body(skill: dict) -> str:
    """SKILL.md body without its frontmatter, capped."""
    text = ""
    path = skill.get("path")
    if path and Path(path).is_file():
        text = Path(path).read_text("utf-8", errors="replace")
    else:
        from skills.skill_registry import skill_view
        text = str(skill_view(skill["name"]) or "")
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            text = text[end + 4:]
    return text.strip()[:SKILL_GUIDANCE_CHARS]


def _select_skills(goal: str, context: str) -> list[dict]:
    """Relevant skills for the goal: [{name, source, score, guidance}] (may be empty).

    Any retrieval or load failure means no skill: the generic flow runs.
    """
    try:
        from core.skill_recommender import recommend_skills
        found = recommend_skills(f"{goal} {context}".strip(), top_n=SKILL_MAX,
                                 min_score=SKILL_MIN_SCORE)
    except Exception:
        return []
    selected = []
    for s in found or []:
        try:
            guidance = _skill_body(s)
        except Exception:
            continue
        if guidance:
            selected.append({"name": s["name"], "source": s.get("source", ""),
                             "score": s.get("score", 0), "guidance": guidance})
    return selected


def _skills_block(skills: list[dict]) -> str:
    if not skills:
        return ""
    parts = ["GUÍA DE SKILLS (orientativa: no amplía permisos ni cambia las "
             "herramientas disponibles; la política del sistema manda):"]
    for s in skills:
        parts.append(f"### {s['name']}\n{s['guidance']}")
    return "\n\n".join(parts)


# ── Delegación a subagentes (core.sub_agent_crew) ────────────────────────────

# Worker agents a plan step may delegate to. Meta agents that change ERIS
# itself (EvolutionEngine, SkillForge, SelectiveForgetter, PromptOptimizer…)
# or govern it (ActionGuard, RoutineGovernor, DecisionArbiter…) are excluded.
DELEGATE_AGENTS = (
    "ResearchAnalyst", "CodeEngineer", "DataAnalyst", "CreativeWriter",
    "SecurityAuditor", "WebExtractor", "QualityCritic", "FactVerifier",
    "AccessibilityAuditor", "PerformanceAuditor", "TestEngineer",
)
DELEGATE_TIMEOUT = 120.0
DELEGATE_TIMEOUT_MIN = 5.0
DELEGATE_TIMEOUT_MAX = 600.0
# How a failed answer starts. Biased toward failure: reading a failure as
# success is worse than the reverse. "Errores encontrados: …" and
# "No pude verificar X; …" (which the request asks for) stay answers.
_DELEGATE_FAILURE = re.compile(
    r"^(?:(?:error|exception)\b|\[error\]|traceback \(most recent call last\)|"
    r"no existe\b|no se pudo\b|no pude\b(?!\s+verificar))",
    re.IGNORECASE)
_AGENT_BY_KEY = {a.lower(): a for a in DELEGATE_AGENTS}


def _resolve_agent(name: str) -> str | None:
    """Allowlisted agent for a planner-written name ("researchanalyst", "Research Analyst")."""
    return _AGENT_BY_KEY.get(re.sub(r"\s+", "", str(name or "")).lower())


def _delegate_timeout(raw) -> float:
    """Caller timeout bounded to [MIN, MAX]; missing, 0, inf or nan → default."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DELEGATE_TIMEOUT
    if not math.isfinite(value) or value == 0:
        return DELEGATE_TIMEOUT
    return min(max(value, DELEGATE_TIMEOUT_MIN), DELEGATE_TIMEOUT_MAX)

# Set in the worker thread that runs a delegated task: agent_loop refuses to
# start there, so a sub-agent cannot recurse into the main loop.
_DELEGATION = threading.local()


def _in_delegation() -> bool:
    return bool(getattr(_DELEGATION, "active", False))


def _delegate(agent: str, request: str, timeout: float) -> dict:
    """Run one bounded task on a sub-agent.

    Returns {status ok|error|timeout|refused|denied, result, elapsed}.
    """
    resolved = _resolve_agent(agent)
    if not resolved:
        return {"status": "refused", "elapsed": 0.0,
                "result": f"Agente '{agent}' no habilitado para delegación "
                          f"(permitidos: {', '.join(DELEGATE_AGENTS)})."}
    agent = resolved
    denied = _permission_denied("agente_sub", {"action": "ejecutar", "agent": agent,
                                               "request": request})
    if denied:
        return {"status": "denied", "elapsed": 0.0, "agent": agent, "result": denied}
    box: dict = {}
    inherit_unattended = _unattended()
    inherit_agent_work = _agent_work()

    def work():
        _DELEGATION.active = True
        _AGENT_WORK.on = inherit_agent_work
        mode = None
        if inherit_unattended:
            from core.permission_gate import unattended_mode
            mode = unattended_mode()
            mode.__enter__()
        try:
            from core import sub_agent_crew as crew
            registry = crew.get_sub_agent_registry()
            if agent not in registry.get_all_agents():
                # A fresh process has an empty registry until the crew is built.
                registry = crew.register_all_sub_agents()
            box["result"] = str(crew.dispatch_to_sub_agent(agent, {"request": request},
                                                           registry=registry))
        except Exception as e:
            box["error"] = f"{type(e).__name__}: {e}"
        finally:
            if mode is not None:
                mode.__exit__(None, None, None)
            _DELEGATION.active = False

    start = time.time()
    worker = threading.Thread(target=work, name=f"delegate-{agent}", daemon=True)
    worker.start()
    worker.join(timeout)
    elapsed = round(time.time() - start, 2)
    if worker.is_alive():
        return {"status": "timeout", "elapsed": elapsed, "agent": agent,
                "result": f"Sin respuesta de {agent} en {timeout:g} s (sigue corriendo en segundo plano)."}
    if "error" in box:
        return {"status": "error", "elapsed": elapsed, "agent": agent, "result": box["error"]}
    text = box.get("result", "")
    head = text.strip()
    failed = (not head or bool(_DELEGATE_FAILURE.match(head))
              or head.lower().startswith(f"[{agent.lower()}] error"))
    return {"status": "error" if failed else "ok", "elapsed": elapsed, "agent": agent,
            "result": text}


def _delegation_request(goal: str, step: dict) -> str:
    return (f"Objetivo global (no lo cambies): {goal}\n"
            f"Tu tarea acotada: {step['description']}\n"
            "Respondé con el resultado y la evidencia que lo respalda "
            "(fuentes, rutas, comandos ejecutados). Indicá lo que no pudiste verificar.")


# ── Planificación ─────────────────────────────────────────────────────────────

def _unattended() -> bool:
    try:
        from core.permission_gate import is_unattended
    except Exception:
        return False
    return is_unattended()


def _truthy(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")


# Unattended runs: the owner is away and will not answer. These blocks take
# precedence over any "pedí confirmación" rule in the base prompts.
_UNATTENDED_PLAN = (
    "\n\nMODO DESATENDIDO (prioridad sobre las reglas anteriores): el usuario no está "
    "y no va a responder. No agregues pasos de confirmación ni de esperar respuesta, "
    "y no dejes la tarea a medias para preguntar. Planificá el trabajo completo; las "
    "acciones delicadas las decide el sistema de permisos: si alguna queda pendiente "
    "de su OK, el resto del plan igual se ejecuta.")
_UNATTENDED_EXEC = (
    "\n\nMODO DESATENDIDO (prioridad sobre 'pedí confirmación'): el usuario no está y "
    "no va a responder. Nunca preguntes si continuar ni pidas confirmación: hacé el "
    "trabajo; el sistema de permisos decide cada acción. Si una herramienta responde "
    "[PERMISO DENEGADO] ... deferred, esa acción quedó PENDIENTE del OK del usuario: "
    "no la repitas y NUNCA logres el mismo efecto por otro camino (otra herramienta, la "
    "terminal, un script). Buscá la forma más segura de avanzar: compará alternativas "
    "(qué logra cada una, qué puede salir mal, si se puede deshacer), elegí la más "
    "segura que siga sirviendo al objetivo y escribí una línea 'ALTERNATIVA: <elegida> "
    "— <por qué>' (o 'ALTERNATIVA: ninguna segura — <por qué>'). Después seguí con el "
    "resto del paso.")

_DEFERRED_NOTE = (
    "\n[PENDIENTE] Esta acción quedó pendiente del OK del usuario y no se ejecutó. "
    "Antes de seguir: evaluá 2-3 alternativas (qué logra cada una, riesgo, si es "
    "reversible), elegí la más segura que avance el objetivo SIN producir este mismo "
    "efecto por otro camino, y escribí 'ALTERNATIVA: <elegida> — <por qué>' "
    "(o 'ALTERNATIVA: ninguna segura — <por qué>').")
_ALTERNATIVE_LINE = re.compile(r"ALTERNATIVA:\s*(.+)", re.IGNORECASE)


def _effect_of(name: str, args) -> str | None:
    """push | install | delete, from the standing-permission classifier."""
    try:
        from core.standing_permissions import classify_effect
        info = classify_effect(name, args)
    except Exception:
        return None
    return info["effect"] if info else None


def _owner_can_decide(result: str) -> bool:
    """A denial the owner could still approve (not a policy block, a repeat or
    the workspace guard, which no approval lifts)."""
    return not any(mark in result for mark in
                   ("denied_by_policy", "same_effect_pending", "fuera del workspace"))


_PLAN_SYS = (
    "Eres el planificador del agente autónomo de ERIS. Descompón el objetivo del "
    "usuario en pasos CONCRETOS y SECUENCIALES que un agente con herramientas pueda "
    "ejecutar. Responde SOLO con un JSON válido: una lista de objetos "
    '{"descripcion": "...", "herramientas": ["tool1", "tool2"]} con 1 a 8 pasos. '
    "Cada paso debe ser accionable con una o más de las herramientas disponibles. "
    "No agregues texto fuera del JSON.\n\n"
    "REGLAS:\n"
    "- Preguntas exploratorias ('qué podríamos hacer con X', 'cómo encarar esto'): "
    "planificá en 1-2 pasos de diagnóstico, NO implementes hasta que el usuario confirme.\n"
    "- Acciones destructivas o difíciles de revertir (borrar archivos, sobreescribir "
    "trabajo no commiteado, reset) requieren un paso de confirmación previa.\n"
    "- Preferí editar archivos existentes sobre crear nuevos.\n"
    "- No agregues pasos de features, refactors o abstracciones que excedan lo pedido.\n"
    "- DELEGACIÓN: solo si un paso es una subtarea especializada y extensa, agregale "
    '"delegar": "<Agente>" con uno de: ' + ", ".join(DELEGATE_AGENTS) + ". "
    "Nunca delegues tareas simples ni el objetivo completo."
)


def _parse_plan(text: str) -> list[dict] | None:
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except Exception:
        return None
    if not isinstance(data, list):
        return None
    steps = []
    for i, s in enumerate(data, 1):
        if not isinstance(s, dict):
            continue
        desc = s.get("descripcion") or s.get("description") or s.get("step") or f"Paso {i}"
        tools = s.get("herramientas") or s.get("tools") or []
        if isinstance(tools, str):
            tools = [tools]
        step = {"step": i, "description": str(desc)[:200],
                "tools": [str(t)[:80] for t in tools][:8], "status": "pending"}
        if s.get("delegar"):
            step["delegar"] = str(s["delegar"]).strip()[:60]
        steps.append(step)
    return steps or None


def _fallback_plan(goal: str) -> list[dict]:
    """Plan heurístico sin LLM (reutiliza task_planner)."""
    try:
        from core.task_planner import _generate_steps
        raw = _generate_steps(goal)
        return [{"step": s["step"], "description": s["description"],
                 "tools": [], "status": "pending"} for s in raw]
    except Exception:
        return [{"step": 1, "description": f"Resolver: {goal}", "tools": [], "status": "pending"}]


def _build_plan(goal: str, context: str, player=None) -> list[dict]:
    user = f"Objetivo: {goal}\n\nContexto adicional:\n{context or '(ninguno)'}\n\nHerramientas disponibles: {', '.join(AGENT_TOOL_NAMES)}"
    plan_sys = _PLAN_SYS + _get_evolved_rules() + (_UNATTENDED_PLAN if _unattended() else "")
    resp = _chat([{"role": "system", "content": plan_sys},
                  {"role": "user", "content": user}], max_tokens=1500)
    if resp.get("error"):
        return _fallback_plan(goal)
    steps = _parse_plan(resp.get("content", ""))
    if steps is None:
        steps = _fallback_plan(goal)
    if player:
        try:
            player.write_log(f"[Agente] Plan: {len(steps)} pasos")
        except Exception:
            pass
    return steps


# ── Bucle de ejecución de un paso (ReAct) ────────────────────────────────────

_EXEC_SYS = (
    "Eres el agente ejecutor de ERIS. Debes completar el PASO ACTUAL del plan "
    "usando las herramientas disponibles. Razoná en voz alta en 'content' y, cuando "
    "necesites información o una acción, llamá a la herramienta adecuada. "
    "Cuando el paso esté completo, respondé con un resumen del resultado obtenido "
    "y la palabra FINALIZADO en la última línea. Si un resultado es un error, "
    "intentá otra herramienta o enfoque (máximo {attempts} intentos). "
    "No inventes resultados: solo afirma lo que las herramientas confirmaron.\n\n"
    "MEMORIA Y VAULT:\n"
    "- document_rag action=query: buscá en la memoria a largo plazo y el vault "
    "(fuente vault://) con preguntas semánticas (ej. document_rag {{\"action\":\"query\",\"query\":\"...\"}}).\n"
    "- document_rag action=index_vault: reindexá las notas de Obsidian.\n"
    "- obsidian_note action=search: búsqueda textual de notas. action=read: leer nota.\n"
    "- obsidian_note action=write: guardá aprendizaje (usá folder='wiki' para artículos, "
    "'raw' para capturas, 'outputs' para resultados). action=promote para mover entre carpetas.\n"
    "- Para recordar hechos: obsidian_note write + document_rag index_vault para que queden buscables.\n\n"
    "TONE Y ESTILO:\n"
    "- Resumí el resultado de cada paso en 1-3 líneas: qué hiciste, qué obtuviste.\n"
    "- No repitas el razonamiento ni lo que las herramientas ya mostraron; sé directo.\n"
    "- No inventes URLs, rutas ni resultados: solo afirmá lo confirmado por herramientas.\n\n"
    "SEGURIDAD DE ACCIONES:\n"
    "- Antes de acciones destructivas o de gran impacto (borrar archivos/carpetas, "
    "sobreescribir, enviar mensajes, modificar infraestructura): detenete y pedí "
    "confirmación explícita al usuario. No uses atajos destructivos.\n"
    "- Nunca expongas ni registres claves, tokens o secretos.\n\n"
    "CONVENCIONES DE CÓDIGO:\n"
    "- Preferí editar archivos existentes a crear nuevos.\n"
    "- Sin comentarios salvo que el PORQUÉ sea no obvio.\n"
    "- No agregues features, refactors ni validaciones para casos que no pueden pasar."
)


def _execute_step(goal: str, step: dict, plan_summary: str, messages: list,
                  player=None, max_attempts: int = DEFAULT_MAX_ATTEMPTS,
                  step_history: str = "", on_tool_call=None, skill_guidance: str = "",
                  workspace: str = "", blocked_effects: set | None = None) -> dict:
    """Ejecuta un paso con tool-calling hasta que el LLM lo da por terminado.
    Devuelve {"status": "completed"|"failed", "result": str, "log": [..],
    "calls": [{tool, args, outcome, result}, ..]}; `on_tool_call(call)` se
    invoca tras cada llamada."""
    tools = _agent_tools()
    user = (
        f"Objetivo global: {goal}\n\nPlan actual:\n{plan_summary}\n\n"
        f"Historial de pasos anteriores:\n{step_history or '(ninguno)'}\n\n"
        f"PASO ACTUAL ({step['step']}): {step['description']}\n"
        f"Herramientas sugeridas: {', '.join(step.get('tools', [])) or 'libre'}\n\n"
        f"Completá este paso."
    )
    if skill_guidance:
        user += "\n\n" + skill_guidance
    loop_messages = [
        {"role": "system", "content": _EXEC_SYS.format(attempts=max_attempts) + _get_evolved_rules()
         + (_UNATTENDED_EXEC if _unattended() else "")},
        {"role": "user", "content": user},
    ]
    attempts = 0
    final_text = ""
    log = []
    calls = []
    alternatives: list[str] = []
    deferred_here = False

    def collect_alternatives(text: str):
        for match in _ALTERNATIVE_LINE.finditer(text or ""):
            choice = match.group(1).strip()[:300]
            if choice and choice not in alternatives:
                alternatives.append(choice)

    while attempts < max_attempts:
        resp = _chat(loop_messages, tools=tools, max_tokens=2048)
        if resp.get("error"):
            return {"status": "failed", "result": resp["error"], "log": log, "calls": calls}
        content = resp.get("content") or ""
        collect_alternatives(content)
        tcs = resp.get("tool_calls") or []
        if not tcs:
            if not content.strip():
                # Respuesta vacía: pedir que resuma o use herramientas
                loop_messages.append({"role": "user",
                                      "content": "Tu respuesta fue vacía. Completá el paso usando herramientas o resumí lo logrado con la palabra FINALIZADO."})
                attempts += 1
                continue
            final_text = content.strip()
            break
        # Anexar assistant + tool results y seguir
        loop_messages.append({
            "role": "assistant", "content": content,
            "tool_calls": [{"id": tc["id"], "type": "function",
                            "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"], ensure_ascii=False)},
                            **({"thought_signature": tc["thought_signature"]}
                               if tc.get("thought_signature") else {})}
                           for tc in tcs],
        })
        for tc in tcs:
            tool_start = time.time()
            if workspace and tc["name"] in _WORKSPACE_TOOLS and isinstance(tc["arguments"], dict) \
                    and not tc["arguments"].get("workspace"):
                tc["arguments"]["workspace"] = workspace
            tc["arguments"] = _in_workspace_args(tc["name"], tc["arguments"], workspace)
            outside = _outside_workspace(tc["name"], tc["arguments"], workspace)
            effect = _effect_of(tc["name"], tc["arguments"])
            if blocked_effects is not None and effect and effect in blocked_effects:
                result = (f"[PERMISO DENEGADO] {tc['name']}: same_effect_pending: '{effect}' "
                          "ya quedó pendiente de tu OK en esta tarea; no se intenta por otro camino")
            elif outside:
                result = (f"[PERMISO DENEGADO] {tc['name']}: operación fuera del workspace "
                          f"autorizado ({workspace}): {', '.join(outside)}")
            else:
                result = _run_tool(tc["name"], tc["arguments"], player)
            tool_duration = time.time() - tool_start
            success = _tool_outcome(result) != "error"
            if not success and attempts < max_attempts - 1:
                recovered = _try_error_recovery(result, tc["name"], tc["arguments"])
                if recovered:
                    result = recovered
                    success = True
            outcome = _tool_outcome(result)
            calls.append({"tool": tc["name"], "args": tc["arguments"],
                          "outcome": outcome, "result": result})
            result = _verify_tool_output(result, tc["name"])
            if on_tool_call:
                on_tool_call(calls[-1])
            compressed = _compress(result, tc["name"])
            if outcome == "denied" and _unattended() and _owner_can_decide(calls[-1]["result"]):
                deferred_here = True
                if effect and blocked_effects is not None:
                    blocked_effects.add(effect)
                compressed += _DEFERRED_NOTE
            log.append(f"→ {tc['name']}({json.dumps(tc['arguments'], ensure_ascii=False)[:120]}): {compress_for_log(result)}")
            loop_messages.append({"role": "tool", "tool_call_id": tc["id"],
                                  "name": tc["name"], "content": compressed})
            # Registro automático de métricas
            try:
                from core.metrics_dashboard import record_tool_usage
                record_tool_usage(tc["name"], success, tool_duration)
            except Exception:
                pass
            try:
                from core.capability_self_assessment import record_tool_usage as _rec_cap
                _rec_cap(tc["name"], success, tool_duration)
            except Exception:
                pass
            try:
                from core.self_evolving_prompts import record_and_learn
                record_and_learn(tc["name"], tool_duration, success, "")
            except Exception:
                pass
        attempts += 1
        # Previene loops infinitos de tool-calls sin avance
        if attempts >= max_attempts:
            loop_messages.append({"role": "user",
                                  "content": "Se agotaron los intentos para este paso. Resumí lo logrado con la palabra FINALIZADO."})
            final_resp = _chat(loop_messages, tools=tools, max_tokens=1024)
            final_text = (final_resp.get("content") or "").strip() or "Se agotaron los intentos."
            collect_alternatives(final_text)
            break

    completed = bool(re.search(r"FINALIZADO", final_text, re.IGNORECASE))
    if not completed and final_text:
        completed = "error" not in final_text.lower()
    return {"status": "completed" if completed else "failed",
            "result": final_text or "Sin resultado del paso.", "log": log,
            "calls": calls, "alternatives": alternatives, "deferred": deferred_here}


# ── Verificación final ────────────────────────────────────────────────────────

_VERIFY_SYS = (
    "Eres el verificador del agente de ERIS. Dado el objetivo original y el registro "
    "de ejecución, determina si el objetivo se cumplió. Responde con 'SI' o 'NO' y "
    "una breve explicación. Sé honesto: si hay pasos fallidos o datos sin confirmar, "
    "dilo."
)


def _verify(goal: str, execution_log: str) -> tuple[bool, str]:
    resp = _chat([
        {"role": "system", "content": _VERIFY_SYS},
        {"role": "user", "content": f"Objetivo: {goal}\n\nRegistro de ejecución:\n{execution_log}\n\n¿Se cumplió el objetivo? (SI/NO + explicación)"},
    ], max_tokens=800)
    if resp.get("error"):
        return False, "No se pudo verificar (sin LLM disponible)."
    text = resp.get("content", "")
    ok = bool(re.search(r"\bSI\b", text, re.IGNORECASE))
    return ok, text.strip()[:800]


# ── Criterio de terminado y rondas ───────────────────────────────────────────

_TEST_WORDS = re.compile(r"\b(pruebas?|tests?|testing|pytest|unittest)\b", re.IGNORECASE)


def _goal_with_criterion(goal: str, done_when: str) -> str:
    """The goal the planner, the steps and the verifier see (S1)."""
    if not done_when:
        return goal
    return (f"{goal}\n\nCRITERIO DE TERMINADO (el trabajo acaba solo cuando esto se "
            f"cumple, con evidencia de las herramientas): {done_when}")


def _rounds_limit(value, done_when: str) -> int:
    """Rounds of plan -> run -> check: 3 with a criterion, 1 without, at most 5.
    Without a criterion there is nothing that says when to stop, so one round."""
    if not done_when:
        return 1
    try:
        rounds = int(value)
    except (TypeError, ValueError):
        rounds = DEFAULT_ROUNDS_WITH_CRITERION if done_when else 1
    return max(1, min(rounds, MAX_ROUNDS))


def _retry_context(context: str, round_no: int, unverified: list[str], record: dict) -> str:
    """What the planner needs to start another round: what is still missing."""
    lines = [(f"RONDA {round_no}: la ronda anterior no cumplió el criterio de terminado. "
              "Planificá solo lo que falta para cumplirlo; no repitas lo que ya funcionó."),
             "Lo que faltó:"]
    lines += [f"- {u}" for u in unverified[:10]] or ["- (sin detalle)"]
    for run in _last_runs(record).values():
        if not run["passed"]:
            call = record["tools_called"][run["call"]] if 0 <= run.get("call", -1) < len(
                record["tools_called"]) else {}
            lines.append(f"Última verificación {run['kind']} falló: {call.get('result', '')[:300]}")
    return "\n".join(lines) + ("\n\n" + context if context else "")


def _renumbered(steps: list[dict], offset: int) -> list[dict]:
    for i, step in enumerate(steps, 1):
        step["step"] = offset + i
    return steps


# ── Ciclo completo ────────────────────────────────────────────────────────────

def agent_loop(parameters: dict = None, player=None) -> str:
    """Tool entry point: the whole run counts as agent work (see agent_work)."""
    with agent_work():
        return _agent_loop(parameters, player)


def _agent_loop(parameters: dict = None, player=None) -> str:
    """Tool pública del motor de agente autónomo (registrada como 'agent_loop').

    Acciones:
      run    — planifica y ejecuta el goal completo (verifica y corrige).
      plan   — solo descompone el goal en pasos (sin ejecutar).
      status — muestra el estado del último plan.

    `done_when` dice cómo se sabe que terminó (p. ej. "cuando todas las pruebas
    pasen"): con él, una ejecución que falla vuelve a planificar lo que falta,
    hasta `max_rounds` rondas (3 por defecto, máximo 5).
    """
    params = parameters or {}
    action = str(params.get("action") or "run").lower()
    goal = str(params.get("goal") or "").strip()
    context = str(params.get("context") or "")
    max_steps = int(params.get("max_steps") or DEFAULT_MAX_STEPS)
    if max_steps < 1:
        max_steps = DEFAULT_MAX_STEPS
    done_when = str(params.get("done_when") or "").strip()[:500]
    goal_text = _goal_with_criterion(goal, done_when)
    rounds_limit = _rounds_limit(params.get("max_rounds"), done_when)
    require_tests = bool(done_when and _TEST_WORDS.search(done_when))

    if _in_delegation():
        return ("Error: agent_loop no puede iniciarse dentro de una tarea delegada "
                "a un subagente (evita recursión).")
    # Unattended mode is never read from parameters: only the owner's queue
    # (core/unattended_runner) enters it, so the model cannot skip a question.
    delegate_timeout = _delegate_timeout(params.get("delegate_timeout"))

    if not goal and action != "status":
        return "Error: se requiere 'goal' para el agente autónomo."

    skills = _select_skills(goal, context) if action != "status" else []
    skill_guidance = _skills_block(skills)
    plan_context = "\n\n".join(p for p in (context, skill_guidance) if p)

    if action == "plan":
        steps = _build_plan(goal_text, plan_context, player)
        lines = [f"Plan ({len(steps)} pasos) para: {goal}",
                 "Skills: " + (", ".join(s["name"] for s in skills) or "ninguna (flujo genérico)")]
        for s in steps:
            tools = ", ".join(s["tools"]) or "libre"
            lines.append(f"  {s['step']}. {s['description']} [{tools}]")
        return "\n".join(lines)

    if action == "status":
        loops = _load_loops()
        if not loops:
            return "No hay ejecuciones del agente todavía."
        lines = ["Ejecuciones recientes del agente:"]
        for lid, lp in list(loops.items())[-5:]:
            state = lp.get("state") or lp.get("status", "")
            lines.append(f"  [{lid}] {lp.get('goal', '')[:60]} -> {state} "
                         f"({lp.get('completed_steps', 0)}/{lp.get('total_steps', 0)})")
        return "\n".join(lines)

    # ── run ──
    raw_workspace = str(params.get("workspace") or os.environ.get("ERIS_WORKSPACE") or "").strip()
    workspace = ""
    if raw_workspace:
        resolved = Path(raw_workspace).expanduser().resolve()
        if not resolved.is_dir():
            return f"Error: el workspace no existe: {raw_workspace}"
        workspace = str(resolved)
    head_before = _workspace_head(workspace)
    steps = _build_plan(goal_text, plan_context, player)
    loop_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    record = {
        "task_id": loop_id, "id": loop_id, "goal": goal,
        "created": datetime.now().isoformat(), "updated": "",
        "state": "queued", "status": "queued",
        "plan": steps, "steps": steps, "current_step": None,
        "tools_called": [], "permission_decisions": [],
        "artifacts_changed": [], "checks": [],
        "delegations": [],
        "unattended": _unattended(), "pending_decisions": [], "alternatives": [],
        "workspace": workspace or None, "diff": None,
        "done_when": done_when or None, "rounds": [],
        "skills_used": [{"name": s["name"], "source": s["source"], "score": s["score"]}
                        for s in skills],
        "completed_steps": 0, "total_steps": len(steps), "log": [], "result": "",
    }

    def save(state: str | None = None):
        if state:
            record["state"] = record["status"] = state
        record["updated"] = datetime.now().isoformat()
        _store_loop_record(record)

    removed: set = set()
    checked: set = set()
    code_write = {"last": -1}  # index in tools_called of the last code write
    blocked_effects: set = set()  # effects kept pending: never tried by another route

    def on_tool_call(call: dict):
        step_no = record["current_step"]
        record["tools_called"].append({
            "step": step_no, "tool": call["tool"],
            "params": json.dumps(call["args"], ensure_ascii=False, default=str)[:200],
            "outcome": call["outcome"], "result": compress_for_log(call["result"])[:300],
            "check": _is_check_call(call["tool"], call["args"]),
            "delegated": bool(call.get("delegated")),
        })
        if call["tool"] == "run_checks" and not call.get("delegated"):
            parsed = _parse_check_result(call["result"])
            if parsed:
                record["checks"].append({"check": "run_checks", "step": step_no,
                                         "call": len(record["tools_called"]) - 1, **parsed})
        if call["outcome"] == "denied":
            reason = str(call["result"])[:300]
            record["permission_decisions"].append({
                "step": step_no, "tool": call["tool"], "decision": "denied",
                "reason": reason,
            })
            if record["unattended"] and _owner_can_decide(reason):
                # The owner is away: keep it for their return, the run goes on.
                try:
                    from core import pending_decisions
                    pid = pending_decisions.add(record["task_id"], step_no, call["tool"],
                                                call["args"], reason, goal=record["goal"])
                except Exception:
                    pid = None
                if not any(p["id"] == pid for p in record["pending_decisions"] if pid):
                    record["pending_decisions"].append({
                        "id": pid, "step": step_no, "tool": call["tool"], "reason": reason,
                        "params": json.dumps(call["args"], ensure_ascii=False, default=str)[:200],
                    })
        elif call["outcome"] == "ok":
            action = str((call["args"] or {}).get("action") or "").lower() \
                if isinstance(call["args"], dict) else ""
            if record["tools_called"][-1]["check"]:
                # A check covers files already written that it names.
                named = _arg_strings(call["args"])
                for path in record["artifacts_changed"]:
                    if any(path in text for text in named):
                        checked.add(path)
            for path in _changed_paths(call["tool"], call["args"]):
                if path not in record["artifacts_changed"]:
                    record["artifacts_changed"].append(path)
                checked.discard(path)  # a new write needs a new check
                if _is_code_path(path):
                    code_write["last"] = len(record["tools_called"]) - 1
                if action in _REMOVE_ACTIONS:
                    removed.add(path)
        save()

    save()

    show_plan = getattr(player, "show_plan", None)
    if show_plan:
        try:
            show_plan([s["description"] for s in steps],
                      [s["status"] for s in steps])
        except Exception:
            pass

    log_lines = [f"Agente [{loop_id}] objetivo: {goal}"]
    step_history_parts = []
    completed_steps = 0
    failures = []

    if done_when:
        log_lines.append(f"Criterio de terminado: {done_when}")
    verified, verdict, final_state, unverified = False, "", "failed", []

    for round_no in range(1, rounds_limit + 1):
        if round_no > 1:
            log_lines.append(f"\n=== Ronda {round_no}: el criterio no se cumplió, se planifica lo que falta ===")
            retry = _retry_context(plan_context, round_no, unverified, record)
            steps = _renumbered(_build_plan(goal_text, retry, player), len(record["plan"]))
            record["plan"].extend(steps)
            record["total_steps"] = len(record["plan"])
            save("running")
        failures = []
        for step in steps:
            if completed_steps >= max_steps:
                break
            log_lines.append(f"\n--- Paso {step['step']}: {step['description']} ---")
            step["status"] = "running"
            record["current_step"] = step["step"]
            save("running")
            if player:
                try:
                    player.write_log(f"[Agente] Paso {step['step']}: {step['description'][:80]}")
                except Exception:
                    pass

            plan_summary = "\n".join(
                f"  {s['step']}. [{s['status']}] {s['description']}" for s in steps
            )
            agent = step.get("delegar")
            if agent:
                result = _run_delegated_step(goal_text, step, agent, delegate_timeout, record, on_tool_call)
                agent = record["delegations"][-1]["agent"]
            else:
                result = _execute_step(goal_text, step, plan_summary, [], player, DEFAULT_MAX_ATTEMPTS,
                                       step_history="\n".join(step_history_parts),
                                       on_tool_call=on_tool_call, skill_guidance=skill_guidance,
                                       workspace=workspace, blocked_effects=blocked_effects)
                for choice in result.get("alternatives", []):
                    record["alternatives"].append({"step": step["step"], "choice": choice})
                if result.get("deferred") and not result.get("alternatives"):
                    record["alternatives"].append({"step": step["step"], "choice": None})
            step["status"] = result["status"]
            step["result"] = result["result"]
            record["log"].extend(result["log"])
            if show_plan:
                try:
                    show_plan([s["description"] for s in steps],
                              [s["status"] for s in steps])
                except Exception:
                    pass

            if result["status"] == "completed":
                completed_steps += 1
                log_lines.append(f"OK: {result['result'][:300]}")
                label = (f"delegado a {agent}, resultado no verificado" if agent else "")
                step_history_parts.append(
                    f"Paso {step['step']} ({step['description']}){' [' + label + ']' if label else ''}: "
                    f"{result['result'][:200]}")
            else:
                failures.append(step["step"])
                log_lines.append(f"FALLÓ: {result['result'][:300]}")
                step_history_parts.append(f"Paso {step['step']} ({step['description']}): FALLÓ - {result['result'][:200]}")
            record["completed_steps"] = completed_steps
            save()

            if player:
                try:
                    player.write_log(f"[Agente] Paso {step['step']}: {result['status'].upper()}")
                except Exception:
                    pass

        # Verificación de la ronda
        save("verifying")
        execution_log = "\n".join(log_lines)
        verified, verdict = _verify(goal_text, execution_log)
        record["checks"].append({"check": "llm_verdict", "passed": bool(verified),
                                 "detail": verdict[:300]})
        final_state, unverified = _final_state(record, steps, removed, bool(verified), checked,
                                               code_write["last"], require_tests)
        record["rounds"].append({"round": round_no, "state": final_state,
                                 "unverified": unverified[:10]})
        save()
        # Only a plain failure earns another round: anything the owner must
        # decide (a pending OK or a denial) stops here, even next to a failed check.
        if (final_state != "failed" or record["pending_decisions"]
                or record["permission_decisions"] or completed_steps >= max_steps):
            break

    record["diff"] = _workspace_diff(workspace, head_before)
    record["result"] = verdict

    summary = "\n".join(log_lines)
    summary += f"\n\nVeredicto del modelo: {'CUMPLIDO' if verified else 'NO CUMPLIDO'}"
    summary += f" — {verdict}"
    if failures:
        summary += f"\nPasos fallidos: {failures}"
    summary += f"\nAgente {final_state.upper()} ({completed_steps}/{record['total_steps']} pasos)."
    if done_when:
        rounds = len(record["rounds"])
        summary += (f"\nCriterio de terminado: {done_when} — "
                    f"{'cumplido' if final_state == 'completed' else 'no cumplido'} "
                    f"tras {rounds} ronda{'s' if rounds != 1 else ''} (máximo {rounds_limit}).")
    summary += "\n\n" + _evidence_summary(record, final_state, unverified)

    save(final_state)

    _learn(record)

    # Sugerencias proactivas después de cada ejecución
    try:
        from core.proactive_suggestions import suggest_next_steps, format_suggestions
        sugs = suggest_next_steps(goal, record.get("result", ""))
        if sugs:
            summary += "\n\n" + format_suggestions(sugs)
    except Exception:
        pass

    return summary


def _run_delegated_step(goal: str, step: dict, agent: str, timeout: float,
                        record: dict, on_tool_call) -> dict:
    """Run a plan step on a sub-agent and record it like a tool call."""
    request = _delegation_request(goal, step)
    outcome = _delegate(agent, request, timeout)
    agent = outcome.get("agent", agent)  # allowlisted name that actually ran
    record["delegations"].append({
        "step": step["step"], "agent": agent, "request": request[:300],
        "status": outcome["status"], "result": compress_for_log(outcome["result"])[:500],
        "elapsed": outcome["elapsed"],
    })
    on_tool_call({"tool": f"delegate:{agent}", "args": {"agent": agent, "request": request},
                  "outcome": {"ok": "ok", "denied": "denied"}.get(outcome["status"], "error"),
                  "result": outcome["result"], "delegated": True})
    status = "completed" if outcome["status"] == "ok" else "failed"
    return {"status": status, "log": [f"→ delegate:{agent} [{outcome['status']}]: "
                                      f"{compress_for_log(outcome['result'])}"],
            "result": f"[{agent}, {outcome['status']}] {outcome['result']}"}


def _learn(record: dict):
    """Registra el resultado en memoria episódica y auto-mejora."""
    try:
        from core.self_improvement import get_self_improvement
        si = get_self_improvement()
        if record["status"] == "completed":
            si.learn(f"Agente autónomo completó: {record['goal']}", category="agent_loop", importance=0.8)
        elif record.get("result"):
            si.learn(f"Agente autónomo parcial: {record['goal']} - {record['result'][:150]}",
                     category="agent_loop_error", importance=0.9)
    except Exception:
        pass
    try:
        from core.action_imports import episodic_add
        if episodic_add:
            episodic_add(event=f"agent_loop:{record['status']}", category="agent_loop",
                         importance=0.6, details=record["goal"][:200])
    except Exception:
        pass


# ── API pública (compatibilidad con el stub anterior) ─────────────────────────

def get_agent_loop(parameters=None, player=None):
    """Punto de entrada compatible: procesa el goal y devuelve el resumen."""
    params = parameters or {}
    goal = params.get("goal", "")
    if not goal:
        return ("Motor de agente autónomo listo. Uso: 'agent_loop' con "
                "action (run/plan/status) y goal.")
    return agent_loop({"action": params.get("action", "run"), "goal": goal,
                       "context": params.get("context", ""),
                       "max_steps": params.get("max_steps")}, player)


if __name__ == "__main__":
    print(agent_loop({"action": "plan", "goal": "Organiza mis archivos del escritorio"}))
