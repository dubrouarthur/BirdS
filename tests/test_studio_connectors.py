"""The connector library of Bird AI Studio (docs/STUDIO.md « Bibliothèque de connecteurs »): the reviewed catalogue
and its validation, the operator switch, the API, and the connect flow against the fake MCP servers. A catalogue
entry is a suggested address: the tests check that it grants nothing (egress rules, sealed token, confirmation
before a tool that writes, whatever the catalogue says)."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from birds.harness import guard
from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import connectors, mcp, seal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import connectors_fixture as fx  # noqa: E402

SECRET = b"test-signing-secret"


def settings(**kw) -> Settings:
    return Settings(**{"demo_delay": 0.0, "signing_secret": SECRET, "signing": "configured", "rate_limit": 0, **kw})


def parse_sse(text: str) -> list[dict]:
    return [json.loads(f[6:]) for f in text.split("\n\n") if f.startswith("data: ")]


@pytest.fixture
def library(monkeypatch):
    """The fixture catalogue, its servers in memory (the real client, the real egress checks, a mock socket)."""
    checked = connectors.validate(fx.CATALOGUE)
    monkeypatch.setattr(connectors, "catalogue", lambda: checked)
    monkeypatch.delenv("BIRD_STUDIO_LIBRARY", raising=False)
    real = guard.resolve
    monkeypatch.setattr(guard, "resolve", lambda host: [fx.PUBLIC_IP] if host.endswith(".example.com") else real(host))
    fakes = fx.servers()
    route = fx.transport(fakes)
    monkeypatch.setattr(mcp, "HTTP_FACTORY", lambda: httpx.Client(transport=route))
    mcp._CACHE.clear()
    return fakes


# ---------------------------------------------------------------- the reviewed catalogue


def test_the_real_catalogue_is_valid_and_says_what_was_verified():
    connectors.catalogue.cache_clear()
    cat = connectors.catalogue()
    entries = cat["connectors"]
    # hundreds of reviewed publishers (registry namespace proven, or the vendor's own documentation)
    assert 200 <= len(entries) <= connectors.MAX_ENTRIES
    assert len({e["id"] for e in entries}) == len(entries)
    raw = connectors.PATH.read_text(encoding="utf-8")
    assert connectors.validate(json.loads(raw)) == cat
    for e in entries:
        u = httpx.URL(e["url"])
        assert u.scheme == "https" and u.port in (None, 443) and not u.userinfo, e["id"]
        mcp.normalize_url(e["url"], mcp.Policy())  # what the pasted-URL flow accepts
        assert e["verified"]["date"] <= cat["reviewed"]
        assert e["description"]["fr"] and e["description"]["en"] and e["verified"]["what"]["fr"]
        v = e["verified"]
        # only what Bird reached, over streamable HTTP, without OAuth, is connectable; nothing unchecked is offered
        if e["status"] == "available":
            assert v["result"] in ("open", "unauthorized") and e["auth"]["kind"] in ("none", "bearer", "header"), e["id"]
            assert e["transport"] == "streamable-http", e["id"]
        if e["auth"]["kind"] in ("oauth", "unknown") or v["result"] == "unverified":
            assert e["status"] == "soon", e["id"]
        # an open server was listed (its counts are kept); a refusal or an unchecked address has no invented count
        if v["result"] == "open":
            assert e["auth"]["kind"] in ("none", "oauth", "unknown") and v["tools"] >= 1 and v["server"], e["id"]
        else:
            assert v["tools"] is None and v["read_only"] is None and (v["result"] != "unverified" or not v["server"]), e["id"]
        # provenance: a registry name, or the vendor's documentation page
        assert e["registry"] or e["docs_url"].startswith("https://"), e["id"]
        assert e.get("website", "https://").startswith("https://"), e["id"]
        if e["status"] == "available":
            assert e["sends"]["fr"] and e["sends"]["en"], e["id"]  # what leaves Bird is said
        asks = e["auth"]["kind"] in ("bearer", "header") or e["auth"].get("optional_token")
        if asks and (e["status"] == "available" or "token_url" in e["auth"]):  # where to get the token, once connectable
            assert e["auth"]["token_url"].startswith("https://") and e["auth"]["token_note"]["en"], e["id"]
    # no remote logo, no secret: a monogram always, an icon only as a local file, nothing like a credential
    assert '"logo"' not in raw and "Bearer " not in raw
    for e in entries:
        assert "icon" not in e or (connectors.ICONS / e["icon"]["file"]).is_file(), e["id"]
    for needle in (r"\bsk-[A-Za-z0-9]{8}", r"\bghp_", r"\bhf_[A-Za-z]{8}", r"\bxoxb-", r"\bsecret_[A-Za-z0-9]{8}"):
        assert not re.search(needle, raw), needle  # a key's shape (« task-mcp » is a host, not a key)
    assert all(c["id"] in {e["category"] for e in entries} for c in cat["categories"])  # no empty category
    # the sources the owner asked for are there: the largest MCP vendors and French public data
    ids = {e["id"] for e in entries}
    assert {"notion", "linear", "atlassian", "github", "gitlab", "sentry", "stripe", "paypal", "asana", "hubspot",
            "intercom", "canva", "figma", "webflow", "wix", "vercel", "supabase", "neon", "zapier", "datagouv"} <= ids  # fmt: skip


def test_the_catalogue_says_what_the_review_says_and_its_names_read_in_both_languages():
    # the human review (scripts/connectors_curation.json) is the source of every name, publisher and description: a
    # hand edit of connectors.json alone would be lost at the next harvest (« Bird (messagerie) » had drifted so)
    cur = json.loads((ROOT / "scripts" / "connectors_curation.json").read_text(encoding="utf-8"))
    reviewed = {e["id"]: e for e in [*cur["registry"].values(), *cur["vendor_docs"]]}
    entries = connectors.load()
    assert {e["id"] for e in entries} == set(reviewed)
    for e in entries:
        r = reviewed[e["id"]]
        assert (e["name"], e["publisher"], e["category"]) == (r["name"], r["publisher"], r["category"]), e["id"]
        assert e["description"] == r["description"], e["id"]
        # a name is one string for both languages: a product's own name, never French words in the English page
        assert not re.search(r"[À-ÿ]|\b(messagerie|médias|vidéo|analyse|productivité|médiathèque)\b", e["name"], re.I), e["name"]


ICON = {"file": "si-github.svg", "kind": "glyph", "color": "181717", "source": "simple-icons", "license": "CC0-1.0"}


def _broken(change) -> dict:
    raw = copy.deepcopy(fx.CATALOGUE)
    change(raw)
    return raw


@pytest.mark.parametrize(
    "change, why",
    [
        (lambda c: c["connectors"][0].update(url="http://carnet.example.com/mcp"), "https"),
        (lambda c: c["connectors"][0].update(url="https://93.184.216.34/mcp"), "domain name"),
        (lambda c: c["connectors"][0].update(url="https://127.0.0.1/mcp"), "domain name"),
        (lambda c: c["connectors"][0].update(url="https://carnet.example.com:8443/mcp"), "port 443"),
        (lambda c: c["connectors"][0].update(url="https://user:pw@carnet.example.com/mcp"), "credentials"),
        (lambda c: c["connectors"][0].update(logo="https://cdn.example.com/logo.svg"), "unknown field"),
        (lambda c: c["connectors"][0].update(monogram="CARNET"), "monogram"),
        (lambda c: c["connectors"][0].update(category="nope"), "category"),
        (lambda c: c["connectors"][0].update(id="Carnet!"), "id"),
        (lambda c: c["connectors"][0]["description"].pop("en"), "fr and en"),
        (lambda c: c["connectors"][0].pop("sends"), "what leaves Bird"),
        (lambda c: c["connectors"][0]["verified"].update(read_only=9), "more read-only"),
        (lambda c: c["connectors"][0]["verified"].update(date="hier"), "YYYY-MM-DD"),
        (lambda c: c["connectors"][0]["verified"].update(result="unauthorized"), "does not match"),
        (lambda c: c["connectors"][0]["auth"].update(token="abc"), "unknown auth field"),
        (lambda c: c["connectors"][1]["auth"].pop("token_url"), "token_url"),
        (lambda c: c["connectors"][1]["auth"].update(token_url="http://coffre.example.com/t"), "https"),
        (lambda c: c["connectors"][1]["auth"].update(kind="header", header="Cookie"), "header name"),
        (lambda c: c["connectors"][1]["verified"].update(tools=3, read_only=1), "tool counts"),
        (lambda c: c["connectors"][2].update(status="available"), "oauth entries are soon"),
        (lambda c: c["connectors"][1].update(status="soon"), "oauth entries are soon"),
        (lambda c: c["connectors"][1].update(id="carnet"), "duplicate id"),
        (lambda c: c["connectors"][1].update(url="https://CARNET.example.com/mcp/"), "same address"),
        (lambda c: c.update(version=2), "version 1"),
        (lambda c: c["categories"].append({"id": "notes", "fr": "Notes", "en": "Notes"}), "duplicate id"),
        (lambda c: c.update(connectors=[c["connectors"][0]] * (connectors.MAX_ENTRIES + 1)), "at most"),
        # nothing unchecked, SSE-only or of unknown sign-in is ever connectable
        (lambda c: c["connectors"][0]["verified"].update(result="unverified", server="", tools=None, read_only=None), "soon"),
        (lambda c: c["connectors"][0].update(transport="sse"), "soon"),
        (lambda c: c["connectors"][0].update(transport="websocket"), "transport"),
        (lambda c: c["connectors"][0]["auth"].update(kind="unknown"), "soon"),
        (lambda c: c["connectors"][2]["auth"].update(kind="unknown"), "does not match"),
        (lambda c: c["connectors"][2]["verified"].update(result="open", server="Agenda", tools=2, read_only=2)
         or c["connectors"][2]["auth"].update(kind="bearer"), "does not match"),
        # where an address comes from is said: the registry, or else the vendor's documentation
        (lambda c: c["connectors"][0].pop("docs_url"), "docs_url"),
        # an icon is a local file Bird serves (CSP: the browser contacts no third party), said where it comes from
        (lambda c: c["connectors"][0].update(icon="https://cdn.example.com/carnet.svg"), "an object"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "file": "https://cdn.example.com/carnet.svg"}), "local file"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "file": "../app.js"}), "local file"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "file": "carnet.svg"}), "local file"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "file": "si-carnet.gif"}), "local file"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "file": "si-absent-icon-for-tests.svg"}), "icon file missing"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "source": "svg-logos"}), "source and file prefix"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "kind": "script"}), "kind"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "color": "red"}), "RRGGBB"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "href": "https://x.example"}), "an object"),
        (lambda c: c["connectors"][0].update(icon={k: v for k, v in ICON.items() if k != "license"}), "licence"),
        (lambda c: c["connectors"][0].update(icon={**ICON, "url": "https://github.com/favicon.ico"}), "url"),
        (lambda c: c.update(featured=["absent"]), "an id of the catalogue"),
        (lambda c: c.update(featured=["carnet", "carnet"]), "distinct"),
        (lambda c: c.update(featured=["carnet"] * 13), "distinct"),
        (lambda c: c.update(extra=1), "version, reviewed"),
        (lambda c: c["connectors"][0].update(website="http://carnet.example.com/"), "https"),
        (lambda c: c.update(categories=[{"id": f"c{i}", "fr": "C", "en": "C"} for i in range(25)]), "1 to 24"),
    ],
)
def test_the_validator_refuses_a_broken_entry(change, why):
    with pytest.raises(connectors.CatalogueError) as e:
        connectors.validate(_broken(change))
    assert why in str(e.value), str(e.value)


def test_an_address_waiting_for_its_check_is_listed_as_soon_with_what_is_known():
    """An entry harvested from the registry but not reached yet: « soon », no tool count, no sign-in invented."""
    raw = copy.deepcopy(fx.CATALOGUE)
    raw["connectors"].append({
        "id": "registre", "name": "Registre", "publisher": "Bird (test)", "monogram": "Re", "category": "notes",
        "description": {"fr": "Une adresse du registre.", "en": "An address from the registry."},
        "url": "https://registre.example.com/mcp", "transport": "sse", "status": "soon", "auth": {"kind": "unknown"},
        "registry": "com.example/registre", "website": "https://example.com/",
        "verified": {"date": "2026-12-09", "result": "unverified", "server": "", "tools": None, "read_only": None,
                     "what": {"fr": "Pas encore contrôlée.", "en": "Not checked yet."}}})  # fmt: skip
    e = connectors.validate(raw)["connectors"][-1]
    assert (e["status"], e["auth"], e["transport"], e["website"]) == ("soon", {"kind": "unknown"}, "sse", "https://example.com/")
    assert connectors.validate(fx.CATALOGUE)["connectors"][0]["transport"] == "streamable-http"  # the default
    # a listing open to anyone that acts on a private account waits too (Google Cloud servers)
    raw["connectors"][-1].update(transport="streamable-http", verified={**raw["connectors"][-1]["verified"],
                                 "result": "open", "server": "Registre 1", "tools": 4, "read_only": 2})  # fmt: skip
    assert connectors.validate(raw)["connectors"][-1]["status"] == "soon"
    raw["connectors"][-1]["status"] = "available"
    with pytest.raises(connectors.CatalogueError, match="soon"):
        connectors.validate(raw)


def test_a_header_entry_keeps_its_header_name_and_an_optional_token_its_link():
    raw = _broken(lambda c: c["connectors"][1]["auth"].update(kind="header", header="X-Api-Key"))
    assert connectors.validate(raw)["connectors"][1]["auth"]["header"] == "X-Api-Key"
    raw = _broken(lambda c: c["connectors"][0]["auth"].update(
        optional_token=True, token_url="https://carnet.example.com/t", token_note={"fr": "Facultatif.", "en": "Optional."}))
    auth = connectors.validate(raw)["connectors"][0]["auth"]
    assert auth == {"kind": "none", "optional_token": True, "token_url": "https://carnet.example.com/t",
                    "token_note": {"fr": "Facultatif.", "en": "Optional."}}  # fmt: skip
    with pytest.raises(connectors.CatalogueError):  # an optional token only on a server that opens without one
        connectors.validate(_broken(lambda c: c["connectors"][1]["auth"].update(optional_token=True)))


# ---------------------------------------------------------------- the operator switch


def test_the_operator_shows_all_hides_or_restricts_to_an_allowlist(library):
    assert connectors.setting("") == (True, None) and connectors.setting("1") == (True, None)
    assert connectors.setting("0") == (False, None) and connectors.setting(" OFF ") == (False, None)
    assert connectors.setting("carnet, agenda") == (True, frozenset({"carnet", "agenda"}))
    assert connectors.setting("../etc, <x>") == (False, frozenset())  # nothing that is not an id
    assert [e["id"] for e in connectors.public("")["connectors"]] == ["carnet", "coffre", "agenda"]
    only = connectors.public("coffre,unknown")
    assert [e["id"] for e in only["connectors"]] == ["coffre"] and [c["id"] for c in only["categories"]] == ["notes"]
    off = connectors.public("0")
    assert off == {"enabled": False, "reviewed": None, "categories": [], "connectors": [], "featured": []}
    assert connectors.enabled("") and not connectors.enabled("0") and not connectors.enabled("unknown")


def test_api_serves_the_library_and_follows_the_switch(library, monkeypatch):
    with TestClient(create_app(settings())) as c:
        assert c.get("/api/studio").json()["connectors"] is True
        got = c.get("/api/studio/connectors").json()
        assert got["enabled"] and got["reviewed"] == "2026-12-09"
        assert [e["id"] for e in got["connectors"]] == ["carnet", "coffre", "agenda"]
        assert got["connectors"][1]["auth"]["token_url"] == "https://coffre.example.com/tokens"
        assert fx.TOKEN not in json.dumps(got)
        monkeypatch.setenv("BIRD_STUDIO_LIBRARY", "carnet")
        assert [e["id"] for e in c.get("/api/studio/connectors").json()["connectors"]] == ["carnet"]
        monkeypatch.setenv("BIRD_STUDIO_LIBRARY", "0")
        assert c.get("/api/studio").json()["connectors"] is False
        assert c.get("/api/studio/connectors").json() == {"enabled": False, "reviewed": None, "categories": [],
                                                          "connectors": [], "featured": []}  # fmt: skip
        # the library hidden, a pasted address still connects: the switch restricts what is suggested, nothing else
        r = c.post("/api/studio/mcp/connect", json={"server": {"url": fx.CARNET, "auth": {"kind": "none"}}})
        assert r.status_code == 200 and len(r.json()["tools"]) == 3


def test_a_broken_catalogue_file_gives_an_empty_library_never_a_half_read_one(monkeypatch):
    def boom():
        raise connectors.CatalogueError("connectors[x]: broken")

    monkeypatch.setattr(connectors, "catalogue", boom)
    monkeypatch.delenv("BIRD_STUDIO_LIBRARY", raising=False)
    assert connectors.enabled() is False
    with TestClient(create_app(settings())) as c:
        assert c.get("/api/studio").json()["connectors"] is False
        r = c.get("/api/studio/connectors")
        assert r.status_code == 503 and r.json()["detail"]["code"] == "catalogue_unavailable"


# ---------------------------------------------------------------- connecting: the pasted-URL route, nothing more


def _entry(c, cid: str) -> dict:
    return next(e for e in c.get("/api/studio/connectors").json()["connectors"] if e["id"] == cid)


def test_an_open_connector_connects_at_once_and_lists_its_tools_live(library):
    with TestClient(create_app(settings())) as c:
        e = _entry(c, "carnet")
        r = c.post("/api/studio/mcp/connect", json={"server": {"id": "srv-carnet", "label": e["name"], "url": e["url"],
                                                               "auth": {"kind": "none"}}})  # fmt: skip
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["server"]["name"] == "Carnet" and "sealed" not in body
        # the list and its labels come from the server, now: the catalogue said « 3 read-only », the server says 2
        assert [(t["name"], t["read_only"]) for t in body["tools"]] == [
            ("search_notes", True), ("create_note", False), ("planted", True)]  # fmt: skip
    assert [h.get("authorization") for h in library["carnet.example.com"].seen_headers] == [None] * 4


def test_a_token_connector_asks_for_the_token_seals_it_and_never_echoes_it(library, capsys):
    with TestClient(create_app(settings())) as c:
        e = _entry(c, "coffre")
        srv = {"id": "srv-coffre", "label": e["name"], "url": e["url"], "auth": {"kind": e["auth"]["kind"]}}
        none = c.post("/api/studio/mcp/connect", json={"server": srv})
        assert none.status_code == 422 and none.json()["detail"]["code"] == "token_required"
        wrong = c.post("/api/studio/mcp/connect", json={"server": srv, "token": "not-the-token"})
        assert wrong.status_code == 502 and wrong.json()["detail"]["code"] == "unauthorized"
        ok = c.post("/api/studio/mcp/connect", json={"server": srv, "token": fx.TOKEN})
        assert ok.status_code == 200 and len(ok.json()["tools"]) == 3
        sealed = ok.json()["sealed"]
        assert sealed.startswith(seal.PREFIX) and fx.TOKEN not in ok.text
        # the sealed token opens for this server only: a catalogue cannot be used to replay it elsewhere
        again = c.post("/api/studio/mcp/connect", json={"server": srv, "sealed": sealed})
        assert again.status_code == 200
        other = c.post("/api/studio/mcp/connect", json={"server": {**srv, "url": fx.CARNET}, "sealed": sealed})
        assert other.status_code == 422 and other.json()["detail"]["code"] == "token_lost"
    out = capsys.readouterr()
    assert fx.TOKEN not in out.out and fx.TOKEN not in out.err
    # the token went to its own server, in the Authorization header, and nowhere else
    assert all(h.get("authorization") != f"Bearer {fx.TOKEN}" for h in library["carnet.example.com"].seen_headers)


def test_an_oauth_only_connector_cannot_be_connected(library):
    with TestClient(create_app(settings())) as c:
        e = _entry(c, "agenda")
        assert e["status"] == "soon" and e["auth"] == {"kind": "oauth"}
        # « oauth » is not a way to save a server: the record is refused, no half-flow
        bad = c.post("/api/studio/mcp/connect", json={"server": {"url": e["url"], "auth": {"kind": "oauth"}}})
        assert bad.status_code == 422 and bad.json()["detail"]["code"] == "bad_auth"
        # and as a plain address it answers what the real ones answer: 401
        r = c.post("/api/studio/mcp/connect", json={"server": {"url": e["url"], "auth": {"kind": "none"}}})
        assert r.status_code == 502 and r.json()["detail"]["code"] == "unauthorized"


def test_the_library_adds_no_trust_the_egress_rules_apply_to_a_catalogued_address(library, monkeypatch):
    # the catalogued name now resolves to a private address (a hijacked DNS, a mistake in a review): refused
    monkeypatch.setattr(guard, "resolve", lambda host: ["10.0.0.7"])
    with TestClient(create_app(settings())) as c:
        e = _entry(c, "carnet")
        r = c.post("/api/studio/mcp/connect", json={"server": {"url": e["url"], "auth": {"kind": "none"}}})
        assert r.status_code == 502 and r.json()["detail"]["code"] == "blocked"
    assert library["carnet.example.com"].seen_headers == []  # no connection at all


def test_connects_stay_rate_limited_for_catalogued_servers(library, monkeypatch):
    monkeypatch.setenv("BIRD_STUDIO_CONNECTS_PER_MIN", "2")
    with TestClient(create_app(settings())) as c:
        body = {"server": {"url": fx.CARNET, "auth": {"kind": "none"}}}
        assert [c.post("/api/studio/mcp/connect", json=body).status_code for _ in range(3)] == [200, 200, 429]


def test_a_connected_connector_runs_like_a_pasted_server_and_a_write_still_asks(library):
    """The catalogue says « Carnet » is all read-only; its server says create_note writes: Bird asks before it."""
    agent = {"id": "agent-0001", "name": "Notes", "instructions": "Réponds en puces courtes.", "tools": [],
             "mcp": [{"server": "srv-carnet", "tools": ["search_notes", "create_note"]}]}  # fmt: skip
    with TestClient(create_app(settings())) as c:
        e = _entry(c, "carnet")
        assert e["verified"]["read_only"] == e["verified"]["tools"] == 3
        srv = {"id": "srv-carnet", "label": e["name"], "url": e["url"], "auth": {"kind": "none"}}
        studio = {"agent": agent, "skills": [], "servers": [srv]}
        ask = {"messages": [{"role": "user", "content": "Que dit le carnet sur le budget ?"}], "studio": studio}
        events = parse_sse(c.post("/api/chat", json=ask).text)
        assert any(ev["type"] == "answer" and "Réunion budget 2027" in ev["content"] for ev in events)
        fake = library["carnet.example.com"]
        assert [x["name"] for x in fake.calls] == ["search_notes"]
        write = {"messages": [{"role": "user", "content": "Crée une note « Courses »"}], "studio": studio}
        events = parse_sse(c.post("/api/chat", json=write).text)
        confirm = next(ev for ev in events if ev["type"] == "confirm")
        assert confirm["label"] == "Créer une note · Carnet"
        assert [x["name"] for x in fake.calls] == ["search_notes"]  # nothing written before « Autoriser »
        done = parse_sse(c.post("/api/chat", json={**write, "approved": [confirm["token"]]}).text)
        assert any(ev["type"] == "answer" and "Note créée" in ev["content"] for ev in done)
        assert fake.calls[-1]["name"] == "create_note"


def test_the_per_agent_caps_are_unchanged(library):
    from birds.web.studio import spec

    nine = {"id": "agent-0001", "name": "Trop", "mcp": [{"server": "srv-carnet", "tools": [f"t{i}" for i in range(9)]}]}
    with pytest.raises(spec.SpecError):
        spec.clean_agent(nine)
    five = {"id": "agent-0001", "name": "Trop", "mcp": [{"server": f"srv-{i:05d}", "tools": []} for i in range(5)]}
    with pytest.raises(spec.SpecError):
        spec.clean_agent(five)
    assert spec.MAX_ENABLED_TOOLS == 8 and spec.MAX_SERVERS_PER_AGENT == 4 and spec.AUTH_KINDS == ("none", "bearer", "header")


# ---------------------------------------------------------------- the reviewer's script, the page's logic


def test_the_check_script_compares_what_it_observes_with_the_catalogue(library, monkeypatch, capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import studio_connectors_check as check

    assert check.expected({"auth": {"kind": "none"}}) == "open"
    assert check.expected({"auth": {"kind": "bearer"}}) == check.expected({"auth": {"kind": "oauth"}}) == "unauthorized"
    seen: dict = {}

    def note(r):
        seen.update(status=r.status_code, www_authenticate=r.headers.get("www-authenticate", ""))

    http = httpx.Client(transport=fx.transport(library), event_hooks={"response": [note]})
    open_row = check.probe(fx.CARNET, http, mcp.Policy(), seen)
    assert (open_row["result"], open_row["tools"], open_row["read_only"]) == ("open", 3, 2)
    assert open_row["server"]["name"] == "Carnet"
    refused = check.probe(fx.AGENDA, http, mcp.Policy(), seen)
    assert refused["result"] == "unauthorized" and refused["status"] == 401
    assert refused["www_authenticate"] == 'Bearer realm="OAuth"'


def test_page_logic_in_node():
    """tests/js/studio-connectors.test.mjs: search, badges, picks under the cap, the prompt-size estimate, parity."""
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "studio-connectors.test.mjs")],
                       capture_output=True, text=True, timeout=120)  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]


def test_the_library_is_loaded_on_first_need_only():
    """Never with the chat, never with the Studio's first screen: studio.js reaches it through import() alone."""
    from birds.web import assets

    static = ROOT / "birds" / "web" / "static"
    for entry in ("app.js", "studio.js"):
        graph = assets.static_graph(entry)
        assert not [n for n in graph if n.startswith("studio-connectors")], entry
    page = (static / "studio.js").read_text(encoding="utf-8")
    assert 'import("./studio-connectors.js")' in page
    index = (static / "index.html").read_text(encoding="utf-8")
    assert "studio-connectors" not in index
    module = (static / "studio-connectors.js").read_text(encoding="utf-8")
    # what the catalogue and a server say is text, never markup; an outside link opens apart, with no way back
    assert "innerHTML" not in module and 'rel: "noopener noreferrer"' in module and 'target: "_blank"' in module
