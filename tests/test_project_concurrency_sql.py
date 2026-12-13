"""Concurrent project sync on a disposable BIRD_TEST_PG, initialized as in test_workshop.py.

Requires the projects migrations and a test owner able to add temporary auth.users.
Only the service role performs project operations. No connection to hosted Supabase.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
PSQL = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]


def query(statement, **variables):
    args = [item for k, v in variables.items() for item in ("-v", f"{k}={v}")]
    result = subprocess.run([*PSQL, *args], input=statement, capture_output=True, text=True, timeout=12)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def accounts():
    one, two = uuid4(), uuid4()
    query("insert into auth.users (id) values (:'a'), (:'b');", a=one, b=two)
    try:
        yield one, two
    finally:
        query("delete from auth.users where id in (:'a', :'b');", a=one, b=two)


def rpc(owner, op, *, app="bird_sync_qa", **args):
    return json.loads(query(
        "set application_name = :'app'; set lock_timeout = '7s'; set role service_role; "
        "select public.bird_projects(:'op', :'owner', :'args');",
        app=app, owner=owner, op=op, args=json.dumps(args),
    ))


@contextmanager
def uncommitted(owner, op):
    """Keep the first write invisible to other clients until the competing request arrives."""
    args = json.dumps(dict(id="pTest", updated=200, key_id="qa", body="TkVX", max_projects=1))
    cmd = [*PSQL, "-v", f"owner={owner}", "-v", f"op={op}", "-v", f"args={args}"]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as writer:
        try:
            writer.stdin.write(
                "begin; set local idle_in_transaction_session_timeout = '10s'; set local role service_role; "
                "select public.bird_projects(:'op', :'owner', :'args');\n"
            )
            writer.stdin.flush()
            latest = json.loads(writer.stdout.readline())
            assert latest["ok"]
            yield latest["rev"]
            _, err = writer.communicate("commit;\n", timeout=10)
            assert writer.returncode == 0, err
        finally:
            if writer.poll() is None:
                writer.communicate("rollback;\n", timeout=10)


def overlap(owner, first, second, **args):
    app = "bird_sync_" + uuid4().hex
    with ThreadPoolExecutor(max_workers=1) as worker:
        with uncommitted(owner, first) as rev:
            request = worker.submit(rpc, owner, second, app=app, **args)
            # Commit only after observing real blocking, never rely on a fixed scheduling delay.
            deadline = time.monotonic() + 4
            while query("select exists(select 1 from pg_stat_activity where application_name = :'app' "
                        "and wait_event_type = 'Lock');", app=app) != "t":
                assert not request.done(), f"competing request completed early: {request.result()}"
                assert time.monotonic() < deadline, "competing write did not reach the lock"
                time.sleep(0.02)
        return rev, request.result()


@pytest.mark.parametrize("first", ["proj_put", "proj_delete"])
@pytest.mark.parametrize("second", ["proj_put", "proj_delete"])
def test_first_sync_preserves_the_newer_write_or_tombstone(accounts, first, second):
    owner, _ = accounts
    rev, result = overlap(owner, first, second, id="pTest", updated=100, key_id="qa", body="T0xE")
    deleted = first == "proj_delete"
    assert result == dict(ok=False, code="conflict", deleted=deleted, updated=200, rev=rev)
    item = rpc(owner, "proj_get", id="pTest")["item"]
    assert item == dict(id="pTest", rev=rev, deleted=deleted, updated=200,
                        key_id=None if deleted else "qa", body=None if deleted else "TkVX")


def test_quota_applies_to_new_projects_but_not_to_a_newer_edit(accounts):
    owner, _ = accounts
    args = dict(updated=300, key_id="qa", body="eA==", max_projects=1)
    _, result = overlap(owner, "proj_put", "proj_put", id="pOther", **args)
    assert result == dict(ok=False, code="quota", projects=1)
    assert rpc(owner, "proj_get", id="pOther")["item"] is None
    _, result = overlap(accounts[1], "proj_put", "proj_put", id="pTest", **args)
    assert result["ok"] and rpc(accounts[1], "proj_get", id="pTest")["item"]["body"] == "eA=="


def test_wipe_includes_a_create_already_in_progress(accounts):
    owner, _ = accounts
    _, result = overlap(owner, "proj_put", "proj_wipe")
    assert result["ok"] and not rpc(owner, "proj_list")["items"]


def test_another_owner_can_write_the_same_id_independently(accounts):
    one, two = accounts
    with uncommitted(one, "proj_put"):
        assert rpc(two, "proj_put", id="pTest", updated=100, key_id="qa", body="T0xE")["ok"]
    assert rpc(one, "proj_get", id="pTest")["item"]["body"] == "TkVX"
    assert rpc(two, "proj_get", id="pTest")["item"]["body"] == "T0xE"


def test_projects_remain_server_only():
    for role in ("anon", "authenticated"):
        assert query("select has_function_privilege(:'role', 'public.bird_projects(text,uuid,jsonb)', 'execute');",
                     role=role) == "f"
        assert query("select has_table_privilege(:'role', 'bird.ws_projects', 'select,insert,update,delete');",
                     role=role) == "f"
    assert query("select relrowsecurity from pg_class where oid = 'bird.ws_projects'::regclass;") == "t"


def test_removing_a_test_owner_clears_only_their_ciphertext(accounts):
    one, two = accounts
    for owner in (one, two):
        assert rpc(owner, "proj_put", id="pTest", updated=100, key_id="qa", body="T0xE")["ok"]
    query("delete from auth.users where id = :'owner';", owner=one)
    assert query("select count(*) from bird.ws_projects where user_id = :'owner';", owner=one) == "0"
    assert rpc(two, "proj_get", id="pTest")["item"]["body"] == "T0xE"
