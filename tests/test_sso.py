"""Sign-in with Google / Microsoft (birds/web/sso.py, docs/SSO.md): the authorize redirect and its PKCE challenge,
the signed state cookie (CSRF), the code exchanged by the server, the same ``bird_s`` session as the emailed code,
no open redirect, providers off by default, the emailed code hidden once SSO is on. A fake Supabase in memory
(tests/fake_supabase.py): no network."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("fastapi")

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.web import accounts as A
from birds.web import sso as S
from birds.web.server import create_app
from birds.web.settings import Settings

KEY = b"k" * 32
EMAIL = "camille@example.org"
BASE = "https://bird.test"


def make(fake: FakeSupabase | None = None, **kw):
    fake = fake or FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, sso_providers=("google", "azure"))  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    return app, fake


def start(c: TestClient, provider: str = "google", next_path: str | None = None):
    params = {"next": next_path} if next_path is not None else None
    r = c.get(f"/api/auth/sso/{provider}", params=params, follow_redirects=False)
    assert r.status_code == 302, r.text
    return r, parse_qs(urlsplit(r.headers["location"]).query)


def come_back(c: TestClient, fake: FakeSupabase, q: dict, email: str = EMAIL, provider: str = "google"):
    """Supabase's redirect after consent: redirect_to with the code appended."""
    code = fake.consent(email, q["code_challenge"][0], provider)
    back = urlsplit(q["redirect_to"][0])
    return c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False)


# ---------------------------------------------------------------- pure parts


def test_pkce_challenge_is_rfc7636_s256():
    # RFC 7636 appendix B
    assert S.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_safe_next_refuses_every_way_out_of_the_site():
    assert S.safe_next("/studio?x=1") == "/studio?x=1"
    assert S.safe_next("/#frag") == "/"
    for bad in (None, "", "https://evil.example/", "//evil.example", "/\\evil.example", "\\\\evil", "evil.example",
                "javascript:alert(1)", "/\x00x", "/x\ny", "/api/auth/logout", "/" + "a" * 600, " //evil.example",
                "/./api/auth/logout", "/x/../api/auth/delete", "/%2e/api/x", "/%2E%2e/api/x", "/a/.%2E/api"):  # fmt: skip
        assert S.safe_next(bad) == "/", bad
    assert S.with_signin("/studio?x=1&signin=old", "ok") == "/studio?x=1&signin=ok"


def test_settings_from_env():
    s = Settings.from_env({"BIRD_SSO_PROVIDERS": " Google, azure,facebook,google "})
    assert s.sso_providers == ("google", "azure") and s.auth_email is None
    assert Settings.from_env({"BIRD_AUTH_EMAIL": "1"}).auth_email is True
    assert Settings.from_env({"BIRD_AUTH_EMAIL": "0"}).auth_email is False
    assert Settings.from_env({}).sso_providers == ()


# ---------------------------------------------------------------- what the page is told


def test_health_says_how_to_sign_in():
    app, _ = make()
    with TestClient(app, base_url=BASE) as c:
        h = c.get("/api/health").json()
        assert h["accounts"] is True and h["auth"] == {"email": False, "sso": ["google", "azure"]}
    app, _ = make(auth_email=True)
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["auth"] == {"email": True, "sso": ["google", "azure"]}
    app, _ = make(sso_providers=())  # accounts as before: the emailed code only
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["auth"] == {"email": True, "sso": []}
    app, _ = make(accounts=False)  # accounts off: nothing at all
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/health").json()["auth"] == {"email": False, "sso": []}
        assert c.get("/api/auth/sso/google", follow_redirects=False).status_code == 404


def test_a_provider_not_enabled_is_404():
    app, fake = make(sso_providers=("google",))
    with TestClient(app, base_url=BASE) as c:
        for p in ("azure", "apple", "facebook", "Google"):
            r = c.get(f"/api/auth/sso/{p}", follow_redirects=False)
            assert r.status_code == 404, p
        assert c.get("/api/auth/sso/google", follow_redirects=False).status_code == 302
    app, _ = make(sso_providers=())
    with TestClient(app, base_url=BASE) as c:
        assert c.get("/api/auth/sso/google", follow_redirects=False).status_code == 404
        assert c.get("/api/auth/sso/callback?code=x&state=y", follow_redirects=False).status_code == 404
    assert not fake.calls  # nothing reached Supabase


