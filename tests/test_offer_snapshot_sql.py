"""Exercise the offer snapshot on a disposable BIRD_TEST_PG. All fixtures roll back."""

import json
import os

import pytest

from tests.test_subscriptions_sql import SERVICE, sql

pytestmark = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
RPC = "public.bird_offer_snapshot()"
SNAPSHOT = f"select {RPC};"
PUBLIC = "select public.bird_cloud_pricing('public','{}'::jsonb);"


def test_snapshot_is_a_read_only_service_rpc():
    assert sql("""
        select prosecdef and provolatile='s' and 'search_path=""'=any(proconfig)
          and prorettype='jsonb'::regtype
          and not exists (
            select from aclexplode(coalesce(proacl, acldefault('f', proowner))) acl
            where acl.privilege_type='EXECUTE' and acl.grantee not in (proowner, 'service_role'::regrole)
          )
        from pg_proc where oid=:'rpc'::regprocedure;
    """, rpc=RPC) == "t"
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'role', :'rpc', 'execute');", role=role, rpc=RPC) == (
            "t" if role == "service_role" else "f")
        for table in ("bird.cloud_prices", "bird.subscription_plans"):
            assert sql("select has_table_privilege(:'role', :'tbl', 'select');", role=role, tbl=table) == "f"
    assert json.loads(sql("begin read only;" + SERVICE + SNAPSHOT + "rollback;"))["ok"]


def test_price_book_unchanged_and_only_selected_plan_fields_in_offer_order():
    raw = sql("""
        begin;
        update bird.cloud_prices set published=true where version=(select max(version) from bird.cloud_prices);
        insert into bird.subscription_plans(id,name,tier,status,price_cents,messages,agent,access)
        values ('max','Max','pro','active',9500,10,2,'{"sandbox":true,"sandbox_limit":3}'),
               ('plus','Plus','pro','active',450,10,2,'{"max_reflexion":"faucon"}'),
               ('essential','Essentiel','free','active',100,10,2,'{"images":null,"office":true}'),
               ('private_test','Custom','pro','active',750,42,9,'{}')
        on conflict (id) do update set status=excluded.status, name=excluded.name, tier=excluded.tier,
            price_cents=excluded.price_cents, access=excluded.access;
    """ + SERVICE + PUBLIC + SNAPSHOT + """
        reset role;
        update bird.subscription_plans set status='archived' where id='max';
        update bird.subscription_plans set status='draft' where id='plus';
        update bird.cloud_prices set published=false where version=(select max(version) from bird.cloud_prices);
    """ + SERVICE + PUBLIC + SNAPSHOT + "rollback;")
    published, active, unpublished, hidden = map(json.loads, raw.splitlines())
    assert published["ok"] and published["pricing"]["published"]
    offers = active.pop("offers")
    assert active == published
    assert [offer["id"] for offer in offers] == ["free", "essential", "plus", "pro", "max"]
    assert all(set(o) == {"id", "name", "tier", "status", "price_cents", "access"} for o in offers)
    assert offers[1] == {"id": "essential", "name": "Essentiel", "tier": "free", "status": "active",
                         "price_cents": 100, "access": {"images": None, "office": True}}
    assert offers[-1]["access"] == {"sandbox": True, "sandbox_limit": 3}
    assert unpublished == {"ok": True, "pricing": None}
    assert hidden == {**unpublished, "offers": [offers[0], offers[1], offers[3]]}


def test_read_conflicts_if_nested_volatile_pricing_rpc_sees_a_later_revision():
    # Advance the command counter inside one statement instead of relying on concurrent test timing.
    # A STABLE function keeps the outer snapshot. The VOLATILE inner RPC can see the new version.
    raw = sql("""
        begin;
        create function pg_temp.publish() returns void language plpgsql volatile as $$
        begin
          update bird.subscription_plans set name='New offer' where id='free';
          insert into bird.cloud_prices(version,published,input_micros,output_micros,topup_cents,plans,models)
            select version+1,true,input_micros,output_micros,topup_cents,plans,models
            from bird.cloud_prices order by version desc limit 1;
        end;
        $$;
        with writer as materialized (select pg_temp.publish())
        select public.bird_offer_snapshot() from writer;
    """ + SERVICE + SNAPSHOT + "rollback;")
    overlap, retry = map(json.loads, raw.splitlines())
    assert overlap == {"ok": False, "code": "conflict"}
    assert retry["ok"] and retry["pricing"]["published"] and retry["offers"][0]["name"] == "New offer"
