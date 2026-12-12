"""The store of one engine turn (birds/engine/store.py, migration 0026): sealed bodies bound to the owner, the kind and
the record's id; insert-only call records (a retried call keeps its first result, a pending one is replaced once);
the turn's 25 MB of files; one acting tool at a time; the one-minute window of calls; the 24-hour purge; an owner
wiped at once. The Supabase transport is checked against a fake PostgREST (no network)."""

from __future__ import annotations

import json

import httpx
import pytest

from birds.engine import session as S
from birds.engine import store as ST
from birds.web.workspace import crypto

SECRET = b"test-signing-secret-0123456789abcdef"
RING = crypto.Keyring([("k1", b"\x07" * 32)])


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def _world(ring=RING):
    clock = Clock()
    raw = ST.MemoryCalls(clock=clock)
    store = ST.EngineStore(raw, ring)
    tok, rec = S.open_session(store, SECRET, owner=S.owner_key(SECRET, "acct"), cid="c1", turn="t1", mode="agent",
                              machine="m1", lang="fr", request="x", tools=["calculate"], now=clock.t)  # fmt: skip
    return clock, raw, store, rec


def test_rows_are_sealed_and_bound_to_owner_kind_and_id():
    _, raw, store, rec = _world()
    row = raw.sessions[rec["tid"]]
    assert row["key_id"] == "k1" and "Bonjour" not in row["body"] and rec["owner"] in row["owner"]
    assert store.put_call(rec["owner"], rec["tid"], "call_1", {"status": "done", "text": "Paris 120"})
    body = raw.calls[(rec["tid"], "call_1")]["body"]
    assert "Paris" not in body
    assert store.get_call(rec["owner"], rec["tid"], "call_1")["text"] == "Paris 120"
    # the same sealed body copied under another call id, or read for another owner: never opened
    raw.calls[(rec["tid"], "call_2")] = {**raw.calls[(rec["tid"], "call_1")], "call_id": "call_2"}
    with pytest.raises(ST.StoreError) as e:
        store.get_call(rec["owner"], rec["tid"], "call_2")
    assert e.value.code == "unreadable"
    assert store.get_call("u-" + "0" * 32, rec["tid"], "call_1") is None


def test_a_clear_row_is_never_trusted_in_a_sealed_store():
    _, raw, store, rec = _world()
    raw.calls[(rec["tid"], "planted")] = {"call_id": "planted", "owner": rec["owner"], "key_id": ST.PLAIN,
                                          "body": "eyJ0ZXh0IjogIngifQ==", "status": "done", "created": 0}  # fmt: skip
    with pytest.raises(ST.StoreError):
        store.get_call(rec["owner"], rec["tid"], "planted")


def test_a_shared_store_needs_the_data_key():
    with pytest.raises(ValueError):
        ST.EngineStore(ST.SupabaseCalls("https://x.supabase.co", "k"), None)
    with pytest.raises(ValueError):
        ST.SupabaseCalls("http://x.supabase.co", "k")


def test_call_records_are_insert_only_a_pending_one_is_replaced_once():
    _, _, store, rec = _world()
    o, t = rec["owner"], rec["tid"]
    assert store.put_call(o, t, "c", {"status": "done", "text": "first"})
    assert not store.put_call(o, t, "c", {"status": "done", "text": "second"})  # a retried call: the first stands
    assert store.get_call(o, t, "c")["text"] == "first"
    assert store.put_call(o, t, "p", {"status": "pending", "text": "waiting"})
    assert store.put_call(o, t, "p", {"status": "done", "text": "ran"}, replace=True)
    assert not store.put_call(o, t, "p", {"status": "done", "text": "again"}, replace=True)
    assert [c["call_id"] for c in store.list_calls(t)] == ["c", "p"]


def test_session_merge_with_version_check_and_revocation():
    _, raw, store, rec = _world()
    store.update_session(rec["tid"], lambda r: {**r, "state": {**r["state"], "calls": r["state"]["calls"] + 1}})
    got, version, revoked = store.load_session(rec["tid"])
    assert got["state"]["calls"] == 1 and version == 2 and not revoked
    with pytest.raises(ST.StoreError) as e:
        raw.call("session_cas", {"tid": rec["tid"], "version": 1, "key_id": "k1", "body": "x"})
    assert e.value.code == "version_conflict"
    store.revoke(rec["tid"])
    with pytest.raises(ST.StoreError) as e:
        store.update_session(rec["tid"], lambda r: r)
    assert e.value.code == "revoked"


