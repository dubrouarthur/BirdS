"""Opt-in prototype. On a disposable BIRD_TEST_PG migrated through 20261214201000:

psql $BIRD_TEST_PG -X -v ON_ERROR_STOP=1 -1 -f deploy/catalogue/experimental-cloud-reservations.sql
python -m pytest -q tests/test_cloud_reservations_sql.py

The tests do not install the prototype on a regular test database.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest

from tests.test_cloud_usage_sql import ACCEPTED, SAVE, accounts, event, month, offer, published, record  # noqa: F401
from tests.test_subscriptions_sql import SERVICE, rpc, sql

pytestmark = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
CALL = "select public.bird_cloud_reservation(:'action', :'request'::jsonb);"
TOKENS = {"prompt_tokens": 10_000, "completion_tokens": 0}


@pytest.fixture(scope="module", autouse=True)
def prototype():
    if sql("select to_regprocedure('public.bird_cloud_reservation(text,jsonb)') is null;") == "t":
        pytest.skip("install deploy/catalogue/experimental-cloud-reservations.sql on the disposable database")


@pytest.fixture
def case(accounts, published):  # noqa: F811 - reuse the real usage-ledger fixtures
    uid, other = accounts
    cap = offer(uid)["remaining_micros"]
    return dict(uid=uid, ref=str(uuid4()), version=published["version"], model_id="bird35", max_micros=cap), other


def key(hold):
    return {"uid": hold["uid"], "ref": hold["ref"]}


def call(action, body):
    return json.loads(sql(SERVICE + CALL, action=action, request=json.dumps(body)))


def settle(hold, receipt=TOKENS):
    return call("settle", key(hold) | {"receipt": receipt})


def denied(reason):
    return {"ok": False, "code": reason}


def race(calls):
    gate = Barrier(len(calls), timeout=10)

    def run(fn):
        gate.wait()
        return fn()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def test_server_only_no_direct_table_access():
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'role','public.bird_cloud_reservation(text,jsonb)','execute');",
                   role=role) == ("t" if role == "service_role" else "f")
        assert sql("select has_table_privilege(:'role','bird.cloud_reservations','select,update,insert,delete,truncate');",
                   role=role) == "f"
    assert sql("select relrowsecurity from pg_class where oid='bird.cloud_reservations'::regclass;") == "t"
    assert sql("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
               "where oid='public.bird_cloud_reservation(text,jsonb)'::regprocedure;") == "t"


def test_six_competing_models_cannot_reserve_the_same_balance(case):
    hold, other = case
    candidates = [hold | {"ref": str(uuid4()), "model_id": "deepseek-v41-flash" if n % 2 else "bird35"} for n in range(6)]
    results = race([lambda item=item: call("hold", item) for item in candidates])
    assert results.count(denied("insufficient")) == 5
    winner, = [r for r in results if r["ok"]]
    assert winner["state"] == "held" and not winner["replayed"]
    # The same reference belongs to a different namespace on another account.
    assert call("status", {"uid": other, "ref": winner["ref"]}) == denied("not_found")
    assert call("hold", hold | {"uid": other, "ref": winner["ref"]})["state"] == "held"
    assert month(hold["uid"])["models"] == []
    assert sql("select count(*) from bird.usage_daily where user_id=:'uid';", uid=hold["uid"]) == "0"


def test_two_partial_holds_consume_the_balance_until_one_is_settled(case):
    hold, _ = case
    half = hold | {"max_micros": hold["max_micros"] // 2}
    another = half | {"ref": str(uuid4()), "model_id": "deepseek-v41-flash"}
    assert call("hold", half)["ok"] and call("hold", another)["ok"]
    extra = hold | {"ref": str(uuid4()), "max_micros": 1}
    assert call("hold", extra) == denied("insufficient")
    assert settle(half)["ok"]
    assert call("hold", extra | {"max_micros": half["max_micros"] - 3600})["ok"]
    assert call("hold", hold | {"ref": str(uuid4()), "max_micros": 1}) == denied("insufficient")


def test_lost_ack_and_concurrent_retries_neither_restart_work_nor_record_twice(case):
    hold, _ = case
    uid, full = hold["uid"], hold["max_micros"]
    replies = race([lambda: call("hold", hold)] * 5)
    starts = [r for r in replies if r["state"] == "held" and not r["replayed"]]
    assert len(starts) == 1
    assert replies.count(starts[0] | {"replayed": True}) == 4
    for change in ({"max_micros": 1}, {"model_id": "ext-demo"}, {"version": hold["version"] + 1}):
        assert call("hold", hold | change) == denied("conflict")
    replies = race([lambda: settle(hold)] * 5)
    assert sum(not r["replayed"] for r in replies if r["state"] == "settled") == 1
    assert call("hold", hold) == starts[0] | {"replayed": True, "state": "settled"}
    assert settle(hold, TOKENS | {"completion_tokens": 1}) == denied("conflict")
    assert call("release", key(hold)) == denied("conflict")
    assert month(uid)["models"][0]["measured"] == 1
    assert offer(uid)["remaining_micros"] == full - 3600
    remaining = hold | {"ref": str(uuid4()), "max_micros": full - 3600}
    assert call("hold", remaining)["state"] == "held"
    assert call("hold", hold | {"ref": str(uuid4()), "max_micros": 1}) == denied("insufficient")


def test_release_is_idempotent_and_cannot_reopen_an_abandoned_job(case):
    hold, _ = case
    assert call("hold", hold)["ok"]
    released = call("release", key(hold))
    assert released["state"] == "released"
    assert call("release", key(hold)) == call("hold", hold) == released | {"replayed": True}
    assert settle(hold) == denied("conflict")
    assert call("hold", hold | {"ref": str(uuid4())})["state"] == "held"


def test_release_and_settlement_are_mutually_exclusive(case):
    hold, _ = case
    assert call("hold", hold)["ok"]
    settled, released = race([lambda: settle(hold), lambda: call("release", key(hold))])
    assert [settled, released].count(denied("conflict")) == 1
    final = call("status", key(hold))["state"]
    assert final == ("settled" if settled["ok"] else "released")
    assert month(hold["uid"])["amount_micros"] == (3600 if settled["ok"] else 0)


def test_lazy_expiry_reclaims_capacity_without_revival_or_late_debits(case):
    hold, _ = case
    assert call("hold", hold)["ok"]
    # Advance only the disposable fixture's lease, without exposing a caller-supplied clock.
    sql("update bird.cloud_reservations set started_at=now()-interval '15 minutes', expires_at=now() "
        "where uid=:'uid' and ref=:'ref';", **key(hold))
    assert call("hold", hold | {"ref": str(uuid4())})["state"] == "held"
    expired = call("hold", hold)
    assert expired["replayed"] and expired["state"] == "expired"
    assert settle(hold) == call("release", key(hold)) == denied("expired")
    assert month(hold["uid"])["models"] == []


def test_fractional_overrun_and_invalid_receipts_roll_back_the_insert_only(case):
    hold, _ = case
    uid = hold["uid"]
    small = hold | {"max_micros": 1}
    assert call("hold", small)["ok"]
    # At 0.36 microeuros/token, 1.08 exceeds the hold even though it rounds to 1.
    assert settle(small, TOKENS | {"prompt_tokens": 3}) == denied("over_limit")
    assert settle(small, {}) == denied("incomplete")
    for extra in ({"cached_tokens": 10001}, {"uid": uid}, {"model_id": "ext-demo"}, {"amount_picos": 0}):
        assert settle(small, TOKENS | extra) == denied("invalid")
    assert month(uid)["models"] == [] and not offer(uid)["incomplete"]
    assert call("hold", hold | {"ref": str(uuid4())}) == denied("insufficient")
    assert settle(small, TOKENS | {"prompt_tokens": 2})["state"] == "settled"
    assert call("hold", hold | {"ref": str(uuid4())}) == denied("insufficient")


def test_cached_tokens_and_images_share_one_cap_at_admission_even_after_downgrade(case):
    hold, _ = case
    uid = hold["uid"]
    special = hold | {"model_id": "ext-demo", "max_micros": 3600}
    assert call("hold", special) == denied("forbidden")
    assert rpc("assign", uid=uid, plan_id="pro", previous="free")["ok"]
    assert call("hold", special)["state"] == "held"
    assert rpc("assign", uid=uid, plan_id="free", previous="pro")["ok"]
    # 100,000 cached tokens at 0.018 + one image at 1,800 microeuros.
    receipt = dict(prompt_tokens=100_000, cached_tokens=100_000, completion_tokens=0,
                   images=1, image_unknown=0, image_cost_micros=250, image_amount_micros=1800)
    assert settle(special, receipt | {"image_amount_micros": 1801}) == denied("over_limit")
    assert settle(special, receipt | {"image_unknown": 1, "image_cost_micros": 0, "image_amount_micros": 0}) == denied("incomplete")
    assert settle(special, receipt)["state"] == "settled"
    assert settle(special, receipt)["replayed"]
    assert month(uid)["images"] == 1 and month(uid)["amount_micros"] == 3600
    assert call("hold", special | {"ref": str(uuid4())}) == denied("forbidden")
    free = hold | {"ref": str(uuid4()), "max_micros": 5000}
    assert call("hold", free)["ok"]
    assert settle(free, receipt) == denied("forbidden")


def test_existing_receipts_unknown_spend_and_conflicting_references(case):
    hold, _ = case
    uid = hold["uid"]
    assert record(event(uid, ref=hold["ref"], **TOKENS)) == ACCEPTED
    assert call("hold", hold) == denied("conflict")
    assert call("hold", hold | {"ref": str(uuid4())}) == denied("insufficient")
    assert record(event(uid)) == ACCEPTED
    assert call("hold", hold | {"ref": str(uuid4()), "max_micros": 1}) == denied("incomplete")


def test_repricing_after_hold_keeps_original_rate_and_rejects_stale_starts(case):
    hold, _ = case
    uid = hold["uid"]
    assert call("hold", hold)["ok"]
    price = offer(uid)["pricing"]
    price["models"][0]["input_micros"] *= 2
    saved, stale, settled, paid = map(json.loads, sql(
        "begin;" + SERVICE + SAVE + CALL +
        "select public.bird_cloud_reservation('settle', :'settle'::jsonb);" +
        "select public.bird_cloud_usage('month', jsonb_build_object('uid', :'uid'::text));rollback;",
        prices=json.dumps(price), action="hold", request=json.dumps(hold | {"ref": str(uuid4())}),
        settle=json.dumps(key(hold) | {"receipt": TOKENS}), uid=uid).splitlines())
    assert saved["ok"] and stale == denied("stale_price")
    assert settled["state"] == "settled" and paid["usage"]["amount_micros"] == 3600
    assert call("status", key(hold))["state"] == "held" and month(uid)["models"] == []


def test_utc_month_boundary_and_unpublished_prices(case):
    hold, _ = case
    # Writes stay inside a rolled-back transaction. Costs stop at midnight UTC even
    # when the database session itself is in the UTC+14 time zone.
    before, after = map(json.loads, sql("""
        begin;
        set local time zone 'Pacific/Kiritimati';
        insert into bird.cloud_usage(uid,ref,started_at,version,model_id,prompt_tokens,completion_tokens,amount_picos)
        select :'uid',gen_random_uuid(),(date_trunc('month',now() at time zone 'UTC') - interval '1 microsecond')
          at time zone 'UTC',:version,'bird35',10000,0,3600000000;
        set role service_role;
        select public.bird_cloud_reservation('hold', :'request'::jsonb);
        select public.bird_cloud_usage('offer',jsonb_build_object('uid', :'uid'::text));
        rollback;
        """, request=json.dumps(hold), uid=hold["uid"], version=hold["version"]).splitlines())
    assert before["state"] == "held" and after["offer"]["remaining_micros"] == hold["max_micros"]
    private = offer(hold["uid"])["pricing"] | {"published": False}
    saved, blocked = map(json.loads, sql("begin;" + SERVICE + SAVE + CALL + "rollback;",
                                          prices=json.dumps(private), action="hold", request=json.dumps(hold)).splitlines())
    assert saved["ok"] and blocked == denied("unavailable")


def test_invalid_inputs_and_unsupported_isolation_cannot_bypass_budget(case):
    hold, _ = case
    for amount in (True, None, "1", 0, -1, 0.1, 100000000001):
        assert call("hold", hold | {"max_micros": amount}) == denied("invalid")
    for extra in ({"uid": "bad"}, {"ref": None}, {"started_at": "yesterday"}, {"plan_id": "pro"}, {"version": "2"}):
        assert call("hold", hold | extra) == denied("invalid")
    assert call("hold", hold | {"uid": str(uuid4())}) == denied("unavailable")
    assert call("hold", hold | {"model_id": "missing"}) == denied("forbidden")
    assert json.loads(sql("begin isolation level repeatable read;" + SERVICE + CALL + "rollback;",
                          action="hold", request=json.dumps(hold))) == denied("isolation")
    assert call("status", key(hold)) == denied("not_found")
