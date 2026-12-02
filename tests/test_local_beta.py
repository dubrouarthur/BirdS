"""Bird local in closed beta (birds/web/local_beta.py, docs/LOCAL.md § Bêta fermée): what the hosted site offers for
Bird local (health, install scripts, install tickets, relay tokens, the waitlist) to signed-out, signed-in-not-allowed,
allowed and revoked people; tickets that expire or are tampered with; relay tokens revoked; nothing leaked. The local
side (the relay token kept 0600, sent with each relayed search; 403 → Wikipedia) too. Fake Supabase, no network."""

from __future__ import annotations

import json
import os
import stat
import time

import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.harness.tools import search as S
from birds.web import local as L
from birds.web import local_beta as B
from birds.web.server import create_app
from birds.web.settings import Settings
from tests.fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase

KEY = b"b" * 32
EMAIL = "camille@example.org"


@pytest.fixture
def relay_stub(monkeypatch):
    class Stub:
        last = {"backend": "searxng"}

        def search(self, q, n, lang=None):
            return [{"title": "Lyon", "url": "https://fr.wikipedia.org/wiki/Lyon", "snippet": "Ville"}]

    monkeypatch.setattr(S, "make_search", lambda cfg, http: Stub())


def make(beta="closed", **kw):
    fake = FakeSupabase(fixed_code="123456")
    opts = dict(demo_delay=0.0, rate_limit=0, signing="configured", signing_secret=KEY, supabase_url=URL,
                supabase_secret_key=SECRET, supabase_publishable_key=PUBLISHABLE, local_beta=beta,
                local_bird_port=8765)  # fmt: skip
    opts.update(kw)
    app = create_app(Settings(**opts))
    if app.state.accounts.auth is not None:
        app.state.accounts.auth._client = fake.client()
    app.state.quota_shared = None
    return app, fake


def sign_in(c, email=EMAIL):
    c.post("/api/auth/start", json={"email": email})
    assert c.post("/api/auth/verify", json={"email": email, "code": "123456"}).status_code == 200


def health_local(c) -> dict:
    return c.get("/api/health").json()["local_bird"]


def test_defaults_closed_on_the_hosted_deployment_open_elsewhere():
    assert Settings.from_env({"VERCEL": "1"}).local_beta == "closed"
    assert Settings.from_env({"VERCEL": "1", "BIRD_LOCAL_BETA": "open"}).local_beta == "open"
    assert Settings.from_env({}).local_beta == "open" and Settings().local_beta == "open"
    s = Settings.from_env({"BIRD_LOCAL_BETA_EMAILS": " A@b.fr, nope ,c@d.fr"})
    assert s.local_beta_emails == ("a@b.fr", "c@d.fr")


def test_open_beta_changes_nothing():
    app, _ = make(beta="open")
    with TestClient(app) as c:
        assert health_local(c) == {"offered": True}
        r = c.get("/install.sh")
        assert r.status_code == 200 and 'BIRD_BETA_TICKET="${BIRD_BETA_TICKET:-}"' in r.text
        assert c.get("/install.ps1").status_code == 200


def test_closed_signed_out_and_not_allowed_get_nothing_to_install():
    app, fake = make()
    with TestClient(app) as c:
        assert health_local(c) == {"offered": False, "beta": "closed", "signed_in": False, "requested": False}
        for path in ("/install.sh", "/install.ps1", "/install.sh?t=", "/install.sh?t=abc.def"):
            r = c.get(path)
            assert r.status_code == 403 and "bêta fermée" in r.text and "git clone" not in r.text, path
        assert c.post("/api/local/beta/ticket").status_code == 401
        sign_in(c)
        assert health_local(c) == {"offered": False, "beta": "closed", "signed_in": True, "requested": False}
        r = c.post("/api/local/beta/ticket")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "beta_closed"
        # the waitlist
        r = c.post("/api/local/beta/request", json={"message": "Je teste sur un Mac M2"})
        assert r.json() == {"requested": True} and fake.requests[fake.user_id(EMAIL)] == "Je teste sur un Mac M2"
        assert health_local(c)["requested"] is True
        assert c.post("/api/local/beta/request", json={}, headers={"origin": "https://evil.example"}).status_code == 403


def test_allowed_people_get_a_short_lived_ticket_and_the_script_carries_it():
    app, fake = make()
    fake.grant(EMAIL)
    with TestClient(app, base_url="https://bird.test") as c:
        sign_in(c)
        assert health_local(c) == {"offered": True, "beta": "allowed"}
        got = c.post("/api/local/beta/ticket").json()
        ticket = got["ticket"]
        assert got["expires_in"] == 1800 and len(ticket) < 300
        sh = c.get(f"/install.sh?t={ticket}")
        assert sh.status_code == 200 and sh.headers["cache-control"] == "no-store"
        assert f'BIRD_BETA_TICKET="${{BIRD_BETA_TICKET:-{ticket}}}"' in sh.text
        assert 'BIRD_SITE="${BIRD_SITE:-https://bird.test}"' in sh.text
        ps = c.get(f"/install.ps1?t={ticket}")
        assert (
            ps.status_code == 200 and f"else {{ '{ticket}' }}" in ps.text and "$Site = 'https://bird.test'" in ps.text
        )
        # tampered, or another key's
        assert c.get(f"/install.sh?t={ticket[:-2]}xx").status_code == 403
        other = B.LocalBeta(Settings(signing_secret=b"z" * 32, local_beta="closed"), app.state.accounts)
        forged = other.ticket(B.User(fake.user_id(EMAIL), EMAIL), time.time())
        assert c.get(f"/install.sh?t={forged}").status_code == 403


