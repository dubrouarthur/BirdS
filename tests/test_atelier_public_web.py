"""Public Web settings affect only the project owner's private Atelier readers."""

from __future__ import annotations

import httpx
import pytest

from birds.envs import public_web
from birds.harness import guard
from birds.harness.tools import search
from birds.web import atelier_sources, atelier_turn
from birds.web.studio import identity
from tests.test_atelier_turn import scenario as scenario
from tests.test_engine_execute import Backend, fresh, world
from tests.test_session_panel_web import make, new_project, panel_plan

SET = "/api/session/public-web"
GET = "/api/session/state"
USER = identity.Identity("11111111-1111-4111-8111-111111111111", "owner@example.com", None)
HOST = "docs.python.org"
URL = "https://" + HOST + "/3/library/functions.html"
POLICY = {"mode": "hosts", "hosts": [HOST]}
CONTEXT = {public_web.KEY: POLICY}
AUTO = {"mode": "auto", "hosts": []}


@pytest.fixture
def project(tmp_path, monkeypatch):
    client, store = make(tmp_path)
    panel_plan(client, USER.user_id, "pro")
    monkeypatch.setattr(identity, "current", lambda _: USER)
    monkeypatch.setenv("BIRD_ATELIER", "owner")
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier:owner")
    monkeypatch.setenv("BIRD_ATELIER_RAILWAY_ENVIRONMENT", atelier_turn.ENVIRONMENT)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda settings: None)
    return client, store, new_project(client, 1)


def test_panel_uses_the_running_workshops_idle_timeout_and_refreshes_on_change(project, monkeypatch):
    from types import SimpleNamespace

    client, _, pid = project
    ready = SimpleNamespace(ready=True, url="https://runner.example.com", token="test")
    manager = SimpleNamespace(idle_min=15, peek=lambda owner, key: ready)
    monkeypatch.setattr(atelier_turn, "manager_for", lambda settings: manager)
    monkeypatch.setattr(atelier_turn, "runner_issue", lambda health: "")
    monkeypatch.setattr(atelier_turn, "services", lambda state: (None, None, ""))
    first = client.post(GET, json={"project": pid}).json()["environment"]
    assert first["kind"] == "dedicated" and first["limits"]["idle_min"] == 15
    manager.idle_min = 10
    updated = client.post(GET, json={"project": pid, "have": {"environment": first["etag"]}}).json()["environment"]
    assert updated["limits"]["idle_min"] == 10 and updated["etag"] != first["etag"]


@pytest.mark.parametrize("setting", [POLICY, AUTO])
def test_user_setting_is_local_to_one_project_even_without_a_running_vm(project, monkeypatch, setting):
    client, store, pid = project
    other = new_project(client, 1)
    first = client.post(GET, json={"project": pid}).json()["environment"]
    assert first["public_web"] == {"mode": "ask", "hosts": [], "max_hosts": 8}
    head = store.open(pid).ref()
    saved = client.post(SET, json={"project": pid, **setting})
    assert saved.status_code == 200 and saved.json()["public_web"] == {**setting, "max_hosts": 8}
    after = client.post(GET, json={"project": pid, "have": {"environment": first["etag"]}}).json()["environment"]
    assert after["public_web"] == saved.json()["public_web"] and after["etag"] != first["etag"]
    assert after["network"]["level"] == "none"
    assert store.open(pid).ref() == head and len(store.open(pid).log()) == 1
    assert client.post(GET, json={"project": other}).json()["environment"]["public_web"] == first["public_web"]
    assert client.post(SET, json={"project": pid, "mode": "off"}).json()["public_web"]["hosts"] == []
    assert public_web.load(store.meta(pid)).mode == "off"
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
    assert "public_web" not in client.post(GET, json={"project": pid}).json()["environment"]
    assert client.post(SET, json={"project": pid, **setting}).status_code == 404


@pytest.mark.parametrize("message,granted", [
    ("Corrige les imports Python.", True),
    ("Update the Python examples.", True),
    ("Corrige Python sans réseau.", False),
    ("N’accède pas à internet pour cette correction.", False),
    ("Check Python locally, no online requests.", False),
    ("Don't go online. Read " + URL, False),
    ('"https://docs.python.org/"', False),
    ("", False),
])
def test_automatic_readers_granted_by_project_but_vetoed_by_latest_request(scenario, message, granted):
    args, spec, db, _ = scenario
    args["projects"].meta = lambda _: {public_web.KEY: AUTO}
    args["prompt"] = "Read https://private.invalid"
    args["request"].messages = [{"role": "user", "content": args["prompt"]},
                                {"role": "user", "content": message}]
    args["agent"]._allowed = lambda: {"web_search", "read_page", "web_fetch", "lookup_entity", "get_statistics"}
    created = []
    original = db.create_session
    db.create_session = lambda rec: (created.append(rec), original(rec))[-1]
    atelier_turn.drive(**args)
    rec = created[0]
    assert set(rec["tools"]) == ({"web_search", "read_page"} if granted else set())
    assert rec["web"] == ("bird" if granted else "off")
    if granted:
        assert rec["request"] == message and rec["context"][public_web.KEY]["mode"] == "auto"
        assert "automatic public HTTPS" in spec["system_prompt"]
    assert {"web_fetch", "web_search"} <= set(spec["settings"]["permissions"]["deny"])


