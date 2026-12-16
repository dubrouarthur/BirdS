"""Free accounts (birds/web/accounts.py, docs/QUOTAS.md § Comptes gratuits): sign-in by an emailed code through
Bird's server, the session cookie, the day's use per person in the database, refresh, revocation, sign-out,
deletion, and the soft sign-up wall's numbers. A fake Supabase in memory (tests/fake_supabase.py): no network."""

from __future__ import annotations

import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness.llm import EndpointError
from birds.web import accounts as A
from birds.web import quota as Q
from birds.web.server import create_app
from birds.web.settings import Settings

KEY = b"k" * 32
NOON = datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("Europe/Paris")).timestamp()
MSG = {"messages": [{"role": "user", "content": "bonjour"}]}
EMAIL = "camille@example.org"


class Model:
    kind, model, tools = "completions", "fake-4b", []

    def run(self, request, ctx) -> None:
        text = request.messages[-1]["content"]
        if "panne" in text:
            raise EndpointError("waking", "the endpoint is waking up")
        if "équipe" in text and request.agent != "off":
            ctx.emit({"type": "agent_start", "run": "r1", "plan": []})
        ctx.emit({"type": "answer", "content": "ok", "sources": [], "files": [], "draft_email": None})


def make(fake: FakeSupabase | None = None, **kw):
    fake = fake or FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, anon_daily_messages=2,
                anon_daily_agent=1, supabase_url=URL, supabase_secret_key=SECRET,
                supabase_publishable_key=PUBLISHABLE, user_daily_messages=3, user_daily_agent=1)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts), server_backend=Model())
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    app.state.quota_clock = lambda: NOON
    app.state.quota_shared = None  # the anonymous shared counter (bird_quota) is tested in test_quota_api.py
    return app, fake


def events(r) -> list[dict]:
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def sign_in(c: TestClient, email: str = EMAIL, code: str = "123456"):
    assert c.post("/api/auth/start", json={"email": email}).json() == {"ok": True}
    return c.post("/api/auth/verify", json={"email": email, "code": code})


# ---------------------------------------------------------------- pure parts


def test_clean_email_and_code():
    assert A.clean_email("  Camille@Example.ORG ") == "camille@example.org"
    for bad in ("", "camille", "a@b", "a b@c.fr", "x@-bad.fr", "a@b.c\nd@e.fr", "@example.org", "a" * 250 + "@ex.org"):
        assert A.clean_email(bad) is None, bad
    assert A.clean_code(" 123 456 ") == "123456" and A.clean_code("123-456") == "123456"
    assert A.clean_code("12345") is None and A.clean_code("abcdef") is None and A.clean_code(None) is None


def test_settings_and_tiers():
    s = Settings.from_env({"VERCEL": "1"})
    assert (s.anon_daily_messages, s.anon_daily_agent) == (2, 2)  # the legacy unit: 0.02 credit a day, 2 missions at most
    assert (s.user_daily_messages, s.user_daily_agent, s.accounts) == (100, 10, True)
    s = Settings.from_env({"BIRD_USER_DAILY_MESSAGES": "250", "BIRD_USER_DAILY_AGENT": "x", "BIRD_ACCOUNTS": "0",
                           "BIRD_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_x"})  # fmt: skip
    assert (s.user_daily_messages, s.user_daily_agent, s.accounts) == (250, 10, False)
    assert s.supabase_publishable_key == "sb_publishable_x" and "sb_secret" not in repr(s)
    acc = A.Accounts(Settings(signing_secret=KEY, signing="configured", user_daily_messages=100), None)
    assert acc.enabled is False  # no Supabase: nothing is offered
    free = acc.policy(A.Member("u", "e", "free"))
    assert (free.messages, free.agent, free.tier, free.ip_factor, free.warn_at) == (100, 10, "free", 0, 5)
    assert acc.policy(A.Member("u", "e", "pro")).messages == 1000
    assert acc.policy(A.Member("u", "e", "mystery")).messages == 100  # an unknown tier counts as free
    assert A.Accounts(Settings(signing_secret=KEY, user_daily_messages=0, user_daily_agent=0), None).policy(
        A.Member("u", "e")) is None  # fmt: skip


