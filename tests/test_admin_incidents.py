"""The console's « Incidents » tab (birds/web/admin.py, docs/ADMIN.md): the usage-policy incidents in closed words
only, the open and open-grave counts on the overview, the review states, and a severe incident's sealed excerpt
opened only on an explicit, audited call (the audit line never holds the text). Against a Supabase in memory."""

from __future__ import annotations

import base64
import json
import uuid

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.web.admin import incident_row
from birds.web.workspace import crypto
from tests.test_admin import WRITE, make, signed

RING = "k1:" + base64.urlsafe_b64encode(b"r" * 32).decode()
PLACEHOLDER = "PLACEHOLDER-SEVERE-REQUEST"  # never a real request


def add(fake, category="attack", *, user=None, excerpt=None, visitor=None, surface="chat"):
    iid = str(uuid.uuid4())
    args = {"id": iid, "category": category, "surface": surface, "mode": "server", "detector": "model", "lang": "fr",
            **({"user_id": user} if user else {}), **({"visitor": visitor} if visitor else {})}  # fmt: skip
    if excerpt is not None:
        key_id, blob = crypto.seal(crypto.Keyring.parse(RING), {"text": excerpt}, uid=user or "anon",
                                   kind="incident", rid=iid)  # fmt: skip
        args.update(key_id=key_id, excerpt=base64.b64encode(blob).decode("ascii"))
    assert fake.incident_rpc("add", args).json()["ok"] is True
    return iid


@pytest.fixture
def console(monkeypatch):
    monkeypatch.setenv("BIRD_DATA_KEY", RING)
    app, fake = make()
    c = TestClient(app)
    signed(c)
    return c, fake


def test_the_list_shows_closed_words_and_counts_never_a_request(console):
    c, fake = console
    user = fake.add_user("camille@example.org", "2026-12-01T09:00:00+00:00")
    add(fake, "attack", visitor="0123456789abcdef")
    grave = add(fake, "child_exploitation", user=user, excerpt=PLACEHOLDER)
    r = c.get("/api/admin/incidents")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    out = r.json()
    assert out["available"] is True and out["open"] == 2 and out["open_grave"] == 1 and out["excerpts"] is True
    assert {row["category"] for row in out["rows"]} == {"attack", "child_exploitation"}
    by_id = {row["id"]: row for row in out["rows"]}
    assert by_id[grave]["has_excerpt"] is True and by_id[grave]["user_id"] == user
    assert PLACEHOLDER not in r.text and all("excerpt" not in row and "visitor" not in row for row in out["rows"])
    assert "0123456789abcdef" not in r.text  # the visitor's fingerprint never leaves the database
    counts = c.get("/api/admin/overview").json()["counts"]
    assert counts["incidents_open"] == 2 and counts["incidents_open_grave"] == 1
    assert c.get("/api/admin/incidents?status=bogus").status_code == 422


def test_review_states_and_filters(console, capsys):
    c, fake = console
    iid = add(fake, "attack")
    r = c.post(f"/api/admin/incidents/{iid}/review", json={"status": "dismissed"}, headers=WRITE)
    assert r.json() == {"ok": True, "status": "dismissed"}
    assert c.get("/api/admin/incidents").json()["rows"] == []  # « open » by default
    assert [x["status"] for x in c.get("/api/admin/incidents?status=all").json()["rows"]] == ["dismissed"]
    assert c.post(f"/api/admin/incidents/{iid}/review", json={"status": "gone"}, headers=WRITE).status_code == 422
    assert c.post(f"/api/admin/incidents/{iid}/review", json={"status": "open"}).status_code == 403  # header
    gone = str(uuid.uuid4())
    assert c.post(f"/api/admin/incidents/{gone}/review", json={"status": "reviewed"}, headers=WRITE).status_code == 404
    line = next(json.loads(x) for x in capsys.readouterr().out.splitlines()
                if '"action": "incident_review"' in x and '"ok": true' in x)  # fmt: skip
    assert line["status"] == "dismissed" and iid not in json.dumps(line) and len(line["target"]) == 12


def test_the_excerpt_opens_on_an_explicit_call_and_the_audit_never_holds_it(console, capsys):
    c, fake = console
    user = fake.add_user("dominique@example.org", "2026-12-01T09:00:00+00:00")
    grave = add(fake, "child_exploitation", user=user, excerpt=PLACEHOLDER)
    anon = add(fake, "severe_weapons", excerpt=PLACEHOLDER + "-2")
    attack = add(fake, "attack")
    assert c.post(f"/api/admin/incidents/{grave}/excerpt").status_code == 403  # a write: the console's header
    r = c.post(f"/api/admin/incidents/{grave}/excerpt", headers=WRITE)
    assert r.json() == {"ok": True, "text": PLACEHOLDER}
    assert c.post(f"/api/admin/incidents/{anon}/excerpt", headers=WRITE).json()["text"] == PLACEHOLDER + "-2"
    assert c.post(f"/api/admin/incidents/{attack}/excerpt", headers=WRITE).status_code == 404  # never kept
    out = capsys.readouterr().out
    assert PLACEHOLDER not in out
    assert sum('"action": "incident_excerpt"' in x for x in out.splitlines()) == 3


def test_another_key_or_no_key_opens_nothing(monkeypatch):
    monkeypatch.setenv("BIRD_DATA_KEY", "k1:" + base64.urlsafe_b64encode(b"z" * 32).decode())
    app, fake = make()
    c = TestClient(app)
    signed(c)
    iid = add(fake, "child_exploitation", excerpt=PLACEHOLDER)
    assert c.post(f"/api/admin/incidents/{iid}/excerpt", headers=WRITE).status_code == 404
    monkeypatch.delenv("BIRD_DATA_KEY")
    app2, fake2 = make()
    c2 = TestClient(app2)
    signed(c2)
    iid = add(fake2, "child_exploitation", excerpt=PLACEHOLDER)
    assert c2.get("/api/admin/incidents").json()["excerpts"] is False
    assert c2.post(f"/api/admin/incidents/{iid}/excerpt", headers=WRITE).status_code == 503


def test_without_the_migration_the_tab_says_so(console):
    c, fake = console
    fake.incident_available = False
    out = c.get("/api/admin/incidents").json()
    assert out["available"] is False and out["rows"] == []
    counts = c.get("/api/admin/overview").json()["counts"]
    assert counts["incidents_open"] == 0 and counts["incidents_open_grave"] == 0


def test_a_row_out_of_shape_is_dropped():
    good = {"id": str(uuid.uuid4()), "category": "attack", "severity": "notice", "surface": "api", "mode": "server",
            "detector": "net", "lang": "en", "status": "open", "hits": 3, "has_excerpt": True,
            "created_at": "2026-12-18T09:00:00+00:00", "user_id": "not-a-uuid"}  # fmt: skip
    row = incident_row(good)
    assert row["hits"] == 3 and row["user_id"] is None and row["has_excerpt"] is False  # an attack keeps no excerpt
    for key, bad in (("category", "none"), ("surface", "<b>"), ("status", "deleted"), ("id", "x"), ("mode", None)):
        assert incident_row({**good, key: bad}) is None, key
    assert incident_row("row") is None
