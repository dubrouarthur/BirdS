"""Live subscription defaults on a disposable BIRD_TEST_PG with 20261213171500 applied."""
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from tests.test_subscriptions_sql import ADMIN, DAY, PG, PSQL, SERVICE, payload, rpc, sql
from tests.test_subscriptions_sql import accounts as accounts

pytestmark = pytest.mark.skipif(not PG, reason="no disposable BIRD_TEST_PG")
DEFAULTS = {"free": {"messages": 1, "agent": 1}, "pro": {"messages": 5, "agent": 2}}
CHARGE = "select public.bird_plan_usage(:'uid', :'day', :dm, :da, :'defaults'::jsonb);"


def charge(uid, dm=0, da=0):
    return json.loads(sql(SERVICE + CHARGE, uid=uid, day=DAY, dm=dm, da=da, defaults=json.dumps(DEFAULTS)))


def test_plan_usage_is_service_only():
    name = "public.bird_plan_usage(uuid,date,integer,integer,jsonb)"
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'role', :'rpc', 'execute');", role=role, rpc=name) == (
            "t" if role == "service_role" else "f")
    assert sql("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
               "where oid = :'rpc'::regprocedure;", rpc=name) == "t"


def test_live_tier_controls_defaults_without_losing_usage_or_overrides(accounts):
    one, two, plan = accounts
    assert charge(one, 1, 1)["plan"]["messages"] == 1  # no profile yet
    assert charge(one, 1)["scope"] == "messages"
    assert charge(two, 1, 1)["plan"]["messages"] == 5
    assert rpc("assign", uid=one, previous="free", plan_id="pro")["ok"]
    assert charge(one, 1, 1)["a"] == 2
    assert charge(one, 0, 1)["scope"] == "agent"
    assert rpc("assign", uid=one, previous="pro", plan_id="free")["ok"]
    refused = charge(one, 1)
    assert refused["scope"] == "messages" and refused["m"] == 2 and refused["plan"]["messages"] == 1
    assert charge(one, -1, -1)["m"] == 1
    assert rpc("save", plan={**plan, "agent": 0, "access": {"files": False}})["ok"]
    assert rpc("assign", uid=one, previous="free", plan_id=plan["id"])["ok"]
    result = charge(one, 2, 2)
    assert result["ok"] and result["m"] == result["a"] == 3
    assert result["plan"]["agent"] == 0 and result["plan"]["access"] == {"files": False}
    assert charge(one, 1)["scope"] == "messages"


def test_missing_or_malformed_defaults_never_turn_into_unlimited_access(accounts):
    one, _, _ = accounts
    for bucket in [None, {}, {"messages": 0}, {"messages": True, "agent": 1},
                   {"messages": -1, "agent": 2}, {"messages": 2, "agent": "1"}]:
        cmd = [*PSQL, "-v", "uid=" + one, "-v", "day=" + DAY.isoformat(), "-v", "dm=1", "-v", "da=0",
               "-v", "defaults=" + json.dumps({"free": bucket})]
        result = subprocess.run(cmd, input=SERVICE + CHARGE, text=True, capture_output=True, timeout=12)
        assert result.returncode and "invalid plan usage defaults" in result.stderr
    assert charge(one)["m"] == 0


def test_charge_during_downgrade_chooses_caps_only_after_the_assignment_commits(accounts):
    one, two, _ = accounts
    app = "plan_usage_" + uuid4().hex
    writer_cmd = [*PSQL, "-v", "op=assign", "-v", "body=" + payload(uid=two, previous="pro", plan_id="free")]
    with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
        writer_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as writer:
        try:
            writer.stdin.write("begin; set local idle_in_transaction_session_timeout = '12s'; " + SERVICE + ADMIN + "\n")
            writer.stdin.flush()
            assert json.loads(writer.stdout.readline())["ok"]
            query = "set application_name = :'app'; " + SERVICE + CHARGE
            blocked = pool.submit(sql, query, app=app, uid=two, day=DAY, dm=2, da=0, defaults=json.dumps(DEFAULTS))
            deadline = time.monotonic() + 4
            while sql("select exists(select 1 from pg_stat_activity where application_name = :'app' "
                      "and wait_event_type = 'Lock');", app=app) != "t":
                assert not blocked.done() and time.monotonic() < deadline
                time.sleep(0.02)
            assert charge(one, 1)["ok"]  # unrelated accounts are not waiting for this assignment
            _, err = writer.communicate("commit;\n", timeout=10)
            assert writer.returncode == 0, err
            result = json.loads(blocked.result())
            assert not result["ok"] and result["scope"] == "messages" and result["m"] == 0
            assert result["plan"]["id"] == "free" and result["plan"]["messages"] == 1
        finally:
            if writer.poll() is None:
                writer.communicate("rollback;\n", timeout=10)
