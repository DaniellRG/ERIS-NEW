"""Her little web servers answer only this PC, and what acts asks for the token."""
import http.client
import re
import socket

import pytest

from core.security import local_web


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ask(port, path="/", method="GET", **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
    answer = c.getresponse()
    return answer.status, answer.read().decode("utf-8", "replace"), answer


def test_names_and_origins():
    for good in ("127.0.0.1:80", "localhost", "[::1]:5"):
        assert local_web.host_ok(good)
    for bad in (None, "", "evil.com", "127.0.0.1.evil.com", "192.168.1.5:80", "localhost@evil.com", "["):
        assert not local_web.host_ok(bad)
    assert local_web.origin_ok(None, "localhost:1") and local_web.origin_ok("http://localhost:1", "localhost:1")
    for bad in ("null", "http://evil.com", "http://localhost:2", "https://localhost:1"):
        assert not local_web.origin_ok(bad, "localhost:1")
    assert not local_web.same_token("", "") and not local_web.same_token(None, "a") and local_web.same_token("a", "a")


# ── the page she serves (web_designer) ──

@pytest.fixture
def page(tmp_path, monkeypatch):
    from actions import web_designer as wd
    monkeypatch.setattr(wd, "_SERVERS", {})
    folder = tmp_path / "web"
    (folder / "sub").mkdir(parents=True)
    (folder / "index.html").write_text("hola", encoding="utf-8")
    (folder / ".env").write_text("KEY", encoding="utf-8")
    (folder / "sub" / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("KEY", encoding="utf-8")
    port = free_port()
    said = wd.web_designer({"action": "serve", "folder": str(folder), "port": port})
    yield wd, port, said
    wd._stop_servers()


def test_the_page_is_only_for_this_pc(page):
    wd, port, said = page
    assert wd._SERVERS[port].server_address[0] == "127.0.0.1" and "Solo lo ve esta PC" in said
    assert ask(port)[:2] == (200, "hola") and ask(port, "/sub/a.txt")[0] == 200
    for path in ("/sub/", "/.env", "/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt"):
        status, body, _ = ask(port, path)
        assert status in (301, 404) and "KEY" not in body and "a.txt" not in body, path  # 301: the folder, whose list is a 404
    assert ask(port, Host="evil.com")[0] == 404


def test_the_house_sees_it_only_when_he_asks(tmp_path, monkeypatch):
    import http.server
    from actions import web_designer as wd
    monkeypatch.setattr(wd, "_SERVERS", {})
    asked = []

    class Fake:  # never a real port open to the network in a test
        def __init__(self, address, handler):
            asked.append(address)
            self.serve_forever = self.shutdown = self.server_close = lambda: None
    monkeypatch.setattr(http.server, "ThreadingHTTPServer", Fake)
    wd._serve(tmp_path, 1, lan=True)
    wd.web_designer({"action": "serve", "folder": str(tmp_path), "port": 2})
    assert asked == [("0.0.0.0", 1), ("127.0.0.1", 2)]


def test_a_folder_with_more_than_a_page_is_refused(monkeypatch):
    from pathlib import Path
    from actions import web_designer as wd
    monkeypatch.setattr(wd, "_SERVERS", {})
    repo = Path(wd.__file__).resolve().parent.parent
    for folder in (Path.home(), Path.home().parent, repo, repo / "config", repo / "data", Path(repo.anchor)):
        assert "más que una página" in wd._serve(folder, free_port()), folder
    assert wd._SERVERS == {}


# ── the numbers of the PC (dashboard_server) ──

def test_the_dashboard_is_only_for_this_pc(monkeypatch):
    from actions import dashboard_server as d
    monkeypatch.setattr(d, "DASHBOARD_PORT", free_port())
    monkeypatch.setattr(d, "_server", None)
    monkeypatch.setattr(d, "_get_stats", lambda: {"top": []})
    d.start_dashboard()
    try:
        assert d._server.server_address[0] == "127.0.0.1"
        status, _, answer = ask(d.DASHBOARD_PORT, "/api/stats")
        assert status == 200 and answer.getheader("Access-Control-Allow-Origin") is None
        assert ask(d.DASHBOARD_PORT, "/api/stats", Host="evil.com")[0] == 403
    finally:
        d.stop_dashboard()
    assert "innerHTML" not in d.DASHBOARD_HTML


# ── the work that arrives by web (web_jobs) ──

@pytest.fixture
def jobs(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    from actions import web_jobs as w
    monkeypatch.setattr(w, "JOBS_FILE", tmp_path / "jobs.json")
    return w


def test_work_is_taken_only_from_the_owner(jobs):
    web = jobs.app.test_client()
    form = {"name": "borrar todo", "details": "x"}
    assert web.post("/api/submit", data=form).status_code == 401
    assert web.get("/api/jobs").status_code == web.get("/").status_code == web.get("/?t=mal").status_code == 401
    assert not jobs.JOBS_FILE.exists()
    opened = web.get(f"/?t={jobs._TOKEN}")
    assert opened.status_code == 302 and "HttpOnly" in opened.headers["Set-Cookie"] and "SameSite=Strict" in opened.headers["Set-Cookie"]
    assert web.get("/").status_code == 200
    # Another page of the same browser, with his cookie.
    assert web.post("/api/submit", data=form, headers={"Origin": "http://evil.com"}).status_code == 403
    assert web.get("/api/jobs", headers={"Host": "evil.com"}).status_code == 403
    assert web.post("/api/submit", data=form, headers={"Origin": "http://localhost"}).status_code == 200
    assert web.get("/api/jobs/next").status_code == 405  # reading never takes a job away
    assert "borrar todo" in jobs.JOBS_FILE.read_text(encoding="utf-8")


def test_her_answer_has_the_address_with_the_key(jobs, monkeypatch):
    monkeypatch.setattr(jobs.threading, "Thread", lambda target, kwargs, daemon: type("T", (), {"start": lambda self: asked.append(kwargs)})())
    asked = []
    said = jobs.web_jobs({"action": "start", "port": 5999})
    assert asked[0]["host"] == "127.0.0.1" and f"http://127.0.0.1:5999/?t={jobs._TOKEN}" in said


def test_nothing_else_listens_to_everyone():
    from pathlib import Path
    repo = Path(__file__).resolve().parent.parent
    for name in ("next", "react", "vue", "angular"):
        assert "0.0.0.0" not in (repo / "actions" / f"{name}_designer.py").read_text(encoding="utf-8")
    for name in ("docker-compose.yml", "deploy/docker-compose.yml"):
        ports = re.findall(r'- "([\d.:]+:\d+)"', (repo / name).read_text(encoding="utf-8"))
        assert ports and all(p.startswith("127.0.0.1:") for p in ports), name
    server = (repo / "main_server.py").read_text(encoding="utf-8")
    assert "origins=[None]" in server and "0.0.0.0" not in server