def test_files_are_sealed_and_capped_per_turn():
    _, raw, store, rec = _world()
    o, t = rec["owner"], rec["tid"]
    store.put_file(o, t, "a" * 40, b"hello world", 30)
    assert b"hello" not in raw.files[(t, "a" * 40)]["body"].encode()
    fresh = ST.EngineStore(raw, RING)  # another instance: no cache, the row is opened
    assert fresh.get_file(o, t, "a" * 40) == b"hello world"
    with pytest.raises(ST.StoreError) as e:
        store.put_file(o, t, "b" * 40, b"x" * 25, 30)
    assert e.value.code == "limit_bytes"
    with pytest.raises(ST.StoreError) as e:
        store.put_file(o, t, "c" * 40, b"x" * (ST.MAX_FILE + 1), 0)
    assert e.value.code == "limit_bytes"


def test_one_acting_tool_at_a_time():
    clock, raw, store, rec = _world()
    t = rec["tid"]
    raw.call("lock", {"tid": t, "holder": "call_a", "ttl": 60})
    with pytest.raises(ST.StoreError) as e:
        with store.effect_lock(t, "call_b", wait=0.0):
            pass
    assert e.value.code == "busy"
    clock.t += 61  # the lease ends by itself
    with store.effect_lock(t, "call_b", wait=0.0):
        assert raw.leases[t][0] == "call_b"
    assert t not in raw.leases


def test_calls_per_minute():
    clock, _, store, rec = _world()
    t = rec["tid"]
    assert all(store.hit(t, 3) for _ in range(3))
    assert not store.hit(t, 3)
    clock.t += 61
    assert store.hit(t, 3)


def test_purge_after_24_hours_and_wipe_owner():
    clock, raw, store, rec = _world()
    store.put_call(rec["owner"], rec["tid"], "c", {"status": "done"})
    clock.t += ST.KEEP_S + 1
    assert store.purge() == 1 and not raw.sessions and not raw.calls
    _, raw2, store2, rec2 = _world()
    store2.put_file(rec2["owner"], rec2["tid"], "a" * 40, b"x", 0)
    store2.wipe_owner(rec2["owner"])
    assert not raw2.sessions and not raw2.files


def test_bad_requests_are_refused():
    raw = ST.MemoryCalls()
    for op, args in (("drop_table", {}), ("session_get", {"tid": "../x"}), ("call_get", {"tid": "a" * 26}),
                     ("wipe_owner", {"owner": "alice"})):  # fmt: skip
        with pytest.raises(ST.StoreError):
            raw.call(op, args)


def test_supabase_transport_maps_errors_and_hides_details():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body["op"], request.headers.get("apikey")))
        if body["op"] == "session_get":
            return httpx.Response(400, json={"message": "not_found"})
        if body["op"] == "hit":
            return httpx.Response(500, json={"message": "connection to 10.0.0.3 failed"})
        return httpx.Response(200, json={"ok": True})

    calls = ST.SupabaseCalls("https://proj.supabase.co", "secret-key",
                             client=httpx.Client(transport=httpx.MockTransport(handler)))  # fmt: skip
    assert calls.call("revoke", {"tid": "a" * 26}) == {"ok": True}
    with pytest.raises(ST.StoreError) as e:
        calls.call("session_get", {"tid": "a" * 26})
    assert e.value.code == "not_found"
    with pytest.raises(ST.StoreError) as e:
        calls.call("hit", {"tid": "a" * 26})
    assert e.value.code == "store_error" and "10.0.0.3" not in str(e.value)
    with pytest.raises(ST.StoreError):
        calls.call("anything_else", {})
    assert seen[0] == ("/rest/v1/rpc/bird_engine_calls", "revoke", "secret-key")


def test_from_settings_needs_supabase_and_the_data_key():
    class Conf:
        supabase_url, supabase_secret_key = "https://proj.supabase.co", "k"

    assert isinstance(ST.from_settings(Conf(), RING), ST.EngineStore)
    assert ST.from_settings(type("C", (), {"supabase_url": None, "supabase_secret_key": None})(), RING) is None


def test_migration_matches_the_store_contract():
    from pathlib import Path

    sql = (Path(__file__).resolve().parents[1] / "deploy/supabase/migrations/0026_engine_calls.sql").read_text()
    for op in ST.OPS:
        assert f"'{op}'" in sql
    assert "security definer" in sql and "set search_path = ''" in sql
    assert "grant execute on function public.bird_engine_calls(text, jsonb) to service_role" in sql
    assert "enable row level security" in sql and "revoke all on function" in sql
