"""Multi-user foundation end to end: open mode, first admin, sign-in, roles,
personal API tokens, REST API v1, audit actors, shared-password fallback.

Drives the real ASGI app in-process (no network). Run with pytest, or
directly: python3 tests/test_foundation.py
"""

import json
import os
import sys
import tempfile
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from echowatch.store import Store  # noqa: E402
from echowatch.web import actions  # noqa: E402
from echowatch.workspace import Workspace  # noqa: E402
from test_customer_ops import _app, _request  # noqa: E402


class Client:
    def __init__(self, app):
        self.app, self.cookie = app, ""

    def call(self, method, path, body=b"", headers=None, form=False):
        h = {"host": "testserver", **(headers or {})}
        if self.cookie:
            h["cookie"] = self.cookie
        if form:
            h["content-type"] = "application/x-www-form-urlencoded"
        status, hdrs, data = _request(self.app, method, path, h, body)
        if "set-cookie" in hdrs:
            jar = SimpleCookie(hdrs["set-cookie"])
            if "ew_session" in jar:
                self.cookie = f"ew_session={jar['ew_session'].value}" if jar["ew_session"].value else ""
        return status, hdrs, data

    def login(self, email, password):
        return self.call("POST", "/login", f"email={email}&password={password}&next=/".encode(), form=True)


def _db(tmp):
    db = str(Path(tmp) / "f.db")
    Store(db).close()
    return db


def _api(client, method, path, token=None, body=None):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    if body is not None:
        headers["content-type"] = "application/json"
    status, _, data = client.call(method, path, json.dumps(body).encode() if body is not None else b"", headers)
    return status, json.loads(data or b"{}")


def test_open_mode_then_first_admin_turns_on_sign_in():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        app = _app(db)
        if app is None:
            return
        c = Client(app)
        assert c.call("GET", "/")[0] == 200  # open single-user mode
        assert _api(c, "GET", "/api/v1/me")[1]["via"] == "open"
        status, hdrs, _ = c.call("POST", "/users/save", b"email=ops@example.com&password=correct-horse-1&role=viewer",
                                 form=True)
        assert status == 303 and hdrs["location"].startswith("/login")
        ws = Workspace(db)
        assert ws.accounts().by_email("ops@example.com").role == "admin"  # first account is always admin
        ws.close()
        status, hdrs, _ = c.call("GET", "/")
        assert status == 303 and hdrs["location"].startswith("/login")  # sign-in now required
        assert _api(c, "GET", "/api/v1/me")[0] == 401
        assert c.call("GET", "/healthz")[0] == 200 and c.call("GET", "/api/docs")[0] == 200  # still public
        assert c.login("ops@example.com", "wrong-password-x")[1]["location"].startswith("/login?")
        assert c.login("ops@example.com", "correct-horse-1")[0] == 303 and c.cookie
        status, _, body = c.call("GET", "/settings")
        assert status == 200 and "ops@example.com" in body.decode()


def _team(db):
    ws = Workspace(db)
    acc = ws.accounts()
    acc.create("admin@example.com", "admin-password-1", role="admin")
    acc.create("ed@example.com", "editor-password-1", role="editor")
    acc.create("view@example.com", "viewer-password-1", role="viewer")
    ws.close()


def test_roles_gate_pages_actions_and_backup():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        app = _app(db)
        if app is None:
            return
        viewer, editor, admin = Client(app), Client(app), Client(app)
        viewer.login("view@example.com", "viewer-password-1")
        editor.login("ed@example.com", "editor-password-1")
        admin.login("admin@example.com", "admin-password-1")
        sub_form = b"name=Acme&any_terms=acme"
        status, hdrs, _ = viewer.call("POST", "/subscriptions/save", sub_form,
                                      {"referer": "http://testserver/subscriptions"}, form=True)
        assert status == 303 and "error" in hdrs["location"]
        page = viewer.call("GET", hdrs["location"])[2].decode()
        assert "只读角色不能执行这个操作" in page
        assert editor.call("POST", "/subscriptions/save", sub_form, form=True)[1]["location"].endswith("msg=saved")
        assert editor.call("GET", "/backup.db")[0] == 403
        assert admin.call("GET", "/backup.db")[0] == 200
        assert editor.call("POST", "/users/save", b"email=x@example.com&password=xxxxxxxxxxxx", form=True)[0] == 303
        ws = Workspace(db)
        assert ws.accounts().by_email("x@example.com") is None  # editor may not add people
        log = ws.audit_log(20)
        ws.close()
        assert any(r["actor"] == "ed@example.com" and r["action"] == "subscriptions/save" for r in log)
        assert "密码" not in json.dumps(log, ensure_ascii=False) and "editor-password-1" not in json.dumps(log)