def test_email_code_is_off_once_sso_is_on_unless_asked():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        assert c.post("/api/auth/start", json={"email": EMAIL}).status_code == 404
        assert c.post("/api/auth/verify", json={"email": EMAIL, "code": "123456"}).status_code == 404
        assert not fake.calls  # no email asked of Supabase
    app, fake = make(auth_email=True)
    with TestClient(app, base_url=BASE) as c:
        assert c.post("/api/auth/start", json={"email": EMAIL}).json() == {"ok": True}


# ---------------------------------------------------------------- the flow


def test_start_redirects_to_supabase_with_a_pkce_challenge_and_a_signed_state():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        r, q = start(c, "google", "/studio")
        loc = urlsplit(r.headers["location"])
        assert f"{loc.scheme}://{loc.netloc}" == URL and loc.path == "/auth/v1/authorize"
        assert q["provider"] == ["google"] and q["code_challenge_method"] == ["s256"]
        assert "scopes" not in q
        assert len(q["code_challenge"][0]) == 43  # base64url of a SHA-256, no padding
        back = urlsplit(q["redirect_to"][0])
        assert (back.scheme, back.netloc, back.path) == ("https", "bird.test", "/api/auth/sso/callback")
        state = parse_qs(back.query)["state"][0]
        assert len(state) >= 32
        cookie = r.headers["set-cookie"]
        assert cookie.startswith("bird_sso=")
        for attr in ("HttpOnly", "SameSite=Lax", "Path=/api/auth/sso", f"Max-Age={S.STATE_TTL}", "Secure"):
            assert attr in cookie, attr
        # the verifier never leaves in the URL; the publishable key neither (Supabase's authorize takes none)
        assert "code_verifier" not in r.headers["location"] and PUBLISHABLE not in r.headers["location"]
        assert r.headers["cache-control"] == "no-store"
        _, q2 = start(c, "azure")
        assert q2["provider"] == ["azure"] and q2["scopes"] == ["email"]  # Microsoft gives the address with « email »
        assert q2["code_challenge"] != q["code_challenge"]  # a fresh verifier every time
    assert not fake.calls  # the start is a redirect only: nothing sent to Supabase from here


def test_callback_exchanges_the_code_and_opens_the_same_session_as_the_email_code():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c, "google", "/studio?tab=agents")
        r = come_back(c, fake, q)
        assert r.status_code == 303
        assert r.headers["location"] == "/studio?tab=agents&signin=ok"
        cookies = r.headers.get_list("set-cookie")
        session = next(x for x in cookies if x.startswith("bird_s="))
        for attr in ("HttpOnly", "SameSite=Lax", "Path=/api", "Secure", f"Max-Age={int(A.SESSION_TTL)}"):
            assert attr in session, attr
        assert any(x.startswith("bird_sso=;") and "Max-Age=0" in x for x in cookies)  # the state is spent
        # the exchange: PKCE grant, the verifier whose challenge went out, the publishable key
        token = [x for x in fake.calls if x[1].startswith("/auth/v1/token")]
        assert token and token[0][1] == "/auth/v1/token?grant_type=pkce" and token[0][2]["apikey"] == PUBLISHABLE
        me = c.get("/api/auth/me").json()
        assert me["enabled"] is True and me["account"] == {"email": EMAIL, "tier": "free", "name": "", "provider": "google"}
        uid = fake.user_id(EMAIL)
        assert uid in fake.profiles  # bird_member: the profile row, as for the emailed code
        # a replayed callback (same code, cookie gone): refused, the session stays as it is
        assert c.get("/api/auth/sso/callback?state=x&code=y", follow_redirects=False).headers["location"].endswith(
            "signin=expired")  # fmt: skip
        assert c.post("/api/auth/logout").json() == {"ok": True}
        assert c.get("/api/auth/me").json()["account"] is None


