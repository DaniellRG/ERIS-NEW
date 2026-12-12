"""Security contract of the web dashboard (actions/dashboard_web.py).

Covers S1 of odd/tasks/eris-agent-runtime.md: loopback bind by default,
token-protected POST endpoints, JSON-only bodies, Origin/Host checks
(CSRF + DNS rebinding) and permission-gated tool execution.
"""
import http.client
import json
import threading

import pytest

import actions.dashboard_web as dw


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(dw, "_STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(dw, "_call_agent", lambda message: f"echo:{message}")
    monkeypatch.setattr(dw, "_call_tool", lambda name, action: f"tool:{name}:{action}")
    srv = dw._build_server(0, "127.0.0.1", tmp_path)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _post(srv, path, body, headers=None):
    port = srv.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    base = {"Host": f"127.0.0.1:{port}"}
    base.update(headers or {})
    conn.request("POST", path, body=body, headers=base)
    resp = conn.getresponse()
    data = resp.read().decode("utf-8")
    conn.close()
    return resp.status, data


def _auth_headers():
    return {"Content-Type": "application/json", "X-ERIS-Token": dw.get_dashboard_token()}


def test_default_bind_is_loopback():
    assert dw._bind_host({}) == "127.0.0.1"


def test_bind_host_can_be_opened_explicitly():
    assert dw._bind_host({"dashboard_host": "0.0.0.0"}) == "0.0.0.0"


def test_post_without_token_is_rejected(server):
    status, _ = _post(server, "/api/chat", json.dumps({"message": "hola"}),
                      {"Content-Type": "application/json"})
    assert status == 401


def test_post_with_wrong_token_is_rejected(server):
    status, _ = _post(server, "/api/tool", json.dumps({"tool": "x"}),
                      {"Content-Type": "application/json", "X-ERIS-Token": "nope"})
    assert status == 401


def test_bearer_token_is_accepted(server):
    status, data = _post(server, "/api/chat", json.dumps({"message": "hola"}),
                         {"Content-Type": "application/json",
                          "Authorization": f"Bearer {dw.get_dashboard_token()}"})
    assert status == 200
    assert json.loads(data)["response"] == "echo:hola"


def test_non_json_body_is_rejected(server):
    headers = _auth_headers()
    headers["Content-Type"] = "text/plain"
    status, _ = _post(server, "/api/chat", json.dumps({"message": "hola"}), headers)
    assert status == 415


def test_foreign_origin_is_rejected(server):
    headers = _auth_headers()
    headers["Origin"] = "https://evil.example"
    status, _ = _post(server, "/api/chat", json.dumps({"message": "hola"}), headers)
    assert status == 403


def test_foreign_host_is_rejected(server):
    headers = _auth_headers()
    headers["Host"] = "evil.example:8888"
    status, _ = _post(server, "/api/chat", json.dumps({"message": "hola"}), headers)
    assert status == 403


def test_authorized_same_origin_chat_and_tool_work(server):
    port = server.server_address[1]
    headers = _auth_headers()
    headers["Origin"] = f"http://127.0.0.1:{port}"
    status, data = _post(server, "/api/chat", json.dumps({"message": "hola"}), headers)
    assert status == 200 and json.loads(data)["response"] == "echo:hola"
    status, data = _post(server, "/api/tool", json.dumps({"tool": "t", "action": "status"}), headers)
    assert status == 200 and json.loads(data)["response"] == "tool:t:status"


def test_served_page_embeds_token_and_health_stays_open(server):
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/")
    resp = conn.getresponse()
    html = resp.read().decode("utf-8")
    assert resp.status == 200
    assert dw.get_dashboard_token() in html
    conn.request("GET", "/health")
    resp = conn.getresponse()
    assert resp.status == 200 and json.loads(resp.read())["status"] == "ok"
    conn.close()


class _Gate:
    def __init__(self, allowed):
        self.allowed = allowed
        self.calls = []

    def check(self, name, params):
        self.calls.append((name, params))
        return type("R", (), {"allowed": self.allowed, "reason": "denied_by_user"})()


def test_call_tool_is_denied_by_permission_gate(monkeypatch):
    import core.permission_gate as pg
    import core.agent_architecture as aa
    gate = _Gate(False)
    ran = []
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, **kw: ran.append(name) or "ran")
    out = dw._call_tool("terminal_agent", "run")
    assert gate.calls == [("terminal_agent", {"action": "run"})]
    assert ran == []
    assert "denegado" in out.lower()


def test_call_tool_runs_when_gate_allows(monkeypatch):
    import core.permission_gate as pg
    import core.agent_architecture as aa
    monkeypatch.setattr(pg, "get_permission_gate", lambda: _Gate(True))
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, **kw: f"ran:{name}:{args['action']}:{kw}")
    # gated=False: the dashboard already asked the gate, no second prompt
    assert dw._call_tool("system_monitor", "status") == "ran:system_monitor:status:{'gated': False}"


def test_stalled_body_times_out_instead_of_hanging(server):
    """Authenticated POST announcing a huge body must not pin the handler forever."""
    import socket
    import time
    port = server.server_address[1]
    token = dw.get_dashboard_token()
    raw = (f"POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
           f"Content-Type: application/json\r\nX-ERIS-Token: {token}\r\n"
           f"Content-Length: 99999999999\r\n\r\n{{")
    sock = socket.create_connection(("127.0.0.1", port), timeout=30)
    sock.sendall(raw.encode())
    start = time.monotonic()
    try:
        sock.recv(1024)  # server closes or answers once its read times out
    except OSError:
        pass
    sock.close()
    assert time.monotonic() - start < dw._REQUEST_TIMEOUT + 5
