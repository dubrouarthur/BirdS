"""Private brief sources on a disposable BIRD_TEST_PG with 0003_studio, 0019 and 20261215202000.

Only synthetic accounts and in-memory credentials. Exercise the RPC as service_role,
with a separate PostgreSQL session for every request. No Google or Supabase traffic.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from birds.web.studio import chat_store, identity, personal
from tests.test_project_concurrency_sql import PG, PSQL, query
from tests.test_project_concurrency_sql import accounts as accounts

pytestmark = pytest.mark.skipif(not PG, reason="requires disposable PostgreSQL")
CALL = "select public.bird_connectors(:'op', :'owner', :'args');"


def command(owner, op, args):
    return [*PSQL, "-v", f"owner={owner}", "-v", f"op={op}", "-v", f"args={json.dumps(args)}"]


def rpc(op, owner, args, *, app="brief_qa"):
    response = subprocess.run(
        [*command(owner, op, args), "-v", f"app={app}"],
        input="set application_name = :'app'; set lock_timeout = '7s'; set role service_role; " + CALL,
        text=True, capture_output=True, timeout=12,
    )
    if response.returncode and "limit_connectors" in response.stderr:
        raise chat_store.StoreError("limit_connectors")
    assert response.returncode == 0, "connector RPC failed"
    return json.loads(response.stdout)


def test_sealed_sources_are_private_and_late_grants_cannot_undo_disconnect(accounts):
    cfg = SimpleNamespace(key=secrets.token_bytes(32), store=SimpleNamespace(call=rpc))
    a, b = [identity.Identity(str(uid), f"{uid}@example.test") for uid in accounts]
    for source in chat_store.PERSONAL_IDS:
        marker = personal._reserve(cfg, a, source)
        assert not personal._unpack(cfg, a, source, marker)
        assert personal._reserve(cfg, a, source) == marker
        tokens = {"enabled": True, "access_token": secrets.token_hex(2048), "refresh_token": secrets.token_hex(2048)}
        grant = personal._swap(cfg, a, source, marker, tokens)
        assert personal._read(cfg, a, [source])[source] == grant
        assert personal._unpack(cfg, a, source, grant) == tokens
        assert personal._read(cfg, b, [source])[source] is None
        assert not personal._unpack(cfg, b, source, grant)["enabled"]
        assert personal._reserve(cfg, b, source) != marker
        disabled = personal._swap(cfg, a, source, grant, {**tokens, "enabled": False})
        with pytest.raises(HTTPException) as stale:
            personal._swap(cfg, a, source, marker, tokens)
        assert stale.value.status_code == 409 and personal._read(cfg, a, [source])[source] == disabled

    records = rpc("list", a.user_id, {})
    assert len(records["connectors"]) == 2 and not chat_store.mcp_records(records)
    assert "bsk1." not in json.dumps(records)
    original = personal._read(cfg, b, list(chat_store.PERSONAL_IDS))
    rpc("delete", b.user_id, {"id": chat_store.PERSONAL_IDS["gmail"]})
    with pytest.raises(HTTPException) as stale:
        personal._swap(cfg, b, "gmail", original["gmail"], tokens)
    assert stale.value.status_code == 409
    assert personal._read(cfg, b, list(original)) == {**original, "gmail": None}
    assert rpc("list", a.user_id, {}) == records


def connector(index):
    return {"connector": {"id": f"client_{index}", "label": "Demo", "url": "https://example.test/mcp"}}


def test_two_concurrent_saves_cannot_take_the_last_mcp_slot_twice(accounts):
    owner = accounts[0]
    for index in range(19):
        assert rpc("save", owner, connector(index))["ok"]
    app = "brief_" + uuid4().hex
    with ThreadPoolExecutor(max_workers=1) as pool:
        with subprocess.Popen(command(owner, "save", connector(19)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as writer:
            try:
                writer.stdin.write("begin; set local idle_in_transaction_session_timeout='12s'; "
                                   "set local role service_role; " + CALL + "\n")
                writer.stdin.flush()
                assert json.loads(writer.stdout.readline())["ok"]
                pending = pool.submit(rpc, "save", owner, connector(20), app=app)
                deadline = time.monotonic() + 4
                while query("select exists(select 1 from pg_stat_activity where application_name=:'app' "
                            "and wait_event_type='Lock');", app=app) != "t":
                    assert not pending.done(), "second save completed before commit"
                    assert time.monotonic() < deadline, "second save did not reach the lock"
                    time.sleep(0.02)
                writer.communicate("commit;\n", timeout=10)
                assert writer.returncode == 0
            finally:
                if writer.poll() is None:
                    writer.communicate("rollback;\n", timeout=10)
        with pytest.raises(chat_store.StoreError) as refused:
            pending.result()
        assert refused.value.code == "limit_connectors"

    cfg = SimpleNamespace(key=secrets.token_bytes(32), store=SimpleNamespace(call=rpc))
    me = identity.Identity(str(owner), "test@example.test")
    for source in chat_store.PERSONAL_IDS:
        assert personal._reserve(cfg, me, source)
    assert rpc("save", owner, connector(0))["ok"]
    rows = rpc("list", owner, {})
    assert len(rows["connectors"]) == 22 and len(chat_store.mcp_records(rows)) == 20
