"""Account history consent. The SQL cases use only synthetic users on a disposable BIRD_TEST_PG."""

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx
import pytest

from birds.web.workspace.store import MemoryWorkspace, SupabaseWorkspace, WorkspaceError
from tests.test_subscriptions_sql import PSQL, SERVICE, sql

PG = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
RPC = "public.bird_workspace_account(text, uuid, jsonb)"


def test_routes_only_account_reads_and_choices_through_the_new_rpc():
    calls = []

    def handle(request):
        body = json.loads(request.content)
        calls.append((request.url.path.split("/")[-1], body["op"], body["args"]))
        return httpx.Response(200, json={"history_on": True})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        store = SupabaseWorkspace("https://db.example.invalid", "test", client=client)
        for op in ("state", "consent", "changes", "wipe", "mem_get", "proj_list"):
            store.call(op, str(uuid4()), {"history": "yes"} if op == "consent" else {})
    assert calls == [
        ("bird_workspace_account", "state", {}), ("bird_workspace_account", "consent", {"history": "yes"}),
        ("bird_workspace", "changes", {}), ("bird_workspace", "wipe", {}), ("bird_workspace", "mem_get", {}),
        ("bird_projects", "proj_list", {}),
    ]


@pytest.fixture(params=["memory", pytest.param("postgres", marks=PG)])
def workspace(request):
    a, b = str(uuid4()), str(uuid4())
    if request.param == "memory":
        yield MemoryWorkspace().call, a, b
        return
    sql("insert into auth.users(id,email) values (:'a',:'a'||'@example.invalid'),(:'b',:'b'||'@example.invalid');", a=a, b=b)

    def call(op, uid, args):
        fn = "bird_workspace_account" if op in ("state", "consent") else "bird_workspace"
        return json.loads(sql(SERVICE + f"select public.{fn}(:'op', :'uid', :'args'::jsonb);",
                              op=op, uid=uid, args=json.dumps(args)))

    try:
        yield call, a, b
    finally:
        sql("delete from auth.users where id in (:'a', :'b');", a=a, b=b)


def decisions(call, uid):
    rows = call("export_page", uid, {})["consents"]
    return [r["value"] for r in rows if r["kind"] == "sync" and r["version"] == 2]


def test_account_default_uses_existing_state_without_inventing_a_decision(workspace):
    pytest.importorskip("fastapi")
    from birds.web.workspace.api import WorkspaceConfig, _account_history

    call, a, b = workspace
    cfg = WorkspaceConfig(ring=None, store=None, account_history=True)
    assert _account_history(cfg, call("state", a, {})) and not decisions(call, a)
    assert _account_history(cfg, call("consent", a, {"memory": "later", "later": False}))
    assert not _account_history(cfg, call("consent", b, {"sync": "later", "later": True}))
    assert not _account_history(cfg, call("consent", a, {"history": "no"}))
    assert not _account_history(cfg, call("state", a, {}))
    assert decisions(call, a) == ["no"] and not decisions(call, b)


def test_first_choice_is_explicit_idempotent_and_isolated(workspace):
    call, a, b = workspace
    st = call("state", a, {})
    assert st["history_on"] is st["sync_on"] is None
    assert call("consent", a, {"memory": "later", "later": True})["history_on"] is None
    assert not decisions(call, a)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda _: call("consent", a, {"history": "yes", "sync": None, "version": 1}), range(8)))
    assert all(r["history_on"] is True and r["sync_on"] is None and r["memory_on"] is None for r in rows)
    assert decisions(call, a) == ["yes"]
    assert call("state", b, {})["history_on"] is None and not decisions(call, b)
    for choice in ("no", "no", "yes"):
        result = call("consent", a, {"history": choice})
        assert result["history_on"] is (choice == "yes") and not result["footprint_sync"]
        assert result["prefs_rev"] == 0 and result["sync_decided"] is None
    assert sorted(decisions(call, a)) == ["no", "yes", "yes"]


def test_refusal_is_a_decision_and_memory_consent_remains_independent(workspace):
    call, a, _ = workspace
    result = call("consent", a, {"history": "no", "sync": None, "memory": "yes", "version": 1})
    assert result["history_on"] is False and result["sync_on"] is None and result["memory_on"] is True
    assert call("consent", a, {"memory": "no"})["history_on"] is False
    assert call("consent", a, {"sync": "later"})["history_on"] is False
    assert decisions(call, a) == ["no"]


@pytest.mark.parametrize("full", ["yes", "no", "wipe"])
def test_full_decision_or_wipe_supersedes_stale_history_request(workspace, full):
    call, a, _ = workspace
    assert call("consent", a, {"history": "yes"})["history_on"] is True
    if full == "wipe":
        call("wipe", a, {"stop": True})
    else:
        call("consent", a, {"sync": full})
    assert call("state", a, {})["history_on"] is None
    st = call("consent", a, {"history": "no" if full == "yes" else "yes"})
    assert st["history_on"] is None and st["sync_on"] is (full == "yes")
    assert decisions(call, a) == ["yes"]


def test_history_only_after_declining_sync_requires_current_choice(workspace):
    call, a, _ = workspace
    st = call("consent", a, {"sync": "no"})
    fresh = {"history": "yes", "history_after": st["sync_decided"]}
    assert call("consent", a, {"history": "yes", "history_after": "stale"})["history_on"] is None
    st = call("consent", a, fresh)
    assert st["history_on"] is True and st["sync_on"] is None
    call("wipe", a, {"stop": True})
    assert call("consent", a, fresh)["history_on"] is None


def test_racing_opt_in_cannot_restore_history_after_full_refusal(workspace):
    call, a, _ = workspace
    args = [{"history": "yes"}, {"sync": "no"}, {"history": "yes"}, {"history": "yes"}]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda data: call("consent", a, data), args))
    result = call("state", a, {})
    assert result["sync_on"] is False and result["history_on"] is None
    assert decisions(call, a) in ([], ["yes"])


@pytest.mark.parametrize("args", [{"history": True}, {"history": "later"}, {"history": None},
                                   {"history": "yes", "sync": "no"}, {"history": "yes", "footprint": True}])
def test_invalid_requests_do_not_set_consent(workspace, args):
    call, a, _ = workspace
    with pytest.raises((WorkspaceError, AssertionError), match="bad_request"):
        call("consent", a, args)
    assert not decisions(call, a) and call("state", a, {})["history_on"] is None


@PG
def test_function_is_service_only_and_rejects_nonexistent_users():
    assert sql("""
        select prosecdef and 'search_path=""'=any(proconfig) and prorettype='jsonb'::regtype
          and proargnames = array['op','uid','args']
          and not exists (
            select from aclexplode(coalesce(proacl, acldefault('f', proowner))) acl
            where acl.privilege_type='EXECUTE' and acl.grantee not in (proowner, 'service_role'::regrole)
          )
        from pg_proc where oid=:'rpc'::regprocedure;
    """, rpc=RPC) == "t"
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'role', :'rpc', 'execute');",
                   role=role, rpc=RPC) == ("t" if role == "service_role" else "f")
    for op, expected in (("state", "not_found"), ("consent", "not_found"), ("wipe", "bad_request")):
        query = SERVICE + "select public.bird_workspace_account(:'op', :'uid', '{}'::jsonb);"
        proc = subprocess.run([*PSQL, "-v", f"op={op}", "-v", f"uid={uuid4()}"],
                              input=query, text=True, capture_output=True, timeout=12)
        assert proc.returncode and expected in proc.stderr
