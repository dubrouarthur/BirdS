"""The synced workspace's routes (/api/workspace/*, docs/SYNC.md) against MemoryWorkspace: who may call them, the
consent, put / changes / conflicts / quota / tombstones / wipe, the settings allowlist, the export, the rate limits,
and that nothing readable ever reaches the « database »."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.workspace import crypto
from birds.web.workspace.store import MemoryWorkspace

UID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
KEY = "k1:" + base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")


class Who:
    def __init__(self, uid, email="ana@example.org", tier="free"):
        self.id, self.email, self.tier = uid, email, tier


def make(sync="1", memory="0", who=None, ring=True, quotas=None):
    app = create_app(Settings(demo_delay=0.0, rate_limit=0))
    cfg = app.state.workspace
    cfg.enabled, cfg.sync_mode, cfg.memory_mode = True, sync, memory
    cfg.ring = crypto.Keyring.parse(KEY) if ring else None
    cfg.store = MemoryWorkspace()
    cfg.admin_emails = frozenset({"owner@example.org"})
    if quotas:
        cfg.quotas = quotas
    current = who if who is not None else [Who(UID)]
    app.state.account_of = lambda request: current[0]
    return app, cfg, current


def conv(n=2, title="Plan"):
    turns = []
    for i in range(n):
        turns.append({"role": "user", "id": f"u{i}", "content": f"question {i}"})
        turns.append({"role": "assistant", "id": f"a{i}", "answer": {"content": f"réponse {i}"}})
    return {"id": "c1", "title": title, "turns": turns, "attachments": []}


def put(c, cid="c1", base=0, body=None, title="Plan secret"):
    body = body or conv()
    return c.put(f"/api/workspace/convs/{cid}", json={"base_rev": base, "updated": 1000, "meta": {"title": title,
                 "created": 1, "n": len(body["turns"])}, "conv": body})  # fmt: skip


def test_signed_out_flag_off_no_key_and_no_consent():
    app, cfg, who = make()
    with TestClient(app) as c:
        who[0] = None
        assert c.get("/api/workspace").status_code == 401
        who[0] = Who(UID)
        cfg.sync_mode = "0"
        r = c.get("/api/workspace/changes")
        assert r.status_code == 404 and r.json()["detail"]["code"] == "sync_off"
        cfg.sync_mode = "owner"  # only the owner's addresses
        assert c.get("/api/workspace/changes").status_code == 404
        who[0] = Who(UID, "owner@example.org")
        assert c.get("/api/workspace/changes").status_code == 403  # offered, not chosen
        cfg.ring = None  # no BIRD_DATA_KEY: off, whatever the flag
        assert c.get("/api/workspace/changes").json()["detail"]["code"] == "sync_off"
        assert app.state.workspace.deploy() == {"sync": False, "memory": False}


def test_workspace_rejects_an_old_tabs_reads_and_writes_after_a_cookie_change():
    app, _, who = make()
    with TestClient(app) as c:
        c.headers["X-Bird-Workspace"] = hashlib.sha256(b"bird-owner|ana@example.org").hexdigest()[:16]
        assert c.post("/api/workspace/consent", json={"sync": True}).status_code == 200
        assert put(c).status_code == 200
        who[0] = Who(OTHER, "bea@example.org")
        assert c.get("/api/workspace/changes").status_code == 412
        assert c.post("/api/workspace/consent", json={"sync": True}).status_code == 412
        assert put(c).status_code == 412
        assert c.delete("/api/workspace/convs/c1").status_code == 412
        del c.headers["X-Bird-Workspace"]
        assert c.post("/api/workspace/consent", json={"sync": True}).status_code == 200
        assert c.get("/api/workspace/changes").json()["items"] == []


def test_cross_origin_is_refused():
    app, _, _ = make()
    with TestClient(app) as c:
        r = c.post("/api/workspace/consent", json={"sync": True}, headers={"Origin": "https://evil.test"})
        assert r.status_code == 403


def test_consent_then_put_changes_get_and_nothing_clear_in_the_database():
    app, cfg, _ = make()
    with TestClient(app) as c:
        st = c.get("/api/workspace").json()
        assert st["ask"] is True and st["sync"]["available"] and not st["sync"]["on"]
        assert put(c).status_code == 403  # nothing is sent before the choice
        st = c.post("/api/workspace/consent", json={"sync": True, "v": 1}).json()
        assert st["sync"]["on"] and st["ask"] is False
        r = put(c)
        assert r.status_code == 200
        rev = r.json()["rev"]
        ch = c.get("/api/workspace/changes?since=0").json()
        assert ch["items"][0]["meta"]["title"] == "Plan secret" and ch["cursor"] == rev
        got = c.get("/api/workspace/convs/c1").json()
        assert got["conv"]["turns"][3]["answer"]["content"] == "réponse 1" and got["rev"] == rev
        assert c.get(f"/api/workspace/changes?since={rev}").json()["items"] == []
        # the database saw sealed bytes only: no title, no message, in any call
        dump = json.dumps(cfg.store.calls) + json.dumps(cfg.store.people, default=str)
        assert "Plan secret" not in dump and "question 1" not in dump and "réponse" not in dump


def test_a_record_does_not_open_under_another_account_or_id():
    app, cfg, who = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        put(c)
        row = cfg.store.people[UID]["convs"]["c1"]
        # copied into another person's rows, or under another id: unreadable
        who[0] = Who(OTHER)
        c.post("/api/workspace/consent", json={"sync": True})
        cfg.store.people[OTHER]["convs"]["c1"] = dict(row)
        assert c.get("/api/workspace/convs/c1").status_code == 500
        assert c.get("/api/workspace/convs/c1").json()["detail"]["code"] == "unreadable"
        who[0] = Who(UID)
        cfg.store.people[UID]["convs"]["c2"] = dict(row, id="c2")
        assert c.get("/api/workspace/convs/c2").status_code == 500


def test_conflicts_and_the_three_resolutions_are_possible():
    app, _, _ = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        r1 = put(c).json()["rev"]
        assert put(c, base=r1, body=conv(3)).status_code == 200  # push: server is a prefix of local
        r = put(c, base=r1, body=conv(4))  # another device sent first
        assert r.status_code == 409
        d = r.json()["detail"]
        assert d["code"] == "conflict" and d["rev"] > r1
        # take / fork happen in the browser (sync-data.js resolve); with the fresh rev the push goes
        assert put(c, base=d["rev"], body=conv(4)).status_code == 200
        assert put(c, cid="new1", base=5).status_code == 409  # never seen: base must be 0


def test_too_large_and_quota():
    app, _, _ = make(quotas={"free": (2, 10_000_000), "pro": (5, 10_000_000)})
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        assert put(c, "a1").status_code == 200 and put(c, "a2").status_code == 200
        r = put(c, "a3")
        assert r.status_code == 413 and r.json()["detail"]["code"] == "quota"
        big = conv()
        big["turns"][1]["answer"]["content"] = "x" * 3_100_000
        r = put(c, "a1", body=big, base=1)
        assert r.status_code == 413 and r.json()["detail"]["code"] == "too_large"
        temp = dict(conv(), temp=True)
        assert put(c, "t1", body=temp).status_code == 422  # a temporary chat never leaves the device
        assert put(c, "bad id!").status_code in (404, 422)


def test_tombstone_purge_reset_and_flags():
    app, cfg, _ = make()
    now = [1_000_000.0]
    cfg.store.clock = lambda: now[0]
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        rev = put(c).json()["rev"]
        f = c.patch("/api/workspace/convs/c1/flags", json={"pin": 5, "title": "Nouveau titre", "at": 2000}).json()
        assert f["rev"] > rev
        old = c.patch("/api/workspace/convs/c1/flags", json={"pin": None, "at": 1500}).json()  # older: ignored
        assert old["rev"] == f["rev"]
        item = c.get(f"/api/workspace/changes?since={rev}").json()["items"][0]
        assert item["meta"]["title"] == "Nouveau titre" and item["meta"]["pin"] == 5
        d = c.delete("/api/workspace/convs/c1").json()["rev"]
        ch = c.get(f"/api/workspace/changes?since={f['rev']}").json()["items"]
        assert ch == [{"id": "c1", "rev": d, "deleted": True, "updated": ch[0]["updated"]}]
        assert c.get("/api/workspace/convs/c1").status_code == 404
        assert put(c, base=f["rev"]).status_code == 409  # a later local edit never resurrects it (it forks)
        now[0] += 91 * 86400  # the tombstone is purged after 90 days
        assert c.get("/api/workspace/changes?since=0").json()["items"] == []
        assert c.get(f"/api/workspace/changes?since={rev}").json()["reset"] is True


def test_wipe_moves_the_epoch_and_stops_the_sync():
    app, _, _ = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        put(c)
        e0 = c.get("/api/workspace").json()["epoch"]
        assert c.request("DELETE", "/api/workspace/convs", json={"confirm": False}).status_code == 400
        r = c.request("DELETE", "/api/workspace/convs", json={"confirm": True, "stop": True}).json()
        assert r["epoch"] == e0 + 1
        st = c.get("/api/workspace").json()
        assert st["sync"]["on"] is False and st["quota"]["convs"] == 0
        assert c.get("/api/workspace/changes").status_code == 403
        # « Désactiver seulement » moves the epoch too
        c.post("/api/workspace/consent", json={"sync": True})
        e1 = c.get("/api/workspace").json()["epoch"]
        assert c.post("/api/workspace/consent", json={"sync": False}).json()["epoch"] == e1 + 1


def test_prefs_allowlist_never_keeps_an_endpoint_or_a_token():
    app, cfg, _ = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        assert c.get("/api/workspace/prefs").json() == {"rev": 0, "prefs": None}
        prefs = {"lang": "en", "theme": "dark", "endpoint": "https://evil.test", "token": "sk-abc", "access": "x",
                 "mode": "user", "custom": {"on": True, "about": "Juriste", "style": "court", "x": 1},
                 "footprint": {"totals": {"wh": 3}}}  # fmt: skip
        r = c.put("/api/workspace/prefs", json={"base_rev": 0, "updated": 1, "prefs": prefs})
        assert r.status_code == 200
        kept = r.json()["prefs"]
        assert kept == {"lang": "en", "theme": "dark", "custom": {"on": True, "about": "Juriste", "style": "court"}}
        assert c.put("/api/workspace/prefs", json={"base_rev": 0, "updated": 2, "prefs": prefs}).status_code == 409
        got = c.get("/api/workspace/prefs").json()
        assert got["prefs"]["custom"]["about"] == "Juriste" and "token" not in json.dumps(got)
        assert "Juriste" not in json.dumps(cfg.store.calls)
        # the footprint follows only when the person ticked it
        c.post("/api/workspace/consent", json={"footprint": True})
        r = c.put("/api/workspace/prefs", json={"base_rev": got["rev"], "updated": 3, "prefs": prefs})
        assert r.json()["prefs"]["footprint"] == {"totals": {"wh": 3}}


def test_export_streams_and_its_conversations_section_has_the_backup_format():
    app, _, _ = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        for i in range(3):
            put(c, f"c{i}", title=f"T{i}")
        r = c.get("/api/workspace/export")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        data = json.loads(r.text)
        assert data["format"] == "bird.account-export" and data["account"]["email"] == "ana@example.org"
        sec = data["conversations"]
        assert sec["format"] == "bird.conversations" and sec["version"] == 1
        assert sorted(sec["conversations"]) == ["c0", "c1", "c2"] and {e["title"] for e in sec["index"]} == {"T0", "T1", "T2"}
        assert data["consents"][0]["kind"] == "sync"
        for _ in range(2):
            c.get("/api/workspace/export")
        assert c.get("/api/workspace/export").status_code == 429  # 3 an hour


def test_export_never_downloads_broken_json_when_the_store_fails():
    """Audit 4: a store timeout mid-stream gave a 200 with truncated JSON, saved silently as the GDPR export."""
    app, cfg, _ = make()
    with TestClient(app, raise_server_exceptions=False) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        for i in range(3):
            put(c, f"c{i}", title=f"T{i}")
        real = cfg.store.call
        calls = []

        def down(op, uid, args):
            if op == "export_page":
                raise RuntimeError("store timeout")
            return real(op, uid, args)

        cfg.store.call = down
        r = c.get("/api/workspace/export")  # unreachable from the start: a clean error, no file
        assert r.status_code == 502 and r.json()["detail"]["code"] == "store_unreachable"

        def mid(op, uid, args):  # the first page comes, the second one never does
            if op == "export_page":
                calls.append(1)
                if len(calls) > 1:
                    raise RuntimeError("store timeout")
                return real(op, uid, {**args, "limit": 2})
            return real(op, uid, args)

        cfg.store.call = mid
        r = c.get("/api/workspace/export")
        data = json.loads(r.text)  # always valid JSON
        assert r.status_code == 200 and data["incomplete"] is True and data["error"] == "store_unreachable"
        assert sorted(data["conversations"]["conversations"]) == ["c0", "c1"]
    js = (Path(__file__).parent.parent / "birds/web/static/workspace.js").read_text()
    assert '"incomplete":true' in js and 't("ws.export.partial")' in js


def test_reads_are_rate_limited():
    app, _, _ = make()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"sync": True})
        codes = [c.get("/api/workspace/changes").status_code for _ in range(121)]
        assert codes[-1] == 429 and codes[0] == 200


def test_me_says_the_workspace_and_ask_comes_back_once_after_14_days():
    from birds.web.workspace.api import public_state

    app, cfg, who = make(memory="1")
    cfg.backend = type("B", (), {"llm": object(), "tok": object()})()
    st = {"sync_on": None, "memory_on": None, "ws_asked": 1, "ws_later_at": "2026-11-01T00:00:00+00:00"}
    now = 1_796_000_000.0  # mid-December 2026
    assert public_state(cfg, who[0], st, now)["ask"] is True  # « Plus tard » 14 days ago: asked once more
    assert public_state(cfg, who[0], {**st, "ws_asked": 2}, now)["ask"] is False  # then only in Settings
    assert public_state(cfg, who[0], {**st, "ws_later_at": "2026-12-14T00:00:00+00:00"}, now)["ask"] is False
    assert app.state.workspace_me(None, who[0])["ask"] is True


def test_account_default_binds_conversations_projects_and_preferences_to_the_signed_in_owner():
    app, cfg, who = make()
    cfg.account_history = True
    with TestClient(app) as first, TestClient(app) as second:
        state = first.get("/api/workspace").json()
        assert state["sync"]["default_on"] and state["sync"]["history_available"]
        assert not state["sync"]["decided"] and state["sync"]["on"] and not state["ask"]
        assert state["sync"]["footprint"] and "history" not in state["sync"]
        assert "history_offer" not in state["sync"]
        assert app.state.workspace_me(None, who[0])["sync"] == state["sync"]
        assert first.post("/api/workspace/consent", json={"sync": True, "history": True}).status_code == 400
        for invalid in ("yes", 1):
            assert first.post("/api/workspace/consent", json={"history": invalid}).status_code == 422
        from tests.test_projects import BODY, pput

        custom = {"on": True, "about": "Juriste", "style": "court"}
        prefs = {"theme": "dark", "custom": custom, "footprint": {"totals": {"wh": 3}}}
        assert first.put("/api/workspace/prefs", json={"updated": 1, "base_rev": 0, "prefs": prefs}).status_code == 200
        assert second.get("/api/workspace/prefs").json()["prefs"] == prefs
        assert pput(first).status_code == 200
        project = second.get("/api/workspace/projects").json()["items"][0]["project"]
        assert project["instructions"] == BODY["instructions"] and project["files"][0] == BODY["files"][0]
        assert "Juriste" not in json.dumps(cfg.store.calls)
        assert "confidentiel" not in json.dumps(cfg.store.calls)
        for flag in ("device", "temp"):
            assert put(first, body={**conv(), flag: True}).status_code == 422
        assert put(first).status_code == 200
        assert second.get("/api/workspace/changes").json()["items"][0]["id"] == "c1"
        assert second.get("/api/workspace/convs/c1").json()["conv"] == conv()
        assert put(second).status_code == 409
        assert first.get("/api/workspace/export").json()["consents"] == []
        who[0] = None
        assert second.get("/api/workspace/changes").status_code == 401
        who[0] = Who(OTHER, "bea@example.org")
        first.headers["X-Bird-Workspace"] = hashlib.sha256(b"bird-owner|ana@example.org").hexdigest()[:16]
        assert first.get("/api/workspace/changes").status_code == 412
        assert put(first).status_code == 412
        assert second.get("/api/workspace/changes").json()["items"] == []
        assert second.get("/api/workspace/convs/c1").status_code == 404
        assert second.get("/api/workspace/prefs").json()["prefs"] is None
        assert second.get("/api/workspace/projects").json()["items"] == []
        who[0] = Who(UID)
        assert second.get("/api/workspace/convs/c1").json()["conv"] == conv()
        assert second.post("/api/workspace/consent", json={"sync": False}).json()["epoch"] == state["epoch"] + 1
        assert first.get("/api/workspace/changes").status_code == 403
        assert put(first).status_code == 403
        state = first.get("/api/workspace").json()
        assert state["sync"]["history_available"]
        fresh = {"history": True, "history_after": state["sync"]["history_after"]}
        for stale in ({"history": True}, {"history": True, "history_after": "stale"}):
            assert not second.post("/api/workspace/consent", json=stale).json()["sync"].get("history")
        state = second.post("/api/workspace/consent", json=fresh).json()
        assert state["sync"]["history"] and not state["sync"]["on"]
        assert first.get("/api/workspace/convs/c1").json()["conv"] == conv()
        assert first.get("/api/workspace/prefs").status_code == 403


def test_account_sync_does_not_activate_memory_or_recall():
    app, cfg, _ = make(memory="1")
    cfg.account_history, cfg.personalize_mode = True, "1"
    cfg.backend = type("B", (), {"llm": object(), "tok": object()})()
    with TestClient(app) as c:
        state = c.get("/api/workspace").json()
        assert state["memory"]["available"] and not state["memory"]["on"] and not state["ask"]
        assert not state["perso"]["recall"] and state["sync"]["footprint"]
        assert c.post("/api/workspace/memory/refresh", json={}).status_code == 403
        for choice in ("later", True, False):
            st = c.post("/api/workspace/consent", json={"memory": choice}).json()
            assert st["memory"]["on"] is (choice is True)
            assert st["sync"]["default_on"] and st["sync"]["on"] and not st["sync"]["decided"]
            assert not st["perso"]["recall"]
        assert put(c).status_code == 200
        st = c.post("/api/workspace/consent", json={"history": False}).json()
        assert st["sync"]["decided"] and not st["sync"].get("history")
        for choice in (True, False):
            st = c.post("/api/workspace/consent", json={"memory": choice}).json()
            assert not st["sync"].get("history") and put(c).status_code == 403
        assert c.get("/api/workspace/changes").status_code == 403
        assert c.post("/api/workspace/consent", json={"history": True}).json()["sync"]["history"]
        assert c.get("/api/workspace/convs/c1").json()["conv"] == conv()
        assert c.request("DELETE", "/api/workspace/convs", json={"confirm": True, "stop": True}).status_code == 200
        sync = c.get("/api/workspace").json()["sync"]
        assert not sync["on"] and not sync.get("history") and put(c).status_code == 403


def test_no_default_without_confirmed_account_state_or_sync_availability():
    app, cfg, who = make(sync="owner")
    cfg.account_history = True
    with TestClient(app) as c:
        assert app.state.workspace_me(None, who[0]) is None and put(c).status_code == 404
        who[0] = Who(UID, "owner@example.org")
        assert app.state.workspace_me(None, who[0])["sync"]["default_on"]
        original = cfg.store.call
        for field in ("history_on", "sync_on", "sync_decided", "ws_asked", "sync_deferred"):
            def partial(op, uid, args, omit=field):
                row = original(op, uid, args)
                row.pop(omit, None)
                return row
            cfg.store.call = partial
            sync = c.get("/api/workspace").json()["sync"]
            assert not sync["on"] and not sync.get("history")
            assert put(c).status_code == 403
        cfg.store.call = original
        cfg.ring = None
        assert "sync" not in (app.state.workspace_me(None, who[0]) or {}) and put(c).status_code == 404


@pytest.mark.parametrize("decision", [False, "later"])
def test_account_history_never_overrides_previous_decline_or_deferral(decision):
    app, cfg, _ = make()
    with TestClient(app) as c:
        assert c.post("/api/workspace/consent", json={"sync": decision}).status_code == 200
        cfg.account_history = True
        sync = c.get("/api/workspace").json()["sync"]
        assert not sync["on"] and not sync.get("history")
        assert put(c).status_code == 403
        assert c.post("/api/workspace/consent", json={"sync": True}).status_code == 200
        assert put(c).status_code == 200


@pytest.mark.parametrize("explicit", [False, True])
def test_history_only_keeps_conversations_and_epoch_but_stops_projects_and_preferences(explicit):
    app, cfg, _ = make()
    cfg.account_history = True
    with TestClient(app) as c:
        choice = {"history": True}
        if explicit:
            st = c.post("/api/workspace/consent", json={"sync": True}).json()
            choice["history_after"] = st["sync"]["history_after"]
            assert c.post("/api/workspace/consent", json={"history": True}).json()["sync"]["on"]
        assert put(c).status_code == 200
        before = c.get("/api/workspace").json()
        st = c.post("/api/workspace/consent", json=choice).json()
        assert st["sync"]["history"] and st["sync"]["decided"] and not st["sync"]["on"]
        assert "default_on" not in st["sync"] and st["epoch"] == before["epoch"]
        assert c.get("/api/workspace/convs/c1").json()["conv"] == conv()
        assert c.get("/api/workspace/prefs").status_code == c.get("/api/workspace/projects").status_code == 403
        assert c.post("/api/workspace/consent", json={"sync": False}).json()["epoch"] == st["epoch"] + 1
        assert c.get("/api/workspace/convs/c1").status_code == 403


def test_legacy_or_declined_footprint_is_never_assumed_to_be_enabled():
    app, cfg, _ = make()
    cfg.account_history = True
    with TestClient(app) as c:
        assert c.get("/api/workspace").json()["sync"]["footprint"]
        cfg.store.people[UID]["profile"]["footprint_set"] = None
        assert not c.get("/api/workspace").json()["sync"]["footprint"]
        for choice in (True, False):
            st = c.post("/api/workspace/consent", json={"footprint": choice}).json()
            assert st["sync"]["default_on"] and st["sync"]["footprint"] is choice
            assert c.get("/api/workspace").json()["sync"]["footprint"] is choice
        prefs = {"theme": "light", "footprint": {"totals": {"wh": 9}}}
        result = c.put("/api/workspace/prefs", json={"updated": 1, "base_rev": 0, "prefs": prefs})
        assert result.json()["prefs"] == {"theme": "light"}


def test_recall_cannot_read_default_backups_without_permission():
    app, cfg, who = make()
    cfg.account_history, cfg.personalize_mode = True, "1"
    with TestClient(app) as c:
        assert put(c, title="Budget 2027").status_code == 200
        cfg.store.calls.clear()
        recall = app.state.workspace_recall(who[0])
        assert recall.docs("Budget") == [] and not recall.stats["sync_on"]
        assert not any(op in ("changes", "get") for op, _ in cfg.store.calls)
        st = c.post("/api/workspace/consent", json={"sync": True}).json()
        recall = app.state.workspace_recall(who[0])
        assert st["perso"]["recall"] and {doc.conv for doc in recall.docs("Budget")} == {"c1"}
        c.post("/api/workspace/consent", json={"history": True, "history_after": st["sync"]["history_after"]})
        assert recall.docs("Budget") == []  # still in the same agent run after a change from another device
        assert app.state.workspace_recall(who[0]).docs("Budget") == []


def test_previously_authorized_write_fails_if_another_device_has_disabled_sync():
    app, cfg, _ = make()
    cfg.account_history = True
    original = cfg.store.call

    def other_device(op, uid, args):
        if op == "put":
            original("consent", uid, {"sync": "no"})
        return original(op, uid, args)

    cfg.store.call = other_device
    with TestClient(app) as c:
        assert c.get("/api/workspace").json()["sync"]["on"]
        assert put(c).status_code == 403
        assert not cfg.store.people[UID]["convs"]


def test_remote_pause_or_revocation_invalidates_pinned_notes_and_recall():
    app, cfg, who = make(memory="1")
    cfg.account_history, cfg.personalize_mode = True, "1"
    cfg.backend = type("B", (), {"llm": object(), "tok": object()})()
    with TestClient(app) as c:
        c.post("/api/workspace/consent", json={"memory": True})
        data = {"kind": "role", "text": "Juriste."}
        assert c.put("/api/workspace/memory/items/mperso1", json=data).status_code == 200
        recall = app.state.workspace_recall(who[0])
        lines, rev = app.state.workspace_remember(who[0], None)
        assert lines and recall.notes() and recall.docs()
        assert app.state.workspace_remember(who[0], rev)[0] == lines
        # Simulate another worker changing the profile without clearing this process's caches.
        cfg.store.call("mem_pause", UID, {"paused": True})
        assert app.state.workspace_remember(who[0], rev)[0] == []
        assert recall.docs() == recall.notes() == []
        cfg.store.call("mem_pause", UID, {"paused": False})
        assert app.state.workspace_remember(who[0], rev)[0] == lines and recall.docs()
        cfg.store.call("consent", UID, {"memory": "no"})
        cfg.store.calls.clear()
        assert app.state.workspace_remember(who[0], rev)[0] == []
        assert recall.docs() == recall.notes() == []
        assert not any(op in ("mem_snapshot", "mem_get", "changes", "get") for op, _ in cfg.store.calls)
