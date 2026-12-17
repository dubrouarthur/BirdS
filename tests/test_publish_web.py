"""« Publier » on the person's Vercel account (birds/web/publish_web.py) against a fake of Vercel's HTTP API
(tests/publish_fakes.py): dormant without its settings, a Bird account, same-origin, the signed card, the warnings,
the key that blocks, the sealed record, the exact egress hosts, and « En ligne » only after Bird's own check."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException

from birds.web import publish_vercel as pv
from birds.web import publish_web, tokens
from birds.web.studio import chat_connectors, chat_store, identity, mcp, seal
from tests import publish_fakes as fk
from tests import test_codegit_web as web

ADA = identity.Identity("00000000-0000-4000-8000-000000000001", "private@example.invalid")
BOB = identity.Identity("00000000-0000-4000-8000-000000000002")
API = "/api/publish/"
PAGE = "<!doctype html><title>Invités</title><h1>Fête</h1>\n"


@pytest.fixture
def site(tmp_path, monkeypatch):
    fake = fk.FakeVercel()
    state = SimpleNamespace(account=ADA, fake=fake, same_origin=True, hosts=[])

    fake.github = github = fk.FakeGithub()
    state.github = github

    state.supabase = supabase = fk.FakeSupabase()  # dormant here: its settings are only set by tests/test_publish_data.py

    def serve(request):
        state.hosts.append(request.url.host)
        return (github if request.url.host == fk.GH_HOST else supabase if request.url.host == fk.SB_HOST else fake)(request)

    monkeypatch.setenv("BIRD_VERCEL_CLIENT_ID", fk.CLIENT_ID)
    monkeypatch.setenv("BIRD_VERCEL_CLIENT_SECRET", fk.CLIENT_SECRET)
    monkeypatch.setenv("BIRD_VERCEL_INTEGRATION_SLUG", "bird-test")
    monkeypatch.setenv("BIRD_PUBLIC_URL", "https://bird.example")
    monkeypatch.setattr(pv, "_pause", lambda s: None)
    c, store = web.make_app(tmp_path, fake=serve, monkeypatch=monkeypatch)
    c.app.state.connectors_store = chat_store.MemoryStore()
    conf = SimpleNamespace(access_code="", signing_secret=web.SECRET)
    cfg = chat_connectors.register(c.app, conf, lambda _: None, SimpleNamespace(allow=lambda _: True), lambda _: "-",
                                   SimpleNamespace(key=seal.key_from_env(web.SECRET), policy=mcp.Policy(pin_dns=False)))
    monkeypatch.setattr(identity, "current", lambda _: state.account)

    def guard_request(request):
        if not state.same_origin:
            raise HTTPException(403, {"code": "forbidden_origin"})

    from birds.web import codegit_web

    publish_web.register(c.app, web.Settings(), guard_request=guard_request, check_access=lambda r: None,
                         rate_allow=lambda r: True, store=store, who=codegit_web.WHO, egress_cfg=web.Cfg(),
                         http_factory=lambda: httpx.Client(transport=httpx.MockTransport(serve)),
                         github_http=lambda: httpx.Client(transport=httpx.MockTransport(serve)))
    state.client, state.store, state.cfg = c, store, cfg
    return state


def connect(site):
    c = site.client
    r = c.get(API + "vercel/oauth/start", follow_redirects=False)
    assert r.status_code == 302
    url = urlsplit(r.headers["location"])
    assert url.netloc == "vercel.com" and url.path == "/integrations/bird-test/new"
    state = parse_qs(url.query)["state"][0]
    assert ADA.user_id not in str(tokens.verify(state, web.SECRET))
    page = c.get(API + "vercel/oauth/callback", params={"code": fk.CODE, "state": state, "configurationId": fk.INSTALL})
    assert page.status_code == 200 and 'data-error=""' in page.text, page.text
    return page


def project(site, files=None):
    files = files or [{"path": "index.html", "text": PAGE}, {"path": "app.js", "text": "window.App = {};\n"}]
    return web.new_project(site.client, files)["project"]


def run(site, body):
    r = site.client.post(API + "run", json=body)
    if r.status_code != 200:
        return r, []
    return r, [json.loads(x) for x in r.text.splitlines() if x.strip()]


def publish(site, pid, **extra):
    card = site.client.post(API + "prepare", json={"project": pid, **extra})
    assert card.status_code == 200, card.text
    r, events = run(site, {"project": pid, **extra, "confirm": card.json()["confirm"]})
    assert r.status_code == 200, r.text
    return card.json(), events


# ---------------------------------------------------------------- dormant


def test_everything_is_dormant_without_the_settings(site, monkeypatch):
    monkeypatch.delenv("BIRD_VERCEL_CLIENT_SECRET")
    c = site.client
    pid = project(site)
    assert publish_web.enabled() is False
    for method, path, body in [("get", "config", None), ("post", "status", {"project": pid}),
                               ("post", "prepare", {"project": pid}), ("post", "run", {"project": pid, "confirm": "x"}),
                               ("post", "unpublish", {"project": pid, "confirm": "x"}),
                               ("get", "vercel/oauth/start", None), ("get", "vercel/oauth/callback", None),
                               ("post", "vercel/disconnect", {"confirm": True})]:
        r = getattr(c, method)(API + path, **({"json": body} if body else {}), **({"follow_redirects": False} if method == "get" else {}))
        assert r.status_code == 404 and r.json()["detail"]["code"] == "publish_off", (path, r.status_code)
    assert site.hosts == []  # nothing left this server
    # and the rest of Bird is as before: the project still opens, the chat's connectors list is empty
    assert c.post("/api/code/project/state", json={"project": pid}).status_code == 200
    assert c.get("/api/connectors").json()["connectors"] == []


def test_the_app_factory_keeps_the_routes_dormant_in_a_plain_deployment(monkeypatch):
    for name in ("BIRD_VERCEL_CLIENT_ID", "BIRD_VERCEL_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    from fastapi.testclient import TestClient

    from birds.web.server import create_app
    from tests.test_web import settings

    c = TestClient(create_app(settings()))
    assert c.get(API + "config").status_code == 404
    assert c.get(API + "vercel/oauth/start", follow_redirects=False).status_code == 404
    # the two answers that tell the page the feature exists carry nothing: no button, no block in Réglages
    assert "publish" not in c.get("/api/connectors/catalog").json()
    assert "publish" not in c.post("/api/code/project/config", json={}).json()
    monkeypatch.setenv("BIRD_VERCEL_CLIENT_ID", fk.CLIENT_ID)
    monkeypatch.setenv("BIRD_VERCEL_CLIENT_SECRET", fk.CLIENT_SECRET)
    assert c.get("/api/connectors/catalog").json()["publish"] is True
    assert c.post("/api/code/project/config", json={}).json()["publish"] is True


def test_a_beta_list_hides_everything_from_the_accounts_outside_it(site, monkeypatch):
    c = site.client
    pid = project(site)
    monkeypatch.setenv("BIRD_PUBLISH_BETA_EMAILS", " Someone@Example.invalid , other@example.invalid")
    # ADA (private@example.invalid) is not on the list: the same answers as switched off, no hint in the two flags
    for method, path, body in [("get", "config", None), ("post", "status", {"project": pid}),
                               ("post", "prepare", {"project": pid}), ("post", "run", {"project": pid, "confirm": "x"}),
                               ("post", "unpublish", {"project": pid, "confirm": "x"}),
                               ("get", "vercel/oauth/start", None), ("get", "vercel/oauth/callback", None),
                               ("post", "vercel/disconnect", {"confirm": True})]:
        r = getattr(c, method)(API + path, **({"json": body} if body else {}), **({"follow_redirects": False} if method == "get" else {}))
        assert r.status_code == 404 and r.json()["detail"]["code"] == "publish_off", (path, r.status_code)
    assert "publish" not in c.post("/api/code/project/config", json={}).json()
    assert site.hosts == []
    assert pv.open_to(SimpleNamespace()) is False  # nobody signed in, or accounts away: closed
    # on the list, whatever the case: everything as without a beta
    monkeypatch.setenv("BIRD_PUBLISH_BETA_EMAILS", "x@example.invalid,PRIVATE@example.INVALID")
    assert c.get(API + "config").json()["enabled"] is True
    assert c.post("/api/code/project/config", json={}).json()["publish"] is True
    connect(site)
    assert c.post(API + "prepare", json={"project": pid}).status_code == 200
    # an empty list is no list
    monkeypatch.setenv("BIRD_PUBLISH_BETA_EMAILS", " , ")
    assert pv.beta_emails() == frozenset() and c.get(API + "config").status_code == 200


def test_the_session_panel_learns_the_address_only_for_an_app_that_is_online(tmp_path):
    from birds.envs import snapshot
    from tests.test_envs_snapshot import repo_with

    repo, shas = repo_with(tmp_path)
    pub = {"host": "invites-ines.vercel.app", "state": "live", "head": shas[-1], "at": 1765400000}
    block, _ = snapshot.changes_block({"publish": pub}, repo)
    assert block["online"] == {"host": "invites-ines.vercel.app", "url": "https://invites-ines.vercel.app",
                               "in_sync": True, "at": "2025-12-10T20:53:20Z"}  # fmt: skip
    assert snapshot.changes_block({"publish": {**pub, "head": shas[0]}}, repo)[0]["online"]["in_sync"] is False
    for meta in ({}, {"publish": {**pub, "state": "offline"}}, {"publish": {**pub, "host": "evil.example"}}, {"publish": "x"}):
        assert "online" not in snapshot.changes_block(meta, repo)[0]


# ---------------------------------------------------------------- account, origin


def test_a_bird_account_is_required(site):
    pid = project(site)
    site.account = identity.ANONYMOUS
    c = site.client
    assert c.get(API + "config").json() == {"enabled": True, "signed": False}
    page = c.get(API + "vercel/oauth/start", follow_redirects=False)  # said on the tab's own page, never raw JSON
    assert page.status_code == 200 and 'data-error="account"' in page.text and "set-cookie" not in {k.lower() for k in page.headers if "bird_vc_oauth=" in page.headers[k] and "Max-Age=600" in page.headers[k]}
    for path, body in [("prepare", {"project": pid}), ("run", {"project": pid, "confirm": "x"}),
                       ("unpublish", {"project": pid, "confirm": "x"}), ("vercel/disconnect", {"confirm": True})]:
        r = c.post(API + path, json=body)
        assert r.status_code == 401 and r.json()["detail"]["code"] == "account_required", path
    assert site.hosts == []


def test_writes_want_a_same_origin_request(site):
    connect(site)
    pid = project(site)
    site.same_origin = False
    c = site.client
    assert c.get(API + "config").status_code == 403
    assert c.get(API + "vercel/oauth/start", follow_redirects=False).status_code == 403
    for path, body in [("status", {"project": pid}), ("prepare", {"project": pid}),
                       ("run", {"project": pid, "confirm": "x"}), ("unpublish", {"project": pid, "confirm": "x"}),
                       ("vercel/disconnect", {"confirm": True})]:
        assert c.post(API + path, json=body).status_code == 403, path


def test_another_persons_project_is_not_found(site):
    connect(site)
    pid = project(site)
    site.account = BOB
    assert site.client.post(API + "status", json={"project": pid}).status_code == 404
    assert site.client.post(API + "prepare", json={"project": pid}).status_code == 404


# ---------------------------------------------------------------- the connection


def test_the_connection_is_one_sealed_account_record_and_never_a_chat_connector(site):
    c = site.client
    assert c.get(API + "config").json() == {"enabled": True, "signed": True, "vercel": {"connected": False}}
    page = connect(site)
    assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "no-referrer"
    assert 'data-team="ines-martin"' in page.text and "<script>" not in page.text
    for secret in (fk.TOKEN, fk.INSTALL, fk.TEAM, "bsk1.", ADA.email):
        assert secret not in page.text
    assert publish_web.COOKIE not in c.cookies
    box = site.cfg.store.data[ADA.user_id][pv.RECORD_ID]
    assert box["url"] == "https://api.vercel.com" and box["auth"] == {"kind": "oauth"}
    assert fk.TOKEN not in json.dumps(box) and fk.INSTALL not in json.dumps(box)
    opened = json.loads(seal.open_sealed(site.cfg.key, box["token_sealed"], owner=ADA.owner, url=pv.RECORD_URL))
    assert opened == {"i": fk.INSTALL, "t": fk.TEAM, "a": fk.TOKEN}
    with pytest.raises(seal.SealError):  # bound to the account and to the host
        seal.open_sealed(site.cfg.key, box["token_sealed"], owner=BOB.owner, url=pv.RECORD_URL)
    with pytest.raises(seal.SealError):
        seal.open_sealed(site.cfg.key, box["token_sealed"], owner=ADA.owner, url="https://api.vercel.com.evil.test")
    cfg = c.get(API + "config")
    assert cfg.json()["vercel"] == {"connected": True, "team": "ines-martin", "apps": []}
    assert "no-store" in cfg.headers["cache-control"]
    for secret in (fk.TOKEN, fk.INSTALL, "bsk1."):
        assert secret not in cfg.text
    # not an MCP connector: absent from the chat's list and from a turn's connectors
    assert c.get("/api/connectors").json()["connectors"] == []
    assert chat_store.mcp_records(site.cfg.store.call("list", ADA.user_id, {})) == []
    assert c.delete("/api/connectors/" + pv.RECORD_ID).status_code == 422


@pytest.mark.parametrize("after", [identity.ANONYMOUS, BOB])
def test_an_account_switch_during_consent_stops_before_the_exchange(site, after):
    c = site.client
    r = c.get(API + "vercel/oauth/start", follow_redirects=False)
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    site.account = after
    assert 'data-error="state"' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE, "state": state}).text
    assert site.fake.exchanges == 0 and site.cfg.store.data == {}


def test_the_callback_refuses_a_forged_missing_or_replayed_state(site, monkeypatch):
    c = site.client
    r = c.get(API + "vercel/oauth/start", follow_redirects=False)
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    assert 'data-error="state"' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE, "state": state + "x"}).text
    c.get(API + "vercel/oauth/start", follow_redirects=False)  # the cookie is cleared by each landing page
    assert 'data-error="state"' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE}).text
    c.get(API + "vercel/oauth/start", follow_redirects=False)  # another start: the old state no longer matches
    assert 'data-error="state"' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE, "state": state}).text
    c.cookies.clear()
    assert 'data-error="state"' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE, "state": state}).text
    assert 'data-error="declined"' in c.get(API + "vercel/oauth/callback", params={"error": "access_denied"}).text
    assert site.fake.exchanges == 0 and site.cfg.store.data == {}
    # the owner may rely on the HttpOnly cookie alone when Vercel does not send the state back
    monkeypatch.setenv("BIRD_VERCEL_STATE_OPTIONAL", "1")
    c.get(API + "vercel/oauth/start", follow_redirects=False)
    assert 'data-error=""' in c.get(API + "vercel/oauth/callback", params={"code": fk.CODE}).text
    assert site.fake.exchanges == 1


def test_a_refused_exchange_says_so_without_detail(site):
    c = site.client
    r = c.get(API + "vercel/oauth/start", follow_redirects=False)
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    page = c.get(API + "vercel/oauth/callback", params={"code": "code_wrong_wrong_wrong", "state": state})
    assert 'data-error="exchange"' in page.text and site.cfg.store.data == {}


def test_disconnect_removes_the_access_at_vercel_and_the_record(site):
    connect(site)
    c = site.client
    assert c.post(API + "vercel/disconnect", json={}).status_code == 422
    assert c.post(API + "vercel/disconnect", json={"confirm": True}).json() == {"ok": True, "revoked": True}
    assert site.fake.removed == [fk.INSTALL]
    assert pv.RECORD_ID not in site.cfg.store.data[ADA.user_id]
    assert c.get(API + "config").json()["vercel"] == {"connected": False}
    assert c.post(API + "prepare", json={"project": project(site)}).status_code == 409


# ---------------------------------------------------------------- the card and the publication


def test_publish_a_static_app_with_the_signed_card_real_steps_and_birds_own_check(site):
    connect(site)
    pid = project(site)
    c = site.client
    st = c.post(API + "status", json={"project": pid}).json()
    assert st["publication"] is None and st["signed"] and st["vercel"]["connected"]
    site.hosts.clear()
    card = c.post(API + "prepare", json={"project": pid}).json()
    assert card["mode"] == "new" and card["name"] == "ma-page" and card["address"] == "ma-page.vercel.app"
    assert card["address_final"] is False and card["team"] == "ines-martin" and card["version"] == 1
    assert card["count"] == 2 and card["bytes"] == len(PAGE.encode()) + 17 and card["files"] == ["app.js", "index.html"]
    assert card["blocked"] == [] and card["ack"] == [] and card["expires_in"] == 600
    assert site.hosts == []  # the card sends nothing anywhere
    for secret in (fk.TOKEN, fk.SHORT, fk.INSTALL, "bsk1."):
        assert secret not in json.dumps(card)
    assert c.post(API + "run", json={"project": pid, "confirm": card["confirm"] + "x"}).status_code == 400
    assert site.fake.projects == {}
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert r.headers["content-type"].startswith("application/x-ndjson")
    steps = [(e["step"], e["state"]) for e in events if "step" in e]
    assert steps == [("project", "run"), ("project", "done"), ("upload", "run"), ("upload", "run"), ("upload", "run"),
                     ("upload", "done"), ("deploy", "run"), ("deploy", "done"), ("verify", "run"), ("verify", "done")]
    assert [e.get("done") for e in events if e.get("step") == "upload"] == [0, 1, 2, 2]
    done = events[-1]
    assert done["done"] is True and done["exact"] is True and done["version"] == 1
    pub = done["publication"]
    assert pub["url"] == "https://ma-page.vercel.app" and pub["state"] == "live" and pub["current"] == 1
    assert pub["versions"][0]["verified"] is True and pub["team"] == "ines-martin"
    for secret in (fk.TOKEN, fk.SHORT, fk.INSTALL, "prj_", "dpl_"):
        assert secret not in r.text
    # exact hosts only: the API, then the published address
    assert set(site.hosts) == {"api.vercel.com", "ma-page.vercel.app"}
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == PAGE.encode()
    assert site.fake.auth[-1] == "Bearer " + fk.SHORT  # a one-hour token for the operation
    meta = site.store.meta(pid)["publish"]
    assert meta["state"] == "live" and meta["project"].startswith("prj_") and meta["versions"][0]["deployment"]
    st = c.post(API + "status", json={"project": pid}).json()
    assert st["behind"] == 0 and st["publication"]["url"] == "https://ma-page.vercel.app"
    assert "prj_" not in json.dumps(st) and "dpl_" not in json.dumps(st)
    apps = c.get(API + "config").json()["vercel"]["apps"]
    assert [(a["name"], a["state"], a["host"]) for a in apps] == [("ma-page", "live", "ma-page.vercel.app")]


def test_a_stale_card_is_refused_and_nothing_is_sent(site):
    connect(site)
    pid = project(site)
    c = site.client
    card = c.post(API + "prepare", json={"project": pid}).json()
    c.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "<p>2</p>"}]})
    site.hosts.clear()
    r = c.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"
    # another address than the one the card showed
    card = c.post(API + "prepare", json={"project": pid}).json()
    r = c.post(API + "run", json={"project": pid, "name": "autre-nom", "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"
    # a card of another project
    other = project(site)
    r = c.post(API + "run", json={"project": other, "confirm": card["confirm"]})
    assert r.status_code == 409
    assert site.hosts == [] and site.fake.projects == {}


def test_an_expired_card_is_refused(site, monkeypatch):
    connect(site)
    pid = project(site)
    monkeypatch.setattr(publish_web, "CONFIRM_TTL", -5)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    r = site.client.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "confirm_invalid"


def test_a_card_does_not_survive_a_change_of_vercel_connection(site):
    connect(site)
    pid = project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    box = site.cfg.store.data[ADA.user_id][pv.RECORD_ID]
    other = json.dumps({"i": "icfg_another0000000000001", "t": fk.TEAM, "a": fk.TOKEN})
    box["token_sealed"] = seal.seal(site.cfg.key, other, owner=ADA.owner, url=pv.RECORD_URL)
    r = site.client.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "confirm_stale"


def test_an_executable_needs_its_tick(site):
    connect(site)
    pid = project(site, [{"path": "index.html", "text": PAGE}, {"path": "outil.exe", "text": "MZ pas vraiment"}])
    c = site.client
    card = c.post(API + "prepare", json={"project": pid}).json()
    assert card["ack"] == ["executables"] and card["report"]["executables"][0]["path"] == "outil.exe"
    r = c.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 409 and r.json()["detail"] | {"message": ""} == {
        "code": "ack_required", "message": "", "missing": ["executables"]}
    assert site.fake.projects == {}
    r, events = run(site, {"project": pid, "confirm": card["confirm"], "ack": ["executables"]})
    assert events[-1]["done"] is True


@pytest.mark.parametrize("files, why", [
    ([{"path": "config.js", "text": 'const k = "sk_live_' + "a" * 24 + '";\n'}], "api_key"),
    ([{"path": ".env.local", "text": "A=1\n"}, {"path": "keys/id_rsa", "text": "x"}], "name"),
    ([{"path": "db.js", "text": 'const key = "sb_secret_' + "b" * 30 + '";\n'}], "supabase_secret"),
])
def test_a_key_in_a_file_blocks_publishing_without_any_tick_box(site, files, why):
    connect(site)
    pid = project(site, [{"path": "index.html", "text": PAGE}, *files])
    c = site.client
    card = c.post(API + "prepare", json={"project": pid}).json()
    assert card["blocked"] and card["blocked"][0]["why"] == why and "confirm" not in card
    # a confirmation signed for the same files by other means does not pass either
    forged = tokens.sign({"k": "publish", "p": "x"}, web.SECRET, 600)
    assert c.post(API + "run", json={"project": pid, "confirm": forged, "ack": ["secrets"]}).status_code == 409
    site.hosts.clear()
    from birds.web import codegit_web

    good = tokens.sign({"k": "publish", "p": _key(pid), "inst": _inst()}, web.SECRET, 600)
    r = c.post(API + "run", json={"project": pid, "confirm": good, "ack": ["secrets", "executables"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "secret_found"
    assert site.hosts == [] and site.fake.projects == {} and codegit_web.STORE is site.store


def _key(pid):
    import hashlib
    import hmac

    return hmac.new(web.SECRET, ("publish-project:" + pid).encode(), hashlib.sha256).hexdigest()[:24]


def _inst():
    import hashlib

    return hashlib.sha256(fk.INSTALL.encode()).hexdigest()[:16]


def test_hidden_files_stay_home_and_an_app_without_a_home_page_is_refused(site):
    connect(site)
    c = site.client
    pid = project(site, [{"path": "index.html", "text": PAGE}, {"path": ".github/workflows/x.yml", "text": "on: push\n"}])
    card, events = publish(site, pid)
    assert card["hidden"] == [".github/workflows/x.yml"] and card["count"] == 1
    assert set(site.fake.sites["ma-page.vercel.app"]) == {"index.html"}
    other = project(site, [{"path": "main.py", "text": "print(1)\n"}])
    r = c.post(API + "prepare", json={"project": other})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_index"
    r = c.post(API + "prepare", json={"project": other, "name": "Pas Un Slug"})
    assert r.status_code == 422


def test_a_bad_address_is_refused_and_a_taken_one_proposes_another(site):
    connect(site)
    pid = project(site)
    c = site.client
    for bad in ("-a", "a--b", "a_b", "x" * 60, "é"):
        assert c.post(API + "prepare", json={"project": pid, "name": bad}).status_code == 422, bad
    first = project(site)
    publish(site, first, name="invites")
    card = c.post(API + "prepare", json={"project": pid, "name": "invites"}).json()
    r, events = run(site, {"project": pid, "name": "invites", "confirm": card["confirm"]})
    err = events[-1]["error"]
    assert err["code"] == "vercel_name_taken" and err["hint"] == "invites-2" and "invites-2" in err["message"]
    assert site.store.meta(pid).get("publish") is None


def test_the_address_is_the_one_vercel_gave_never_a_guess(site):
    connect(site)
    site.fake.taken.add("ma-page.vercel.app")
    pid = project(site)
    card, events = publish(site, pid)
    assert card["address"] == "ma-page.vercel.app" and card["address_final"] is False
    assert events[-1]["publication"]["url"] == "https://ma-page-ines.vercel.app"


@pytest.mark.parametrize("what, code, state", [("verify", "verify_failed", "unverified"),
                                               ("protected", "verify_protected", "unverified")])
def test_a_page_that_does_not_answer_is_never_called_online(site, what, code, state):
    connect(site)
    pid = project(site)
    if what == "protected":
        site.fake.protected = True
    else:
        site.fake.fail.add("verify")
    card, events = publish(site, pid)
    assert ("verify", "failed") in [(e.get("step"), e.get("state")) for e in events]
    last = events[-1]
    assert "done" not in last and last["error"]["code"] == code and last["publication"]["state"] == state
    assert last["publication"]["versions"][0]["verified"] is False
    assert site.store.meta(pid)["publish"]["state"] == "unverified"
    app_row = site.client.get(API + "config").json()["vercel"]["apps"][0]
    assert app_row["state"] == "unverified"


@pytest.mark.parametrize("what, step, code", [("upload", "upload", "vercel_upload"), ("deploy", "deploy", "vercel_refused"),
                                              ("build", "deploy", "vercel_build"), ("alias", "deploy", "vercel_alias")])
def test_a_refusal_names_its_step_keeps_the_previous_version_and_never_quotes_vercel(site, what, step, code):
    connect(site)
    pid = project(site)
    publish(site, pid)
    site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "<p>v2</p>"}]})
    site.fake.fail.add(what)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    err = events[-1]["error"]
    assert err["code"] == code and err["step"] == step and "secret detail" not in r.text and fk.TOKEN not in r.text
    meta = site.store.meta(pid)["publish"]
    assert meta["current"] == 1 and meta["state"] == "live" and len(meta["versions"]) == 1
    assert site.fake.sites["ma-page.vercel.app"]["index.html"] == PAGE.encode()


def test_a_lost_connection_asks_to_reconnect(site):
    connect(site)
    pid = project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    site.fake.short_lived = False
    site.fake.fail.add("auth")
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 200 and events[-1]["error"]["code"] == "vercel_lost"
    box = site.cfg.store.data[ADA.user_id][pv.RECORD_ID]
    box["token_sealed"] = "bsk1.garbage"
    r = site.client.post(API + "prepare", json={"project": pid})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "vercel_lost"


def test_an_integration_with_short_lived_tokens_only_connects_and_publishes(site):
    site.fake.no_long_token = True
    connect(site)
    sealed = site.cfg.store.call("secrets", ADA.user_id, {"ids": [pv.RECORD_ID]})["secrets"][pv.RECORD_ID]
    assert fk.TOKEN not in seal.open_sealed(site.cfg.key, sealed, owner=ADA.owner, url=pv.RECORD_URL)
    assert site.client.get(API + "config").json()["vercel"]["team"] == "ines-martin"
    pid = project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    r = site.client.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert json.loads(r.text.strip().splitlines()[-1])["done"] is True
    assert set(site.fake.auth) == {"Bearer " + fk.SHORT}


def test_the_token_kept_at_install_serves_when_no_short_lived_one_is_issued(site):
    connect(site)
    site.fake.short_lived = False
    card, events = publish(site, project(site))
    assert events[-1]["done"] is True and site.fake.auth[-1] == "Bearer " + fk.TOKEN


def test_the_number_of_live_apps_is_limited(site, monkeypatch):
    monkeypatch.setenv("BIRD_PUBLISH_LIMIT", "1")
    connect(site)
    publish(site, project(site), name="une")
    other = project(site)
    r = site.client.post(API + "prepare", json={"project": other, "name": "deux"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "limit_apps"


# ---------------------------------------------------------------- the client alone


def test_calls_leave_only_for_exact_hosts(monkeypatch):
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["76.76.21.21"])
    seen = []

    def serve(request):
        seen.append(request.url.host)
        return httpx.Response(200, content=b"<h1>x</h1>", headers={"content-type": "text/html"})

    http = httpx.Client(transport=httpx.MockTransport(serve))
    for url, hosts in [("https://api.vercel.com.evil.test/v2/user", {"api.vercel.com"}),
                       ("http://api.vercel.com/v2/user", {"api.vercel.com"}),
                       ("https://api.vercel.com:8443/v2/user", {"api.vercel.com"}),
                       ("https://user@api.vercel.com/v2/user", {"api.vercel.com"})]:
        with pytest.raises(pv.VercelError) as e:
            pv._request(http, web.Cfg(), "GET", url, hosts)
        assert e.value.code == "egress"
    for host in ("evil.test", "x.vercel.app.evil.test", "a.b.vercel.app", "vercel.app", "127.0.0.1", "UPPER.vercel.app"):
        assert pv.verify(host, b"<h1>x</h1>", http, web.Cfg(), tries=1) == {"ok": False, "why": "address"}
    assert seen == []
    assert pv.verify("ok-app.vercel.app", b"<h1>x</h1>", http, web.Cfg(), tries=1) == {"ok": True, "exact": True, "status": 200}
    assert seen == ["ok-app.vercel.app"]
    # a private address behind the name is refused by the guard
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["10.0.0.8"])
    assert pv.verify("ok-app.vercel.app", b"", http, web.Cfg(), tries=1) == {"ok": False, "why": "egress"}


def test_redirects_are_never_followed_and_a_login_wall_is_not_online(monkeypatch):
    monkeypatch.setattr("birds.harness.guard.resolve", lambda host: ["76.76.21.21"])
    monkeypatch.setattr(pv, "_pause", lambda s: None)
    seen = []

    def serve(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"location": "https://vercel.com/login?next=x"})

    http = httpx.Client(transport=httpx.MockTransport(serve))
    assert pv.verify("ok-app.vercel.app", b"x", http, web.Cfg()) == {"ok": False, "why": "protected"}
    assert len(seen) == 1


def test_names_and_settings():
    assert pv.slug_of("Invités de la fête !") == "invites-de-la-fete"
    assert pv.slug_of("  ") == "app-bird" and pv.slug_of("a" * 90) == "a" * 52
    assert pv.valid_slug("invites-ines") and not pv.valid_slug("Invites") and not pv.valid_slug("a--b")
    assert re.fullmatch(r"[0-9a-f]{40}", pv.file_entries({"a": b"x"})[0]["sha"])
    assert pv.hard_secrets({"a.js": b'"sb_secret_abcdefghijklmnop"', "b.js": b"sb_publishable_abc"}) == ["a.js"]


def test_messages_are_bilingual_and_never_name_hardware():
    for code, pair in publish_web.MESSAGES.items():
        assert set(pair) == {"fr", "en"} and pair["fr"] and pair["en"], code
        assert not re.search(r"(?i)gpu|serveur de calcul|carte graphique", pair["fr"] + pair["en"])


# ---------------------------------------------------------------- lot 2: new version, rollback, take offline


def test_a_new_version_a_rollback_and_taking_the_app_offline(site):
    connect(site)
    pid = project(site)
    c = site.client
    publish(site, pid)
    first = c.post(API + "status", json={"project": pid}).json()
    host, v1 = first["publication"]["host"], first["publication"]["versions"][0]
    assert first["behind"] == 0 and first["publication"]["state"] == "live" and v1["n"] == 1
    # Bird moves ahead: the status counts it, the new card is an update of the same address
    c.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "<p>2</p>"}]})
    assert c.post(API + "status", json={"project": pid}).json()["behind"] == 1
    card, events = publish(site, pid)
    assert card["address"] == host and events[-1]["done"] is True
    assert len(site.fake.projects) == 1  # the same Vercel project, a new deployment
    assert site.fake.sites[host]["index.html"].endswith(b"<p>2</p>")
    now = c.post(API + "status", json={"project": pid}).json()
    assert now["behind"] == 0 and now["publication"]["current"] == 2 and [v["n"] for v in now["publication"]["versions"]] == [2, 1]
    # « Revenir à cette version »: only a head that was published, through a card of its own
    assert c.post(API + "prepare", json={"project": pid, "head": "0" * 40}).status_code in (404, 409, 422)
    card, events = publish(site, pid, head=v1["head"])
    assert events[-1]["done"] is True and not site.fake.sites[host]["index.html"].endswith(b"<p>2</p>")
    back = c.post(API + "status", json={"project": pid}).json()
    assert back["publication"]["current"] == 3 and back["publication"]["versions"][0]["of"] == 1
    assert back["behind"] == 1  # Bird's newest version is not the one online
    # « Retirer du web »: a signed card of its own; a publish card does not do it
    wrong = c.post(API + "prepare", json={"project": pid}).json()
    r = c.post(API + "unpublish", json={"project": pid, "action": "unpublish", "confirm": wrong["confirm"]})
    assert r.status_code == 409 and site.fake.projects
    off = c.post(API + "prepare", json={"project": pid, "action": "unpublish"}).json()
    assert off["action"] == "unpublish" and off["host"] == host
    r = c.post(API + "unpublish", json={"project": pid, "action": "unpublish", "confirm": off["confirm"]})
    assert r.status_code == 200, r.text
    assert site.fake.projects == {} and host not in site.fake.sites
    gone = c.post(API + "status", json={"project": pid}).json()
    assert gone["publication"]["state"] == "offline" and len(gone["publication"]["versions"]) == 3  # the history stays
    assert c.get(API + "config").json()["vercel"]["apps"] == []
    # the same card twice: nothing left to remove
    r = c.post(API + "unpublish", json={"project": pid, "action": "unpublish", "confirm": off["confirm"]})
    assert r.status_code == 409
    # and it can go online again
    _, events = publish(site, pid)
    assert events[-1]["done"] is True


# ---------------------------------------------------------------- review of lot 1 and 2


def test_ready_is_not_online_until_the_address_is_assigned(site, monkeypatch):
    connect(site)
    pid = project(site)
    site.fake.alias_polls = 3  # READY three polls before the production address serves the new files
    publish(site, pid)
    site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "<p>v2</p>"}]})
    _, events = publish(site, pid)
    assert events[-1]["done"] is True and events[-1]["exact"] is True  # the new page, not the previous one
    polls = [c for c in site.fake.calls if "/v13/deployments/" in c[1]]
    assert len(polls) >= 2 * (site.fake.polls_before_ready + 3 - 1)
    ready = {"readyState": "READY", "alias": ["ma-page.vercel.app"]}
    assert pv._deployment("dpl_1", {**ready, "aliasAssigned": False})["assigned"] is False
    assert pv._deployment("dpl_1", {**ready, "aliasAssigned": 1766000000000})["assigned"] is True
    assert pv._deployment("dpl_1", ready)["assigned"] is True and pv._deployment("dpl_1", {"readyState": "READY"})["assigned"] is False


def test_the_files_are_served_as_they_are_whatever_the_tree_looks_like(site):
    connect(site)
    files = [{"path": "index.html", "text": PAGE}, {"path": "public/logo.txt", "text": "x"},
             {"path": "package.json", "text": '{"scripts":{"build":"echo no"}}'}]
    pid = project(site, files)
    publish(site, pid)
    assert site.fake.settings_seen == [{"framework": None, "buildCommand": "", "installCommand": "", "outputDirectory": "."}]
    assert pv.needs_pinning(["a/public/x", "index.html"]) is False and pv.needs_pinning(["vercel.json"]) is True
    # Vercel refuses the pinned settings: such a tree is not published at all rather than served differently
    site.fake.refuse_pinned = True
    site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "2"}]})
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    _, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "vercel_settings" and site.store.meta(pid)["publish"]["current"] == 1
    # a plain tree goes through with the documented minimal settings
    plain = project(site)
    _, events = publish(site, plain, name="simple")
    assert events[-1]["done"] is True and site.fake.settings_seen[-1] == {"framework": None}


def test_another_vercel_connection_never_reports_offline_and_never_updates_in_silence(site):
    connect(site)
    pid = project(site)
    publish(site, pid)
    assert site.store.meta(pid)["publish"]["inst"] == publish_web.hashlib.sha256(fk.INSTALL.encode()).hexdigest()[:16]
    # the person reconnects another Vercel account: same Bird project, another installation
    m = site.store.meta(pid)
    m["publish"]["inst"] = "0" * 16
    site.store.write_meta(pid, m)
    c = site.client
    r = c.post(API + "prepare", json={"project": pid, "action": "unpublish", "lang": "fr"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "other_connection" and "autre connexion" in r.json()["detail"]["message"]
    assert site.store.meta(pid)["publish"]["state"] == "live" and site.fake.projects  # nothing said offline, nothing deleted
    card = c.post(API + "prepare", json={"project": pid, "name": "ailleurs"}).json()
    assert card["mode"] == "new" and card["other"] is True and card["address_final"] is False


def test_an_update_whose_project_is_gone_stops_and_the_next_card_is_a_new_publication(site):
    connect(site)
    pid = project(site)
    publish(site, pid)
    site.client.post("/api/code/project/commit", json={"project": pid, "files": [{"path": "index.html", "text": PAGE + "2"}]})
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    site.fake.projects.clear()
    _, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "vercel_gone" and site.fake.projects == {}  # no project created in silence
    assert site.store.meta(pid)["publish"]["state"] == "offline"
    assert site.client.post(API + "prepare", json={"project": pid}).json()["mode"] == "new"


def test_a_first_publication_that_fails_after_the_project_exists_is_retried_as_an_update(site, monkeypatch):
    connect(site)
    pid = project(site)
    site.fake.fail.add("upload")
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    _, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["error"]["code"] == "vercel_upload" and len(site.fake.projects) == 1
    pub = site.store.meta(pid)["publish"]
    assert pub["state"] == "pending" and pub["project"] in site.fake.projects
    status = site.client.post(API + "status", json={"project": pid}).json()
    assert status["publication"]["state"] == "pending" and status["publication"]["url"] is None
    # it holds its place in the limit
    monkeypatch.setenv("BIRD_PUBLISH_LIMIT", "1")
    other = project(site)
    r = site.client.post(API + "prepare", json={"project": other, "name": "autre"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "limit_apps"
    # the retry updates the project Bird created: no second project, no « name taken » by ourselves
    site.fake.fail.clear()
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    assert card["mode"] == "update" and card["address_final"] is False
    _, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True and len(site.fake.projects) == 1
    # and a project that never went online can be removed
    off = site.client.post(API + "prepare", json={"project": pid, "action": "unpublish"}).json()
    assert site.client.post(API + "unpublish", json={"project": pid, "action": "unpublish", "confirm": off["confirm"]}).status_code == 200


def test_the_limit_counts_what_is_not_offline_and_is_checked_again_at_the_run(site, monkeypatch):
    connect(site)
    monkeypatch.setenv("BIRD_PUBLISH_LIMIT", "1")
    a, b = project(site), project(site)
    card_a = site.client.post(API + "prepare", json={"project": a, "name": "un"}).json()
    card_b = site.client.post(API + "prepare", json={"project": b, "name": "deux"}).json()  # two cards side by side
    site.fake.fail.add("verify")
    _, events = run(site, {"project": a, "name": "un", "confirm": card_a["confirm"]})
    assert site.store.meta(a)["publish"]["state"] == "unverified"  # not « live », and it counts
    r = site.client.post(API + "run", json={"project": b, "name": "deux", "confirm": card_b["confirm"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "limit_apps" and len(site.fake.projects) == 1
    # the place is given back after a refusal: the same project can be tried again
    r = site.client.post(API + "run", json={"project": b, "name": "deux", "confirm": card_b["confirm"]})
    assert r.json()["detail"]["code"] == "limit_apps"


def test_a_disconnect_during_a_publication_is_not_undone_by_its_end(site, monkeypatch):
    connect(site)
    pid = project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    real = pv.verify

    def leave_meanwhile(*a, **k):  # « Déconnecter » lands while the page is being checked
        site.cfg.store.call("delete", ADA.user_id, {"id": pv.RECORD_ID})
        return real(*a, **k)

    monkeypatch.setattr(pv, "verify", leave_meanwhile)
    _, events = run(site, {"project": pid, "confirm": card["confirm"]})
    assert events[-1]["done"] is True
    assert site.cfg.store.call("list", ADA.user_id, {})["connectors"] == []
    assert site.client.get(API + "config").json()["vercel"] == {"connected": False}


def test_the_app_list_stays_small_enough_for_its_column(site):
    connect(site)
    rec = {"id": pv.RECORD_ID, "url": pv.RECORD_URL, "label": "Vercel", "auth": {"kind": "oauth"}, "tools": [],
           "about": {"team": "ines-martin", "apps": [{"k": f"k{i}", "name": "n" * 52, "host": "h" * 60 + ".vercel.app",
                                                     "state": "offline", "title": "t" * 80} for i in range(39)]}}  # fmt: skip
    sealed = site.cfg.store.call("secrets", ADA.user_id, {"ids": [pv.RECORD_ID]})["secrets"][pv.RECORD_ID]
    site.cfg.store.call("save", ADA.user_id, {"connector": rec, "token_sealed": sealed})
    pid = project(site)
    publish(site, pid)
    about = next(r for r in site.cfg.store.call("list", ADA.user_id, {})["connectors"] if r["id"] == pv.RECORD_ID)["about"]
    assert len(json.dumps(about, ensure_ascii=False).encode()) <= publish_web.ABOUT_BYTES
    assert about["apps"][0]["state"] == "live" and set(about["apps"][0]) == {"k", "name", "host", "state", "title"}


def test_a_busy_token_endpoint_is_not_an_expired_connection_and_a_refused_grant_is(site):
    connect(site)
    pid = project(site)
    card = site.client.post(API + "prepare", json={"project": pid}).json()
    site.fake.fail.add("token_busy")
    r = site.client.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 502 and r.json()["detail"]["code"] == "vercel_unreachable"
    site.fake.fail = {"token"}  # the installation was removed at Vercel (invalid_grant): the install-time token is not tried
    site.fake.auth.clear()
    r = site.client.post(API + "run", json={"project": pid, "confirm": card["confirm"]})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "vercel_lost"
    assert "Bearer " + fk.TOKEN not in site.fake.auth
    site.fake.fail.clear()
    r, events = run(site, {"project": pid, "confirm": card["confirm"]})  # and the place was given back each time
    assert events[-1]["done"] is True


def test_a_403_asks_for_all_projects_only_when_the_installation_is_limited_to_some(site):
    connect(site)
    pid = project(site)
    site.fake.fail.add("scope")
    card = site.client.post(API + "prepare", json={"project": pid, "lang": "fr"}).json()
    _, events = run(site, {"project": pid, "confirm": card["confirm"], "lang": "fr"})
    err = events[-1]["error"]  # the person allowed every project: Bird does not tell them to do it again
    assert err["code"] == "vercel_forbidden" and err["step"] == "project" and "Tous les projets" not in err["message"]
    assert site.fake.projects == {} and "publish" not in site.store.meta(pid)
    site.fake.fail.clear()
    # created plain (Vercel refuses the protection setting to an integration): Bird's own check then decides
    card = site.client.post(API + "prepare", json={"project": pid, "lang": "fr"}).json()
    _, events = run(site, {"project": pid, "confirm": card["confirm"], "lang": "fr"})
    assert events[-1]["done"] is True and len(site.fake.projects) == 1
    other = project(site)
    site.fake.fail.add("scope")
    pid = other
    site.fake.selection = "selected"
    card = site.client.post(API + "prepare", json={"project": pid, "name": "autre", "lang": "fr"}).json()
    _, events = run(site, {"project": pid, "name": "autre", "confirm": card["confirm"], "lang": "fr"})
    assert events[-1]["error"]["code"] == "vercel_scope" and "Tous les projets" in events[-1]["error"]["message"]
    assert not any(fk.TOKEN in json.dumps(e) or "secret detail" in json.dumps(e) for e in events)


def test_only_birds_own_page_starts_a_connection_and_refusals_are_localized(site):
    c = site.client
    r = c.get(API + "vercel/oauth/start", headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 200 and 'data-error="origin"' in r.text and "location" not in r.headers
    assert c.get(API + "vercel/oauth/start", headers={"Sec-Fetch-Site": "same-origin"}, follow_redirects=False).status_code == 302
    r = c.post(API + "status", json={"project": "cp_" + "f" * 32, "lang": "fr"})
    assert r.status_code == 404 and r.json()["detail"]["message"] == "Ce projet est introuvable."
    r = c.post(API + "vercel/disconnect", json={"lang": "en"})
    assert r.status_code == 422 and r.json()["detail"]["message"] == "Confirm first."
    for code in ("not_found", "rate_limited", "confirm_required", "other_connection", "vercel_gone", "vercel_alias", "vercel_settings"):
        assert publish_web.MESSAGES[code]["fr"] != publish_web.MESSAGES[code]["en"]


def test_the_vercel_record_is_outside_the_twenty_connectors_both_ways(site):
    def mcp(i):
        return {"connector": {"id": f"c{i}", "label": "x", "url": "https://mcp.example.org", "auth": {"kind": "none"}, "tools": []}}

    for i in range(19):
        site.cfg.store.call("save", ADA.user_id, mcp(i))
    connect(site)
    site.cfg.store.call("save", ADA.user_id, mcp(19))  # the twentieth connector is still accepted with Vercel connected
    site.client.post(API + "vercel/disconnect", json={"confirm": True})
    connect(site)  # and Vercel still connects with twenty connectors
    assert site.client.get(API + "config").json()["vercel"]["connected"] is True
    with pytest.raises(Exception, match="limit_connectors"):
        site.cfg.store.call("save", ADA.user_id, mcp(20))
    sql = (Path(__file__).resolve().parents[1] / "deploy/supabase/migrations/20261217100000_publish_quota.sql").read_text()
    assert "'publish-vercel', 'publish-supabase'" in sql and "c.id <> all(v_free)) >= 20" in sql
