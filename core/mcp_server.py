"""
ERIS MCP Server — Exponer tools de Eris como servidor MCP (Model Context Protocol).
Permite que otros agents/LLMs usen las tools de Eris vía JSON-RPC.
"""
import json
import sys
import time
from pathlib import Path
from typing import Any

_SERVER_INFO = {
    "name": "eris-mcp-server",
    "version": "1.0.0",
    "description": "Eris AI Assistant — MCP Server exposing all 370+ tools",
}


def _get_tool_list() -> list:
    """Get all registered tools as MCP tool definitions."""
    try:
        from core.tool_declarations import TOOL_DECLARATIONS
        return [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["parameters"],
            }
            for t in TOOL_DECLARATIONS
        ]
    except Exception:
        return []


def _call_tool(name: str, arguments: dict) -> str:
    """Call a tool by name through the central permission gate (fail-closed)."""
    try:
        from core.agent_architecture import _run_tool
        if not isinstance(arguments, dict):
            arguments = {}
        return str(_run_tool(name, arguments))
    except Exception as e:
        return json.dumps({"error": str(e)[:500]})


def handle_jsonrpc(request: dict) -> dict:
    """Handle a JSON-RPC 2.0 request."""
    method = request.get("method", "")
    params = request.get("params", {})
    req_id = request.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": _SERVER_INFO,
            },
        }
    elif method == "tools/list":
        tools = _get_tool_list()
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
    elif method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        result = _call_tool(tool_name, arguments)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": result}]},
        }
    elif method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    elif method == "notifications/initialized":
        return None  # notification, no response
    else:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def run_stdio_server():
    """Run MCP server over stdio (for local integration)."""
    print(f"[MCP] Starting {_SERVER_INFO['name']} v{_SERVER_INFO['version']}", file=sys.stderr)
    print("[MCP] Listening on stdin/stdout", file=sys.stderr)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle_jsonrpc(request)
            if response is not None:
                print(json.dumps(response), flush=True)
        except json.JSONDecodeError as e:
            error_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {e}"}}
            print(json.dumps(error_resp), flush=True)
        except Exception as e:
            error_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(e)}}
            print(json.dumps(error_resp), flush=True)


def mcp_server_tool(parameters: dict = None, player=None) -> str:
    """Tool entry point — for when Gemini calls this tool."""
    params = parameters or {}
    action = params.get("action", "status").lower()

    if action == "status":
        tools = _get_tool_list()
        return f"MCP Server: {_SERVER_INFO['name']} v{_SERVER_INFO['version']}\nTools disponibles: {len(tools)}\nModo: stdio JSON-RPC 2.0"

    elif action == "start":
        return "Para iniciar el MCP server, ejecutá: python -m core.mcp_server (stdio mode). Integrá con Claude Desktop o cualquier MCP client."

    elif action == "tools":
        tools = _get_tool_list()
        return f"Tools MCP ({len(tools)}):\n" + "\n".join(f"  - {t['name']}: {t['description'][:80]}" for t in tools[:30]) + ("\n  ..." if len(tools) > 30 else "")

    elif action == "call":
        tool_name = params.get("tool_name", "")
        tool_args = json.loads(params.get("tool_args", "{}")) if params.get("tool_args") else {}
        if not tool_name:
            return "Necesito 'tool_name'."
        result = _call_tool(tool_name, tool_args)
        return f"Tool '{tool_name}' resultado:\n{result[:2000]}"

    return f"Acción '{action}' no reconocida. Usa: status, start, tools, call"


# ── HTTP Transport (StreamableHTTP / SSE) ─────────────────────────────────────

