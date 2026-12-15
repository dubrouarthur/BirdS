"""Contracts through a real upgrade and UTC renewals, with synthetic accounts only.

Use a separate empty database in the disposable BIRD_TEST_PG cluster. No need to
uninstall anything from the database used by the rest of the SQL test suite.
"""
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from birds.web.cloud_pricing import account_offer
from tests.test_cloud_prices import INITIAL
from tests.test_subscriptions_sql import DEFAULTS, PG, sql

pytestmark = pytest.mark.skipif(not PG, reason="requires disposable PostgreSQL")
MIGRATIONS = Path(__file__).resolve().parents[1] / "deploy" / "supabase" / "migrations"
UPGRADE = (MIGRATIONS / "20261215093000_subscription_terms.sql").read_text()


@pytest.fixture(scope="module")
def fresh():
    if sql("select rolcreatedb or rolsuper from pg_roles where rolname=current_user;") != "t":
        pytest.skip("the upgrade test requires a disposable database with CREATEDB")
    name = "terms_test_" + uuid4().hex
    connect = f"\\connect {name}\n"
    sql(f"create database {name} template template0;")
    try:
        # Use the same functions, roles and grant boundaries as the deployed database.
        files = [MIGRATIONS / (stem + ".sql") for stem in (
            "0003_accounts", "0007_admin", "0021_image_endpoints", "20261213163000_subscriptions",
            "20261213171500_subscription_usage_defaults")]
        files += sorted([*MIGRATIONS.glob("20261214*_birdcloud_*.sql"),
                         *MIGRATIONS.glob("20261214*_subscription_sandbox*.sql")])
        files.append(MIGRATIONS / "20261215092000_account_access.sql")
        sql(connect + "begin; create schema auth; create table auth.users(id uuid primary key, email text, "
            "deleted_at timestamptz, created_at timestamptz default now(), last_sign_in_at timestamptz);\n"
            + "\n".join(f.read_text() for f in files) + "\ncommit;")
        yield connect + "begin; set local timezone='America/Los_Angeles';\n"
    finally:
        sql(f"drop database {name};")


# Only the database clock is substituted, inside the rollback-only transaction.
# The SQL that chooses both edges of the month and validates receipts stays untouched.
CLOCK = """
do $test$
declare f text := pg_get_functiondef('public.bird_cloud_usage(text,jsonb)'::regprocedure);
begin
  if position('now()' in f)=0 then raise exception 'check test clock'; end if;
  execute replace(f,'now()', 'current_setting(''terms_test.clock'')::timestamptz');
end;
$test$;
"""
PUBLISH = """
set local role service_role;
select public.bird_cloud_pricing('save', :'book'::jsonb);
reset role;
"""
MEMBERS = """
set local role service_role;
select public.bird_account_access('offer', jsonb_build_object('uid', :'old'));
select public.bird_cloud_usage('members', jsonb_build_object('uids',jsonb_build_array(:'old', :'new')));
reset role;
"""


def books():
    a = deepcopy(INITIAL)
    a.update(published=True)
    b = deepcopy(a)
    b["version"] += 1
    for offer in b["plans"]:
        if offer["id"] != "free":
            offer["price_cents"] += 50
        offer["credit_cents"] += 10
    b["models"][0]["input_micros"] = 400000
    return dict(first=json.dumps(a), second=json.dumps(b))


def publish(key):
    return PUBLISH.replace(":'book'", f":'{key}'")


def check_offer(raw, plan, included, price):
    verified = account_offer(lambda *_: raw, "synthetic")
    assert verified and verified["plan_id"] == plan
    assert verified["included_micros"] == included
    terms = next(b for b in raw["offer"]["pricing"]["plans"] if b["id"] == plan)
    assert terms["price_cents"] == price
    return verified


