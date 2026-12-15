"""BirdCloud usage simulation on a disposable BIRD_TEST_PG with cloud migrations through 20261214224000."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest

from birds.web.cloud_usage import ChatMeter
from tests.test_subscriptions_sql import SERVICE, rpc, sql

pytestmark = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
RECORD = "select public.bird_cloud_usage('record', :'event'::jsonb);"
MONTH = "select public.bird_cloud_usage('month', jsonb_build_object('uid', :'uid'::text));"
OFFER = "select public.bird_cloud_usage('offer', jsonb_build_object('uid', :'uid'::text));"
SAVE = "select public.bird_cloud_pricing('save', :'prices'::jsonb);"
ACCEPTED = {"ok": True, "recorded": True}
REPLAYED = {"ok": True, "recorded": False, "reason": "duplicate"}
CONFLICT = {"ok": False, "code": "conflict"}
INVALID = {"ok": False, "code": "invalid"}
MIGRATIONS = Path(__file__).resolve().parents[1] / "deploy" / "supabase" / "migrations"


def record(event):
    return json.loads(sql(SERVICE + RECORD, event=json.dumps(event)))


def month(uid):
    return json.loads(sql(SERVICE + MONTH, uid=uid))["usage"]


def offer(uid):
    return json.loads(sql(SERVICE + OFFER, uid=uid))["offer"]


@pytest.fixture(scope="module")
def published():
    # The concurrency test needs a committed price snapshot visible to all workers.
    price = json.loads(sql(SERVICE + "select public.bird_cloud_pricing('read', '{}');"))["pricing"]
    price.update(published=True, topup_cents=500, models=[
        dict(id="bird35", label="Bird 35", enabled=True, input_micros=360000, output_micros=2160000,
             cost_input_micros=60000, cost_output_micros=360000),
        dict(id="deepseek-v41-flash", label="DeepSeek V4.1 Flash", enabled=True,
             input_micros=900000, output_micros=3600000, cost_input_micros=150000, cost_output_micros=600000,
             cached_input_micros=18000, cost_cached_input_micros=3000),
        dict(id="ext-demo", label="Demo", provider="hf", remote_model="Team/Demo:example",
             min_plan="pro", plan_ids=["pro", "max"], vision=False, context=8192, enabled=True,
             input_micros=900000, output_micros=3600000, cost_input_micros=150000, cost_output_micros=600000,
             cached_input_micros=18000, cost_cached_input_micros=3000),
    ])
    saved = json.loads(sql(SERVICE + SAVE, prices=json.dumps(price)))
    assert saved["ok"], saved
    try:
        yield saved["pricing"]
    finally:
        # On a fresh database the fixture can be the first ever publication.
        # Release only the baselines it created, atomically with its own book.
        baseline = ""
        if sql("select to_regclass('bird.initial_subscription_terms') is not null;") == "t":
            baseline = "delete from bird.initial_subscription_terms where version=:version;"
        sql("begin;" + baseline + "delete from bird.cloud_prices where version=:version; commit;",
            version=saved["pricing"]["version"])


@pytest.fixture
def accounts(published):
    one, two = str(uuid4()), str(uuid4())
    sql("insert into auth.users(id,email) values (:'one', :'one'||'@example.invalid'),(:'two', :'two'||'@example.invalid');",
        one=one, two=two)
    try:
        yield one, two
    finally:
        sql("delete from auth.users where id in (:'one',:'two');", one=one, two=two)


def event(uid, **fields):
    # Use the database clock, including when tests run in a different time zone.
    return dict(uid=uid, ref=str(uuid4()), started_at=sql("select clock_timestamp();"), model_id="bird35") | fields


def test_usage_permissions():
    for role in ("anon", "authenticated", "service_role"):
        allowed = sql("select has_function_privilege(:'role','public.bird_cloud_usage(text,jsonb)','execute');",
                      role=role)
        assert allowed == ("t" if role == "service_role" else "f")
        assert sql("select has_table_privilege(:'role','bird.cloud_usage','select,insert,update,delete,truncate');",
                   role=role) == "f"
    assert sql("select relrowsecurity from pg_class where oid='bird.cloud_usage'::regclass;") == "t"
    assert sql("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
               "where oid='public.bird_cloud_usage(text,jsonb)'::regprocedure;") == "t"


def test_identical_concurrent_events_conflicts_and_account_isolation(accounts):
    one, two = accounts
    payload = event(one, prompt_tokens=1_000_000, completion_tokens=250_000)
    barrier = Barrier(6)

    def send(_):
        barrier.wait(timeout=10)
        return record(payload)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(send, range(6)))
    assert results.count(ACCEPTED) == 1
    assert results.count(REPLAYED) == 5
    assert record(payload | {"completion_tokens": 1}) == CONFLICT
    assert record(payload | {"model_id": "deepseek-v41-flash"}) == CONFLICT
    assert month(two)["models"] == []
    # The same reference has no effect on a different account.
    assert record(payload | {"uid": two, "completion_tokens": 0}) == ACCEPTED
    assert month(one)["amount_micros"] == 900000
    assert month(two)["amount_micros"] == 360000
    assert month(one)["models"][0]["measured"] == 1
    sql("delete from auth.users where id=:'one';", one=one)
    assert sql("select count(*) from bird.cloud_usage where uid=:'one';", one=one) == "0"
    assert month(two)["amount_micros"] == 360000


def test_repricing_uses_admission_time_even_when_a_new_price_precedes_recording(accounts, published):
    one, _ = accounts
    old = event(one, prompt_tokens=1_000_000, completion_tokens=0)
    changed = {**published, "models": [{**published["models"][0], "input_micros": 720000}, *published["models"][1:]]}
    current = ("select public.bird_cloud_usage('record', :'event'::jsonb || "
               "jsonb_build_object('ref', :'other'::text, 'started_at',clock_timestamp()));")
    saved, first, second, result = map(json.loads, sql(
        "begin;" + SERVICE + SAVE + RECORD + current + MONTH + "rollback;",
        prices=json.dumps(changed), event=json.dumps(old), other=uuid4(), uid=one).splitlines())
    assert saved["pricing"]["version"] == published["version"] + 1
    assert first == second == ACCEPTED
    assert result["usage"]["amount_micros"] == 360000 + 720000
    assert month(one)["models"] == []


def test_fractional_microeuros_sum_before_rounding_and_unknown_tokens_stay_incomplete(accounts):
    one, _ = accounts
    payload = event(one, prompt_tokens=1, completion_tokens=0)
    assert record(payload) == ACCEPTED
    assert month(one)["amount_micros"] == 0
    assert record(payload | {"ref": str(uuid4())}) == ACCEPTED
    assert offer(one)["incomplete"] is False
    unknown = event(one)
    assert record(unknown) == ACCEPTED
    assert offer(one)["incomplete"] is True
    assert record(unknown) == REPLAYED
    assert record(unknown | {"prompt_tokens": 0, "completion_tokens": 0}) == CONFLICT
    assert record(event(one, prompt_tokens=1)) == INVALID
    assert record(event(one, model_id="not-listed", prompt_tokens=1000, completion_tokens=3000)) == ACCEPTED
    result = month(one)
    assert result["amount_micros"] == 1  # 0.36 + 0.36, not two roundings to zero
    known, missing = result["models"]
    assert known["id"] == "bird35" and known["amount_micros"] == 1
    assert (known["measured"], known["incomplete"], known["prompt_tokens"]) == (2, 1, 2)
    assert (missing["measured"], missing["incomplete"], missing["amount_micros"]) == (0, 1, 0)


def test_cached_tokens_are_a_subset_of_input_and_use_the_configured_rate_once(accounts):
    one, two = accounts
    payload = event(one, model_id="deepseek-v41-flash", prompt_tokens=1_000_000,
                    cached_tokens=900_000, completion_tokens=10_000)
    assert record(payload) == ACCEPTED
    assert record(payload) == REPLAYED
    assert record(payload | {"cached_tokens": 10}) == CONFLICT
    usage = month(one)
    assert usage["amount_micros"] == 90_000 + 16_200 + 36_000
    assert usage["models"][0]["prompt_tokens"] == 1_000_000
    # Without a separate cache price every prompt token uses the standard price.
    assert record(event(two, prompt_tokens=1_000_000, cached_tokens=1_000_000, completion_tokens=0)) == ACCEPTED
    assert month(two)["amount_micros"] == 360000
    for invalid in (-1, 1_000_001, True, 0.5):
        assert record(payload | {"ref": str(uuid4()), "cached_tokens": invalid}) == INVALID
    assert record(event(one, cached_tokens=1)) == INVALID


def test_credit_allowance_is_shared_across_models_and_never_changes_daily_quotas(accounts, published):
    one, two = accounts
    sql("insert into bird.profiles(id,tier) values (:'uid','pro');", uid=two)
    free = offer(one)
    premium = offer(two)
    assert free["included_micros"] == free["remaining_micros"] == published["plans"][0]["credit_cents"] * 10000
    assert premium["remaining_micros"] == published["plans"][3]["credit_cents"] * 10000
    assert record(event(one, prompt_tokens=10000, completion_tokens=0)) == ACCEPTED
    assert record(event(one, model_id="deepseek-v41-flash", prompt_tokens=10000, completion_tokens=0)) == ACCEPTED
    assert record(event(one)) == ACCEPTED  # No measured tokens, no deduction.
    assert offer(one)["remaining_micros"] == free["included_micros"] - 3600 - 9000
    assert record(event(one, prompt_tokens=0, completion_tokens=1_000_000)) == ACCEPTED
    assert offer(one)["remaining_micros"] == 0
    assert offer(two) == premium
    assert sql("select count(*) from bird.usage_daily where user_id in (:'one', :'two');", one=one, two=two) == "0"
    assert sql("select count(*) from bird.profiles where id=:'one';", one=one) == "0"


def test_plan_change_midmonth_keeps_all_prior_usage_and_never_tops_up_on_reassignment(accounts, published):
    one, two = accounts
    allowances = {p["id"]: p["credit_cents"] * 10000 for p in published["plans"]}
    original = offer(one)
    assert offer(two) == original
    first = event(one, prompt_tokens=10000, completion_tokens=0)
    assert record(first) == ACCEPTED

    def switch(previous, target, spent):
        assert rpc("assign", uid=one, plan_id=target, previous=previous)["ok"]
        current = offer(one)
        assert current["month"] == original["month"] and current["plan_id"] == target
        assert current["included_micros"] == allowances[target]
        assert current["remaining_micros"] == max(0, allowances[target] - spent)
        assert month(one)["amount_micros"] == spent

    switch("free", "pro", 3600)
    assert record(first) == REPLAYED
    second = event(one, model_id="ext-demo", prompt_tokens=100000, completion_tokens=0)
    assert record(second) == ACCEPTED
    switch("pro", "free", 93600)
    assert offer(one)["remaining_micros"] == 0
    assert record(second) == REPLAYED
    switch("free", "pro", 93600)
    assert [row["measured"] for row in month(one)["models"]] == [1, 1]
    assert offer(two) == original


@pytest.mark.parametrize("finished", [True, False], ids=["suspended", "worker-cancelled-after-signing"])
def test_suspended_external_turn_records_one_cumulative_receipt_after_lost_ack(accounts, finished):
    one, two = accounts
    assert rpc("assign", uid=one, plan_id="pro", previous="free")["ok"]
    initial = offer(one)["remaining_micros"]
    results = []

    def send(name, args):
        assert (name, args["op"]) == ("bird_cloud_usage", "record")
        result = record(args["p"])
        results.append(result)
        if len(results) == 1:
            raise TimeoutError("simulated lost acknowledgement after commit")
        return result

    start = ChatMeter(one, "ext-demo")
    previous = start.signed_fields()
    start.finish(send, finished)
    assert not results
    for _ in range(2):
        resumed = ChatMeter(one, "ext-demo", previous)
        for completion in (500, 1000):
            resumed.observe(dict(type="usage", tokens_kind="counted", model_id="ext-demo",
                                 prompt_tokens=100000, cached_tokens=90000, completion_tokens=completion))
        resumed.finish(send, True)
    assert results == [ACCEPTED, REPLAYED]
    total = 9000 + 1620 + 3600
    assert month(one)["models"] == [dict(id="ext-demo", measured=1, incomplete=0, prompt_tokens=100000,
                                          completion_tokens=1000, amount_micros=total)]
    assert offer(one)["remaining_micros"] == initial - total
    assert month(two)["models"] == []


def test_suggestions_without_counts_preserve_the_same_monthly_total_in_chat_and_admin(accounts):
    uid, _ = accounts
    previous = ChatMeter(uid, "bird-35b").signed_fields()
    answer = dict(type="usage", tokens_kind="counted", model_id="bird-35b", prompt_tokens=90000,
                  completion_tokens=3000, cached_tokens=2300)
    receipts = []

    def send(name, args):
        assert name == "bird_cloud_usage" and args["op"] == "record"
        receipts.append(record(args["p"]))
        return receipts[-1]

    for _ in range(2):
        meter = ChatMeter(uid, "bird-35b", previous)
        meter.observe(answer)
        meter.observe(dict(answer, tokens_kind="estimated", prompt_tokens=90900, nextsteps={"prompt_tokens": 900}))
        meter.finish(send, True)
    assert receipts == [ACCEPTED, ACCEPTED, REPLAYED, REPLAYED]
    query = "select public.bird_cloud_usage('members', :'page'::jsonb);"
    admin = json.loads(sql(SERVICE + query, page=json.dumps({"uids": [uid]})))["members"][uid]
    summary, chat = month(uid), offer(uid)
    assert chat["incomplete"] is admin["incomplete"] is True
    assert chat["included_micros"] - chat["remaining_micros"] == admin["amount_micros"] == summary["amount_micros"] == 38880
    assert summary["models"] == admin["models"] == [dict(id="bird35", measured=1, incomplete=1,
        prompt_tokens=90000, completion_tokens=3000, amount_micros=38880)]


def test_abandoned_turn_without_resume_never_creates_a_token_charge(accounts):
    from birds.harness.imagegen import BUILTIN

    one, two = accounts
    results = []

    def send(name, args):
        results.append(record(args["p"]))
        return results[-1]

    for uid, signed in ((one, True), (two, False)):
        meter = ChatMeter(uid, "bird35")
        if signed:
            meter.signed_fields()
        meter.finish(send, False)
        assert month(uid)["amount_micros"] == 0
    # Unanswered signed prompts have no receipt. A cancellation without a
    # continuation is still visible as incomplete, with no guessed token count.
    assert results == [ACCEPTED]
    assert month(one)["models"] == []
    assert month(two)["models"][0]["incomplete"] == 1

    # A validated image is retained even if the user never resumes.
    assert rpc("assign", uid=one, plan_id="pro", previous="free")["ok"]
    meter = ChatMeter(one, "ext-demo")
    meter.observe_image(BUILTIN, provider="fal-ai", width=1024, height=1024)
    meter.signed_fields()
    meter.finish(send, False)
    usage = month(one)
    assert results == [ACCEPTED, ACCEPTED]
    assert usage["images"] == 1
    assert usage["amount_micros"] == usage["image_amount_micros"] == 33_334


def test_no_implicit_credit_from_a_custom_plan_or_private_price_book(accounts, published):
    one, _ = accounts
    custom = sql("""
        begin;
        insert into bird.profiles(id,tier) values (:'uid','pro');
        insert into bird.subscription_plans(id,name,tier,status,price_cents,messages,agent)
          values (:'plan','Premium','pro','active',1999,100,10);
        insert into bird.member_subscriptions(user_id,plan_id) values (:'uid',:'plan');
    """ + SERVICE + OFFER + "rollback;", uid=one, plan="other_" + uuid4().hex[:12])
    assert json.loads(custom) == {"ok": True, "offer": None}
    assert offer(str(uuid4())) is None
    saved, invisible, skipped = map(json.loads, sql(
        "begin;" + SERVICE + SAVE + OFFER +
        "select public.bird_cloud_usage('record', :'event'::jsonb || jsonb_build_object('started_at',clock_timestamp()));"
        "rollback;", uid=one, prices=json.dumps({**published, "published": False}),
        event=json.dumps(event(one, prompt_tokens=100, completion_tokens=50))).splitlines())
    assert saved["ok"] and invisible == {"ok": True, "offer": None}
    assert skipped == {"ok": True, "recorded": False, "reason": "unpublished"}


def test_cache_price_pair_validation_in_storage(published):
    model = published["models"][1]
    for bad in [{"cost_cached_input_micros": 0}, {"cached_input_micros": 900001}, {"cost_cached_input_micros": 150001},
                {"cached_input_micros": None}, {"cost_cached_input_micros": 1.5}]:
        partial = {**model, **bad}
        if bad.get("cached_input_micros") is None and "cached_input_micros" in bad:
            partial.pop("cached_input_micros")
        change = {**published, "models": [published["models"][0], partial]}
        assert json.loads(sql("begin;" + SERVICE + SAVE + "rollback;", prices=json.dumps(change))) == INVALID


def test_below_cost_text_cache_and_image_prices_publish_and_use_the_configured_debits(accounts, published):
    one, _ = accounts
    rate = published["models"][0] | dict(input_micros=20, output_micros=40, cached_input_micros=10,
                                        cost_cached_input_micros=1000)
    plans = [p if p["id"] == "free" else p | {"price_cents": 1, "credit_cents": 100} for p in published["plans"]]
    prices = published | {"plans": plans, "topup_cents": 1, "models": [rate]}
    item = event(one, prompt_tokens=1_000_000, cached_tokens=500_000, completion_tokens=1_000_000,
                 images=1, image_unknown=0, image_cost_micros=20_000, image_amount_micros=10)
    charge = RECORD.replace(":'event'::jsonb", ":'event'::jsonb || jsonb_build_object('started_at', now())")
    saved, public, recorded, replayed, usage, stale = map(json.loads, sql(
        "begin;" + SERVICE + SAVE + "select public.bird_cloud_pricing('public','{}');"
        + charge + charge + MONTH + SAVE + "rollback;",
        prices=json.dumps(prices), event=json.dumps(item), uid=one).splitlines())
    assert saved == public == {"ok": True, "pricing": prices | {"version": published["version"] + 1}}
    assert recorded == ACCEPTED and replayed == REPLAYED and stale == CONFLICT
    assert usage["usage"]["image_amount_micros"] == 10
    assert usage["usage"]["amount_micros"] == 10 + 5 + 40 + 10


@pytest.mark.parametrize("zone", ["America/Los_Angeles", "Pacific/Kiritimati"])
def test_month_uses_utc_half_open_interval(accounts, published, zone):
    # Seed boundary instants directly, outside the RPC's two-day admission window.
    one, _ = accounts
    stamp, result = sql("""
        begin;
        set local time zone :'zone';
        with span as (select date_trunc('month',now() at time zone 'UTC') as start)
        insert into bird.cloud_usage(uid,ref,started_at,version,model_id,prompt_tokens,completion_tokens,amount_picos)
        select :'uid',gen_random_uuid(),(start + offset_by) at time zone 'UTC',:version,'bird35',n,0,n * 360000
        from span cross join (values (interval '-1 microsecond',1), (interval '0',2),
              (interval '1 month -1 microsecond',4), (interval '1 month',8)) events(offset_by,n);
        select to_char(now() at time zone 'UTC','YYYY-MM');
    """ + SERVICE + MONTH + "rollback;", zone=zone, uid=one, version=published["version"]).splitlines()
    result = json.loads(result)["usage"]
    assert result["month"] == stamp
    assert result["models"][0]["measured"] == 2
    assert result["models"][0]["prompt_tokens"] == 6


def test_image_generation_and_edit_costs_are_counted_once_and_unknowns_flagged(accounts):
    one, _ = accounts
    payload = event(one, prompt_tokens=10000, completion_tokens=1000, images=3, image_unknown=1, image_cost_micros=50000)
    assert record(payload) == ACCEPTED
    assert record(payload) == REPLAYED
    assert record(payload | {"image_cost_micros": 49900}) == CONFLICT
    assert record(payload | {"images": 0}) == INVALID
    report = month(one)
    assert report["images"] == 3 and report["image_unknown"] == 1 and report["image_amount_micros"] == 300000
    assert report["amount_micros"] == 305760
    assert report["models"][0]["incomplete"] == 1
    assert offer(one)["remaining_micros"] == 0


def test_admin_current_balances_are_batched_scoped_and_exact_even_over_budget(accounts):
    one, two = accounts
    sql("insert into bird.profiles(id,tier) values (:'uid','pro');", uid=two)

    def members(ids):
        query = "select public.bird_cloud_usage('members', :'page'::jsonb);"
        return json.loads(sql(SERVICE + query, page=json.dumps({"uids": ids})))

    for invalid in [[], [one, one], [None], ["invalid"], [str(uuid4()) for _ in range(51)]]:
        assert members(invalid) == INVALID
    assert members([str(uuid4())]) == {"ok": True, "members": {}}
    payload = event(one, prompt_tokens=10000, completion_tokens=1000, images=3, image_unknown=1, image_cost_micros=50000)
    assert record(payload) == ACCEPTED
    assert record(payload) == REPLAYED
    assert record(event(two, prompt_tokens=1, completion_tokens=0)) == ACCEPTED
    page = members([two, one])["members"]
    assert set(page) == {one, two}
    assert page[one]["amount_micros"] == 305760
    assert page[one]["incomplete"] and page[one]["plan_id"] == "free"
    assert page[two]["amount_micros"] == 1
    assert not page[two]["incomplete"] and page[two]["plan_id"] == "pro"
    for uid in page:
        assert "models" not in page[uid]
        assert page[uid]["remaining_micros"] == offer(uid)["remaining_micros"]
    obj = members([one])["members"]
    assert set(obj) == {one}
    detail = obj[one]
    assert detail["models"] == month(one)["models"]
    assert detail["images"] == 3 and detail["image_unknown"] == 1
    assert detail["image_amount_micros"] == 300000
    assert detail["remaining_micros"] == 0
    assert all(detail[k] == v for k, v in page[one].items())


def test_custom_image_price_is_frozen_per_receipt_and_never_charged_twice(accounts):
    one, _ = accounts
    payload = event(one, prompt_tokens=0, completion_tokens=0, images=2, image_unknown=0,
                    image_cost_micros=40000, image_amount_micros=290000)
    assert record(payload) == ACCEPTED
    assert record(payload) == REPLAYED
    assert record(payload | {"image_amount_micros": 300000}) == CONFLICT
    assert record(payload | {"image_amount_micros": 239999}) == CONFLICT
    assert record(payload | {"image_amount_micros": 224719}) == CONFLICT
    assert record(event(one, image_amount_micros=8000)) == INVALID
    assert record(payload | {"ref": str(uuid4()), "image_amount_micros": "290000"}) == INVALID
    assert month(one)["image_amount_micros"] == month(one)["amount_micros"] == 290000


@pytest.mark.parametrize(("cost", "debit"), [(1, 1), (89, 499), (20000, 1), (30000, 90000), (40000, 224720)])
def test_image_margin_is_advisory_but_the_receipt_remains_positive_and_immutable(accounts, cost, debit):
    one, _ = accounts
    payload = event(one, prompt_tokens=0, completion_tokens=0, images=1, image_unknown=0,
                    image_cost_micros=cost, image_amount_micros=debit)
    assert record(payload | {"image_amount_micros": 0}) == INVALID
    assert record(payload | {"image_amount_micros": -1}) == INVALID
    assert record(payload) == ACCEPTED
    assert record(payload) == REPLAYED
    assert record(payload | {"image_amount_micros": debit + 1}) == CONFLICT
    assert month(one)["amount_micros"] == debit


def test_unknown_image_cost_never_permits_a_charge(accounts):
    one, _ = accounts
    payload = event(one, prompt_tokens=0, completion_tokens=0, images=1, image_unknown=1,
                    image_cost_micros=0, image_amount_micros=0)
    assert record(payload | {"image_amount_micros": 1}) == INVALID
    assert record(payload | {"image_unknown": 0}) == INVALID
    assert record(payload) == ACCEPTED
    report = month(one)
    assert report["amount_micros"] == 0 and report["image_unknown"] == 1


def test_image_margin_migration_keeps_old_receipts_and_privileges(accounts):
    one, _ = accounts
    # Restore just the previous function body, without applying any permission changes.
    previous = (MIGRATIONS / "20261214201000_birdcloud_image_rates.sql").read_text().split("revoke all", 1)[0]
    migration = (MIGRATIONS / "20261214223000_birdcloud_image_margin.sql").read_text()
    identity = ("select jsonb_build_array(oid,proowner,proacl,prosecdef,proconfig) from pg_proc "
                "where oid='public.bird_cloud_usage(text,jsonb)'::regprocedure;")
    receipt = "select to_jsonb(c) from bird.cloud_usage c where uid=:'uid'::uuid;"
    old = event(one, prompt_tokens=0, completion_tokens=0, images=1, image_unknown=0, image_cost_micros=20000)
    explicit = event(one, prompt_tokens=0, completion_tokens=0, images=1, image_unknown=0,
                     image_cost_micros=20000, image_amount_micros=112360)
    other = RECORD.replace(":'event'", ":'explicit'")
    query = "\n".join(["begin;", previous, identity, SERVICE, RECORD, other, "reset role;", receipt,
                       migration, identity, receipt, migration, identity, SERVICE, RECORD, other, "rollback;"])
    lines = sql(query, uid=one, event=json.dumps(old), explicit=json.dumps(explicit)).splitlines()
    before, saved, rejected, initial, after, copied, rerun, replay, accepted = map(json.loads, lines)
    assert before == after == rerun
    assert initial == copied and initial["image_amount_micros"] == 120000
    assert saved == ACCEPTED and replay == REPLAYED
    assert rejected == INVALID and accepted == ACCEPTED


@pytest.mark.parametrize(("original", "change"), [
    ("declare", "declare -- unrelated migration"),
    ("security definer", "security invoker"),
])
def test_image_margin_migration_refuses_other_definitions(original, change):
    previous = (MIGRATIONS / "20261214201000_birdcloud_image_rates.sql").read_text().split("revoke all", 1)[0]
    migration = (MIGRATIONS / "20261214223000_birdcloud_image_margin.sql").read_text()
    with pytest.raises(AssertionError, match="Unexpected bird_cloud_usage definition"):
        sql("begin;\n" + previous.replace(original, change, 1) + migration + "\nrollback;")


def test_advisory_migration_preserves_historical_receipts_and_privileges(accounts):
    one, _ = accounts
    previous = (MIGRATIONS / "20261214201000_birdcloud_image_rates.sql").read_text().split("revoke all", 1)[0]
    old_margin = (MIGRATIONS / "20261214223000_birdcloud_image_margin.sql").read_text()
    migration = (MIGRATIONS / "20261214224000_birdcloud_advisory_margin.sql").read_text()
    identity = ("select jsonb_build_array(oid,proowner,proacl,prosecdef,proconfig) from pg_proc "
                "where oid='public.bird_cloud_usage(text,jsonb)'::regprocedure;")
    snapshot = "select jsonb_agg(to_jsonb(c) order by ref) from bird.cloud_usage c where uid=:'uid'::uuid;"
    old = event(one, prompt_tokens=0, completion_tokens=0, images=1, image_unknown=0, image_cost_micros=20000)
    explicit = old | {"ref": str(uuid4()), "image_amount_micros": 112360}
    under = old | {"ref": str(uuid4()), "image_amount_micros": 100}
    rated = RECORD.replace(":'event'", ":'explicit'")
    cheap = RECORD.replace(":'event'", ":'under'")
    query = "\n".join(["begin;", previous, old_margin, identity, SERVICE, RECORD, rated, cheap, "reset role;", snapshot,
                       migration, identity, snapshot, migration, identity, SERVICE, RECORD, rated, cheap, MONTH, "rollback;"])
    lines = sql(query, uid=one, event=json.dumps(old), explicit=json.dumps(explicit), under=json.dumps(under)).splitlines()
    before, a, b, rejected, initial, after, copied, rerun, replay_a, replay_b, accepted, usage = map(json.loads, lines)
    assert before == after == rerun and initial == copied
    assert a == b == accepted == ACCEPTED and rejected == INVALID and replay_a == replay_b == REPLAYED
    assert usage["usage"]["amount_micros"] == 120000 + 112360 + 100


def test_advisory_migration_does_not_replace_an_unrecognised_function():
    migration = (MIGRATIONS / "20261214224000_birdcloud_advisory_margin.sql").read_text()
    with pytest.raises(AssertionError, match="Unexpected bird_cloud_usage definition"):
        sql("begin; alter function public.bird_cloud_usage(text,jsonb) security invoker;\n" + migration + "\nrollback;")