def run_http_server(host: str = "127.0.0.1", port: int = 8899, token: str = "") -> None:
    """Corre el MCP server sobre HTTP (StreamableHTTP + SSE).

    Protocolo:
      POST /mcp      → JSON-RPC 2.0 (request → response)
      GET  /mcp/sse  → SSE stream para notificaciones (si el cliente lo necesita)
      GET  /health   → {"status": "ok", "tools": N}

    Auth: Bearer token en header Authorization (igual que el resto de ERIS).
    Si token == "" solo responde initialize/tools/list/ping: `tools/call`
    devuelve 401 (ninguna tool se ejecuta sin autenticación). Toda llamada
    autenticada pasa además por el permission gate central.
    """
    import threading as _th
    from http.server import BaseHTTPRequestHandler, HTTPServer

    _token = token

    class _Handler(BaseHTTPRequestHandler):

        def log_message(self, fmt, *args):  # silenciar logs de acceso
            pass

        def _send_json(self, data: dict, status: int = 200):
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _check_auth(self) -> bool:
            if not _token:
                return True
            auth = self.headers.get("Authorization", "")
            return auth == f"Bearer {_token}"

        def _refuse(self, status: int, error: str):
            """Answer after reading what was sent: closing with unread data makes Windows
            reset the connection, and the client never sees the answer."""
            try:
                left = min(int(self.headers.get("Content-Length") or 0), 1 << 20)
            except ValueError:
                left = 0
            if left > 0:
                self.rfile.read(left)
            self._send_json({"error": error}, status)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.end_headers()

        def do_GET(self):
            if self.path == "/health":
                tools = _get_tool_list()
                self._send_json({"status": "ok", "server": _SERVER_INFO["name"],
                                 "version": _SERVER_INFO["version"], "tools": len(tools)})
            elif self.path == "/mcp/sse":
                # SSE stub — devuelve stream vacío para clientes que lo pidan
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                # Enviar un ping inicial y mantener vivo
                try:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                except Exception:
                    pass
            else:
                self._send_json({"error": "Not found"}, 404)

        def do_POST(self):
            if self.path not in ("/mcp", "/mcp/"):
                self._refuse(404, "Not found")
                return
            if not self._check_auth():
                self._refuse(401, "Unauthorized")
                return
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length)
            try:
                request = json.loads(body)
            except Exception as e:
                self._send_json(
                    {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": f"Parse error: {e}"}}, 400
                )
                return
            if not _token and (not isinstance(request, dict)
                               or request.get("method") == "tools/call"):
                self._send_json({"error": "Unauthorized: tools/call requires a configured token"}, 401)
                return
            response = handle_jsonrpc(request)
            if response is None:
                self._send_json({}, 204)
            else:
                self._send_json(response)

    server = HTTPServer((host, port), _Handler)
    print(f"[MCP-HTTP] 🚀 Servidor MCP HTTP en http://{host}:{port}/mcp", file=sys.stderr)
    print(f"[MCP-HTTP] 🩺 Health check: http://{host}:{port}/health", file=sys.stderr)
    if _token:
        print(f"[MCP-HTTP] 🔒 Auth: Bearer token requerido", file=sys.stderr)
    else:
        print("[MCP-HTTP] ⚠️  Sin token: tools/call deshabilitado (configurá mcp_token)", file=sys.stderr)

    t = _th.Thread(target=server.serve_forever, daemon=True, name="eris-mcp-http")
    t.start()
    return server


def start_mcp_http_background(host: str = "127.0.0.1", port: int = 8899) -> object:
    """Inicia el servidor MCP HTTP en background. Llama esto desde main.py al arrancar ERIS."""
    try:
        from core.audio_config import get_config
        cfg = get_config()
        token = cfg.get("ERIS_MOBILE_TOKEN", cfg.get("mcp_token", ""))
        mcp_port = int(cfg.get("mcp_http_port", port))
        return run_http_server(host=host, port=mcp_port, token=token)
    except Exception as e:
        print(f"[MCP-HTTP] Error iniciando: {e}", file=sys.stderr)
        return None


if __name__ == "__main__":
    import sys as _sys
    if "--http" in _sys.argv:
        idx = _sys.argv.index("--http")
        _port = int(_sys.argv[idx + 1]) if idx + 1 < len(_sys.argv) else 8899
        srv = run_http_server(port=_port)
        try:
            import time as _t
            while True:
                _t.sleep(1)
        except KeyboardInterrupt:
            srv.shutdown()
    else:
        run_stdio_server()
