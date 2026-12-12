"""
actions/dashboard_web.py — Web dashboard frontend for ERIS.
Serves a real-time dashboard with system status, tools, and chat.
"""
import json
import os
import threading
from datetime import datetime
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_STATE_FILE = _BASE / "data" / "dashboard_state.json"

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ERIS Dashboard</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
:root{--bg:#0f0f23;--card:#1a1a2e;--accent:#e94560;--text:#eee;--muted:#888;--border:#333;--green:#4caf50;--blue:#2196f3}
body{font-family:'Segoe UI',sans-serif;background:var(--bg);color:var(--text);min-height:100vh}
.header{background:linear-gradient(135deg,#1a1a2e,#16213e);padding:20px 30px;display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid var(--accent)}
.header h1{font-size:24px;color:var(--accent)}
.header .status{display:flex;gap:15px;align-items:center}
.header .dot{width:12px;height:12px;border-radius:50%;background:var(--green);animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.container{display:grid;grid-template-columns:1fr 1fr 1fr;gap:20px;padding:20px 30px;max-width:1400px;margin:auto}
.card{background:var(--card);border-radius:12px;padding:20px;border:1px solid var(--border)}
.card h2{color:var(--accent);margin-bottom:15px;font-size:16px;text-transform:uppercase;letter-spacing:1px}
.stat{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border)}
.stat:last-child{border:none}
.stat .label{color:var(--muted)}
.stat .value{font-weight:600}
.stat .value.good{color:var(--green)}
.stat .value.warn{color:#ff9800}
.stat .value.bad{color:var(--accent)}
.full{grid-column:1/-1}
.chat-box{height:300px;overflow-y:auto;padding:10px;background:#111;border-radius:8px;margin-bottom:10px}
.msg{margin:8px 0;padding:8px 12px;border-radius:8px;max-width:80%}
.msg.user{background:var(--accent);margin-left:auto;border-bottom-right-radius:2px}
.msg.eris{background:#16213e;border-bottom-left-radius:2px}
.input-row{display:flex;gap:10px}
.input-row input{flex:1;padding:10px 15px;background:#111;border:1px solid var(--border);border-radius:8px;color:var(--text);font-size:14px}
.input-row button{padding:10px 20px;background:var(--accent);border:none;border-radius:8px;color:#fff;cursor:pointer;font-weight:600}
.tools-grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;max-height:250px;overflow-y:auto}
.tool-chip{background:#111;padding:6px 10px;border-radius:6px;font-size:12px;text-align:center;border:1px solid var(--border)}
.chart-placeholder{height:150px;background:#111;border-radius:8px;display:flex;align-items:center;justify-content:center;color:var(--muted)}
.footer{text-align:center;padding:20px;color:var(--muted);font-size:12px}
</style>
</head>
<body>
<div class="header">
  <h1>⚡ ERIS Dashboard v2.0</h1>
  <div class="status">
    <span id="time"></span>
    <div class="dot" id="statusDot"></div>
    <span id="statusText">Online</span>
  </div>
</div>
<div class="container">
  <div class="card">
    <h2>System</h2>
    <div id="systemStats">
      <div class="stat"><span class="label">CPU</span><span class="value" id="cpu">--</span></div>
      <div class="stat"><span class="label">Memory</span><span class="value" id="mem">--</span></div>
      <div class="stat"><span class="label">Disk</span><span class="value" id="disk">--</span></div>
      <div class="stat"><span class="label">Uptime</span><span class="value" id="uptime">--</span></div>
      <div class="stat"><span class="label">Tools</span><span class="value" id="tools">--</span></div>
    </div>
  </div>
  <div class="card">
    <h2>ERIS Status</h2>
    <div id="erisStats">
      <div class="stat"><span class="label">Version</span><span class="value">2.0</span></div>
      <div class="stat"><span class="label">Language</span><span class="value">Español</span></div>
      <div class="stat"><span class="label">Memory</span><span class="value" id="memEntries">--</span></div>
      <div class="stat"><span class="label">RAG Docs</span><span class="value" id="ragDocs">--</span></div>
      <div class="stat"><span class="label">Plugins</span><span class="value" id="plugins">--</span></div>
    </div>
  </div>
  <div class="card">
    <h2>Activity</h2>
    <div id="activityStats">
      <div class="stat"><span class="label">Tasks</span><span class="value" id="tasks">--</span></div>
      <div class="stat"><span class="label">Reminders</span><span class="value" id="reminders">--</span></div>
      <div class="stat"><span class="label">Backups</span><span class="value" id="backups">--</span></div>
      <div class="stat"><span class="label">Scrapes</span><span class="value" id="scrapes">--</span></div>
      <div class="stat"><span class="label">Charts</span><span class="value" id="charts">--</span></div>
    </div>
  </div>
  <div class="card full">
    <h2>Chat with ERIS</h2>
    <div class="chat-box" id="chatBox">
      <div class="msg eris">Hola! Soy ERIS. ¿En qué puedo ayudarte?</div>
    </div>
    <div class="input-row">
      <input type="text" id="chatInput" placeholder="Escribe un mensaje..." onkeypress="if(event.key==='Enter')sendChat()">
      <button onclick="sendChat()">Enviar</button>
    </div>
  </div>
  <div class="card">
    <h2>Tools ({tool_count})</h2>
    <div class="tools-grid" id="toolsGrid"></div>
  </div>
  <div class="card">
    <h2>Recent Activity</h2>
    <div id="recentActivity" style="max-height:250px;overflow-y:auto;font-size:13px"></div>
  </div>
  <div class="card">
    <h2>Quick Actions</h2>
    <div style="display:grid;gap:8px">
      <button onclick="quickAction('system_monitor','status')" style="padding:8px;background:#16213e;border:1px solid var(--border);border-radius:6px;color:var(--text);cursor:pointer">System Status</button>
      <button onclick="quickAction('memory_consolidation','status')" style="padding:8px;background:#16213e;border:1px solid var(--border);border-radius:6px;color:var(--text);cursor:pointer">Memory Status</button>
      <button onclick="quickAction('self_awareness','capabilities')" style="padding:8px;background:#16213e;border:1px solid var(--border);border-radius:6px;color:var(--text);cursor:pointer">Capabilities</button>
      <button onclick="quickAction('document_rag','stats')" style="padding:8px;background:#16213e;border:1px solid var(--border);border-radius:6px;color:var(--text);cursor:pointer">RAG Stats</button>
      <button onclick="quickAction('auto_backup','backup')" style="padding:8px;background:var(--accent);border:none;border-radius:6px;color:#fff;cursor:pointer;font-weight:600">Run Backup Now</button>
    </div>
  </div>
</div>
<div class="footer">ERIS v2.0 — Powered by big-pickle | Dashboard v1.0</div>
<script>
const ERIS_TOKEN='__ERIS_TOKEN__';
function updateTime(){document.getElementById('time').textContent=new Date().toLocaleString('es-CO')}
setInterval(updateTime,1000);updateTime();

const tools=["system_monitor","memory_consolidation","document_rag","self_awareness","email_manager","calendar_manager","flow_recorder","screenshot_history","clipboard_manager","multi_user","image_generation","voice_cloning_new","browser_extension","smart_notifications","usage_analytics","skill_marketplace","api_server","federated_learning","file_organizer","data_encryption","code_review","web_scraper","data_viz","i18n","proactive_ia","auto_backup","plugin_marketplace","voice_enhanced","dashboard_web"];
const grid=document.getElementById('toolsGrid');
tools.forEach(t=>{const d=document.createElement('div');d.className='tool-chip';d.textContent=t;grid.appendChild(d)});

function addMsg(text,isUser){
  const box=document.getElementById('chatBox');
  const d=document.createElement('div');d.className='msg '+(isUser?'user':'eris');
  d.textContent=text;box.appendChild(d);box.scrollTop=box.scrollHeight;
}
function sendChat(){
  const input=document.getElementById('chatInput');
  const text=input.value.trim();if(!text)return;
  addMsg(text,true);input.value='';
  addMsg('⏳ Pensando...',false);
  fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json','X-ERIS-Token':ERIS_TOKEN},body:JSON.stringify({message:text})})
    .then(r=>r.json())
    .then(d=>{
      const box=document.getElementById('chatBox');
      if(box.lastChild && box.lastChild.textContent.startsWith('⏳'))box.removeChild(box.lastChild);
      addMsg(d.response||'[sin respuesta]',false);
    })
    .catch(e=>{const box=document.getElementById('chatBox');if(box.lastChild&&box.lastChild.textContent.startsWith('⏳'))box.removeChild(box.lastChild);addMsg('[Error: '+e+']',false);});
}
function quickAction(tool,action){
  addMsg('▶ '+tool+' ('+action+')',true);
  addMsg('⏳ Ejecutando...',false);
  fetch('/api/tool',{method:'POST',headers:{'Content-Type':'application/json','X-ERIS-Token':ERIS_TOKEN},body:JSON.stringify({tool,action})})
    .then(r=>r.json())
    .then(d=>{
      const box=document.getElementById('chatBox');
      if(box.lastChild && box.lastChild.textContent.startsWith('⏳'))box.removeChild(box.lastChild);
      addMsg(d.response||'[sin respuesta]',false);
    })
    .catch(e=>{const box=document.getElementById('chatBox');if(box.lastChild&&box.lastChild.textContent.startsWith('⏳'))box.removeChild(box.lastChild);addMsg('[Error: '+e+']',false);});
}
function refreshStatus(){
  fetch('/api/status').then(r=>r.json()).then(d=>{
    const dot=document.getElementById('statusDot');
    const st=document.getElementById('statusText');
    if(d.status==='ok'){dot.style.background='#4caf50';st.textContent='Online '+d.time;}else{st.textContent='Degraded';}
  }).catch(()=>{});
}
setInterval(refreshStatus,5000);
</script>
</body>
</html>""".replace("{tool_count}", str(29))


def _load_state():
    if _STATE_FILE.exists():
        try:
            return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"server_running": False, "port": 8888, "visits": 0, "chat_history": []}

def _save_state(state):
    _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    _STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def dashboard_web(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = params.get("action", "status").lower()

    if action == "status":
        state = _load_state()
        return (
            f"Dashboard Web Status:\n"
            f"  Server: {'Running' if state.get('server_running') else 'Stopped'}\n"
            f"  Port: {state.get('port', 8888)}\n"
            f"  Visits: {state.get('visits', 0)}"
        )

    elif action == "start":
        port = int(params.get("port", 8888))
        return _start_dashboard(port)

    elif action == "stop":
        state = _load_state()
        state["server_running"] = False
        _save_state(state)
        return "Dashboard stopped."

    elif action == "get_html":
        return DASHBOARD_HTML

    elif action == "save_html":
        out = Path(_BASE) / "data" / "dashboard" / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(DASHBOARD_HTML, encoding="utf-8")
        return f"Dashboard HTML saved to: {out}"

    elif action == "chat":
        message = params.get("message", "")
        if not message:
            return "Requires 'message'."
        state = _load_state()
        state.setdefault("chat_history", []).append({
            "user": message,
            "timestamp": datetime.now().isoformat(),
        })
        state["chat_history"] = state["chat_history"][-50:]
        _save_state(state)
        return f"Message received: {message}"

    elif action == "config":
        state = _load_state()
        port = params.get("port")
        if port:
            state["port"] = int(port)
            _save_state(state)
        return json.dumps(state, indent=2, ensure_ascii=False)

    return "Actions: status, start, stop, get_html, save_html, chat, config"


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_REQUEST_TIMEOUT = 10  # seconds a client may stall while sending a request
_TOKEN: str | None = None
_SERVER = None


def get_dashboard_token() -> str:
    """Per-process secret required by every POST endpoint."""
    global _TOKEN
    if _TOKEN is None:
        import secrets
        _TOKEN = secrets.token_urlsafe(32)
    return _TOKEN


def _load_config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def _bind_host(cfg: dict) -> str:
    """Loopback unless the owner explicitly opens the dashboard (dashboard_host)."""
    return str(cfg.get("dashboard_host") or "127.0.0.1")


def _allowed_hosts(cfg: dict) -> set:
    extra = cfg.get("dashboard_allowed_hosts") or []
    if isinstance(extra, str):
        extra = [h.strip() for h in extra.split(",")]
    return _LOOPBACK_HOSTS | {str(h).lower() for h in extra if h}


def _host_name(host_header: str) -> str:
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _call_agent(message: str) -> str:
    """Send the message to ERIS's real agent engine."""
    try:
        from core.agent_architecture import agent_loop
        result = agent_loop({"action": "run", "goal": message, "max_steps": 4})
        return str(result)[:3000]
    except Exception as e:
        return f"[Dashboard] Error del agente: {e}"


def _call_tool(name: str, action: str) -> str:
    """Run a tool only if the permission gate allows it (fail-closed)."""
    params = {"action": action}
    try:
        from core.permission_gate import get_permission_gate
        perm = get_permission_gate().check(name, params)
    except Exception as e:
        return f"[Dashboard] Permiso denegado para '{name}': gate no disponible ({e})"
    if not perm.allowed:
        return f"[Dashboard] Permiso denegado para '{name}': {perm.reason}"
    try:
        from core.agent_architecture import _run_tool
        return str(_run_tool(name, params, gated=False))[:1500]
    except Exception as e:
        return f"[Dashboard] Error tool {name}: {e}"


def _build_server(port: int, host: str, dashboard_dir: Path, cfg: dict | None = None):
    """Create (bind) the dashboard HTTP server without starting it."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import urlparse
    import secrets

    cfg = cfg if cfg is not None else {}
    allowed_hosts = _allowed_hosts(cfg)
    token = get_dashboard_token()

    class DashboardHandler(BaseHTTPRequestHandler):
        timeout = _REQUEST_TIMEOUT  # socket timeout: a stalled body cannot pin a thread

        def _json(self, data: dict, code: int = 200):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self) -> bool:
            return _host_name(self.headers.get("Host", "")) in allowed_hosts

        def _reject_post(self) -> tuple[int, str] | None:
            """Return (status, error) when the POST must be refused."""
            if not self._host_ok():
                return 403, "forbidden host"
            origin = self.headers.get("Origin")
            if origin and origin.rstrip("/").lower() != f"http://{self.headers.get('Host', '')}".lower():
                return 403, "forbidden origin"
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return 415, "application/json required"
            supplied = self.headers.get("X-ERIS-Token") or ""
            auth = self.headers.get("Authorization") or ""
            if not supplied and auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
            if not secrets.compare_digest(supplied.encode(), token.encode()):
                return 401, "unauthorized"
            return None

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in ("/api/health", "/health"):
                self._json({"status": "ok"})
                return
            if not self._host_ok():
                self._json({"error": "forbidden host"}, 403)
                return
            if parsed.path in ("/api/status", "/status"):
                self._json({"status": "ok", "time": datetime.now().isoformat()})
                return
            page = dashboard_dir / "index.html"
            html = page.read_text(encoding="utf-8") if page.exists() else DASHBOARD_HTML
            body = html.replace("__ERIS_TOKEN__", token).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            parsed = urlparse(self.path)
            rejected = self._reject_post()
            if rejected:
                self._json({"error": rejected[1]}, rejected[0])
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(min(length, 1_000_000)).decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                if not isinstance(data, dict):
                    raise ValueError("object expected")
            except (TimeoutError, OSError):
                self.close_connection = True
                return
            except Exception:
                self._json({"error": "invalid json"}, 400)
                return

            if parsed.path == "/api/chat":
                message = str(data.get("message", ""))
                if not message:
                    self._json({"error": "message required"}, 400)
                    return
                state = _load_state()
                state.setdefault("chat_history", []).append({
                    "user": message, "timestamp": datetime.now().isoformat(),
                })
                state["chat_history"] = state["chat_history"][-50:]
                _save_state(state)
                response = _call_agent(message)
                self._json({"response": response, "timestamp": datetime.now().isoformat()})
                return

            if parsed.path == "/api/tool":
                name = str(data.get("tool", ""))
                action = str(data.get("action", "status"))
                if not name:
                    self._json({"error": "tool required"}, 400)
                    return
                self._json({"response": _call_tool(name, action)})
                return

            self._json({"error": "not found"}, 404)

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((host, port), DashboardHandler)


def _start_dashboard(port):
    global _SERVER
    try:
        if _SERVER is not None:
            return f"Dashboard already running at http://127.0.0.1:{_SERVER.server_address[1]}"
        cfg = _load_config()
        host = _bind_host(cfg)

        dashboard_dir = Path(_BASE) / "data" / "dashboard"
        dashboard_dir.mkdir(parents=True, exist_ok=True)
        (dashboard_dir / "index.html").write_text(DASHBOARD_HTML, encoding="utf-8")

        server = _build_server(port, host, dashboard_dir, cfg)
        _SERVER = server
        threading.Thread(target=server.serve_forever, daemon=True).start()

        state = _load_state()
        state["server_running"] = True
        state["port"] = port
        _save_state(state)

        exposure = "local only" if host in _LOOPBACK_HOSTS else f"bound to {host} (token required)"
        return (
            f"Dashboard started at http://127.0.0.1:{port} ({exposure})\n"
            f"Chat y quick actions conectados al agente real de ERIS."
        )
    except Exception as e:
        return f"Error starting dashboard: {e}"
