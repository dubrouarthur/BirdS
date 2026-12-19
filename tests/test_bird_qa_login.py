import json

import httpx
import pytest

from scripts.bird_qa_login import ProbeError, qa_session, sandbox_probe


@pytest.mark.parametrize("case", ["ok", "not_qa", "free", "public", "unavailable", "mismatch", "leak",
                                   "conflict", "revocation", "archive"])
def test_sandbox_probe_is_disposable_and_scoped(case):
    env = {"revision": "1", "secret_storage": case != "unavailable", "public_web": {"mode": "ask"}}
    project = "cp_" + "b" * 32
    active = {}
    deleted = []

    def serve(r):
        body = json.loads(r.content or b"{}")
        route = r.url.path
        if route == "/api/auth/me":
            email = "other@example.org" if case == "not_qa" else "member+bird-qa@example.org"
            return httpx.Response(200, json={"account": {"email": email}})
        if route == "/api/health":
            return httpx.Response(200, json={"quota": {"plan": {"id": "free" if case == "free" else "pro"}}})
        assert r.headers.get("x-bird-workspace")
        if route == "/api/session/cloud":
            return httpx.Response(200, json={"private_chat": case != "public", "projects": True})
        assert case not in ("not_qa", "free", "public")
        if route == "/api/code/project/new":
            active.update(project=project, name=body["name"], ref="own")
            return httpx.Response(200, json=active)
        if route == "/api/code/project/list":
            if active and case == "mismatch":
                active.update(name="Someone else")
            rows = [{"project": "cp_" + "a" * 32, "name": "Unrelated", "ref": "other"}]
            return httpx.Response(200, json={"projects": rows + ([active] if active else [])})
        if route == "/api/code/project/delete":
            assert body == {"confirm": True, "ref": "own"} and active
            deleted.append(active.pop("name"))
            active.clear()
            return httpx.Response(200, json={"ok": True, "archive_removed": case != "archive"})
        assert route == "/api/session/environment" and body["project"] == project
        if "revision" in body:
            if body["revision"] != env["revision"]:
                return httpx.Response(200 if case == "conflict" else 409, json={})
            value = body["secrets"]["REPORT"]
            if case == "leak":
                return httpx.Response(200, json={"echo": value})
            if value or case != "revocation":
                env.update(revision="2", public_web={"mode": body["mode"], "hosts": body.get("hosts", [])},
                           variables=list(body["variables"]) if value else [], ports=body["ports"],
                           instructions=body["instructions"], package_access=False,
                           secrets=[{"name": "REPORT", "url": value["url"], "auth": value["auth"]}] if value else [])
        return httpx.Response(200, json=env)

    with httpx.Client(base_url="https://example.org", transport=httpx.MockTransport(serve)) as client:
        if case == "ok":
            sandbox_probe(client)
        else:
            with pytest.raises(ProbeError):
                sandbox_probe(client)
    assert len(deleted) == int(case not in ("not_qa", "free", "public", "mismatch"))


def test_rejects_non_test_address_before_start():
    with pytest.raises(ProbeError, match="dedicated"):
        with qa_session("member@example.org", lambda: pytest.fail()):
            pytest.fail()


@pytest.mark.parametrize("case", ["ok", "expired", "format", "redirect", "mismatch", "insecure", "cross",
                                 "crash", "uncleared", "wrong_path", "unreadable", "timeout", "missing_account"])
