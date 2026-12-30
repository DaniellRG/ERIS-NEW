"""MCP goes through the central permission gate and never runs tools
anonymously (S2 of odd/tasks/eris-permission-boundary.md)."""
import json
import random
import time
import urllib.error
import urllib.request

import pytest

import core.mcp_server as mcp


class _Gate:
    def __init__(self, allowed=True, boom=False):
        self.allowed, self.boom, self.calls = allowed, boom, []

    def check(self, name, params):
        self.calls.append(name)
        if self.boom:
            raise RuntimeError("gate down")
        return type("R", (), {"allowed": self.allowed, "reason": "deny_autonomous: riesgo high"})()


@pytest.fixture
def tool(monkeypatch):
    ran = []

    def fake_tool(parameters=None):
        ran.append(parameters)
        return "done"

    import core.tool_registry as tr
    monkeypatch.setattr(tr, "get_tool", lambda name: fake_tool)
    monkeypatch.setattr(tr, "get_tool_fn", lambda name: fake_tool, raising=False)
    return ran


def _use_gate(monkeypatch, gate):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)


def _call(name="delete", args=None):
    resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": name, "arguments": args or {"path": "x"}}})
    return resp["result"]["content"][0]["text"]


def test_jsonrpc_call_is_denied_by_the_gate(monkeypatch, tool):
    gate = _Gate(allowed=False)
    _use_gate(monkeypatch, gate)
    text = _call()
    assert "DENEGADO" in text
    assert gate.calls == ["delete"]
    assert tool == []


def test_jsonrpc_call_runs_when_the_gate_allows(monkeypatch, tool):
    _use_gate(monkeypatch, _Gate(allowed=True))
    assert _call() == "done"
    assert tool == [{"path": "x"}]


def test_gate_failure_is_fail_closed(monkeypatch, tool):
    _use_gate(monkeypatch, _Gate(boom=True))
    assert "DENEGADO" in _call()
    assert tool == []


def test_mcp_server_tool_call_action_is_gated(monkeypatch, tool):
    _use_gate(monkeypatch, _Gate(allowed=False))
    out = mcp.mcp_server_tool({"action": "call", "tool_name": "delete",
                               "tool_args": json.dumps({"path": "x"})})
    assert "DENEGADO" in out
    assert tool == []


# ── HTTP transport ───────────────────────────────────────────────────────────

@pytest.fixture
def server(request):
    token = getattr(request, "param", "")
    port = random.randint(19000, 19999)
    srv = mcp.run_http_server(host="127.0.0.1", port=port, token=token)
    time.sleep(0.2)
    yield port
    srv.shutdown()


def _post(port, payload, token=None, content_type="application/json"):
    headers = {"Content-Type": content_type}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"http://127.0.0.1:{port}/mcp",
                                 data=json.dumps(payload).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
         "params": {"name": "calculator", "arguments": {}}}


def test_no_token_refuses_tools_call(server, tool, monkeypatch):
    _use_gate(monkeypatch, _Gate(allowed=True))
    status, _ = _post(server, _CALL)
    assert status == 401
    assert tool == []


def test_no_token_refuses_tools_call_sent_as_text_plain(server, tool, monkeypatch):
    """A web page can send a text/plain POST without a CORS preflight."""
    _use_gate(monkeypatch, _Gate(allowed=True))
    status, _ = _post(server, _CALL, content_type="text/plain")
    assert status == 401
    assert tool == []


def test_no_token_still_lists_tools(server):
    status, resp = _post(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert status == 200
    assert resp["result"]["tools"]


@pytest.mark.parametrize("server", ["s3cret"], indirect=True)
def test_with_token_wrong_or_missing_token_is_401(server):
    assert _post(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[0] == 401
    assert _post(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token="nope")[0] == 401


@pytest.mark.parametrize("server", ["s3cret"], indirect=True)
def test_a_refused_request_always_gets_its_answer(server):
    # Windows resets a connection closed with unread data: the client saw an abort, not the 401
    big = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"x": "y" * 300_000}}
    assert [_post(server, big, token="nope")[0] for _ in range(8)] == [401] * 8


@pytest.mark.parametrize("server", ["s3cret"], indirect=True)
def test_with_token_call_goes_through_the_gate(server, tool, monkeypatch):
    gate = _Gate(allowed=False)
    _use_gate(monkeypatch, gate)
    status, resp = _post(server, _CALL, token="s3cret")
    assert status == 200
    assert "DENEGADO" in resp["result"]["content"][0]["text"]
    assert gate.calls == ["calculator"]
    assert tool == []