def test_disabling_a_person_ends_sessions_and_tokens():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        app = _app(db)
        if app is None:
            return
        ed = Client(app)
        ed.login("ed@example.com", "editor-password-1")
        ws = Workspace(db)
        acc = ws.accounts()
        user = acc.by_email("ed@example.com")
        plain, _ = acc.create_token(user.id, "bot", scope="write")
        acc.update(user.id, disabled=True)
        ws.close()
        assert ed.call("GET", "/")[0] == 303  # session no longer valid
        assert _api(Client(app), "GET", "/api/v1/me", plain)[0] == 401


def test_token_created_in_the_ui_is_shown_exactly_once():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        app = _app(db)
        if app is None:
            return
        ed = Client(app)
        ed.login("ed@example.com", "editor-password-1")
        status, hdrs, _ = ed.call("POST", "/tokens/create", b"name=agent&scope=write", form=True)
        assert status == 303 and "reveal=" in hdrs["location"]
        first = ed.call("GET", hdrs["location"].split("#")[0])[2].decode()
        token = first.split('class="reveal"')[1].split('<pre class="cfg">')[1].split("<")[0]
        assert token.startswith("ew_")
        assert token not in ed.call("GET", hdrs["location"].split("#")[0])[2].decode()  # gone on reload
        # another person cannot claim someone else's reveal
        nonce = parse_qs(urlsplit(hdrs["location"]).query)["reveal"][0]
        actions.REVEAL[nonce] = (999, "ew_secret", 9e18)
        assert "ew_secret" not in ed.call("GET", f"/settings?reveal={nonce}")[2].decode()
        assert _api(Client(app), "GET", "/api/v1/me", token)[1]["role"] == "editor"


def test_rest_api_v1_roles_and_shapes():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        app = _app(db)
        if app is None:
            return
        ws = Workspace(db)
        acc = ws.accounts()
        ed, adm = acc.by_email("ed@example.com"), acc.by_email("admin@example.com")
        read_tok, _ = acc.create_token(ed.id, "dash", scope="read")
        write_tok, _ = acc.create_token(ed.id, "agent", scope="write")
        admin_tok, _ = acc.create_token(adm.id, "ops", scope="write")
        ws.close()
        c = Client(app)
        status, sub = _api(c, "POST", "/api/v1/subscriptions", write_tok,
                           {"name": "Acme", "any_terms": ["acme"], "exclude_terms": "anvil"})
        assert status == 201 and sub["exclude_terms"] == ["anvil"]
        assert _api(c, "POST", "/api/v1/subscriptions", write_tok, {"name": "Acme", "any_terms": ["x"]})[0] == 409
        assert _api(c, "POST", "/api/v1/subscriptions", read_tok, {"name": "B", "any_terms": ["b"]})[0] == 403
        status, sit = _api(c, "GET", "/api/v1/situation?subscription=Acme&window=24h", read_tok)
        assert status == 200 and sit["verdict"] == "na" and len(sit["receipt"]["digest"]) == 64
        assert _api(c, "GET", "/api/v1/situation?window=1y", read_tok)[0] == 400
        assert _api(c, "GET", "/api/v1/situation?subscription=Nope", read_tok)[0] == 404
        status, page = _api(c, "GET", "/api/v1/mentions?per_page=5", read_tok)
        assert status == 200 and set(page) == {"data", "page", "per_page", "total"}
        assert _api(c, "GET", "/api/v1/mentions?per_page=9999", read_tok)[0] == 400
        status, tri = _api(c, "PATCH", "/api/v1/mentions/hn:42", write_tok, {"status": "todo", "tags": ["vip"]})
        assert status == 200 and tri["status"] == "todo"
        assert _api(c, "PATCH", "/api/v1/mentions/hn:42", write_tok, {"status": "bogus"})[0] == 400
        status, rule = _api(c, "POST", "/api/v1/alerts/rules", write_tok,
                            {"destination": "https://open.feishu.cn/open-apis/bot/v2/hook/x", "secret": "s",
                             "subscription_id": sub["id"], "min_level": "watch"})
        assert status == 201 and rule["channel"] == "feishu" and rule["signed"] and "secret" not in rule
        assert all("secret" not in r for r in _api(c, "GET", "/api/v1/alerts/rules", read_tok)[1]["data"])
        assert _api(c, "GET", "/api/v1/users", write_tok)[0] == 403
        assert _api(c, "GET", "/api/v1/users", admin_tok)[1]["total"] == 3
        assert _api(c, "GET", "/api/v1/nothing", read_tok)[0] == 404
        assert _api(c, "DELETE", "/api/v1/situation", admin_tok)[0] == 405
        status, _, raw = c.call("POST", "/api/v1/subscriptions", b"{not json",
                                {"authorization": f"Bearer {write_tok}", "content-type": "application/json"})
        assert status == 400 and json.loads(raw)["error"]["code"] == "bad_request"
        assert _api(c, "GET", "/api/v1/me", "ew_forged")[0] == 401
        spec = json.loads(c.call("GET", "/api/v1/openapi.json")[2])
        assert spec["openapi"] == "3.1.0" and "/api/v1/situation" in spec["paths"]
        ws = Workspace(db)
        actors = {r["actor"] for r in ws.audit_log(50)}
        ws.close()
        assert "ed@example.com (token)" in actors


