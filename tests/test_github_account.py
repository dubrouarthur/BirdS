"""The catalogue, repository picker and publication use one GitHub account, with no live services."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from birds.web import codegit_account, codegit_web, tokens
from birds.web.studio import chat_connectors, chat_store, identity, mcp, oauth, seal
from tests import test_codegit_web as web

ADA = identity.Identity("00000000-0000-4000-8000-000000000001", "private@example.invalid")
BOB = identity.Identity("00000000-0000-4000-8000-000000000002")
CID = codegit_account.GITHUB_ID
URL = web.gh.GITHUB_MCP
API = "/api/code/github/"
ROTATED = "gho_" + "Z" * 36


@pytest.fixture
def site(tmp_path, monkeypatch):
    fake = web.FakeGithub()
    state = SimpleNamespace(account=ADA, exchange=0, login="ada", fake=fake, enabled=True)

    def serve(request):
        if request.url.host == "github.com":
            assert request.url.path == "/login/oauth/access_token"
            payload = parse_qs(request.content.decode())
            assert payload["code"] == ["code_abcdefgh"] and payload["client_secret"] == ["test_secret"]
            state.exchange += 1
            return httpx.Response(200, json={"access_token": web.TOKEN, "token_type": "bearer"})
        assert request.url.host == "api.githubcopilot.com"
        response = fake(request)
        msg = json.loads(request.content or "{}")
        if msg.get("params", {}).get("name") == "get_me" and "get_me" not in fake.fail:
            return fake.reply(msg, json.dumps({"login": state.login}))
        return response

    c, _ = web.make_app(tmp_path, fake=serve, monkeypatch=monkeypatch)
    c.app.state.connectors_store = chat_store.MemoryStore()
    conf = SimpleNamespace(access_code="", signing_secret=web.SECRET)
    cfg = chat_connectors.register(c.app, conf, lambda _: None, SimpleNamespace(allow=lambda _: True), lambda _: "-",
                                   SimpleNamespace(key=seal.key_from_env(web.SECRET), policy=mcp.Policy(pin_dns=False)))
    state.cfg, state.client = cfg, c
    monkeypatch.setattr(identity, "current", lambda _: state.account)
    monkeypatch.setattr(codegit_web, "_oauth_cfg", lambda: ("test_id", "test_secret") if state.enabled else None)
    return state


def start(site):
    r = site.client.get(API + "oauth/start", follow_redirects=False)
    assert r.status_code == 302
    args = parse_qs(urlsplit(r.headers["location"]).query)
    assert args["scope"] == ["repo read:user"]
    state = args["state"][0]
    assert ADA.user_id not in str(tokens.verify(state, web.SECRET))
    return {"code": "code_abcdefgh", "state": state}


def connect(site):
    result = site.client.get(API + "oauth/callback", params=start(site))
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert result.headers["referrer-policy"] == "no-referrer"
    assert web.TOKEN not in result.text and ADA.email not in result.text and 'data-error=""' in result.text
    assert f'data-connector="{CID}"' in result.text and "bird_gh_oauth" not in site.client.cookies
    return result.text


def test_catalogue_checks_the_signed_url_before_choosing_github(site, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("No MCP discovery or connection before GitHub consent")

    monkeypatch.setattr(oauth, "discover", forbidden)
    monkeypatch.setattr(mcp.McpClient, "initialize", forbidden)
    c = site.client
    rec = {"url": URL, "name": "GitHub", "auth": "bearer", "source": "bird"}
    body = {"token": chat_connectors.card_token(rec, web.SECRET)}
    assert c.post("/api/connectors/connect", json={"token": body["token"] + "x"}).status_code == 400
    assert c.post("/api/connectors/connect", json=body).json() == {"needs": "github", "start": API + "oauth/start"}
    site.enabled = False
    assert c.post("/api/connectors/connect", json=body).json() == {"needs": "unavailable"}
    assert site.exchange == 0 and not site.fake.calls


def test_chat_catalogue_reports_the_github_sign_in_method(site):
    cards = site.client.get("/api/connectors/catalog").json()["candidates"]
    github = next(c for c in cards if c["url"] == URL)
    assert github["auth"] == "oauth" and "token_url" not in github and "token_note" not in github
    assert site.client.post("/api/connectors/connect", json={"token": github["token"]}).json()["needs"] == "github"


def test_browser_callback_shares_exact_catalogue_identity_and_legacy_seal(site):
    site.account = identity.ANONYMOUS
    assert CID == "c-ca602dd499edea08"
    assert site.client.get(API + "config").json() == {"oauth": True}
    page = connect(site)
    sealed = re.search(r'name="bird-github" content="([^"]+)"', page)[1]
    assert seal.open_sealed(site.cfg.key, sealed, owner="browser", url=URL) == web.TOKEN
    assert site.client.post(API + "repos", json={"sealed": sealed}).json()["login"] == "ada"
    assert site.client.post(API + "repos", json={"sealed": "account"}).status_code == 401
    assert site.cfg.store.data == {}


@pytest.mark.parametrize("after", [identity.ANONYMOUS, BOB])
def test_account_switch_during_consent_stops_before_exchange(site, after):
    params = start(site)
    site.account = after
    assert 'data-error="state"' in site.client.get(API + "oauth/callback", params=params).text
    assert site.exchange == 0 and site.cfg.store.data == {}


def test_account_shared_across_chat_picker_and_publication_then_rotation_and_deletion(site):
    c = site.client
    config = c.get(API + "config")
    assert config.json() == {"oauth": True, "signed": True} and "no-store" in config.headers["cache-control"]
    page = connect(site)
    assert 'content="account"' in page and 'data-count="1"' in page and "bsk1." not in page
    assert c.get(API + "config").json() == {"oauth": True, "signed": True, "account": True}
    public = c.get("/api/connectors").json()["connectors"]
    assert len(public) == 1 and public[0]["url"] == URL and public[0]["saved"]
    assert "bsk1." not in repr(public)
    for action, extra in [("connect", {}), ("repos", {}), ("branches", {"repo": "ada/site"})]:
        r = c.post(API + action, json={"sealed": "account", **extra})
        assert r.status_code == 200 and "bsk1." not in r.text and web.TOKEN not in r.text
        assert site.fake.auth[-1] == "Bearer " + web.TOKEN
    pid = web.new_project(c)["project"]
    req = {"project": pid, "sealed": "account", "mode": "existing", "repo": "ada/site"}
    card = c.post(API + "prepare", json=req).json()
    req["confirm"] = card["confirm"]
    # A token rotation for the same login does not invalidate the user's confirmation.
    box = site.cfg.store.data[ADA.user_id][CID]
    box["token_sealed"] = web.gh.seal_token(ROTATED, ADA.owner, site.cfg.key)
    assert c.post(API + "publish", json=req).status_code == 200
    assert site.fake.auth[-1] == "Bearer " + ROTATED
    site.fake.calls.clear()
    site.login = "bob"
    assert c.post(API + "publish", json=req).status_code == 409
    assert [name for name, args in site.fake.calls] == ["get_me"]
    assert c.delete("/api/connectors/" + CID).status_code == 200
    assert c.post(API + "publish", json=req).status_code == 401
    assert c.post(API + "repos", json={"sealed": "account"}).status_code == 401
    assert c.get(API + "config").json() == {"oauth": True, "signed": True}
    assert [name for name, args in site.fake.calls] == ["get_me"]


def test_excludes_other_accounts_urls_and_mcp_refresh_bundles(site):
    connect(site)
    c = site.client
    site.account = BOB
    assert c.post(API + "connect", json={"sealed": "account"}).status_code == 401
    site.account = ADA
    rec = site.cfg.store.data[ADA.user_id][CID]
    rec["url"] = URL + "readonly"
    assert "account" not in c.get(API + "config").json()
    assert c.post(API + "repos", json={"sealed": "account"}).status_code == 401
    rec["url"] = URL
    rec["token_sealed"] = web.gh.seal_token(web.TOKEN, BOB.owner, site.cfg.key)
    assert c.post(API + "repos", json={"sealed": "account"}).status_code == 401
    rec["token_sealed"] = oauth.seal_bundle(site.cfg.key, {"a": web.TOKEN, "r": "secret"}, owner=ADA.owner, url=URL)
    assert c.post(API + "attach", json={"repo": "ada/site", "sealed": "account"}).status_code == 401
    rec["auth"] = {"kind": "oauth"}
    assert "account" not in c.get(API + "config").json() and not site.fake.auth


@pytest.mark.parametrize(("problem", "expected"), [("Bad credentials", 401), ("GitHub rate limit", 429),
                                                   ("403 Resource not accessible by personal access token", 422)])
def test_account_auth_errors_do_not_trigger_fallback_or_echo_the_secret(site, problem, expected):
    connect(site)
    site.fake.fail["get_me"] = problem + " " + web.TOKEN
    c = site.client
    assert c.post(API + "connect", json={"sealed": "account", "token": ROTATED}).status_code == 422
    r = c.post(API + "repos", json={"sealed": "account"})
    assert r.status_code == expected and web.TOKEN not in r.text and "bsk1." not in r.text
    assert [name for name, args in site.fake.calls] == ["get_me"]


def test_account_confirmation_cannot_be_used_with_a_browser_credential(site):
    connect(site)
    c = site.client
    req = {"project": web.new_project(c)["project"], "sealed": "account", "mode": "new", "repo": "demo"}
    card = c.post(API + "prepare", json=req).json()
    body = {**req, "confirm": card["confirm"], "sealed": web.sealed_for(ADA.owner)}
    assert c.post(API + "publish", json=body).status_code == 409
    assert [name for name, args in site.fake.calls] == ["get_me"]


def test_store_outage_never_downgrades_to_browser_copy(site, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("private database detail")

    monkeypatch.setattr(site.cfg.store, "call", unavailable)
    r = site.client.get(API + "oauth/callback", params=start(site))
    assert 'data-error="store"' in r.text and 'content=""' in r.text
    assert web.TOKEN not in r.text and "private database detail" not in r.text
    assert site.client.post(API + "repos", json={"sealed": "account"}).status_code == 503