def test_account_probe(case):
    history = []
    address = "probe+bird-qa@example.org"
    account = {"email": address}
    closed = False

    def serve(r):
        nonlocal closed
        assert r.url.host == "www.askbird.io"
        op = r.url.path.split("/")[-1]
        history.append(op)
        if op == "start":
            if case == "redirect":
                return httpx.Response(307, headers={"location": "https://example.org/"})
            if case == "timeout":
                raise httpx.ReadTimeout("confidential")
            if case == "unreadable":
                return httpx.Response(200, content=b"broken")
            return httpx.Response(200, json={"ok": True})
        if op == "verify":
            assert json.loads(r.content)["email"] == address
            if case == "expired":
                return httpx.Response(400, json={"detail": "confidential"})
            cookie = "bird_s=example; HttpOnly; Path=" + ("/" if case == "wrong_path" else "/api")
            if case != "insecure":
                cookie += "; Secure"
            return httpx.Response(200, json={"account": account}, headers={"Set-Cookie": cookie})
        if op == "me":
            if closed and case == "missing_account":
                return httpx.Response(200, json={})
            current = None if closed else ({} if case == "mismatch" else account)
            return httpx.Response(200, json={"account": current})
        assert op == "logout"
        closed = True
        headers = {} if case == "uncleared" else {"Set-Cookie": "bird_s=; Max-Age=0; Path=/api"}
        return httpx.Response(200, json={"ok": True}, headers=headers)

    def invoke():
        with qa_session(address, lambda: "x" if case == "format" else "123456",
                        transport=httpx.MockTransport(serve)) as client:
            if case == "cross":
                client.get("https://example.org/api/chat")
            if case == "crash":
                raise ArithmeticError
    if case == "ok":
        invoke()
        assert history == ["start", "verify", "me", "logout", "me"]
    else:
        with pytest.raises(ArithmeticError if case == "crash" else ProbeError) as err:
            invoke()
        assert not any(secret in str(err.value) for secret in (address, "123456", "confidential"))
    assert history.count("start") == 1
    assert closed == (case not in {"format", "redirect", "expired", "unreadable", "timeout"})


def test_real_account_routes_two_independent_sessions_history_and_revocation():
    from fastapi.testclient import TestClient

    from birds.web.workspace import crypto
    from birds.web.workspace.store import MemoryWorkspace
    from scripts.bird_qa_login import ORIGIN
    from tests.test_accounts import make
    from tests.test_workspace_api import KEY, put

    app, _ = make()
    cfg = app.state.workspace
    cfg.enabled, cfg.sync_mode, cfg.account_history = True, "1", True
    cfg.ring, cfg.store = crypto.Keyring.parse(KEY), MemoryWorkspace()
    with TestClient(app, base_url=ORIGIN) as api:
        def serve(req):
            api.cookies.clear()
            return api.send(req, follow_redirects=False)

        def session(which="one"):
            return qa_session(f"test+bird-qa-{which}@example.org", lambda: "123456",
                              transport=httpx.MockTransport(serve))

        with session() as writer:
            me = writer.get("/api/auth/me").json()
            assert me["workspace"]["sync"]["default_on"]
            assert me["workspace"]["sync"]["on"] and not me["workspace"]["memory"]["on"]
            assert put(writer).status_code == 200
            with session() as reader:
                assert reader.get("/api/workspace/convs/c1").json()["conv"]["title"] == "Plan"
            assert writer.get("/api/workspace/convs/c1").status_code == 200
        with session("two") as other:
            assert other.get("/api/workspace/convs/c1").status_code == 404
        with session() as returned:
            assert returned.get("/api/workspace/convs/c1").json()["conv"]["turns"][1]["role"] == "assistant"


def _trial(address, lifetime=900):
    import hashlib
    import time
    return f"{int(time.time()) + lifetime}:{hashlib.sha256(address.encode()).hexdigest()}"


@pytest.mark.parametrize("reason", ["unset", "expired", "too_long", "not_test", "admin", "disabled", "other",
                                    "no_origin", "http", "cross"])
def test_sso_trial_does_not_change_signin_for_visitors_or_admins(reason):
    from fastapi.testclient import TestClient

    from tests.test_sso import BASE, EMAIL, make

    target = EMAIL if reason == "not_test" else "test+bird-qa@example.org"
    env = _trial(target, {"expired": -1, "too_long": 90_000}.get(reason, 300))
    opts = {"admin_emails": (target.upper(),)} if reason == "admin" else {}
    if reason == "disabled":
        opts["auth_email"] = False
    app, fake = make(qa_email_window="" if reason == "unset" else env, **opts)
    with TestClient(app, base_url="http://bird.test" if reason == "http" else BASE) as c:
        assert c.get("/api/health").json()["auth"] == {"email": False, "sso": ["google", "azure"]}
        headers = {} if reason == "no_origin" else {"Origin": "https://example.org" if reason == "cross" else BASE}
        body = {"email": EMAIL if reason == "other" else target}
        for op in ("start", "verify"):
            if op == "verify":
                body["code"] = "b" * 56
            assert c.post("/api/auth/" + op, json=body, headers=headers).status_code in (403, 404)
        assert not fake.calls


