"""Real RPCs on a disposable BIRD_TEST_PG with the account and subscription migrations through 20261214210000."""

import json
import os
import shlex
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import uuid4

import pytest

PG = os.getenv("BIRD_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="no disposable BIRD_TEST_PG")
PSQL = ["psql", *shlex.split(PG), "-XqtA", "-v", "ON_ERROR_STOP=1"]
DAY = date(2026, 12, 13)
DEFAULTS = {"anon": {"messages": 10, "agent": 2}, "free": {"messages": 100, "agent": 10},
            "pro": {"messages": 1000, "agent": 100}}
SERVICE = "set role service_role; set lock_timeout = '6s';"
ADMIN = "select public.bird_subscriptions(:'op', :'body'::jsonb);"
USAGE = "select public.bird_usage(:'uid', :'day', :dm, :da, :cap_m, :cap_a);"


def sql(query, **params):
    args = [item for k, v in params.items() for item in ("-v", f"{k}={v}")]
    result = subprocess.run([*PSQL, *args], input=query, capture_output=True, text=True, timeout=12)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def payload(**data):
    return json.dumps({"day": DAY.isoformat(), "defaults": DEFAULTS, **data})


def rpc(op, **data):
    return json.loads(sql(SERVICE + ADMIN, op=op, body=payload(**data)))


def usage(uid, dm=0, da=0, caps=(100, 10), day=DAY):
    return json.loads(sql(SERVICE + USAGE, uid=uid, day=day, dm=dm, da=da, cap_m=caps[0], cap_a=caps[1]))


@pytest.fixture
def accounts():
    one, two, key = str(uuid4()), str(uuid4()), "plan_" + uuid4().hex[:16]
    sql("insert into auth.users (id,email) values (:'one', :'one'||'@example.invalid'),(:'two', :'two'||'@example.invalid');"
        "insert into bird.profiles(id,tier) values (:'two','pro');", one=one, two=two)
    try:
        yield one, two, {"id": key, "name": "Équipe", "tier": "pro", "price_cents": None,
                         "messages": 3, "agent": 1, "status": "active", "version": 0}
    finally:
        sql("delete from auth.users where id in (:'one',:'two'); delete from bird.subscription_plans where id=:'key';",
            one=one, two=two, key=key)


def test_rpc_privileges_and_private_catalogue():
    for role in ("anon", "authenticated", "service_role"):
        for rpc_name in ("bird_subscriptions(text,jsonb)", "bird_admin_set_tier(uuid,text)",
                         "bird_usage(uuid,date,integer,integer,integer,integer)"):
            name = "public." + rpc_name
            assert sql("select has_function_privilege(:'role', :'rpc', 'execute');", role=role, rpc=name) == (
                "t" if role == "service_role" else "f")
            assert sql("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
                       "where oid = :'rpc'::regprocedure;", rpc=name) == "t"
        for name in ("bird.subscription_plans", "bird.member_subscriptions", "bird.member_plan_ids"):
            assert sql("select has_table_privilege(:'role', :'rel', 'select,insert,update,delete,truncate');",
                       role=role, rel=name) == "f"
    assert sql("select count(*) from pg_class where relrowsecurity and oid in "
               "('bird.subscription_plans'::regclass,'bird.member_subscriptions'::regclass);") == "2"


def test_seed_defaults_and_explicit_base_plan_edit_preserve_members(accounts):
    one, two, _ = accounts
    result = rpc("list")
    assert result["ok"]
    assert [(p["id"], p["name"], p["price_cents"]) for p in result["plans"][:3]] == [
        ("anon", "Non connecté", 0), ("free", "Free", 0), ("pro", "Premium", 1999)]
    for plan in result["plans"][:3]:
        assert plan["access"] == {} and plan["tier"] == plan["id"] and plan["status"] == "active"
        assert plan["version"] == 1 and (plan["members"] == 0 if plan["id"] == "anon" else plan["members"] >= 1)
        assert DEFAULTS[plan["id"]].items() <= plan.items()
    assert rpc("assignments", uids=[one, two, str(uuid4())]) == {"ok": True, "assignments": {one: "free", two: "pro"}}
    assert usage(two, 1, 1, (42, 4))["plan"]["messages"] == 42
    assert usage(one, 1, 1, (0, 0))["ok"]
    assert sql("select count(*) from bird.profiles where id=:'one';", one=one) == "0"
    # Never commit changes to built-in profiles.
    pro = {**result["plans"][2], "messages": 1, "agent": 1, "price_cents": 0}
    pro.pop("members")
    saved, blocked = map(json.loads, sql("begin;" + SERVICE + ADMIN + USAGE + "rollback;",
                                        op="save", body=payload(plan=pro), uid=two, day=DAY,
                                        dm=1, da=0, cap_m=0, cap_a=0).splitlines())
    assert saved["plan"]["version"] == 2 and saved["plan"]["price_cents"] == 0
    assert blocked["scope"] == "messages" and blocked["plan"]["messages"] == 1
    assert usage(two)["plan"]["price_cents"] == 1999


def test_anon_returns_only_the_public_plan_without_reading_account_or_usage_tables():
    expected = {"id": "anon", "tier": "anon", "name": "Non connecté", "price_cents": 0,
                "status": "active", "members": 0, "messages": 10, "agent": 2, "access": {}, "version": 1}
    assert rpc("anon") == {"ok": True, "plan": expected, "offer": DEFAULTS["free"]}
    assert rpc("list")["plans"][0] == expected
    defaults = {"anon": {"messages": 5, "agent": 1}}
    data, locks = sql("begin;" + SERVICE + ADMIN +
                      "select count(*) from pg_locks l join pg_class c on c.oid=l.relation "
                      "where l.pid=pg_backend_pid() and c.relname in "
                      "('users','profiles','usage_daily','member_plan_ids','member_subscriptions');commit;",
                      op="anon", body=payload(defaults=defaults)).splitlines()
    assert json.loads(data) == {"ok": True, "plan": {**expected, **defaults["anon"]}}
    assert locks == "0"
    edited = {**expected, "messages": 8, "agent": 0, "access": {"images": None, "files": False}}
    edited.pop("members")
    saved, read, conflict = map(json.loads, sql(
        "begin;" + SERVICE + ADMIN + "select public.bird_subscriptions('anon', :'p'::jsonb);" + ADMIN + "rollback;",
        op="save", body=payload(plan=edited), p=payload(defaults=defaults)).splitlines())
    assert read == saved == {"ok": True, "plan": {**edited, "version": 2, "members": 0}}
    assert conflict == {"ok": False, "code": "conflict"}


def test_anon_signup_offer_uses_saved_free_limits_including_an_explicit_zero():
    defaults = {"anon": DEFAULTS["anon"], "free": {"messages": 31, "agent": 3}}
    assert rpc("anon", defaults=defaults)["offer"] == defaults["free"]
    free = {**rpc("list")["plans"][1], "messages": 60, "agent": 0}
    free.pop("members")
    saved, read = map(json.loads, sql(
        "begin;" + SERVICE + ADMIN + "select public.bird_subscriptions('anon', :'p'::jsonb);rollback;",
        op="save", body=payload(plan=free), p=payload(defaults=defaults)).splitlines())
    assert saved["ok"] and read["offer"] == {"messages": 60, "agent": 0}
    assert read["plan"]["messages"] == 10 and read["plan"]["agent"] == 2
    assert rpc("anon", defaults={**defaults, "free": {"messages": True, "agent": 1}})["code"] == "invalid"


def test_anonymous_limits_are_not_assignable_or_reusable_as_a_member_tier(accounts):
    one, two, plan = accounts
    anon = rpc("anon")["plan"]
    for change in ({"tier": "free"}, {"status": "archived"}, {"status": "draft"}, {"name": "Autre"},
                   {"price_cents": 100}, {"price_cents": None}, {"access": {"images": 0}}, {"access": {"images": 5}}):
        assert rpc("save", plan={**anon, **change}) == {"ok": False, "code": "invalid"}
    assert rpc("save", plan={**plan, "tier": "anon"}) == {"ok": False, "code": "invalid"}
    for uid in (one, two):
        assert rpc("assign", uid=uid, plan_id="anon") == {"ok": False, "code": "invalid"}
        assert rpc("assign", uid=uid, plan_id="free", previous="anon") == {"ok": False, "code": "invalid"}
    assert rpc("assignments", uids=[one, two])["assignments"] == {one: "free", two: "pro"}
    assert sql("select count(*) from bird.profiles where id=:'uid';", uid=one) == "0"


def test_plan_access_reaches_usage_and_history_without_silently_resetting_older_clients(accounts):
    one, _, plan = accounts
    access = {"max_reflexion": "albatros", "chat": True, "agent": True, "files": True, "studio": False,
              "office": False, "connectors": True, "images": None}
    assert rpc("save", plan={**plan, "access": access})["plan"]["access"] == access
    assert rpc("assign", uid=one, plan_id=plan["id"])["plan"]["access"] == access
    assert rpc("save", plan={**plan, "version": 1})["plan"]["access"] == access
    assert usage(one, 1, 1)["plan"]["access"] == access
    denied = usage(one, 1, 1)
    assert not denied["ok"] and denied["plan"]["access"] == access
    assert rpc("history", uid=one)["plan"]["access"] == access
    assert "members" not in rpc("history", uid=one)["plan"]
    assert next(p for p in rpc("list")["plans"] if p["id"] == plan["id"])["access"] == access
    for i, level in enumerate(("colibri", "hirondelle", "faucon", "chouette"), 2):
        changed = {"max_reflexion": level, "images": 0 if i == 2 else 1000}
        assert rpc("save", plan={**plan, "version": i, "access": changed})["plan"]["access"] == changed
    assert rpc("save", plan={**plan, "version": 6, "access": {}})["plan"]["access"] == {}
    assert usage(one)["plan"]["access"] == {}


def test_invalid_access_types_cannot_enter_the_catalogue(accounts):
    _, _, plan = accounts
    invalid = [None, [], "all", {"unknown": True}, {"images": 1001}, {"images": -1}, {"images": 2.5},
               {"images": True}, {"images": "1"}, {"max_reflexion": "all"}, {"max_reflexion": None},
               {"chat": [True]}, {"studio": {}}, {"agent": None}, {"files": 1}, {"office": "false"}]
    for access in invalid:
        assert rpc("save", plan={**plan, "access": access}) == {"ok": False, "code": "invalid"}
    assert rpc("save", plan=plan)["plan"]["access"] == {}


def test_sandbox_access_survives_legacy_edits_and_reaches_the_assigned_account(accounts):
    one, _, plan = accounts
    paid = {**plan, "price_cents": 500}
    old = {"images": 2, "office": True, "max_reflexion": "faucon"}
    assert rpc("save", plan={**paid, "access": old})["plan"]["access"] == old
    assert rpc("assign", uid=one, plan_id=plan["id"])["plan"]["access"] == old
    for version, enabled in enumerate((True, False, None), 1):
        rights = {**old, "sandbox": enabled}
        saved = rpc("save", plan={**paid, "version": version, "access": rights})
        assert saved["plan"]["access"] == rights
        assert usage(one)["plan"]["access"] == rights
        assert rpc("history", uid=one)["plan"]["access"] == rights
        if enabled is True:
            # A legacy edit without access must not move a dedicated workspace to an unpaid plan.
            invalid = rpc("save", plan={**paid, "version": version + 1, "price_cents": 0})
            assert invalid == {"ok": False, "code": "invalid"}
            assert usage(one)["plan"]["access"] == rights
    assert rpc("save", plan={**paid, "version": 4})["plan"]["access"] == rights


def test_sandbox_refuses_free_visitor_unpriced_and_non_boolean_grants(accounts):
    _, _, plan = accounts
    denied = {"ok": False, "code": "invalid"}
    for base in rpc("list")["plans"][:2]:
        assert base["id"] in ("anon", "free")
        base.pop("members")
        proposed = {**base, "access": {"sandbox": True}}
        assert rpc("save", plan=proposed) == denied
        if base["id"] == "free":
            assert rpc("save", plan={**proposed, "price_cents": 500}) == denied
    for price in (None, 0):
        assert rpc("save", plan={**plan, "price_cents": price, "access": {"sandbox": True}}) == denied
    for bad in (1, 0, "true", [], {}):
        assert rpc("save", plan={**plan, "price_cents": 500, "access": {"sandbox": bad}}) == denied
    assert rpc("save", plan={**plan, "price_cents": 0, "access": {"sandbox": False}})["ok"]


def test_assignments_are_checked_and_do_not_orphan_profiles(accounts):
    one, two, plan = accounts
    key = plan["id"]
    draft = {**plan, "status": "draft"}
    assert rpc("save", plan=draft) == {"ok": True, "plan": {**draft, "version": 1, "members": 0, "access": {}}}
    assert rpc("assign", uid=one, plan_id=key, previous="free")["code"] == "invalid"
    assert rpc("save", plan=plan)["code"] == "conflict"
    active = {**plan, "version": 1}
    assert rpc("save", plan=active)["plan"]["version"] == 2
    assert rpc("save", plan=active)["code"] == "conflict"
    assert rpc("assign", uid=one, plan_id=key, previous="pro")["code"] == "conflict"
    assert rpc("assign", uid=str(uuid4()), plan_id=key)["code"] == "not_found"
    assert rpc("assign", uid=one, plan_id=key, previous="free") == {
        "ok": True, "plan": {**plan, "members": 1, "version": 2, "access": {}}}
    assert sql("select tier from bird.profiles where id=:'uid';", uid=one) == "pro"
    assert rpc("assignments", uids=[one, two])["assignments"] == {one: key, two: "pro"}
    for change in ({"tier": "free"}, {"status": "archived"}, {"status": "draft"}):
        assert rpc("save", plan={**plan, "version": 2, **change}) == {"ok": False, "code": "in_use"}
    assert rpc("assign", uid=one, plan_id="free", previous=key)["ok"]
    assert usage(one)["plan"]["id"] == "free"
    assert rpc("assign", uid=one, plan_id=key)["ok"]  # compatibility with the first admin release
    assert json.loads(sql(SERVICE + "select public.bird_admin_set_tier(:'uid','free');", uid=one))["ok"]
    assert usage(one)["plan"]["id"] == "free"
    assert rpc("assign", uid=two, plan_id=key)["ok"]
    sql(SERVICE + "select public.bird_forget(:'uid');", uid=two)
    assert rpc("history", uid=two)["plan"]["id"] == "free"
    archived = {**plan, "status": "archived", "version": 2}
    assert rpc("save", plan=archived)["plan"]["members"] == 0
    assert rpc("assign", uid=one, plan_id=key)["code"] == "invalid"


def test_metering_checks_both_dimensions_and_live_plan_even_for_zero_environment_limits(accounts):
    one, _, plan = accounts
    rpc("save", plan=plan)
    rpc("assign", uid=one, plan_id=plan["id"])
    shown = {k: v for k, v in plan.items() if k not in ("status", "version")}
    shown["access"] = {}
    assert usage(one, 1, 1, (1, 1)) == {"ok": True, "m": 1, "a": 1, "scope": None, "plan": shown}
    for dm, da, expected in [(1, 1, "agent"), (0, 1, "agent"), (3, 0, "messages")]:
        assert usage(one, dm, da, (0, 0)) == {"ok": False, "m": 1, "a": 1, "scope": expected, "plan": shown}
    assert usage(one, 2, 0, (1, 1))["m"] == 3
    assert usage(one, -5, -5)["ok"] and usage(one)["m"] == usage(one)["a"] == 0
    assert rpc("save", plan={**plan, "version": 1, "messages": 0, "agent": 0})["ok"]
    assert usage(one, 5, 5, (1, 1))["ok"] and usage(one)["plan"]["messages"] == 0


def test_daily_history_is_zero_filled_chronological_without_contact_data(accounts):
    one, two, _ = accounts
    for uid, offset, m, a in [(one, 30, 2, 2), (one, 29, 1, 0), (one, 1, 0, 0),
                              (two, 3, 0, 1), (one, 0, 3, 1), (two, 0, 2, 1)]:
        usage(uid, m, a, day=DAY - timedelta(days=offset))
    overall, first, second = rpc("list"), rpc("history", uid=one), rpc("history", uid=two)
    assert overall["today"] == {"messages": 5, "agent": 2, "active": 2}
    for item in (overall, first, second):
        assert [x["day"] for x in item["daily"]] == [(DAY - timedelta(days=i)).isoformat() for i in reversed(range(30))]
        assert all(type(x["active"]) is int for x in item["daily"])
        assert "example.invalid" not in str(item) and one not in str(item) and two not in str(item)
        assert item["daily"][-2]["active"] == 0
    assert first["daily"][0]["messages"] == 1 and first["daily"][-1]["messages"] == 3
    assert second["daily"][0]["active"] == 0 and second["daily"][-1]["messages"] == 2
    assert overall["daily"][-4]["active"] == 1
    assert rpc("history", uid=str(uuid4()))["code"] == "not_found"


def test_invalid_inputs_never_publish_or_change_a_plan(accounts):
    one, _, plan = accounts
    invalid = {"ok": False, "code": "invalid"}
    for patch in ({"tier": "other"}, {"agent": 4}, {"messages": -1}, {"agent": True}, {"name": " "},
                  {"name": "x"*51}, {"name": "private\nline"}, {"id": "A"}, {"id": "x"*25},
                  {"price_cents": 10000001}, {"price_cents": "100"}, {"price_cents": 1.5},
                  {"messages": 1000001}, {"version": None}, {"agent": 10**30}, {"status": "hidden"}):
        assert rpc("save", plan={**plan, **patch}) == invalid
    for key in ("free", "pro"):
        for patch in ({"status": "archived"}, {"tier": "free" if key == "pro" else "pro"}):
            assert rpc("save", plan={**plan, "version": 1, "id": key, "tier": key, **patch}) == invalid
    for ids in ([one] * 201, [one, None], [True], {}, ["broken"]):
        assert rpc("assignments", uids=ids) == invalid
    assert rpc("assignments", uids=[]) == {"ok": True, "assignments": {}}
    assert rpc("list", day="2026-02-31") == invalid and rpc("list", defaults={}) == invalid
    assert rpc("assign", uid=one, plan_id=plan["id"])["code"] == "not_found"
    assert rpc("list")["plans"][0]["version"] == 1


def test_concurrent_assignments_versions_and_charges_are_atomic(accounts):
    one, _, plan = accounts
    assert rpc("save", plan=plan)["ok"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        saves = list(pool.map(lambda i: rpc("save", plan={**plan, "version": 1, "name": str(i)}), range(2)))
        assert sorted(s["ok"] for s in saves) == [False, True]
        assert next(s for s in saves if not s["ok"])["code"] == "conflict"
        updates = list(pool.map(lambda _: rpc("assign", uid=one, plan_id=plan["id"], previous="free"), range(2)))
        assert sorted(s["ok"] for s in updates) == [False, True]
        assert next(s for s in updates if not s["ok"])["code"] == "conflict"
        charges = list(pool.map(lambda _: usage(one, 1, 0, (0, 0)), range(12)))
        assert sorted(row["m"] for row in charges if row["ok"]) == [1, 2, 3]
        assert all(row["scope"] == "messages" and row["m"] == 3 for row in charges if not row["ok"])
        assert usage(one)["m"] == 3


@pytest.mark.parametrize("first,second", [
    ("save", "assign"), ("assign", "save"), ("assign", "charge"), ("limit", "charge"),
])
def test_assignment_archive_and_limit_changes_serialize_with_live_transactions(accounts, first, second):
    one, two, plan = accounts
    assert rpc("save", plan=plan)["ok"]
    if first == "limit":
        assert rpc("assign", uid=one, plan_id=plan["id"])["ok"]
    changes = {
        "assign": {"uid": one, "plan_id": plan["id"], "previous": "free"},
        "save": {"plan": {**plan, "status": "archived", "version": 1}},
        "limit": {"plan": {**plan, "messages": 1, "version": 1}},
    }
    app = "subscriptions_" + uuid4().hex
    write = [*PSQL, "-v", "op=" + ("save" if first == "limit" else first),
             "-v", "body=" + payload(**changes[first])]
    with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
        write, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as writer:
        try:
            writer.stdin.write("begin; set local idle_in_transaction_session_timeout = '12s'; " + SERVICE + ADMIN + "\n")
            writer.stdin.flush()
            assert json.loads(writer.stdout.readline())["ok"]
            query = "set application_name = :'app'; " + SERVICE
            if second == "charge":
                blocked = pool.submit(sql, query + USAGE, uid=one, day=DAY, dm=2 if first == "limit" else 4,
                                      da=0, cap_m=0, cap_a=0, app=app)
            else:
                blocked = pool.submit(sql, query + ADMIN, op=second, body=payload(**changes[second]), app=app)
            deadline = time.monotonic() + 4
            while sql("select exists(select 1 from pg_stat_activity where application_name = :'app' "
                      "and wait_event_type = 'Lock');", app=app) != "t":
                assert not blocked.done(), f"operation finished before commit: {blocked.result()}"
                assert time.monotonic() < deadline
                time.sleep(0.02)
            assert usage(two, 1, 0)["ok"]  # unrelated accounts can still use the service
            _, err = writer.communicate("commit;\n", timeout=10)
            assert writer.returncode == 0, err
            got = json.loads(blocked.result())
            assert not got["ok"]
            if second == "charge":
                assert got["scope"] == "messages" and got["m"] == 0 and got["plan"]["id"] == plan["id"]
            else:
                assert got["code"] == ("in_use" if second == "save" else "invalid")
        finally:
            if writer.poll() is None:
                writer.communicate("rollback;\n", timeout=10)


def test_sandbox_limit_is_a_server_side_subscription_setting(accounts):
    one, _, plan = accounts
    paid = {**plan, "price_cents": 500}
    for bad in (0, -1, 11, 1.5, True, "4"):
        assert rpc("save", plan={**paid, "access": {"sandbox_limit": bad}})["code"] == "invalid"
    assert rpc("save", plan={**paid, "access": {"sandbox": False, "sandbox_limit": 3}})["code"] == "invalid"
    assert rpc("save", plan={**plan, "price_cents": 0, "access": {"sandbox_limit": 3}})["code"] == "invalid"
    rights = {"sandbox": True, "sandbox_limit": 4}
    assert rpc("save", plan={**paid, "access": rights})["plan"]["access"] == rights
    assert rpc("assign", uid=one, plan_id=plan["id"])["ok"]
    assert usage(one)["plan"]["access"] == rights
    assert rpc("save", plan={**paid, "version": 1})["plan"]["access"] == rights
    assert rpc("save", plan={**paid, "version": 2, "access": {"sandbox_limit": 1}})["ok"]
    assert usage(one)["plan"]["access"] == {"sandbox_limit": 1}