@pytest.mark.parametrize("early", [True, False], ids=["published-before-upgrade", "first-publication-after-upgrade"])
def test_existing_and_new_contracts_do_not_follow_future_catalogue_edits(fresh, early):
    old, new = str(uuid4()), str(uuid4())
    setup = """
    insert into auth.users(id) values (:'old'), (:'new');
    insert into bird.profiles(id,tier) values (:'old', 'pro');
    """
    query = "".join([fresh, setup, publish("first") if early else "", UPGRADE,
                     "" if early else publish("first"), """
    select count(*) from bird.subscription_terms;
    select count(*) from bird.initial_subscription_terms where plan_id='free';
    """, publish("second"), """
    update bird.subscription_plans set price_cents=2049 where id='pro';
    insert into bird.profiles(id,tier) values (:'new','pro');
    -- Saving an unchanged tier never counts as a new subscription.
    update bird.profiles set tier='pro' where id=:'old';
    set local role service_role;
    select public.bird_account_access('read', :'request'::jsonb)->'plan'->'price_cents';
    select public.bird_account_access('history', :'request'::jsonb)->'plan'->'price_cents';
    select public.bird_account_access('usage', :'request'::jsonb)->'plan'->'price_cents';
    select public.bird_account_access('offer',jsonb_build_object('uid',:'new'));
    reset role;
    """, MEMBERS, """
    update bird.profiles set tier='free' where id=:'old';
    select public.bird_account_access('offer',jsonb_build_object('uid',:'old'));
    update bird.profiles set tier='pro' where id=:'old';
    select public.bird_account_access('offer',jsonb_build_object('uid',:'old'));
    delete from auth.users where id in (:'old',:'new');
    select count(*) from bird.subscription_terms;
    rollback;
    """])
    request = dict(uid=old, defaults=DEFAULTS, day="2026-12-15", d="2026-12-15", dm=0, da=0)
    lines = sql(query, old=old, new=new, request=json.dumps(request), **books()).splitlines()
    initial, pins, free, revised, read, history, usage, latest, before, totals, downgrade, upgrade, retained = map(
        json.loads, lines)
    assert initial["ok"] and revised["ok"] and pins == free == retained == 0
    assert read == history == usage == 1999
    original = check_offer(before, "pro", 10_800_000, 1999)
    assert original["rates"]["bird35"]["input_micros"] == 400_000  # usage tariffs stay live
    check_offer(latest, "pro", 10_900_000, 2049)
    assert totals["members"][old]["included_micros"] == 10_800_000
    assert totals["members"][new]["included_micros"] == 10_900_000
    check_offer(downgrade, "free", 170_000, 0)
    check_offer(upgrade, "pro", 10_900_000, 2049)


@pytest.mark.parametrize(("end", "start"), [
    ("2026-12-31", "2027-01-01"), ("2028-02-29", "2028-03-01"), ("2027-02-28", "2027-03-01"),
])
def test_annual_subscription_renews_monthly_at_utc_midnight(fresh, end, start):
    old, new = str(uuid4()), str(uuid4())
    # Existing annual plan at the upgrade. A later annual subscriber receives the new package.
    setup = """
    insert into bird.subscription_plans(id,name,tier,price_cents,messages,agent,status)
      values('essential','Essentiel','pro',100,200,40,'active');
    insert into auth.users(id) values(:'old'),(:'new');
    insert into bird.profiles(id,tier) values(:'old','pro'),(:'new','pro');
    insert into bird.member_subscriptions(user_id,plan_id) values(:'old','essential');
    """
    assign = """
    insert into bird.member_subscriptions(user_id,plan_id) values(:'new','essential');
    update bird.member_subscriptions set plan_id='essential' where user_id=:'old';
    -- Deterministic catalogue clock before both admissions. The admission itself uses the actual RPC.
    update bird.cloud_prices set changed_at='2026-11-30T00:00:00Z' where version in (3,4);
    set local terms_test.clock=:'last';
    """
    record = "set local role service_role; select public.bird_cloud_usage('record', :'event'::jsonb); reset role;"
    boundary = "set local terms_test.clock=:'midnight';"
    event = dict(uid=old, ref=str(uuid4()), model_id="bird35", started_at=end+"T23:59:59.999999Z",
                 prompt_tokens=100_000, completion_tokens=1_000, images=1, image_unknown=0,
                 image_cost_micros=20_000, image_amount_micros=33_334)
    following = {**event, "ref": str(uuid4()), "started_at": start+"T00:00:00Z"}
    charge = 40_000 + 2_160 + 33_334
    query = "\n".join([fresh, setup, publish("first"), UPGRADE, publish("second"), CLOCK, assign,
                       record, MEMBERS, boundary, record, MEMBERS, record.replace(":'event'", ":'next'"),
                       MEMBERS, "select count(*) from bird.cloud_usage where uid=:'old'; rollback;"])
    first, second, paid, before, previous, duplicate, reset, cleared, second_paid, after, final, kept = map(
        json.loads, sql(query, old=old, new=new, event=json.dumps(event), next=json.dumps(following),
                        last=event["started_at"], midnight=following["started_at"], **books()).splitlines())
    assert first["ok"] and second["ok"] and paid["recorded"] and second_paid["recorded"]
    assert duplicate["reason"] == "duplicate" and kept == 2
    for result, totals, month, debit in ((before, previous, end[:7], charge), (reset, cleared, start[:7], 0),
                                         (after, final, start[:7], charge)):
        offer = check_offer(result, "essential", 430_000, 100)
        assert offer["month"] == month and offer["remaining_micros"] == 430_000 - debit
        admin = totals["members"][old]
        assert admin["month"] == month and admin["amount_micros"] == debit
        assert admin["included_micros"] == 430_000
        assert totals["members"][new]["included_micros"] == 530_000