def test_same_address_by_code_and_by_google_is_one_account():
    app, fake = make(auth_email=True)
    with TestClient(app, base_url=BASE) as c:
        assert c.post("/api/auth/start", json={"email": EMAIL}).json() == {"ok": True}
        assert c.post("/api/auth/verify", json={"email": EMAIL, "code": "123456"}).status_code == 200
        first = fake.user_id(EMAIL)
        c.post("/api/auth/logout")
        _, q = start(c, "google")
        assert come_back(c, fake, q).headers["location"] == "/?signin=ok"
        assert fake.user_id(EMAIL) == first and len(fake.users) == 1
        _, q = start(c, "azure")
        assert come_back(c, fake, q, provider="azure").headers["location"] == "/?signin=ok"
        assert len(fake.users) == 1 and set(fake.identities[first]) == {"google", "azure"}


def test_state_mismatch_or_missing_cookie_never_exchanges_the_code():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c)
        code = fake.consent(EMAIL, q["code_challenge"][0])
        r = c.get(f"/api/auth/sso/callback?state=forged&code={code}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/?signin=expired"
        assert not any(x.startswith("bird_s=") for x in r.headers.get_list("set-cookie"))
        assert not [x for x in fake.calls if x[1].startswith("/auth/v1/token")]
    # login CSRF: an attacker's own callback link opened in another browser (no state cookie there)
    app, fake = make()
    with TestClient(app, base_url=BASE) as attacker, TestClient(app, base_url=BASE) as victim:
        _, q = start(attacker)
        back = urlsplit(q["redirect_to"][0])
        code = fake.consent("mallory@example.org", q["code_challenge"][0])
        r = victim.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False)
        assert r.headers["location"] == "/?signin=expired"
        assert victim.get("/api/auth/me").json()["account"] is None
    # a forged or expired state cookie
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c)
        c.cookies.set("bird_sso", "x.y", domain="bird.test", path="/api/auth/sso")
        assert come_back(c, fake, q).headers["location"] == "/?signin=expired"


def test_a_code_for_another_verifier_is_refused_by_the_exchange():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c)
        back = urlsplit(q["redirect_to"][0])
        code = fake.consent(EMAIL, S.challenge("someone-elses-verifier-" + "x" * 30))
        r = c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False)
        assert r.headers["location"] == "/?signin=expired"
        assert c.get("/api/auth/me").json()["account"] is None


def test_cancelled_consent_and_supabase_down_come_back_calmly():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c, next_path="/studio")
        back = urlsplit(q["redirect_to"][0])
        r = c.get(f"{back.path}?{back.query}&error=access_denied&error_description=The+user+denied",
                  follow_redirects=False)  # fmt: skip
        assert r.headers["location"] == "/studio?signin=cancelled"
        r = c.get(f"{back.path}?{back.query}&error=server_error", follow_redirects=False)
        assert r.headers["location"] == "/?signin=failed"  # the state cookie was spent by the first answer
        _, q = start(c)
        code = fake.consent(EMAIL, q["code_challenge"][0])
        fake.down = True
        back = urlsplit(q["redirect_to"][0])
        r = c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False)
        assert r.headers["location"] == "/?signin=down"
        assert not any(x.startswith("bird_s=") for x in r.headers.get_list("set-cookie"))
        _, q = start(c)  # no code at all (an error the provider put in the fragment)
        back = urlsplit(q["redirect_to"][0])
        assert c.get(f"{back.path}?{back.query}", follow_redirects=False).headers["location"] == "/?signin=failed"


def test_no_open_redirect_through_next():
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        for bad in ("https://evil.example/", "//evil.example/x", "/\\evil.example", "/api/auth/delete"):
            _, q = start(c, next_path=bad)
            r = come_back(c, fake, q)
            assert r.headers["location"] == "/?signin=ok", bad
            c.post("/api/auth/logout")


def test_start_is_rate_limited_per_address():
    app, _ = make()
    with TestClient(app, base_url=BASE) as c:
        codes = [c.get("/api/auth/sso/google", follow_redirects=False).headers["location"] for _ in range(11)]
        assert codes[-1] == "/?signin=busy" and codes[0].startswith(URL)