@pytest.mark.parametrize("url", ["http://docs.python.org", "https://docs.python.org:8443", "https://localhost",
                                 "https://127.0.0.1", "https://billing.internal", URL + "?sig=x",
                                 URL + "?user=private%2540example.org", URL + "#access_token=x"])
def test_automatic_readers_reject_nonpublic_and_private_links(url):
    assert not public_web.load({public_web.KEY: AUTO}).permits(url)


def test_auto_cannot_keep_dormant_hosts_or_override_deployment(project):
    client, store, pid = project
    assert client.post(SET, json={"project": pid, "mode": "auto", "hosts": [HOST]}).status_code == 400
    assert public_web.KEY not in store.meta(pid)
    assert public_web.load({public_web.KEY: {"mode": "auto", "hosts": [HOST]}}).mode == "off"
    from types import SimpleNamespace

    req = SimpleNamespace(messages=[{"role": "user", "content": "Corrige Python."}])
    assert not atelier_sources.web_access(req, {"calculator", "lookup_entity"}, public_web.Policy("auto"))[1]


def test_auto_search_and_read_use_only_public_words_and_approved_urls(monkeypatch):
    queries, outgoing = [], []

    def lookup(_, terms, *a, **kw):
        queries.extend(q for q in terms if q)
        return [{"url": link, "title": "Reference", "snippet": "Official Python documentation"}
                for link in (URL, URL + "?token=123", "http://intranet.invalid/a")], {}

    def fetch(request):
        outgoing.append(request.headers["host"])
        return httpx.Response(200, text="<p>" + "Python reference documentation. " * 40 + "</p>",
                              headers={"content-type": "text/html"})

    monkeypatch.setattr(guard, "resolve", lambda _: ["1.1.1.1"])
    monkeypatch.setattr(Backend, "search", object())
    monkeypatch.setattr(search, "search_many", lookup)
    with httpx.Client(transport=httpx.MockTransport(fetch)) as http:
        monkeypatch.setattr(Backend, "http", http)
        store, ex, token, rec = world(["web_search", "read_page"], "Update Python for private@example.org "
                                      "https://docs.python.org/restricted", mode="atelier", web="bird",
                                      context={public_web.KEY: AUTO})
        for term in ("workspaceonly", "private", "restricted"):
            assert ex.call(rec, "web_search", {"query": term}, term).status == "denied"
        assert ex.call(rec, "read_page", {"url": "https://invented.org/"}, "unknown").is_error
        assert not queries and not outgoing
        assert ex.call(rec, "web_search", {"query": "Python", "alt_query": "private"}, "search").status == "done"
        # MCP authenticates each call again. A page returned by this search is now approved.
        current = fresh(store, token)
        assert queries == ["python"] and current["state"]["found"] == [URL]
        result = ex.call(current, "read_page", {"url": URL}, "read")
        assert result.status == "done", result.text
        assert outgoing == [HOST] and fresh(store, token)["state"]["sources"] == [URL]


@pytest.mark.parametrize("hosts", [[], ["localhost"], ["billing.internal"], ["something.local"], ["10.0.0.1"],
                                   ["*.python.org"], ["https://docs.python.org"], ["python.org:443"], [HOST] * 9])
def test_invalid_settings_are_never_saved(project, hosts):
    client, store, pid = project
    assert client.post(SET, json={"project": pid, "mode": "hosts", "hosts": hosts}).status_code == 400
    assert public_web.KEY not in store.meta(pid)
    assert public_web.load({public_web.KEY: {"mode": "hosts", "hosts": hosts}}).mode == "off"


def test_another_owner_or_disabled_atelier_cannot_set_the_policy(project, monkeypatch):
    client, store, pid = project
    monkeypatch.setenv("BIRD_ENGINE_MODES", "0")
    assert client.post(SET, json={"project": pid, **POLICY}).status_code == 404
    monkeypatch.setenv("BIRD_ENGINE_MODES", "atelier")
    monkeypatch.setenv("BIRD_ATELIER", "1")
    other = identity.Identity("22222222-2222-4222-8222-222222222222", "other@example.com", None)
    monkeypatch.setattr(identity, "current", lambda _: other)
    assert client.post(SET, json={"project": pid, **POLICY}).status_code == 404
    assert client.post(GET, json={"project": pid}).status_code == 404
    assert public_web.KEY not in store.meta(pid)