def test_off_without_supabase_or_with_an_unstable_key():
    for kw in ({"supabase_url": None}, {"signing": "ephemeral"}, {"accounts": False}):
        app, _ = make(**kw)
        with TestClient(app) as c:
            assert c.get("/api/health").json()["accounts"] is False
            assert c.get("/api/auth/me").json() == {"enabled": False, "account": None, "offer": None}
            r = c.post("/api/auth/start", json={"email": EMAIL})
            assert r.status_code == 404  # the app's own 404 (« not_found »)


# ---------------------------------------------------------------- sign-in


def test_sign_in_with_an_emailed_code_sets_a_strict_session_cookie():
    app, fake = make()
    with TestClient(app, base_url="https://bird.test") as c:
        assert c.get("/api/health").json()["accounts"] is True
        me = c.get("/api/auth/me").json()
        assert me == {"enabled": True, "account": None, "quota": None, "offer": {"messages": 3, "agent": 1}}
        r = sign_in(c)
        assert r.status_code == 200
        assert r.json()["account"] == {"email": EMAIL, "tier": "free", "name": "", "provider": "email"}
        assert r.json()["quota"]["messages"] == {"limit": 3, "remaining": 3} and r.json()["quota"]["tier"] == "free"
        cookie = r.headers["set-cookie"]
        assert cookie.startswith("bird_s=")
        for attr in ("HttpOnly", "SameSite=Lax", "Path=/api", "Secure", f"Max-Age={int(A.SESSION_TTL)}"):
            assert attr in cookie
        assert fake.profiles[fake.user_id(EMAIL)]["tier"] == "free"  # the profile row is made at the first sign-in
        me = c.get("/api/auth/me").json()
        assert me["account"] == {"email": EMAIL, "tier": "free", "name": "", "provider": "email"} and me["quota"]["messages"]["remaining"] == 3
        assert "token" not in json.dumps(me) and "uid" not in json.dumps(me)
        # Auth calls carry the publishable key; the SQL functions the secret one
        keys = {(path.split("?")[0], h["apikey"]) for _, path, h in fake.calls}
        assert ("/auth/v1/otp", PUBLISHABLE) in keys and ("/rest/v1/rpc/bird_member", SECRET) in keys


BOOT = {"X-Bird-Boot": "chat"}


def chat_app():
    from birds.web.workspace import crypto
    from birds.web.workspace.store import MemoryWorkspace
    from tests.test_workspace_api import KEY as RING

    app, fake = make(sync_mode="1")
    cfg = app.state.workspace
    cfg.store, cfg.ring = MemoryWorkspace(), crypto.Keyring.parse(RING)
    assert cfg.account_history
    return app, fake, cfg


@pytest.mark.parametrize("consent", [None, {"history": True}, {"sync": True}])
def test_chat_boot_reads_the_profile_once_and_only_returns_the_authorized_index(consent, monkeypatch):
    from tests.test_workspace_api import put

    app, fake, cfg = chat_app()
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        if consent:
            assert c.post("/api/workspace/consent", json=consent).status_code == 200
        assert put(c).status_code == 200
        regular = c.get("/api/auth/me").json()
        assert "health" not in regular and "history" not in regular
        public = c.get("/api/health", headers=BOOT).json()
        assert "account" not in public and "history" not in public and "Plan secret" not in json.dumps(public)
        expected = c.get("/api/workspace/changes?since=0&limit=200").json()
        cfg.store.calls.clear()
        fake.calls.clear()
        reads = []
        service = app.state.accounts
        for key in ("resolve", "usage"):
            original = getattr(service, key)

            def counted(*args, fn=original, name=key, **kwargs):
                reads.append(name)
                return fn(*args, **kwargs)

            monkeypatch.setattr(service, key, counted)
        r = c.get("/api/auth/me", headers=BOOT)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        assert reads == ["resolve", "usage"]
        assert sum(path.endswith("/bird_member") for _, path, _ in fake.calls) == 1
        assert cfg.store.calls == [("state", {}), ("changes", {"since": 0, "limit": 200})]
        data = r.json()
        assert data.pop("history") == expected and "Plan secret" in r.text and "question 1" not in r.text
        health = data.pop("health")
        assert health.keys() == public.keys() and health["quota"] == data["quota"]
        assert data == regular and data["account"]["email"] == EMAIL


