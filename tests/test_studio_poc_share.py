"""« Partager une version d'essai » (birds/web/studio/poc_share.py, docs/STUDIO_WORKFLOWS.md § 12): the snapshot is
built by an allowlist on the server from the owner's stored agent (never a token, a connector, an unticked source, a
writing MCP tool, the memory tools), sealed at rest; expiry and revocation answer 410; the daily cap is atomic and the
visitor's own is 5; the public page has the strict CSP and ``noindex``; the switch off answers 404; ``bird_forget``
of migration 0025 wipes the new tables."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.studio import cadrage_draft, identity, poc, poc_share, spec
from birds.web.studio import poc_store as pstore
from birds.web.studio import store as store_mod
from birds.web.workspace import crypto

SECRET = b"s" * 48
KEY = "k1:" + base64.urlsafe_b64encode(b"\x07" * 32).decode().rstrip("=")
UID = "0b9f7f2e-3a1c-4c55-9f0e-2d7c8a1b9e10"
TOKEN = "sk-live-0123456789abcdef"
ROOT = Path(__file__).resolve().parents[1]


def settings(**kw) -> Settings:
    return Settings(**{"demo_delay": 0.0, "signing_secret": SECRET, "signing": "configured", "rate_limit": 0, **kw})


def sse(text: str) -> list[dict]:
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def tender_agent(**kw) -> dict:
    ex = cadrage_draft.examples()["examples"][0]
    got = cadrage_draft.draft(None, ex["fr"]["description"], current=None, lang="fr")
    a = poc.draft(None, {"cadrage": got["cadrage"], "example": "tender"}, lang="fr")["agent"]
    return {**a, "id": "agent-poc001", **kw}


SERVERS = [
    {"id": "srv-auth01", "label": "Notes privées", "url": "https://notes.example.com/mcp", "auth": {"kind": "bearer"},
     "has_secret": True, "tools": [{"name": "search_notes", "read_only": True}]},
    {"id": "srv-open01", "label": "Annuaire public", "url": "https://open.example.com/mcp", "auth": {"kind": "none"},
     "tools": [{"name": "lookup", "read_only": True}, {"name": "write_entry", "read_only": False}]},
]  # fmt: skip


@pytest.fixture
def account(monkeypatch):
    who = {"me": identity.Identity(UID, "ada@example.org", "free")}
    monkeypatch.setattr(identity, "current", lambda request: who["me"])
    mem = store_mod.MemoryStore()
    monkeypatch.setattr(store_mod, "from_settings", lambda s: mem)
    monkeypatch.setenv("BIRD_STUDIO_POC_SHARE", "1")
    monkeypatch.setenv("BIRD_DATA_KEY", KEY)
    links = pstore.MemoryPocLinks()
    monkeypatch.setattr(pstore, "from_settings", lambda s: links)
    return who, mem, links


def body(**kw) -> dict:
    return {"case_id": "uc-0123abcd", "agent_id": "agent-poc001", "days": 30, "max_day": 20, "lang": "fr", **kw}


DOC = {"doc": "d1", "name": "Références.md", "kind": "md",
       "passages": [{"id": "1.1", "text": "Contrat Lycée Daudet : intervention sous 3 heures."},
                    {"id": "1.2", "text": "Certificat ISO 27001 n° 2025-118."}]}  # fmt: skip


# ---------------------------------------------------------------- the allowlist (unit)


def test_build_keeps_only_the_allowlist():
    a = tender_agent(tools=["read_file", "make_document", "search_knowledge", "get_brief", "web_search"],
                     mcp=[{"server": "srv-auth01", "tools": ["search_notes"]},
                          {"server": "srv-open01", "tools": ["lookup", "write_entry"]}],
                     knowledge=[{"id": "base1", "name": "Mes références"}])  # fmt: skip
    a["tools"] = [*a["tools"], "recall", "memory_lookup"]
    lib = {"agents": [a], "skills": [], "servers": [{**s, "token_sealed": "v1.SEALED-" + TOKEN} for s in SERVERS]}
    b = poc_share.ShareBody(**body(servers=["srv-auth01", "srv-open01"], docs=[DOC]))
    snap, docs, report = poc_share.build(a, lib, b, set(spec.BUILTIN))
    text = json.dumps([snap, docs, report], ensure_ascii=False)
    assert TOKEN not in text and "SEALED" not in text and "token_sealed" not in text
    assert "notes.example.com" not in text  # the server that needs a token never enters
    assert not set(snap["agent"]["tools"]) & poc.NEVER  # memory, brief: never
    assert snap["agent"]["mcp"] == [{"server": "srv-open01", "tools": ["lookup"]}]  # read-only tools only
    assert [s["auth"] for s in snap["servers"]] == [{"kind": "none"}]
    assert snap["agent"]["knowledge"] == [{"id": "poc", "name": snap["agent"]["name"][:60]}]  # the ticked docs only
    why = {(x["what"], x["why"]) for x in report["excluded"]}
    assert {("server", "auth"), ("mcp_tool", "write"), ("source", "unticked"), ("tool", "never")} <= why
    assert snap["agent"]["id"] == "poc-agent0" and "ada@example.org" not in text  # never the author's address


def test_build_unticked_server_and_no_docs():
    a = tender_agent(mcp=[{"server": "srv-open01", "tools": ["lookup"]}])
    lib = {"agents": [a], "skills": [], "servers": SERVERS}
    snap, docs, report = poc_share.build(a, lib, poc_share.ShareBody(**body()), None)
    assert snap["servers"] == [] and snap["agent"]["mcp"] == [] and docs == []
    assert snap["agent"]["knowledge"] == []
    assert ("server", "unticked") in {(x["what"], x["why"]) for x in report["excluded"]}


def test_public_view_never_shows_instructions_or_skill_bodies():
    a = tender_agent()
    snap, docs, _ = poc_share.build(a, {"agents": [a], "skills": [], "servers": []}, poc_share.ShareBody(**body(docs=[DOC])), None)
    view = poc_share.public_view({"created": 1, "expires": 2}, snap, docs, "fr")
    text = json.dumps(view, ensure_ascii=False)
    assert a["instructions"][:40] not in text and "instructions" not in view
    assert view["docs"] == ["Références.md"] and view["workflow"]["steps"][0]["id"] == "s1"
    assert "Lycée Daudet" not in text  # passages stay server-side


def test_visitor_knowledge_selects_passages_by_question():
    k = poc_share.visitor_knowledge([DOC], "Quel délai d'intervention au lycée ?")
    assert k["bases"][0]["id"] == "poc" and k["passages"][0]["text"].startswith("Contrat Lycée")
    assert poc_share.visitor_knowledge([], "x") is None


# ---------------------------------------------------------------- the store (atomic cap, revocation, expiry)


def test_memory_links_cap_visitor_and_revocation():
    now = [1_000_000.0]
    st = pstore.MemoryPocLinks(clock=lambda: now[0])
    sid = "A" * 22
    assert st.call("create", "u1", {"id": sid, "key_id": "k1", "snapshot": "x", "meta": "m", "days": 7, "max_day": 6})["ok"]
    got = [st.call("count_run", None, {"id": sid, "visitor": "v1"})["ok"] for _ in range(6)]
    assert got == [True] * 5 + [False]  # 5 per visitor
    assert st.call("count_run", None, {"id": sid, "visitor": "v1"})["code"] == "limit_visitor"
    assert st.call("count_run", None, {"id": sid, "visitor": "v2"})["ok"]  # 6th of the day
    assert st.call("count_run", None, {"id": sid, "visitor": "v3"})["code"] == "limit_day"
    st.call("revoke", "u1", {"id": sid})
    assert st.call("get", None, {"id": sid})["code"] == "gone"
    assert st.links[sid]["snapshot"] is None and st.links[sid]["meta"] is None  # wiped, the id kept
    sid2 = "B" * 22
    st.call("create", "u1", {"id": sid2, "key_id": "k1", "snapshot": "x", "meta": "m", "days": 7})
    now[0] += 8 * 86400
    assert st.call("get", None, {"id": sid2})["code"] == "expired"
    assert st.links[sid2]["snapshot"] is None
    assert st.call("get", None, {"id": "C" * 22})["code"] == "not_found"


def test_memory_links_limits_live_and_hour():
    st = pstore.MemoryPocLinks()
    for i in range(pstore.MAX_PER_HOUR):
        assert st.call("create", "u1", {"id": f"{i:022d}", "key_id": "k", "snapshot": "x", "meta": "m"})["ok"]
    assert st.call("create", "u1", {"id": "Z" * 22, "key_id": "k", "snapshot": "x", "meta": "m"})["code"] == "limit_hour"


# ---------------------------------------------------------------- the routes


def put_agent(c, a=None):
    r = c.put("/api/studio/agents/agent-poc001", json={"agent": a or tender_agent()})
    assert r.status_code == 200, r.text


def test_share_end_to_end(account):
    who, mem, links = account
    with TestClient(create_app(settings())) as c:
        assert c.get("/api/studio").json()["poc_share"] is True
        put_agent(c)
        pre = c.post("/api/studio/poc/share/preview", json=body(docs=[DOC]))
        assert pre.status_code == 200 and pre.json()["report"]["docs"] == [{"name": "Références.md", "passages": 2}]
        made = c.post("/api/studio/poc/share", json=body(docs=[DOC], max_day=3))
        assert made.status_code == 200
        sid, url = made.json()["id"], made.json()["url"]
        assert len(sid) == 22 and url.endswith("/p/" + sid)
        # nothing readable at rest: the snapshot, the documents and the title are ciphertext
        row = links.links[sid]
        at_rest = json.dumps(row, ensure_ascii=False, default=str)
        assert "Lycée Daudet" not in at_rest and "appel" not in at_rest.lower() and tender_agent()["name"] not in at_rest
        # the public page: CSP, noindex, never cached, never the instructions
        who["me"] = identity.ANONYMOUS
        page = c.get(f"/p/{sid}")
        assert page.status_code == 200 and "default-src 'none'" in page.headers["content-security-policy"]
        assert "noindex" in page.headers["x-robots-tag"] and "no-store" in page.headers["cache-control"]
        assert tender_agent()["instructions"][:40] not in page.text and "Version d&#x27;essai" in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        view = c.get(f"/api/p/{sid}").json()
        assert view["name"] == tender_agent()["name"] and "instructions" not in view
        # a visitor's turn: the demo runs the agent through the chat path; the owner's budget counts it
        conv = "3f2c1a4e-5b6d-4e7f-8a9b-0c1d2e3f4a5b"
        msg = {"messages": [{"role": "user", "content": "Bonjour"}], "conversation": conv, "lang": "fr"}
        r = c.post(f"/api/p/{sid}/chat", json=msg)
        assert r.status_code == 200 and any(e.get("type") == "done" for e in sse(r.text)), r.text[:300]
        assert links.daily[(sid, pstore.day_of(__import__("time").time()))] == 1
        # a workflow started by the visitor, then resumed: one run only
        start = {**msg, "workflow": {"start": {"inputs": {"rfp": "demo:rfp-ville-2026.md", "contexte": ""}}}}
        events = sse(c.post(f"/api/p/{sid}/chat", json=start).text)
        pause = next((e for e in events if e.get("type") == "workflow_pause"), None)
        assert pause is not None and pause.get("token")
        res = c.post(f"/api/p/{sid}/chat", json={**msg, "workflow": {"resume": pause["token"], "decision": "ok"}})
        assert res.status_code == 200
        assert links.links[sid]["runs_total"] == 2
        # the cap of the day (3): the next start is refused, the visitor's own quota untouched
        c.post(f"/api/p/{sid}/chat", json=msg)
        over = c.post(f"/api/p/{sid}/chat", json=msg)
        assert over.status_code == 429 and over.json()["detail"]["code"] == "limit_day"
        # an opinion, sealed
        assert c.post(f"/api/p/{sid}/feedback", json={"thumb": "up", "comment": "Très utile pour nous"}).status_code == 200
        assert "Très utile" not in json.dumps(links.feedbacks[sid], default=str)
        # the owner: counters, the opinion read back, revocation → 410
        who["me"] = identity.Identity(UID, "ada@example.org", "free")
        items = c.get("/api/studio/poc/shares").json()["items"]
        assert items[0]["runs_total"] == 3 and items[0]["up"] == 1 and items[0]["title"] == tender_agent()["name"]
        fb = c.get(f"/api/studio/poc/share/{sid}/feedback").json()["items"]
        assert fb[0]["comment"] == "Très utile pour nous"
        assert c.delete(f"/api/studio/poc/share/{sid}").status_code == 200
        who["me"] = identity.ANONYMOUS
        assert c.get(f"/p/{sid}").status_code == 410
        assert c.get(f"/api/p/{sid}").status_code == 410
        assert c.post(f"/api/p/{sid}/chat", json=msg).status_code == 410
        assert c.get("/p/" + "Q" * 22).status_code == 404


def test_share_needs_an_account_and_the_switch(account, monkeypatch):
    who, _, _ = account
    with TestClient(create_app(settings())) as c:
        put_agent(c)
        who["me"] = identity.ANONYMOUS
        assert c.post("/api/studio/poc/share", json=body()).status_code == 401
    monkeypatch.setenv("BIRD_STUDIO_POC_SHARE", "0")
    who["me"] = identity.Identity(UID, "ada@example.org", "free")
    with TestClient(create_app(settings())) as c:
        r = c.post("/api/studio/poc/share", json=body())
        assert r.status_code == 404 and r.json()["detail"]["code"] == "poc_share_off"
        assert c.get("/p/" + "A" * 22).status_code == 404
        assert c.get("/api/studio").json()["poc_share"] is False


def test_share_refuses_an_agent_not_stored(account):
    with TestClient(create_app(settings())) as c:
        r = c.post("/api/studio/poc/share", json=body(agent_id="agent-unknown1"))
        assert r.status_code == 404 and r.json()["detail"]["code"] == "agent_not_found"


def test_visitor_cannot_name_an_endpoint_or_extra_fields(account):
    with TestClient(create_app(settings())) as c:
        put_agent(c)
        sid = c.post("/api/studio/poc/share", json=body()).json()["id"]
        conv = "3f2c1a4e-5b6d-4e7f-8a9b-0c1d2e3f4a5b"
        bad = {"messages": [{"role": "user", "content": "x"}], "conversation": conv, "studio": {"agent": {}}}
        assert c.post(f"/api/p/{sid}/chat", json=bad).status_code == 422  # extra fields refused
        r = c.post(f"/api/p/{sid}/chat", json={"messages": [{"role": "user", "content": "x"}], "conversation": conv},
                   headers={"x-bird-mode": "user", "x-bird-endpoint": "https://evil.example.com/v1"})  # fmt: skip
        assert r.status_code == 200  # the deployment's mode, never the visitor's endpoint


def test_migration_0025_wipes_with_bird_forget():
    sql = (ROOT / "deploy/supabase/migrations/0025_studio_poc_links.sql").read_text(encoding="utf-8")
    assert "create or replace function public.bird_forget" in sql.lower()
    for table in ("studio.use_cases", "studio.eval_runs", "bird.poc_links"):
        assert table in sql
    assert "security definer" in sql.lower() and "set search_path = ''" in sql.lower()
    assert "revoke all" in sql.lower()
    cases = (ROOT / "deploy/supabase/migrations/0024_studio_use_cases.sql").read_text(encoding="utf-8")
    assert "enable row level security" in cases.lower() and "public.bird_studio_cases" in cases


def test_ring_binds_owner_and_link():
    ring = crypto.Keyring.parse(KEY)
    kid, blob = crypto.seal(ring, {"a": 1}, uid=UID, kind="poc", rid="A" * 22)
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob, uid=UID, kind="poc", rid="B" * 22)
    with pytest.raises(crypto.SealError):
        crypto.open_(ring, kid, blob, uid="someone-else", kind="poc", rid="A" * 22)
    assert os.environ.get("BIRD_STUDIO_POC_SHARE") in (None, "0", "1")
