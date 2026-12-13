"""The owner's console (birds/web/admin.py, docs/ADMIN.md): the two doors (admin code while accounts are off, the
owner's own account), the short admin session, the write guards, every action against a Supabase in memory
(tests/fake_supabase.py), the audit lines, the CSV export, and the account deletion order (bird_forget first)."""

from __future__ import annotations

import json
import time

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.web import admin as A
from birds.web.server import create_app
from birds.web.settings import Settings

KEY = b"a" * 32
CODE = "owner-console-code-2026"
WRITE = {"X-Bird-Admin": "1"}


def make(fake: FakeSupabase | None = None, **kw):
    fake = fake or FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, admin_code=CODE,
                accounts=False)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    return app, fake


def signed(c: TestClient, code: str = CODE):
    r = c.post("/api/admin/session", json={"code": code})
    assert r.status_code == 200, r.text
    return r


def seed(fake: FakeSupabase) -> dict:
    ids = {
        "camille": fake.add_user("camille@example.org", "2026-11-30T09:00:00+00:00"),
        "dominique": fake.add_user("dominique@example.org", "2026-12-01T09:00:00+00:00"),
        "eve": fake.add_user("eve@example.org", "2026-12-02T09:00:00+00:00"),
    }
    fake.requests[ids["dominique"]] = "Je veux Bird sur mon portable"
    fake.request_at[ids["dominique"]] = "2026-12-02T10:00:00+00:00"
    fake.api_requests[ids["eve"]] = {"use_case": "=HYPERLINK(1)", "lang": "en", "created_at": "2026-12-02T11:00:00Z"}
    fake.api_beta["camille@example.org"] = True
    fake.api_keys["11111111-2222-4333-8444-555555555555"] = {"owner": ids["camille"], "prefix": "bird_live_ab12cd",
                                                             "label": "prod", "mode": "live", "revoked_at": None,
                                                             "created_at": "2026-12-02T08:00:00Z", "last_used_on": None}  # fmt: skip
    fake.webinar.append({"webinar": "lancement", "email": "ana@example.org", "name": "=cmd|' /C calc'!A0",
                         "organisation": "Ville de Lyon", "lang": "fr", "consent_at": "2026-12-01T08:00:00Z",
                         "created_at": "2026-12-01T08:00:00Z"})  # fmt: skip
    return ids


# ---------------------------------------------------------------- doors


def test_closed_without_a_door_and_a_short_code_never_opens_it():
    for kw in ({"admin_code": None}, {"admin_code": "short-code"}):
        app, _ = make(**kw)
        c = TestClient(app)
        assert c.get("/admin").status_code == 404
        assert c.get("/api/admin/session").status_code == 404
        assert c.post("/api/admin/session", json={"code": "short-code"}).status_code == 404
    # the short code still opens the operator's diagnostics as before
    app, _ = make(admin_code="short-code")
    assert TestClient(app).get("/api/health/full", headers={"x-bird-admin": "short-code"}).status_code == 200


def test_page_is_noindex_no_store_and_strictly_same_origin():
    app, _ = make()
    c = TestClient(app)
    r = c.get("/admin")
    assert r.status_code == 200 and "Administration" in r.text
    assert r.headers["x-robots-tag"].startswith("noindex") and r.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in r.headers["content-security-policy"] and "frame-ancestors 'none'" in r.headers[
        "content-security-policy"]
    assert '<meta name="robots" content="noindex' in r.text
    for name in ("admin.js", "admin-i18n.js", "admin.css", "programs.js", "programs.css", "quality.js"):
        a = c.get(f"/admin/assets/{name}")
        assert a.status_code == 200 and a.headers["cache-control"] == "no-store"
    assert c.get("/admin/assets/../admin.py").status_code == 404
    assert c.get("/admin/assets/index.html").status_code == 404


