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

from fake_supabase import PUBLISHABLE, SECRET, URL, FakeSupabase
from fastapi.testclient import TestClient

from birds.harness.tools import search as S
from birds.web import local as L
from birds.web import local_beta as B
from birds.web.server import create_app
from birds.web.settings import Settings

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
    assert Settings.from_env({"VERCEL": "1"}).local_beta == "invite"  # by invitation only, since 07/12/2026
    assert Settings.from_env({"VERCEL": "1", "BIRD_LOCAL_BETA": "closed"}).local_beta == "closed"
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


# ---------------------------------------------------------------- the market data relay (audit 4)


def test_the_quote_relay_needs_the_key_and_a_live_installation(monkeypatch):
    """Bird local keeps the share prices of the online mode: Bird's site relays the licensed feed, with the same
    token, rate and daily limits as the search relay; off without a key; only an instrument of Bird's list."""
    from birds.harness.tools.opendata import finance

    seen = []

    def series(ctx, inst, days, key):
        seen.append((inst.key, days, key))
        return [("2026-11-26", 600.0), ("2026-11-27", 610.5)], {"currency": "EUR", "asof_kind": "close"}

    monkeypatch.setattr(finance, "twelve_series", series)
    app, _ = make()
    with TestClient(app) as c:
        assert c.post("/api/quote/relay", json={"key": "lvmh"}).status_code == 404  # no key: no relay
    app, fake = make(twelvedata_api_key="k-srv", relay_daily=2)
    fake.grant(EMAIL)
    with TestClient(app) as c:
        assert c.post("/api/quote/relay", json={"key": "lvmh"}).json()["detail"]["code"] == "beta_closed"
        sign_in(c)
        ticket = c.post("/api/local/beta/ticket").json()["ticket"]
        token = c.post("/api/local/beta/redeem", json={"ticket": ticket}).json()["relay_token"]
        mine = {"X-Bird-Relay": token}
        assert c.post("/api/quote/relay", json={"key": "lvmh"}, headers={"X-Bird-Relay": token[:-1] + "Z"}
                      ).status_code == 403  # fmt: skip
        assert c.post("/api/quote/relay", json={"key": "bitcoin"}, headers=mine).status_code == 422  # not the feed's
        assert c.post("/api/quote/relay", json={"key": "../x"}, headers=mine).status_code == 422
        r = c.post("/api/quote/relay", json={"key": "lvmh", "days": 31}, headers=mine)
        assert r.status_code == 200 and r.json()["rows"] == [["2026-11-26", 600.0], ["2026-11-27", 610.5]]
        assert r.json()["currency"] == "EUR" and r.json()["source"]["label"] == "Twelve Data"
        assert "k-srv" not in r.text and seen == [("lvmh", 31, "k-srv")]
        c.post("/api/quote/relay", json={"key": "lvmh"}, headers=mine)
        assert c.post("/api/quote/relay", json={"key": "lvmh"}, headers=mine).json()["detail"]["code"] == "quota_reached"


def test_bird_local_quotes_shares_through_the_relay():
    from datetime import UTC, datetime
    from pathlib import Path

    from birds.harness import Config, Context
    from birds.harness.tools.opendata import finance

    sent = []

    class Http:
        def __init__(self, status=200, body=None):
            self.status, self.body = status, body

        def post(self, url, json=None, headers=None, timeout=None):
            sent.append((url, json, headers))
            return httpx.Response(self.status, json=self.body or {})

    cfg = Config(workspace=Path("."), audit_file=None, search_relay_url="https://www.askbird.io/",
                 search_relay_token="brl_tok")  # fmt: skip
    assert finance.usable({"symbols": "LVMH"}, cfg)  # the share is offered, as online
    rows = [[f"2026-11-{d:02d}", 600 + d] for d in range(2, 28)] + [["bad", 1], ["2026-11-28", "NaN"]]
    ctx = Context(config=cfg, http=Http(body={"rows": rows, "currency": "EUR"}), lang="fr", request="cours de LVMH")
    ctx.now = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
    text = finance.get_quote({"symbols": "LVMH", "range": "1m"}, ctx)
    ((url, body, headers),) = sent
    assert url == "https://www.askbird.io/api/quote/relay" and body["key"] == "lvmh"
    assert headers == {"X-Bird-Relay": "brl_tok"}
    (item,) = ctx.step_info["widget"]["items"]
    assert item["last"] == 627.0 and item["asof"] == "2026-11-27"  # only dates and finite closes pass
    assert ctx.step_info["widget"]["sources"][0]["label"] == "Twelve Data" and "627,00 EUR" in text
    ctx = Context(config=cfg, http=Http(status=403), lang="fr", request="")
    with pytest.raises(finance.ToolError, match="closed beta"):
        finance.get_quote({"symbols": "LVMH"}, ctx)
    ctx = Context(config=cfg, http=Http(status=404), lang="fr", request="")
    with pytest.raises(finance.ToolError, match="not connected on this server"):  # a site without the feed
        finance.get_quote({"symbols": "LVMH"}, ctx)


def test_invitation_only_offers_nothing_and_serves_no_script_to_the_uninvited():
    # owner's decision, 07/12/2026: Bird local is no longer proposed; only invited people get an install command
    app, fake = make(beta="invite")
    with TestClient(app) as c:
        assert health_local(c) == {"offered": False, "beta": "invite"}  # nothing for the page to show or ask
        for path in ("/install.sh", "/install.ps1", "/install.ps1?t=abc.def"):
            r = c.get(path)
            assert r.status_code == 403 and "invitation" in r.text and "git clone" not in r.text, path
            assert "github.com" not in r.text  # the 403 names no repository
        sign_in(c)
        assert health_local(c) == {"offered": False, "beta": "invite"}
        assert c.post("/api/local/beta/request", json={}).status_code == 403  # no waitlist either
        assert c.post("/api/local/beta/ticket").status_code == 403
    app, fake = make(beta="invite", local_beta_emails=(EMAIL,))
    with TestClient(app) as c:
        sign_in(c)
        assert health_local(c) == {"offered": True, "beta": "allowed"}  # an invited person keeps everything
        tk = c.post("/api/local/beta/ticket").json()["ticket"]
        assert c.get(f"/install.ps1?t={tk}").status_code == 200