def test_chat_boot_guards_origin_owner_and_per_account_read_limit(monkeypatch):
    app, _, cfg = chat_app()
    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        for header in ({"Origin": "https://evil.test"}, {"Sec-Fetch-Site": "same-site"}):
            assert c.get("/api/auth/me", headers={**BOOT, **header}).status_code == 403
        assert c.get("/api/auth/me", headers={**BOOT, "X-Bird-Workspace": "stale"}).status_code == 412
        monkeypatch.setattr(A.Window, "allow", lambda self, key: False)
        assert c.get("/api/auth/me", headers=BOOT).status_code == 429
        assert not any(op == "changes" for op, _ in cfg.store.calls)


@pytest.mark.parametrize("mode", ["guest", "declined", "history_off", "deferred", "unavailable", "owner"])
def test_chat_boot_without_consent_or_access_never_reads_conversations(mode):
    app, _, cfg = chat_app()
    with TestClient(app) as c:
        if mode != "guest":
            assert sign_in(c).status_code == 200
        if mode in ("declined", "history_off", "deferred"):
            decision = {"history": False} if mode == "history_off" else {"sync": "later" if mode == "deferred" else False}
            assert c.post("/api/workspace/consent", json=decision).status_code == 200
        if mode == "unavailable":
            cfg.ring = None
        if mode == "owner":
            cfg.sync_mode = "owner"
        cfg.store.calls.clear()
        data = c.get("/api/auth/me", headers=BOOT).json()
        assert "history" not in data and data["health"]["accounts"]
        assert not any(op == "changes" for op, _ in cfg.store.calls)
        if mode == "guest":
            assert data["quota"] is None and data["health"]["quota"]["tier"] == "anon"
            assert not cfg.store.calls


@pytest.mark.parametrize("failure", ["error", "reset", "epoch"])
def test_chat_boot_index_is_optional_and_a_normal_read_can_retry(failure):
    app, _, cfg = chat_app()
    original = cfg.store.call

    def fail_first_page(op, uid, args):
        if op == "changes":
            if failure == "error":
                raise RuntimeError("private details")
            return {"epoch": 1 if failure == "epoch" else 0, "reset": failure == "reset"}
        return original(op, uid, args)

    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        cfg.store.call = fail_first_page
        r = c.get("/api/auth/me", headers=BOOT)
        assert r.status_code == 200 and "private details" not in r.text
        assert "history" not in r.json() and r.json()["workspace"]["sync"]["on"]
        cfg.store.call = original
        assert c.get("/api/workspace/changes").json()["items"] == []


@pytest.mark.parametrize("headers", [{}, BOOT])
def test_chat_unavailable_index_is_distinct_from_an_empty_or_disabled_history(headers):
    app, _, cfg = chat_app()
    original = cfg.store.call

    def unavailable(op, uid, args):
        if op == "state":
            raise RuntimeError("private details")
        return original(op, uid, args)

    with TestClient(app) as c:
        assert sign_in(c).status_code == 200
        cfg.store.call = unavailable
        r = c.get("/api/auth/me", headers=headers)
        assert r.status_code == 200 and "private details" not in r.text
        assert r.json()["historyUnavailable"] and "workspace" not in r.json() and "history" not in r.json()
        cfg.store.call = original
        data = c.get("/api/auth/me", headers=BOOT).json()
        assert "historyUnavailable" not in data and data["history"]["items"] == []


def test_the_answer_never_says_whether_an_account_exists():
    app, fake = make()
    with TestClient(app) as c:
        first = c.post("/api/auth/start", json={"email": EMAIL})
        again = c.post("/api/auth/start", json={"email": EMAIL})
        other = c.post("/api/auth/start", json={"email": "nouveau@example.org"})
        assert first.json() == again.json() == other.json() == {"ok": True}
        wrong = c.post("/api/auth/verify", json={"email": EMAIL, "code": "000000"})
        unknown = c.post("/api/auth/verify", json={"email": "personne@example.org", "code": "123456"})
        assert wrong.status_code == unknown.status_code == 400
        assert wrong.json() == unknown.json()
        assert wrong.json()["detail"]["code"] == "invalid_code" and "set-cookie" not in wrong.headers