def test_shared_password_still_works_next_to_accounts():
    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        os.environ["ECHOWATCH_PASSWORD"] = "shared-secret-1"
        try:
            app = _app(db)
            if app is None:
                return
            c = Client(app)
            assert c.call("POST", "/login", b"email=&password=shared-secret-1&next=/", form=True)[0] == 303
            assert c.call("GET", "/backup.db")[0] == 200  # shared password acts as admin
        finally:
            del os.environ["ECHOWATCH_PASSWORD"]


def test_cli_users_and_tokens():
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        env = {**os.environ, "ECHOWATCH_NEW_PASSWORD": "cli-password-12", "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        run = lambda *a: subprocess.run([sys.executable, "-m", "echowatch.cli", "--db", db, *a],  # noqa: E731
                                        capture_output=True, text=True, env=env)
        r = run("users", "add", "--email", "ops@example.com", "--role", "viewer")
        assert r.returncode == 0 and "(admin)" in r.stdout  # first account is admin
        r = run("tokens", "create", "--email", "ops@example.com", "--name", "ci", "--scope", "read")
        assert r.returncode == 0 and r.stdout.strip().startswith("ew_")
        assert "ci" in run("tokens", "list").stdout
        assert run("users", "set", "--email", "ops@example.com", "--role", "viewer").returncode == 2  # last admin
        assert run("users", "disable", "--email", "nobody@example.com").returncode == 2


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_foundation: {len(tests)}/{len(tests)} PASS")


def test_mcp_http_gate_accepts_personal_tokens():
    import asyncio

    from echowatch import mcp_server

    with tempfile.TemporaryDirectory() as tmp:
        db = _db(tmp)
        _team(db)
        ws = Workspace(db)
        acc = ws.accounts()
        read_tok, _ = acc.create_token(acc.by_email("view@example.com").id, "agent", scope="read")
        ws.close()
        seen = []

        async def inner(scope, receive, send):
            seen.append(mcp_server.MCP_CALLER.get())
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        gate = mcp_server._TokenGate(inner, "", db)

        def call(token):
            out = {}

            async def send(m):
                if m["type"] == "http.response.start":
                    out["status"] = m["status"]

            async def receive():
                return {"type": "http.request", "body": b""}

            scope = {"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())]}
            asyncio.run(gate(scope, receive, send))
            return out["status"]

        assert call("ew_wrong") == 401 and call("") == 401
        assert call(read_tok) == 200 and seen[-1] == ("view@example.com", "viewer")
        reset = mcp_server.MCP_CALLER.set(("view@example.com", "viewer"))
        try:
            assert "read-only" in mcp_server.triage_mention(db, "hn:1", status="todo")["error"]
        finally:
            mcp_server.MCP_CALLER.reset(reset)