@pytest.mark.parametrize("case", ["ok", "other_user", "unconfirmed", "expired", "numeric", "bad", "valid_code", "during", "changed"])
def test_login_requires_auth_service_confirmation_for_the_configured_mailbox_only(case):
    from fake_supabase import FakeSupabase
    from fastapi.testclient import TestClient

    from tests.test_sso import BASE, EMAIL, make

    address = "test+bird-qa@example.org"
    link = "b" * 56

    class TestAuth(FakeSupabase):
        used = False

        def handle(self, request):
            if request.url.path == "/auth/v1/verify":
                body = json.loads(request.content)
                expected = ({"email": address, "token": "123456", "type": "email"} if case == "valid_code"
                            else {"token_hash": link, "type": "email"})
                if self.used or body != expected:
                    return httpx.Response(403, json={"error_code": "otp_expired"})
                self.used = True
                uid = self.add_user(EMAIL) if case == "other_user" else self.user_id(address)
                session = self.session_for(uid)
                if case != "unconfirmed":
                    session["user"]["email_confirmed_at"] = "2026-01-03T00:00:00Z"
                    self.users[uid].update(email_confirmed_at=session["user"]["email_confirmed_at"])
                if case == "during":
                    app.state.sso.mail_trial = (0, *app.state.sso.mail_trial[1:])
                if case == "changed":
                    self.users[uid]["email"] = EMAIL
                return httpx.Response(200, json=session)
            return super().handle(request)

    app, fake = make(TestAuth(), qa_email_window=_trial(address))
    with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as c:
        assert c.post("/api/auth/start", json={"email": address}).status_code == 200
        if case == "expired":
            app.state.sso.mail_trial = (0, *app.state.sso.mail_trial[1:])
        body = {"email": address, "code": {"bad": "z"*56, "numeric": "000000", "valid_code": "123456"}.get(case, link)}
        reply = c.post("/api/auth/verify", json=body)
        if case in {"ok", "valid_code"}:
            assert reply.status_code == 200 and reply.json()["account"]["email"] == address
            import time
            value = c.cookies["bird_s"]
            now = time.time()
            account = app.state.accounts
            assert account.unseal(value, now)["trial"] is True
            assert "rt" not in account.unseal(value, now)
            assert 0 < account.unseal(value, now)["exp"] - now <= 900
            assert account.resolve(value, now + 1000) == (None, "")
            assert c.get("/api/auth/me").json()["account"]["email"] == address
            assert c.get("/api/admin/users").status_code in (401, 404)
            assert c.post("/api/auth/logout", json={}).status_code == 200
            assert c.post("/api/auth/verify", json=body).status_code == 400
        else:
            assert reply.status_code in (400, 404)
        assert "bird_s" not in c.cookies and not fake.access


@pytest.mark.parametrize("case", ["ok", "wrong", "unconfirmed", "other_user", "closed", "expired", "ordinary",
                                  "admin", "email_on", "cross", "http", "during"])
def test_password_for_the_test_mailbox_only_inside_the_timed_window(case):
    """The timed window also takes a password checked by the auth service, with the same 20-minute session."""
    import time

    from fake_supabase import FakeSupabase
    from fastapi.testclient import TestClient

    from tests.test_sso import BASE, EMAIL, make

    address = "test+bird-qa@example.org"
    secret = "a synthetic password"
    seen = []

    class TestAuth(FakeSupabase):
        def handle(self, request):
            if request.url.path == "/auth/v1/token" and request.url.query == b"grant_type=password":
                body = json.loads(request.content)
                seen.append(body["email"])
                if body != {"email": address, "password": secret}:
                    return httpx.Response(400, json={"error_code": "invalid_credentials"})
                uid = self.user_id(address) or self.add_user(address)
                session = self.session_for(uid)
                if case != "unconfirmed":
                    session["user"]["email_confirmed_at"] = "2026-01-03T00:00:00Z"
                    self.users[uid].update(email_confirmed_at=session["user"]["email_confirmed_at"])
                if case == "other_user":
                    self.users[uid]["email"] = EMAIL
                if case == "during":
                    app.state.sso.mail_trial = (0, *app.state.sso.mail_trial[1:])
                return httpx.Response(200, json=session)
            return super().handle(request)

    opts = {"qa_email_window": "" if case == "closed" else _trial(address, -1 if case == "expired" else 300)}
    if case == "admin":
        opts["admin_emails"] = (address,)
    if case == "email_on":
        opts["auth_email"] = True
    app, fake = make(TestAuth(), **opts)
    origin = "https://example.org" if case == "cross" else BASE
    with TestClient(app, base_url="http://bird.test" if case == "http" else BASE, headers={"Origin": origin}) as c:
        body = {"email": EMAIL if case == "ordinary" else address, "password": "no" if case == "wrong" else secret}
        reply = c.post("/api/auth/qa/password", json=body)
        if case == "ok":
            assert reply.status_code == 200 and reply.json()["account"]["email"] == address
            now = time.time()
            sealed = app.state.accounts.unseal(c.cookies["bird_s"], now)
            assert sealed["trial"] is True and "rt" not in sealed and 0 < sealed["exp"] - now <= 1200
            assert app.state.accounts.resolve(c.cookies["bird_s"], now + 1300) == (None, "")
            assert c.get("/api/admin/users").status_code in (401, 404)
            assert c.post("/api/auth/logout", json={}).status_code == 200
        else:
            assert reply.status_code in ((401,) if case in {"wrong", "unconfirmed", "other_user", "during"} else (403, 404))
            assert secret not in reply.text
            if case in {"closed", "expired", "ordinary", "admin", "email_on", "cross", "http"}:
                assert not seen  # the auth service is never asked outside the window or for another mailbox
        if case != "ok":
            assert "bird_s" not in c.cookies