def test_code_door_works_while_accounts_are_off_and_sets_a_strict_short_cookie(capsys):
    app, _ = make()
    assert app.state.accounts.enabled is False
    c = TestClient(app)
    st = c.get("/api/admin/session").json()
    assert st == {"signed_in": False, "via": None, "doors": {"code": True, "account": False}, "account": None,
                  "database": True, "ads": False}  # fmt: skip  (« Annonces »: only with BIRD_ADS=1)
    assert c.get("/api/admin/overview").status_code == 401
    bad = c.post("/api/admin/session", json={"code": CODE + "x"})
    assert bad.status_code == 401 and bad.json()["detail"]["code"] == "bad_code"
    r = signed(c)
    cookie = r.headers["set-cookie"]
    for part in ("bird_adm=", "HttpOnly", "SameSite=Strict", "Path=/api/admin", "Max-Age=1800"):
        assert part in cookie
    assert c.get("/api/admin/session").json()["signed_in"] is True
    assert c.get("/api/admin/overview").status_code == 200
    out = capsys.readouterr().out
    assert CODE not in out and '"action": "sign_in"' in out and '"ok": false' in out and '"ok": true' in out


def test_code_attempts_are_rate_limited_per_address():
    app, _ = make()
    c = TestClient(app)
    codes = [c.post("/api/admin/session", json={"code": "nope-nope-nope-nope"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 429  # even the right one, for now


def test_cross_origin_sign_in_and_writes_are_refused():
    app, fake = make()
    ids = seed(fake)
    c = TestClient(app)
    evil = {"Origin": "https://evil.example"}
    assert c.post("/api/admin/session", json={"code": CODE}, headers=evil).status_code == 403
    signed(c)
    url = f"/api/admin/users/{ids['eve']}/tier"
    assert c.post(url, json={"tier": "pro"}).status_code == 403  # no X-Bird-Admin header
    assert c.post(url, json={"tier": "pro"}, headers={**WRITE, **evil}).status_code == 403
    assert c.post(url, json={"tier": "pro"}, headers={**WRITE, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert fake.profiles.get(ids["eve"], {}).get("tier") != "pro"


def test_session_expires_after_idle_and_after_a_code_change(monkeypatch):
    app, _ = make()
    c = TestClient(app)
    signed(c)
    adm = app.state.admin
    real = time.time()
    monkeypatch.setattr(A.time, "time", lambda: real + A.IDLE_S + 5)
    assert c.get("/api/admin/overview").status_code == 401
    monkeypatch.setattr(A.time, "time", lambda: real)
    c2 = TestClient(app)
    signed(c2)
    adm.code = "another-owner-code-0000"  # BIRD_ADMIN_CODE rotated: the sessions it opened end
    assert c2.get("/api/admin/overview").status_code == 401
    # and never longer than MAX_S, even when used every few minutes
    adm.code = CODE
    c3 = TestClient(app)
    signed(c3)
    t0 = real
    for step in range(1, 20):
        monkeypatch.setattr(A.time, "time", lambda s=step: t0 + s * 1700)
        r = c3.get("/api/admin/overview")
        if t0 + step * 1700 - t0 > A.MAX_S:
            assert r.status_code == 401
            break
        assert r.status_code == 200
    else:
        pytest.fail("the session outlived MAX_S")


def test_forged_cookie_is_refused():
    app, _ = make()
    c = TestClient(app)
    c.cookies.set("bird_adm", "eyJrIjoiYWRtaW4ifQ.forged", path="/api/admin")
    assert c.get("/api/admin/overview").status_code == 401


def test_account_door_for_the_owners_address_only():
    fake = FakeSupabase(fixed_code="123456")
    app, fake = make(fake, accounts=True, admin_code=None, admin_emails=("owner@example.org",))
    c = TestClient(app)
    assert c.get("/api/admin/session").json()["doors"] == {"code": False, "account": True}
    # a stranger signs in: no door
    c.post("/api/auth/start", json={"email": "stranger@example.org"})
    c.post("/api/auth/verify", json={"email": "stranger@example.org", "code": "123456"})
    assert c.get("/api/admin/session").json()["account"] is None
    assert c.post("/api/admin/session", json={"via": "account"}).status_code == 403
    assert c.post("/api/admin/session", json={"code": "whatever-whatever-1"}).status_code == 403
    # the owner signs in
    o = TestClient(app)
    o.post("/api/auth/start", json={"email": "owner@example.org"})
    o.post("/api/auth/verify", json={"email": "owner@example.org", "code": "123456"})
    assert o.get("/api/admin/session").json()["account"] == {"email": "owner@example.org"}
    assert o.post("/api/admin/session", json={"via": "account"}).status_code == 200
    assert o.get("/api/admin/overview").status_code == 200
    # signing out of the account closes the console too
    o.post("/api/auth/logout")
    assert o.get("/api/admin/overview").status_code == 401


def test_account_door_closed_while_accounts_are_off():
    app, _ = make(admin_code=None, admin_emails=("owner@example.org",))
    assert TestClient(app).get("/admin").status_code == 404


# ---------------------------------------------------------------- reads


def test_overview_users_search_and_pagination():
    app, fake = make()
    ids = seed(fake)
    for k in range(60):
        fake.add_user(f"user{k:02d}@example.net", f"2026-10-{1 + k % 28:02d}T09:00:00+00:00")
    fake.usage[(ids["camille"], "2026-12-02")] = [4, 1]
    c = TestClient(app)
    signed(c)
    o = c.get("/api/admin/overview").json()
    assert o["accounts"] is False and o["counts"]["users"] == 63 and o["counts"]["beta_pending"] == 1
    assert o["counts"]["api"]["pending"] == 1 and o["counts"]["api"]["keys"] == 1
    p1 = c.get("/api/admin/users").json()
    assert p1["total"] == 63 and len(p1["rows"]) == 50 and p1["page"] == 1 and p1["size"] == 50
    assert p1["rows"][0]["email"] == "eve@example.org"  # newest first
    p2 = c.get("/api/admin/users?page=2").json()
    assert len(p2["rows"]) == 13
    found = c.get("/api/admin/users", params={"q": "CAMILLE"}).json()
    assert found["total"] == 1 and found["rows"][0]["api"] is True and found["rows"][0]["keys"] == 1
    assert c.get("/api/admin/users?page=abc").json()["page"] == 1
    assert c.get("/api/admin/requests?kind=nope").status_code == 400
    beta = c.get("/api/admin/requests?kind=beta").json()
    assert beta["available"] is True and beta["rows"][0]["email"] == "dominique@example.org"
    keys = c.get("/api/admin/keys").json()
    assert keys["rows"][0]["prefix"] == "bird_live_ab12cd" and "key_hash" not in keys["rows"][0]
    assert c.get("/api/admin/webinar").json()["total"] == 1


def test_api_tables_missing_is_said_not_failed():
    app, fake = make()
    seed(fake)
    fake.api_available = False
    c = TestClient(app)
    signed(c)
    assert c.get("/api/admin/overview").json()["counts"]["api"] == {"available": False}
    assert c.get("/api/admin/requests?kind=api").json()["available"] is False
    assert c.get("/api/admin/keys").json()["available"] is False
    assert c.get("/api/admin/users").json()["api"] is False


def test_database_down_and_missing():
    app, fake = make()
    c = TestClient(app)
    signed(c)
    fake.down = True
    r = c.get("/api/admin/users")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "unavailable"
    app2, _ = make(supabase_url=None, supabase_secret_key=None)
    c2 = TestClient(app2)
    signed(c2)
    assert c2.get("/api/admin/session").json()["database"] is False
    assert c2.get("/api/admin/users").json()["detail"]["code"] == "no_database"


def test_answers_are_never_cached():
    app, fake = make()
    seed(fake)
    c = TestClient(app)
    signed(c)
    for path in ("/api/admin/session", "/api/admin/overview", "/api/admin/users", "/api/admin/webinar.csv"):
        assert c.get(path).headers["cache-control"] == "no-store", path


# ---------------------------------------------------------------- writes


def test_tier_change(capsys):
    app, fake = make()
    ids = seed(fake)
    c = TestClient(app)
    signed(c)
    r = c.post(f"/api/admin/users/{ids['eve']}/tier", json={"tier": "pro"}, headers=WRITE)
    assert r.json() == {"ok": True, "tier": "pro"} and fake.profiles[ids["eve"]]["tier"] == "pro"
    assert c.post(f"/api/admin/users/{ids['eve']}/tier", json={"tier": "gold"}, headers=WRITE).status_code == 422
    assert c.post("/api/admin/users/not-a-uuid/tier", json={"tier": "pro"}, headers=WRITE).status_code == 404
    gone = "00000000-0000-4000-8000-000000000000"
    assert c.post(f"/api/admin/users/{gone}/tier", json={"tier": "pro"}, headers=WRITE).status_code == 404
    out = capsys.readouterr().out
    line = next(json.loads(x) for x in out.splitlines() if '"action": "tier"' in x and '"ok": true' in x)
    assert line["via"] == "code" and line["tier"] == "pro" and len(line["target"]) == 12
    assert ids["eve"] not in out and "eve@example.org" not in out


def test_beta_grant_revoke_and_requests():
    app, fake = make()
    ids = seed(fake)
    c = TestClient(app)
    signed(c)
    assert c.post("/api/admin/beta", json={"email": "New@Example.org"}, headers=WRITE).json()["email"] == "new@example.org"
    assert fake.beta["new@example.org"] is True
    assert c.post("/api/admin/beta", json={"email": "nope"}, headers=WRITE).status_code == 422
    c.post("/api/admin/beta", json={"email": "new@example.org", "grant": False}, headers=WRITE)
    assert fake.beta["new@example.org"] is False
    # approve Dominique's Bird local request, refuse Eve's API request
    r = c.post(f"/api/admin/requests/beta/{ids['dominique']}", json={"decision": "approve"}, headers=WRITE)
    assert r.json()["ok"] and fake.beta["dominique@example.org"] is True
    assert c.get("/api/admin/requests?kind=beta").json()["total"] == 0
    r = c.post(f"/api/admin/requests/api/{ids['eve']}", json={"decision": "refuse"}, headers=WRITE)
    assert r.json()["decision"] == "refuse" and ids["eve"] not in fake.api_requests
    assert c.post(f"/api/admin/requests/api/{ids['eve']}", json={"decision": "refuse"}, headers=WRITE).status_code == 404
    assert c.post(f"/api/admin/requests/api/{ids['eve']}", json={"decision": "maybe"}, headers=WRITE).status_code == 400
    # approve an API request
    fake.api_requests[ids["eve"]] = {"use_case": None, "lang": "fr", "created_at": "2026-12-02T12:00:00Z"}
    c.post(f"/api/admin/requests/api/{ids['eve']}", json={"decision": "approve"}, headers=WRITE)
    assert fake.api_beta["eve@example.org"] is True


def test_api_access_revoke_revokes_keys_and_key_revoke():
    app, fake = make()
    seed(fake)
    c = TestClient(app)
    signed(c)
    kid = "11111111-2222-4333-8444-555555555555"
    assert c.post(f"/api/admin/keys/{kid}/revoke", headers=WRITE).json() == {"ok": True}
    assert fake.api_keys[kid]["revoked_at"]
    assert c.post("/api/admin/keys/22222222-2222-4333-8444-555555555555/revoke", headers=WRITE).status_code == 404
    fake.api_keys[kid]["revoked_at"] = None
    c.post("/api/admin/api-access", json={"email": "camille@example.org", "grant": False}, headers=WRITE)
    assert fake.api_beta["camille@example.org"] is False and fake.api_keys[kid]["revoked_at"]


def test_delete_needs_the_address_and_takes_the_self_deletion_path():
    app, fake = make()
    ids = seed(fake)
    c = TestClient(app)
    signed(c)
    url = f"/api/admin/users/{ids['dominique']}/delete"
    r = c.post(url, json={"email": "someone@example.org"}, headers=WRITE)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "confirm" and ids["dominique"] in fake.users
    fake.calls.clear()
    assert c.post(url, json={"email": " Dominique@Example.org "}, headers=WRITE).json() == {"ok": True}
    assert ids["dominique"] not in fake.users and ids["dominique"] not in fake.requests
    paths = [p for _, p, _ in fake.calls]
    forget = paths.index("/rest/v1/rpc/bird_forget")
    delete = next(i for i, p in enumerate(paths) if p.startswith("/auth/v1/admin/users/"))
    assert forget < delete  # bird_forget first, while the person's address and wallet can still be read
    assert c.post(url, json={"email": "dominique@example.org"}, headers=WRITE).status_code == 404


def test_webinar_csv_is_attachment_and_formula_safe():
    app, fake = make()
    seed(fake)
    c = TestClient(app)
    assert c.get("/api/admin/webinar.csv").status_code == 401
    signed(c)
    r = c.get("/api/admin/webinar.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith('attachment; filename="bird-webinaire-')
    text = r.content.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "webinar,email,name,organisation,lang,consent_at,created_at"
    assert "'=cmd" in lines[1] and "Ville de Lyon" in lines[1]


def test_csv_cell():
    assert A.csv_cell("=1+1") == "'=1+1" and A.csv_cell("+33 6") == "'+33 6" and A.csv_cell("@x") == "'@x"
    assert A.csv_cell("-2") == "'-2" and A.csv_cell("Lyon") == "Lyon" and A.csv_cell(None) == ""
    assert A.csv_cell("a\x00b") == "a b"


def test_logout_clears_the_cookie():
    app, _ = make()
    c = TestClient(app)
    signed(c)
    r = c.post("/api/admin/logout")
    assert "Max-Age=0" in r.headers["set-cookie"]
    assert c.get("/api/admin/overview").status_code == 401


def test_wrong_codes_from_everywhere_rest_the_code_door_but_successes_never_count():
    app, _ = make()
    adm = app.state.admin
    adm.windows["ip"].n = 10_000  # as if every try came from another address
    c = TestClient(app)
    for _ in range(40):
        signed(c)  # the owner's own sign-ins: never counted
    for _ in range(A.FAILS_PER_HOUR):
        assert c.post("/api/admin/session", json={"code": "wrong-wrong-wrong-1"}).status_code == 401
    assert c.post("/api/admin/session", json={"code": CODE}).status_code == 429


def test_settings_read_admin_emails():
    s = Settings.from_env({"BIRD_ADMIN_EMAILS": " Owner@Example.org, nope ,second@example.org"})
    assert s.admin_emails == ("owner@example.org", "second@example.org")


# ---------------------------------------------------------------- review hardening


def test_health_full_is_no_unlimited_oracle_for_the_admin_code():
    app, _ = make()
    c = TestClient(app)
    assert c.get("/api/health/full", headers={"x-bird-admin": CODE}).status_code == 200
    for i in range(5):
        assert c.get("/api/health/full", headers={"x-bird-admin": f"guess-{i}"}).status_code == 404
    # this address is resting now: even the right code is refused, and the wrong guesses count for the console too
    assert c.get("/api/health/full", headers={"x-bird-admin": CODE}).status_code == 404
    assert len(app.state.admin.fails) == 5
    # successes never count: a monitor polling with the right code keeps working
    app2, _ = make()
    c2 = TestClient(app2)
    for _ in range(12):
        assert c2.get("/api/health/full", headers={"x-bird-admin": CODE}).status_code == 200


def test_health_full_rests_when_the_console_door_rests():
    app, _ = make()
    app.state.admin.fails_max = 2
    c = TestClient(app)
    for code in ("nope-1-xxxxxxxxxxxxx", "nope-2-xxxxxxxxxxxxx"):
        assert c.post("/api/admin/session", json={"code": code}).status_code == 401
    assert c.get("/api/health/full", headers={"x-bird-admin": CODE}).status_code == 404


def test_the_cookie_never_carries_a_bare_hash_of_the_code():
    import base64
    import hashlib
    import zlib

    app, _ = make()
    c = TestClient(app)
    signed(c)
    raw = c.cookies.get(A.COOKIE).split(".")[0]
    payload = json.loads(zlib.decompress(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))))
    assert payload["fp"] != hashlib.sha256(("code\x1f" + CODE).encode()).hexdigest()[:32]
    assert CODE not in json.dumps(payload)
    assert c.get("/api/admin/overview").status_code == 200


def test_audit_target_is_keyed(capsys):
    import hashlib

    make()
    A.audit("tier", "code", True, "camille@example.org")
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["target"] != hashlib.sha256(b"camille@example.org").hexdigest()[:12]
    assert "camille" not in json.dumps(line)


def test_csv_cell_sees_formulas_behind_blanks_and_full_width_signs():
    assert A.csv_cell(" =1+1") == "' =1+1" and A.csv_cell("\n=1+1") == "'\n=1+1"
    assert A.csv_cell("＝cmd") == "'＝cmd" and A.csv_cell(" @x") == "' @x"
    assert A.csv_cell("Ville de Lyon") == "Ville de Lyon" and A.csv_cell("a=b") == "a=b"