@pytest.mark.parametrize("url", ["http://docs.python.org", "https://docs.python.org:8443", "https://evil.python.org",
                                 "https://sub.docs.python.org", "https://docs.python.org.other.org", URL + "?sig=x",
                                 URL + "#access_token=x", "https://u:pw@docs.python.org", "https://docs.python.org."])
def test_scoped_web_rejects_non_https_and_lookalikes(url):
    policy = public_web.load(CONTEXT)
    assert not policy.permits(url)
    assert policy.permits(URL) and policy.permits("https://docs.python.org:443/3/")


@pytest.mark.parametrize("message,expected", [
    ("Corrige le script.", set()),
    ("Consulte https://outside.org/a.", set()),
    ("Consulte " + URL, {"read_page"}),
    ("Cherche en ligne la documentation de Python.", {"web_search", "read_page"}),
    ("Corrige " + URL + " sans utiliser Internet.", set()),
])
def test_domain_list_only_restricts_consent_and_cannot_be_overridden_by_chat(message, expected):
    from types import SimpleNamespace

    offered = {"read_page", "web_search"}
    request = SimpleNamespace(messages=[{"role": "user", "content": message}], public_web={"mode": "ask"})
    policy = public_web.load(CONTEXT)
    words, tools = atelier_sources.web_access(request, offered, policy)
    assert tools == expected and "outside.org" not in words
    note = atelier_sources.instructions(tools, policy)
    assert HOST in note and "HTTPS" in note and "offline" in note
    assert not atelier_sources.web_access(request, offered, public_web.Policy("off"))[1]


def test_search_filter_is_enforced_before_the_model_and_the_user_see_results(monkeypatch):
    queries = []

    def lookup(_, terms, *a, **kw):
        queries.extend(terms)
        return [{"url": link, "title": title, "snippet": "Official documentation"} for link, title in
                [(URL, "Reference"), ("https://sub.docs.python.org/a", "Other"), (URL + "?token=123", "Private")]], {}

    monkeypatch.setattr(Backend, "search", object())
    monkeypatch.setattr(search, "search_many", lookup)
    store, ex, token, rec = world(["web_search", "read_page"], "Cherche sur le web Python.",
                                  mode="atelier", web="bird", context=CONTEXT)
    got = ex.call(rec, "web_search", {"query": "Python"}, "one")
    assert got.status == "done" and "Reference" in got.text and "Other" not in got.text and "Private" not in got.text
    assert fresh(store, token)["state"]["found"] == [URL]
    assert all("site:" + HOST in q for q in queries if q)
    monkeypatch.setenv("BIRD_ATELIER_PUBLIC_WEB", "0")
    assert ex.call(rec, "web_search", {"query": "Python"}, "two").status == "denied"
    assert ex.call(rec, "read_page", {"url": URL}, "three").status == "denied"


@pytest.mark.parametrize("pin", [True, False])
@pytest.mark.parametrize("redirect", ["https://other.org/page", "http://docs.python.org/public", URL + "?token=secret"])
def test_read_page_preserves_operator_egress_and_blocks_redirects_before_resolving_the_target(redirect, pin, monkeypatch):
    outgoing, lookups = [], []

    def fetch(request):
        outgoing.append((request.url.host, request.headers["host"]))
        return httpx.Response(302, headers={"location": redirect})

    monkeypatch.setattr(guard, "resolve", lambda host: lookups.append(host) or ["1.1.1.1"])
    monkeypatch.setattr(Backend, "config", {"pin_dns": pin, "browser_url": "https://browser.org", "browser_token": "x"})
    with httpx.Client(transport=httpx.MockTransport(fetch)) as http:
        monkeypatch.setattr(Backend, "http", http)
        _, ex, _, rec = world(["read_page"], "Consulte " + URL, mode="atelier", web="bird", context=CONTEXT)
        got = ex.call(rec, "read_page", {"url": URL, "render": True}, "one")
        assert got.is_error and outgoing == [("1.1.1.1" if pin else HOST, HOST)] and lookups == [HOST]


def test_even_an_allowed_domain_must_resolve_only_to_public_addresses(monkeypatch):
    outgoing = []
    monkeypatch.setattr(guard, "resolve", lambda _: ["1.1.1.1", "127.0.0.1"])
    with httpx.Client(transport=httpx.MockTransport(lambda req: outgoing.append(req))) as http:
        monkeypatch.setattr(Backend, "http", http)
        _, ex, _, rec = world(["read_page"], "Consulte " + URL, mode="atelier", web="bird", context=CONTEXT)
        assert ex.call(rec, "read_page", {"url": URL}, "one").is_error and not outgoing
