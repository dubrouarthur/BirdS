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
RPC = "public.bird_workspace_sync(text, uuid, jsonb)"


def test_routes_only_account_state_choices_and_guarded_writes_through_the_new_rpc():
    calls = []

    def handle(request):
        body = json.loads(request.content)
        calls.append((request.url.path.split("/")[-1], body["op"], body["args"]))
        return httpx.Response(200, json={"history_on": True})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        store = SupabaseWorkspace("https://db.example.invalid", "test", client=client)
        for op in ("state", "consent", "changes", "wipe", "mem_get", "proj_list"):
            store.call(op, str(uuid4()), {"history": "yes"} if op == "consent" else {})
        store.call("proj_put", str(uuid4()), {"_sync_guard": True})
    assert calls == [
        ("bird_workspace_sync", "state", {}), ("bird_workspace_sync", "consent", {"history": "yes"}),
        ("bird_workspace", "changes", {}), ("bird_workspace", "wipe", {}), ("bird_workspace", "mem_get", {}),
        ("bird_projects", "proj_list", {}), ("bird_workspace_sync", "proj_put", {"_sync_guard": True}),
    ]


@pytest.fixture(params=["memory", pytest.param("postgres", marks=PG)])
def workspace(request):
    a, b = str(uuid4()), str(uuid4())
    if request.param == "memory":
        yield MemoryWorkspace().call, a, b
        return
    sql("insert into auth.users(id,email) values (:'a',:'a'||'@example.invalid'),(:'b',:'b'||'@example.invalid');", a=a, b=b)

    def call(op, uid, args):
        fn = "bird_workspace_sync" if op in ("state", "consent") or args.get("_sync_guard") else "bird_workspace"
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
    from birds.web.workspace.api import WorkspaceConfig, _account_default

    call, a, b = workspace
    cfg = WorkspaceConfig(ring=None, store=None, account_history=True)
    assert _account_default(cfg, call("state", a, {})) and not decisions(call, a)
    for flag in (True, False):
        assert _account_default(cfg, call("consent", a, {"memory": "later", "later": flag}))
    assert not _account_default(cfg, call("consent", b, {"sync": "later", "later": True}))
    assert not _account_default(cfg, call("consent", a, {"history": "no"}))
    assert not _account_default(cfg, call("state", a, {}))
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
    for op, expected in (("state", "not_found"), ("consent", "not_found"), ("rekey_put", "bad_request")):
        query = SERVICE + "select public.bird_workspace_sync(:'op', :'uid', '{}'::jsonb);"
        proc = subprocess.run([*PSQL, "-v", f"op={op}", "-v", f"uid={uuid4()}"],
                              input=query, text=True, capture_output=True, timeout=12)
        assert proc.returncode and expected in proc.stderr


def test_account_write_guard_is_checked_again_after_a_downgrade_or_refusal(workspace):
    call, a, b = workspace
    args = {"_sync_guard": True, "key_id": "key", "body": "YQ==", "base_rev": 0, "updated": 2}
    assert call("prefs_put", a, args)["ok"]
    assert call("proj_put", a, dict(args, id="pA123"))["ok"]
    assert call("state", b, {})["prefs_rev"] == 0
    before = call("consent", a, {"sync": "yes"})
    stamp = {"history": "yes", "history_after": before["sync_decided"]}
    assert call("consent", a, dict(stamp, history_after="stale"))["sync_on"]
    partial = call("consent", a, stamp)
    assert partial["sync_on"] is None and partial["history_on"] is True and partial["ws_epoch"] == before["ws_epoch"]
    assert decisions(call, a) == ["yes"]
    for op in ("prefs_put", "proj_put", "proj_delete"):
        with pytest.raises((WorkspaceError, AssertionError), match="no_consent"):
            call(op, a, args)
    assert call("put", a, dict(args, id="c43", meta="AA==", max_bytes=2048, max_convs=3, created=1, n=2))["ok"]
    st = call("consent", a, {"sync": "no"})
    assert st["ws_epoch"] == before["ws_epoch"] + 1 and not st["sync_on"]
    for op in ("put", "flags", "delete"):
        with pytest.raises((WorkspaceError, AssertionError), match="no_consent"):
            call(op, a, args)
    call("wipe", a, {"stop": True, "_sync_guard": True})
    assert call("state", a, {})["convs"] == 0


def test_default_refusal_blocks_a_write_started_before_the_choice_and_advances_epoch_once(workspace):
    call, a, b = workspace
    assert call("state", a, {})["ws_epoch"] == 0
    for _ in range(2):
        assert call("consent", a, {"sync": "no"})["ws_epoch"] == 1
        with pytest.raises((WorkspaceError, AssertionError), match="no_consent"):
            call("prefs_put", a, {"_sync_guard": True})
    assert call("consent", b, {"sync": "later"})["sync_deferred"]
    with pytest.raises((WorkspaceError, AssertionError), match="no_consent"):
        call("proj_put", b, {"_sync_guard": True})


def test_footprint_default_does_not_override_explicit_settings(workspace):
    call, a, _ = workspace
    assert call("state", a, {})["footprint_set"] is False
    for value in (False, True, False):
        assert call("consent", a, {"footprint": value})["footprint_set"] is True
        assert call("state", a, {})["footprint_sync"] is value
    with pytest.raises((WorkspaceError, AssertionError), match="no_consent"):
        call("prefs_put", a, {"_sync_guard": True, "_with_footprint": True})


@PG
def test_old_profile_and_old_rpc_choices_remain_authoritative():
    uid = str(uuid4())
    try:
        sql("""insert into auth.users(id,email) values (:'uid',:'uid'||'@example.invalid');
               insert into bird.profiles(id, footprint_set) values (:'uid', null)
               on conflict (id) do update set footprint_set = null;""", uid=uid)
        def state():
            return json.loads(sql(SERVICE + "select public.bird_workspace_sync('state', :'uid', '{}');", uid=uid))
        old = state()
        assert old["footprint_set"] is None and not old["footprint_sync"]
        sql(SERVICE + """select public.bird_workspace_account('consent', :'uid', '{"footprint":false}');""", uid=uid)
        assert state()["footprint_set"] is True and not state()["footprint_sync"]
        sql("update bird.profiles set ws_asked=1 where id=:'uid';", uid=uid)
        assert state()["sync_deferred"]
    finally:
        sql("delete from auth.users where id=:'uid';", uid=uid)


def test_racing_wipe_cannot_leave_late_preferences_in_a_stopped_account(workspace):
    call, a, _ = workspace
    args = {"_sync_guard": True, "key_id": "key", "body": "YQ==", "base_rev": 0, "updated": 2}
    assert call("state", a, {})["sync_on"] is None

    def try_write():
        try:
            call("prefs_put", a, args)
        except (WorkspaceError, AssertionError) as err:
            assert "no_consent" in str(err)

    with ThreadPoolExecutor(5) as pool:
        futures = [pool.submit(try_write), pool.submit(call, "wipe", a, {"stop": True, "_sync_guard": True})]
        futures += [pool.submit(try_write) for _ in range(3)]
        for future in futures:
            future.result()
    st = call("state", a, {})
    assert st["sync_on"] is False and st["prefs_rev"] == 0