@pytest.mark.parametrize("case", ["ok", "mismatch", "expired", "rejected", "empty", "large", "mixed", "other", "redirect", "error"])
def test_operator_password_client_keeps_identity_and_never_resends(case):
    email = "test+bird-qa@example.org"
    address = "other@example.org" if case == "other" else email
    secret = {"large": "x" * 513, "empty": ""}.get(case, "  test-only non-secret  ")
    calls = []

    def serve(r):
        calls.append(r.url.path)
        assert r.url.host == "www.askbird.io"
        if r.url.path == "/api/auth/qa/password":
            assert r.method == "POST"
            assert json.loads(r.content) == {"email": email, "password": secret}
            if case in {"expired", "rejected", "redirect"}:
                return httpx.Response({"expired": 404, "rejected": 401, "redirect": 307}[case],
                                      headers={"location": "https://example.org/"}, json={"detail": secret})
            cookie = "bird_s=example; HttpOnly; Secure; Path=/api"
            return httpx.Response(200, json={"account": {"email": email}}, headers={"Set-Cookie": cookie})
        if r.url.path == "/api/auth/logout":
            return httpx.Response(200, json={"ok": True}, headers={"Set-Cookie": "bird_s=; Max-Age=0; Path=/api"})
        assert r.url.path == "/api/auth/me"
        account = {"email": "other@example.org" if case == "mismatch" else email}
        return httpx.Response(200, json={"account": account if "bird_s" in r.headers.get("cookie", "") else None})

    def enter():
        with qa_session(address, lambda: secret, transport=httpx.MockTransport(serve),
                        password=True, already_sent=case == "mixed"):
            if case == "error":
                raise ArithmeticError
            assert case == "ok"

    if case == "ok":
        enter()
    else:
        with pytest.raises(ArithmeticError if case == "error" else ProbeError) as err:
            enter()
        if secret:
            assert secret not in str(err.value)
    if case in {"empty", "large", "mixed", "other"}:
        assert calls == []
    elif case in {"expired", "rejected", "redirect"}:
        assert calls == ["/api/auth/qa/password"]
    else:
        assert calls[:3] == ["/api/auth/qa/password", "/api/auth/me", "/api/auth/logout"]
        if case != "mismatch":
            assert calls[3:] == ["/api/auth/me"]


def test_hidden_input_fails_closed(monkeypatch):
    import warnings

    from scripts import bird_qa_login as cli

    def insecure(_):
        warnings.warn("unsafe echo", cli.getpass.GetPassWarning, stacklevel=2)
        pytest.fail("unmasked prompt reached")

    monkeypatch.setattr(cli.getpass, "getpass", insecure)
    with pytest.raises(ProbeError, match="secure interactive"):
        cli._masked("password")


@pytest.mark.parametrize("flag", ["--password", "--password=", "--pass="])
def test_bad_password_arguments_are_not_echoed(flag, capsys):
    from scripts import bird_qa_login as cli

    parser = cli._QAParser(allow_abbrev=False)
    parser.add_argument("--password", action="store_true")
    value = "synthetic-only"
    with pytest.raises(SystemExit) as exc:
        parser.parse_args([flag, value] if flag == "--password" else [flag + value])
    assert exc.value.code == 2
    assert value not in capsys.readouterr().err