def test_a_ticket_expires_and_a_spoofed_host_never_reaches_the_script():
    app, fake = make()
    fake.grant(EMAIL)
    beta = app.state.local_beta
    with TestClient(app) as c:
        sign_in(c)
        old = beta.ticket(B.User(fake.user_id(EMAIL), EMAIL), time.time() - B.TICKET_TTL - 5)
        assert c.get(f"/install.sh?t={old}").status_code == 403
        ticket = c.post("/api/local/beta/ticket").json()["ticket"]
        r = c.get(f"/install.sh?t={ticket}", headers={"x-forwarded-host": 'evil.example"; rm -rf ~; echo "'})
        assert r.status_code == 200 and "rm -rf ~" not in r.text and "https://www.askbird.io" in r.text


def test_redeem_once_then_the_relay_needs_the_token_and_revocation_stops_it(relay_stub):
    app, fake = make()
    fake.grant(EMAIL)
    beta = app.state.local_beta
    with TestClient(app) as c:
        sign_in(c)
        ticket = c.post("/api/local/beta/ticket").json()["ticket"]
        # an install without a token (an earlier version): a clear refusal
        r = c.post("/api/search/relay", json={"q": "lyon"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "beta_closed"
        got = c.post("/api/local/beta/redeem", json={"ticket": ticket, "label": "Linux"})
        token = got.json()["relay_token"]
        assert got.status_code == 200 and token.startswith("brl_")
        assert token not in json.dumps(fake.installs)  # only its hash is stored
        assert c.post("/api/local/beta/redeem", json={"ticket": ticket}).status_code == 403  # once
        r = c.post("/api/search/relay", json={"q": "lyon"}, headers={"X-Bird-Relay": token})
        assert r.status_code == 200 and r.json()["results"][0]["title"] == "Lyon"
        assert (
            c.post("/api/search/relay", json={"q": "x"}, headers={"X-Bird-Relay": token[:-1] + "Z"}).status_code == 403
        )
        fake.revoke(EMAIL)
        assert (
            c.post("/api/search/relay", json={"q": "x"}, headers={"X-Bird-Relay": token}).status_code == 200
        )  # cached
        beta.forget()  # past the 5-minute check
        r = c.post("/api/search/relay", json={"q": "x"}, headers={"X-Bird-Relay": token})
        assert r.status_code == 403
        assert health_local(c)["beta"] == "closed"  # revoked: offered nothing any more


def test_a_revoked_person_cannot_redeem_a_ticket_issued_before():
    app, fake = make()
    fake.grant(EMAIL)
    with TestClient(app) as c:
        sign_in(c)
        ticket = c.post("/api/local/beta/ticket").json()["ticket"]
        fake.revoke(EMAIL)
        app.state.local_beta.forget()
        assert c.post("/api/local/beta/redeem", json={"ticket": ticket}).status_code == 403
        assert c.get(f"/install.sh?t={ticket}").status_code == 403


def test_the_env_allowlist_bootstraps_and_no_database_fails_closed(relay_stub):
    app, fake = make(local_beta_emails=(EMAIL,))
    with TestClient(app) as c:
        sign_in(c)
        assert health_local(c) == {"offered": True, "beta": "allowed"}
        ticket = c.post("/api/local/beta/ticket").json()["ticket"]
        token = c.post("/api/local/beta/redeem", json={"ticket": ticket}).json()["relay_token"]
        assert c.post("/api/search/relay", json={"q": "x"}, headers={"X-Bird-Relay": token}).status_code == 200
    app, _ = make(supabase_url=None)  # closed, accounts off: nobody
    with TestClient(app) as c:
        assert health_local(c)["offered"] is False and c.get("/install.sh").status_code == 403
        assert c.post("/api/search/relay", json={"q": "x"}).status_code == 403


def test_health_never_leaks_tokens_or_addresses():
    app, fake = make()
    fake.grant(EMAIL)
    with TestClient(app) as c:
        sign_in(c)
        text = c.get("/api/health").text
        assert EMAIL not in text and "brl_" not in text and "ticket" not in text


# ---------------------------------------------------------------- the local side


def test_relay_backend_sends_the_token_and_a_403_says_beta_closed():
    seen = {}

    def handler(request):
        seen["h"] = request.headers.get("x-bird-relay")
        return httpx.Response(403, json={"detail": {"code": "beta_closed"}})

    b = S.RelayBackend(
        "https://bird.test", httpx.Client(transport=httpx.MockTransport(handler)), token="brl_" + "a" * 43
    )
    with pytest.raises(S.SearchError) as e:
        b.search("lyon", 3)
    assert e.value.code == "beta_closed" and seen["h"] == "brl_" + "a" * 43
    nob = S.RelayBackend("https://bird.test", httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(S.SearchError):
        nob.search("lyon", 3)
    assert seen["h"] is None


def test_the_relay_token_is_kept_private_on_the_machine(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("BIRD_RELAY_TOKEN", raising=False)
    assert L.load_relay_token() is None
    token = "brl_" + "b" * 43

    def handler(request):
        assert json.loads(request.content)["ticket"] == "tkt.sig"
        return httpx.Response(200, json={"relay_token": token})

    got = L.redeem("https://bird.test", "tkt.sig", "Linux", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert got == token and L.load_relay_token() == token
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(L.relay_file()).st_mode) == 0o600
        os.chmod(L.relay_file(), 0o644)  # readable by others: not trusted
        assert L.load_relay_token() is None
    monkeypatch.setenv("BIRD_RELAY_TOKEN", token)
    assert L.load_relay_token() == token
    with pytest.raises(ValueError):
        L.redeem(
            "https://bird.test",
            "t",
            "x",
            client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403))),
        )
    with pytest.raises(ValueError):
        L.redeem("file:///etc", "t", "x")