def test_an_address_no_provider_verified_never_opens_a_session():
    """« nOAuth »: an Entra tenant may give its user any « mail » (here the address of someone allowed into Bird
    local's beta). Without ``xms_edov`` Supabase gets it unverified and, with « Confirm email » off, still opens a
    session for a user of its own; Bird refuses it and closes that session."""
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c, "azure", "/studio")
        code = fake.consent(EMAIL, q["code_challenge"][0], "azure", verified=False)
        back = urlsplit(q["redirect_to"][0])
        r = c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/studio?signin=unverified"
        assert not any(x.startswith("bird_s=") for x in r.headers.get_list("set-cookie"))
        assert c.get("/api/auth/me").json()["account"] is None
        assert not fake.access and not fake.refresh  # the session Supabase handed over is signed out
        # the same person, verified by Google: signed in
        _, q = start(c, "google")
        assert come_back(c, fake, q).headers["location"] == "/?signin=ok"
    for user in (None, {}, {"email": EMAIL}, {"email": EMAIL, "identities": None},
                 {"email": EMAIL, "identities": [{"identity_data": {"email": EMAIL, "email_verified": False}}]},
                 {"email": EMAIL, "identities": [{"identity_data": {"email": "other@example.org", "email_verified": True}}]},
                 {"email": "", "identities": [{"identity_data": {"email": "", "email_verified": True}}]}):  # fmt: skip
        assert not S.verified_address(user), user
    assert S.verified_address({"email": EMAIL, "identities": ["x", {"identity_data": {"email": EMAIL.upper(),
                                                                                    "email_verified": "true"}}]})  # fmt: skip


def test_the_providers_name_is_kept_cleaned_and_survives_a_check_with_supabase():
    """Member.public() carries the display name a provider gave (docs/SSO.md: « votre nom tel que le donne ce
    compte ») and how the person signed in: the page shows « Camille Dupont » and « Connecté avec Google »."""
    assert A.clean_name("  Camille​ \n Dupont\x00 ") == "Camille Dupont"
    assert A.clean_name("x" * 200) == "x" * A.NAME_MAX
    assert A.clean_name("camille@example.org") == "" and A.clean_name(42) == "" and A.clean_name(None) == ""
    assert A.identity({"user_metadata": {"name": "Cam"}, "app_metadata": {"provider": "azure"}}) == ("Cam", "azure")
    assert A.identity({"user_metadata": "x", "app_metadata": {"provider": "evil"}}) == ("", "")
    app, fake = make()
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c, "google")
        code = fake.consent(EMAIL, q["code_challenge"][0], "google", name="Camille\tDupont")
        back = urlsplit(q["redirect_to"][0])
        assert c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False).status_code == 303
        want = {"email": EMAIL, "tier": "free", "name": "Camille Dupont", "provider": "google"}
        assert c.get("/api/auth/me").json()["account"] == want
        app.state.accounts._checked.clear()  # the next request asks Supabase again (/auth/v1/user)
        assert c.get("/api/auth/me").json()["account"] == want


def test_signed_in_with_names_how_this_session_opened_not_how_the_account_was_made():
    """Supabase's app_metadata.provider is the FIRST way the account was made: a Google account signed in with the
    emailed code on another computer reads « Connecté » by email (provider « email »), its name still shown; signed in
    with Google again, « google »; a check with Supabase never swaps it back."""
    app, fake = make(auth_email=True)
    with TestClient(app, base_url=BASE) as c:
        _, q = start(c, "google")
        code = fake.consent(EMAIL, q["code_challenge"][0], "google", name="Camille Dupont")
        back = urlsplit(q["redirect_to"][0])
        assert c.get(f"{back.path}?{back.query}&code={code}", follow_redirects=False).status_code == 303
        assert c.get("/api/auth/me").json()["account"]["provider"] == "google"
        c.post("/api/auth/logout")
        assert c.post("/api/auth/start", json={"email": EMAIL}).json() == {"ok": True}
        r = c.post("/api/auth/verify", json={"email": EMAIL, "code": "123456"})
        assert r.status_code == 200 and r.json()["account"]["provider"] == "email"
        want = {"email": EMAIL, "tier": "free", "name": "Camille Dupont", "provider": "email"}
        assert c.get("/api/auth/me").json()["account"] == want
        app.state.accounts._checked.clear()  # /auth/v1/user says « google » (app_metadata): the session's way stays
        assert c.get("/api/auth/me").json()["account"] == want
