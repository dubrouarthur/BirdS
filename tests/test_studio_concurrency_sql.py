"""Studio publication on a disposable BIRD_TEST_PG with 0003 and 20261213033000 applied.

The signed-in account is represented by a temporary owner. The RPC is exercised as
service_role. Use an independent psql client for every request, as with PostgREST.
"""

from __future__ import annotations

import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

import pytest

from tests.test_project_concurrency_sql import PG, PSQL, query
from tests.test_project_concurrency_sql import accounts as accounts

pytestmark = pytest.mark.skipif(not PG, reason="no BIRD_TEST_PG")
ID = "agent_demo"
CALL = "select public.bird_studio(:'op', :'owner', :'args');"


def mutation(action, expected, name="New", agent_id=ID):
    args = {"agent": {"id": agent_id, "name": name}} if action == "save" else {"id": agent_id}
    if action == "restore":
        args["version"] = 1
    if expected is not None:
        args["expected_version"] = expected
    return "agent_" + action + ("_checked" if expected is not None else ""), args


def command(owner, op, args):
    return [*PSQL, "-v", f"owner={owner}", "-v", f"op={op}", "-v", f"args={json.dumps(args)}"]


def rpc(owner, op, args, *, app="studio_qa", refusal=None):
    result = subprocess.run(
        [*command(owner, op, args), "-v", f"app={app}"],
        input="set application_name = :'app'; set lock_timeout = '7s'; set role service_role; " + CALL,
        text=True, capture_output=True, timeout=12,
    )
    if refusal:
        assert result.returncode != 0 and refusal in result.stderr, (result.stdout, result.stderr)
        return None
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@contextmanager
def pending(owner, op, args):
    """Hold an actual change open until a competing request is waiting on it."""
    cmd = command(owner, op, args)
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
        try:
            p.stdin.write("begin; set local idle_in_transaction_session_timeout = '12s'; "
                          "set local role service_role; " + CALL + "\n")
            p.stdin.flush()
            line = p.stdout.readline()
            assert line, p.stderr.read()
            result = json.loads(line)
            assert result.get("ok", True)
            yield result
            _, err = p.communicate("commit;\n", timeout=10)
            assert p.returncode == 0, err
        finally:
            if p.poll() is None:
                p.communicate("rollback;\n", timeout=10)


def overlap(owner, first, second, refusal=None):
    app = "studio_" + uuid4().hex
    with ThreadPoolExecutor(max_workers=1) as worker:
        with pending(owner, *first):
            request = worker.submit(rpc, owner, *second, app=app, refusal=refusal)
            deadline = time.monotonic() + 4
            while query("select exists(select 1 from pg_stat_activity where application_name = :'app' "
                        "and wait_event_type = 'Lock');", app=app) != "t":
                assert not request.done(), f"mutation completed before commit: {request.result()}"
                assert time.monotonic() < deadline, "competing mutation did not reach the lock"
                time.sleep(0.02)
        return request.result()


@pytest.mark.parametrize("first,second,base,current", [
    ("save", "save", 0, 1),
    ("save", "save", 1, 2),
    ("save", "delete", 1, 2),
    ("save", "restore", 1, 2),
    ("delete", "save", 1, 0),
    ("delete", "restore", 1, 0),
    ("restore", "save", 2, 3),
])
def test_stale_tab_cannot_replace_an_agent_or_its_history(accounts, first, second, base, current):
    owner, _ = accounts
    for version in range(base):
        assert rpc(owner, *mutation("save", None, f"v{version + 1}"))["version"] == version + 1
    # A publication from an older client also participates in the same lock.
    result = overlap(owner, mutation(first, None, "Latest"), mutation(second, base, "Stale"))
    assert result == dict(ok=False, code="version_conflict", version=current)
    agents = rpc(owner, "library", {})["agents"]
    if current:
        assert agents[0]["name"] == ("v1" if first == "restore" else "Latest")
        versions = rpc(owner, "agent_versions", {"id": ID})["versions"]
        assert [v["version"] for v in versions] == list(range(current, 0, -1))
    else:
        assert not agents


@pytest.mark.parametrize("action", ["save", "delete", "restore"])
def test_checked_agent_writes_require_an_explicit_version(accounts, action):
    owner, _ = accounts
    rpc(owner, *mutation("save", 0))
    op, args = mutation(action, 1)
    for change in ({}, {"expected_version": None}, {"expected_version": -1}, {"expected_version": "1"}):
        bad = {k: v for k, v in args.items() if k != "expected_version"} | change
        rpc(owner, op, bad, refusal="bad_request")
    assert rpc(owner, "library", {})["agents"][0]["version"] == 1


def test_valid_checked_restore_and_delete_use_current_version(accounts):
    owner, _ = accounts
    assert rpc(owner, *mutation("save", 0, "First"))["version"] == 1
    assert rpc(owner, *mutation("save", 1, "Second"))["version"] == 2
    restored = rpc(owner, *mutation("restore", 2))
    assert restored["version"] == 3 and restored["agent"]["name"] == "First"
    assert rpc(owner, *mutation("delete", 3)) == {"ok": True}
    assert rpc(owner, "library", {})["agents"] == []


def test_publication_does_not_block_another_account_or_readers(accounts):
    one, two = accounts
    with pending(one, *mutation("save", 0)):
        assert rpc(two, *mutation("save", 0))["version"] == 1
        assert not rpc(one, "library", {})["agents"]
    assert rpc(two, *mutation("delete", 1))["ok"]
    assert rpc(one, "library", {})["agents"][0]["version"] == 1


def test_simultaneous_first_publications_share_the_last_agent_slot(accounts):
    owner, _ = accounts
    query(
        "set role service_role; select public.bird_studio('agent_save', :'owner', "
        "jsonb_build_object('agent', jsonb_build_object('id', 'agent_'||i, 'name', 'Existing'))) "
        "from generate_series(1, 49) i;",
        owner=owner,
    )
    overlap(owner, mutation("save", 0), mutation("save", 0, agent_id="agent_other"), refusal="limit_agents")
    agents = rpc(owner, "library", {})["agents"]
    assert len(agents) == 50 and "agent_other" not in {a["id"] for a in agents}
    assert rpc(owner, *mutation("save", 1))["version"] == 2


def test_studio_stays_private():
    for role in ("anon", "authenticated"):
        assert query("select has_function_privilege(:'role', 'public.bird_studio(text,uuid,jsonb)', 'execute');",
                     role=role) == "f"
        assert query("select has_table_privilege(:'role', 'studio.agents', 'select,insert,update,delete');",
                     role=role) == "f"
    assert query("select relrowsecurity from pg_class where oid = 'studio.agents'::regclass;") == "t"