def test_bad_input_cross_origin_and_rate_limits():
    app, fake = make()
    with TestClient(app) as c:
        r = c.post("/api/auth/start", json={"email": "pas-une-adresse"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_email"
        r = c.post("/api/auth/start", json={"email": EMAIL}, headers={"origin": "https://evil.example"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "cross_origin"
        r = c.post("/api/auth/verify", json={"email": EMAIL, "code": "1"}, headers={"sec-fetch-site": "cross-site"})
        assert r.status_code == 403
        codes = [c.post("/api/auth/start", json={"email": EMAIL}).status_code for _ in range(6)]
        assert codes[:4] == [200] * 4 and codes[4] == 429  # four codes an hour for one address
        r = c.post("/api/auth/start", json={"email": EMAIL})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "busy" and "retry-after" in r.headers
    app, fake = make()
    with TestClient(app) as c:  # guessing codes: bounded per address
        got = [c.post("/api/auth/verify", json={"email": EMAIL, "code": f"{i:06d}"}).status_code for i in range(9)]
        assert got[:8] == [400] * 8 and got[8] == 429


def test_supabase_refusing_or_down_gives_a_generic_answer():
    app, fake = make()
    fake.otp_status = 429  # the built-in email sender's hourly limit
    with TestClient(app) as c:
        r = c.post("/api/auth/start", json={"email": EMAIL})
        assert r.status_code == 429 and r.json()["detail"]["code"] == "busy"
        fake.otp_status, fake.down = 200, True
        r = c.post("/api/auth/start", json={"email": EMAIL})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
        assert EMAIL not in r.text


def test_supabase_refusals_are_told_apart_and_logged_for_the_operator(capsys):
    """Audit of 02/12/2026: an address Supabase refuses was « sign-in unavailable » (503) and the log said only
    « unavailable »; now the person can fix their address, and the log names Supabase's status and error code
    (an SMTP failure, a limit, signups off), never the address."""
    app, fake = make()
    with TestClient(app) as c:
        fake.otp_status, fake.otp_error = 400, "email_address_invalid"
        r = c.post("/api/auth/start", json={"email": "x@invalid.example"})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_email"
        fake.otp_status, fake.otp_error = 500, "unexpected_failure"  # e.g. the SMTP server refused the message
        r = c.post("/api/auth/start", json={"email": EMAIL})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
        fake.otp_status, fake.otp_error = 422, "otp_disabled"  # signups off in the dashboard
        assert c.post("/api/auth/start", json={"email": EMAIL}).json()["detail"]["code"] == "unavailable"
    out = capsys.readouterr().out
    lines = [json.loads(x) for x in out.splitlines() if x.startswith('{"event": "auth"')]
    assert {(x["status"], x["reason"]) for x in lines} >= {(400, "email_address_invalid"), (500, "unexpected_failure"),
                                                           (422, "otp_disabled")}  # fmt: skip
    assert EMAIL not in out and "invalid.example" not in out


# ---------------------------------------------------------------- the day's use, per person


def test_a_member_is_counted_in_the_database_with_the_caps_of_the_tier():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        uid = fake.user_id(EMAIL)
        for i in range(3):
            r = c.post("/api/chat", json=MSG)
            assert r.status_code == 200 and r.headers["ratelimit-limit"] == "3"
            assert "bird_q" not in r.headers.get("set-cookie", "")  # no anonymous counter for a member
            first = events(r)[0]
            assert first["type"] == "quota" and first["quota"]["messages"]["remaining"] == 2 - i
            assert first["quota"]["tier"] == "free" and "ticket" not in first
        assert fake.usage[(uid, "2026-12-02")] == [3, 0]
        r = c.post("/api/chat", json=MSG)
        assert r.status_code == 429
        d = r.json()["detail"]
        assert d["code"] == "quota_reached" and d["quota"]["scope"] == "messages" and d["quota"]["tier"] == "free"
        assert "account" in d["message"] and fake.usage[(uid, "2026-12-02")] == [3, 0]  # a refusal costs nothing
        assert c.get("/api/health").json()["quota"]["messages"] == {"limit": 3, "remaining": 0}


def test_a_member_turn_that_fails_is_refunded_in_the_database_and_agent_missions_count():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        uid = fake.user_id(EMAIL)
        ev = events(c.post("/api/chat", json={"messages": [{"role": "user", "content": "panne"}]}))
        refund = [e for e in ev if e["type"] == "quota"][-1]
        assert "ticket" not in refund and refund["quota"]["messages"]["remaining"] == 3
        assert fake.usage[(uid, "2026-12-02")] == [0, 0]
        ev = events(c.post("/api/chat", json={"messages": [{"role": "user", "content": "équipe"}], "agent": "auto"}))
        assert [e for e in ev if e["type"] == "quota"][-1]["quota"]["agent"]["remaining"] == 0
        assert fake.usage[(uid, "2026-12-02")] == [1, 1]
        r = c.post("/api/chat", json={**MSG, "agent": "on"})
        assert r.status_code == 429 and r.json()["detail"]["quota"]["scope"] == "agent"
        # POST /api/quota: the database decides for a member, a ticket is ignored
        assert c.post("/api/quota", json={"ticket": "x"}).json()["quota"]["messages"]["remaining"] == 2


def test_the_database_down_lets_a_member_work():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        fake.down = True
        r = c.post("/api/chat", json=MSG)
        assert r.status_code == 200 and "ratelimit-limit" not in r.headers  # the signed cookie still names them
        assert "bird_q" not in r.headers.get("set-cookie", "")


def test_anonymous_visitors_keep_the_signed_cookie_and_the_member_quota_is_never_in_the_demo():
    app, fake = make()
    with TestClient(app) as c:
        r = c.post("/api/chat", json=MSG)
        assert r.headers["ratelimit-limit"] == "20000" and "bird_q=" in r.headers["set-cookie"]  # micro-credits
        assert events(r)[0]["quota"]["tier"] == "anon"
        sign_in(c)
        r = c.post("/api/chat", json=MSG, headers={"x-bird-mode": "demo"})
        assert r.status_code == 200 and "ratelimit-limit" not in r.headers
        assert set(map(tuple, fake.usage.values())) == {(0, 0)}  # read at sign-in, never counted in the demo


# ---------------------------------------------------------------- the session over time


@pytest.mark.parametrize("headers", [{}, BOOT])
def test_an_expired_access_token_is_refreshed_on_the_server(headers):
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        acc = app.state.accounts
        p = acc.unseal(c.cookies.get("bird_s"), time.time())
        fake.ttl = -3600
        stale = fake.session_for(p["uid"])  # an access token already expired, a refresh token still valid
        fake.ttl = 3600
        c.cookies.clear()
        c.cookies.set("bird_s", acc.seal(A.Member(p["uid"], EMAIL), stale, time.time()))
        fake.calls.clear()
        r = c.get("/api/auth/me", headers=headers)
        assert r.json()["account"]["email"] == EMAIL
        assert "bird_s=" in r.headers.get("set-cookie", "")  # a new session, sealed again
        assert len(r.headers.get_list("set-cookie")) == 1
        assert sum(path.startswith("/auth/v1/token") for _, path, _ in fake.calls) == 1
        assert stale["refresh_token"] not in fake.refresh  # the old refresh token is spent
        fresh = acc.unseal(r.cookies.get("bird_s"), time.time())
        assert fresh["at"] != stale["access_token"] and A.jwt_claims(fresh["at"])["exp"] > time.time()


def test_a_session_ends_when_supabase_no_longer_knows_it():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        fake.users.clear()  # deleted from the dashboard
        app.state.accounts._checked.clear()  # past the short check interval
        r = c.get("/api/auth/me")
        assert r.json()["account"] is None
        assert "bird_s=;" in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]


def test_a_forged_or_foreign_cookie_is_ignored():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        value = c.cookies.get("bird_s")
        c.cookies.clear()
        c.cookies.set("bird_s", value[:-3] + "AAA")
        assert c.get("/api/auth/me").json()["account"] is None
        other = A.Accounts(Settings(signing_secret=b"z" * 32, signing="configured"), None)
        sealed = other.seal(A.Member("00000000-0000-4000-8000-000000000001", "x@y.fr"),
                            {"access_token": "a.b.c", "refresh_token": "r"}, time.time())  # fmt: skip
        c.cookies.clear()
        c.cookies.set("bird_s", sealed)
        assert c.get("/api/auth/me").json()["account"] is None


def test_sign_out():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        r = c.post("/api/auth/logout")
        assert r.json() == {"ok": True} and "Max-Age=0" in r.headers["set-cookie"]
        assert fake.access == {} and fake.refresh == {}  # the session is closed at Supabase too
        assert c.get("/api/auth/me").json()["account"] is None
        assert c.post("/api/chat", json=MSG).headers["ratelimit-limit"] == "20000"  # back to the anonymous day (credits)


def test_delete_the_account_removes_everything():
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        c.post("/api/chat", json=MSG)
        uid = fake.user_id(EMAIL)
        assert c.post("/api/auth/delete", json={}).status_code == 400  # must be confirmed
        r = c.post("/api/auth/delete", json={"confirm": True})
        assert r.json() == {"ok": True} and "Max-Age=0" in r.headers["set-cookie"]
        assert uid not in fake.users and uid not in fake.profiles and fake.usage == {}
        assert any(m == "DELETE" and p == f"/auth/v1/admin/users/{uid}" and h["apikey"] == SECRET
                   for m, p, h in fake.calls)  # fmt: skip
        assert c.get("/api/auth/me").json()["account"] is None
        r = c.post("/api/auth/delete", json={"confirm": True})
        assert r.status_code == 401


def test_logs_never_hold_an_address_a_code_or_a_token(capsys):
    app, fake = make()
    with TestClient(app) as c:
        sign_in(c)
        c.post("/api/auth/verify", json={"email": EMAIL, "code": "999999"})
        for _ in range(4):
            c.post("/api/chat", json=MSG)
        fake.down = True
        c.post("/api/auth/start", json={"email": EMAIL})
        value = c.cookies.get("bird_s") or ""
    out = capsys.readouterr().out
    assert EMAIL not in out and "123456" not in out and "999999" not in out
    assert value and value[:40] not in out and fake.user_id(EMAIL) not in out


def test_quota_public_tier_field():
    p = Q.Policy(messages=10, agent=2)
    pub = Q.public(p, Q.fresh(NOON, "Europe/Paris"), NOON)
    assert pub["tier"] == "anon" and pub["warn_at"] == 3


def test_current_user_and_require_user_for_other_modules():
    """The helper other modules build on (Bird AI Studio): who is signed in, or a 401."""

    def mine(request: A.Request) -> dict:
        user = A.require_user(request)
        return {"id": user.id, "email": user.email, "tier": user.tier, "same": A.current_user(request) is user}

    app, fake = make()
    app.add_api_route("/api/__test/mine", mine)
    with TestClient(app) as c:
        r = c.get("/api/__test/mine")
        assert r.status_code == 401 and r.json()["detail"]["code"] == "signed_out"
        sign_in(c)
        got = c.get("/api/__test/mine").json()
        assert got == {"id": fake.user_id(EMAIL), "email": EMAIL, "tier": "free", "same": True}
    app, _ = make(supabase_url=None)  # accounts off: nobody, a plain 401
    app.add_api_route("/api/__test/mine", mine)
    with TestClient(app) as c:
        assert c.get("/api/__test/mine").status_code == 401


def test_a_flood_of_keys_never_resets_a_full_window():
    """Audit 4: Window cleared every key past 5,000; one /64 of throwaway addresses (or emails) then reopened the
    8 tries that guard one address's 6-digit code. Eviction as server.RateLimiter: a full key stays full."""
    from birds.web import quota as Q

    clock = [0.0]
    w = A.Window(8, 600, max_keys=5000, clock=lambda: clock[0])
    for _ in range(9):
        w.allow("code|victim")
    assert w.full("code|victim")
    for i in range(5001):
        clock[0] += 0.01
        w.allow(Q.network(f"2001:db8::{i:x}"))  # one /64: a single key
        w.allow(f"code|throwaway{i}")
    assert w.allow("code|victim") is False and len(w._hits) <= 5000
    assert Q.network("2001:db8::1") == Q.network("2001:db8::ffff")  # two addresses of one /64 share a window
