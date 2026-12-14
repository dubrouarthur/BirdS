"""Verify the catalogue RPC on a disposable BIRD_TEST_PG migrated through 20261214200000."""

import json
import os
from pathlib import Path

import pytest

from tests.test_subscriptions_sql import SERVICE, sql

pytestmark = pytest.mark.skipif(not os.getenv("BIRD_TEST_PG"), reason="requires disposable PostgreSQL")
READ = "select public.bird_cloud_pricing('read', '{}');"
SAVE = "select public.bird_cloud_pricing('save', :'prices'::jsonb);"
INVALID = {"ok": False, "code": "invalid"}
BASE = dict(id="bird35", label="Bird Full", enabled=True, input_micros=360000,
            output_micros=2160000, cost_input_micros=60000, cost_output_micros=360000)
FACTORY = BASE | dict(id="bird-factory", label="Bird Factory", min_plan="free")
BUILTIN = BASE | dict(id="qwen3-vl", label="Qwen3 VL", min_plan="plus")
HF = BASE | dict(id="ext-demo", label="Demo HF", provider="hf", remote_model="Team_1/Chat.v2:provider-1",
                 context=8192, vision=False, plan_ids=["max", "essential"], min_plan="essential")
OVH = BASE | dict(id="ext-ovh", label="Demo OVH", provider="ovh", remote_model="Chat_2.1-Pro",
                  context=1048576, vision=True, plan_ids=["plus"], min_plan="plus")


@pytest.fixture(scope="module")
def current():
    return json.loads(sql(SERVICE + READ))["pricing"]


def test_catalogue_rpc_remains_private():
    for role in ("anon", "authenticated", "service_role"):
        assert sql("select has_function_privilege(:'role','public.bird_cloud_pricing(text,jsonb)','execute');",
                   role=role) == ("t" if role == "service_role" else "f")
        assert sql("select has_table_privilege(:'role','bird.cloud_prices','select,insert,update,delete,truncate');",
                   role=role) == "f"
    assert sql("select prosecdef and 'search_path=\"\"' = any(proconfig) from pg_proc "
               "where oid='public.bird_cloud_pricing(text,jsonb)'::regprocedure;") == "t"


def test_published_inkling_price_roundtrips_with_plan_permissions(current):
    row = json.loads((Path(__file__).parents[1] / "deploy/catalogue/inkling-2-small.json").read_text())
    prices = current | {"models": [*current["models"], row], "published": True}
    result = json.loads(sql("begin;" + SERVICE + SAVE + "rollback;", prices=json.dumps(prices)))
    assert result == {"ok": True, "pricing": prices | {"version": current["version"] + 1}}


def test_catalogue_revision_round_trips_without_reordering_or_rewriting_an_old_release(current):
    models = [BASE, FACTORY, BUILTIN | {"plan_ids": ["max", "plus"]}, HF, OVH,
              BASE | {"id": "custom", "label": "Custom", "min_plan": "free", "plan_ids": ["pro", "free"]}]
    prices = current | {"models": models, "published": False}
    saved, read, public, stale = map(json.loads, sql(
        "begin;" + SERVICE + SAVE + READ + "select public.bird_cloud_pricing('public','{}');" + SAVE + "rollback;",
        prices=json.dumps(prices)).splitlines())
    assert saved == read == {"ok": True, "pricing": prices | {"version": current["version"] + 1}}
    assert public == {"ok": True, "pricing": None}
    assert stale == {"ok": False, "code": "conflict"}
    assert json.loads(sql(SERVICE + READ))["pricing"] == current


def test_catalogue_preserves_legacy_rows_and_exact_length_limits(current):
    hf = HF | {"id": "ext-" + "x" * 36, "remote_model": "A" * 96 + "/" + "B" * 96 + ":" + "c" * 48}
    ovh = OVH | {"remote_model": "A" * 128}
    prices = current | {"models": [BASE, FACTORY, BUILTIN, hf, ovh]}
    result = json.loads(sql("begin;" + SERVICE + SAVE + "rollback;", prices=json.dumps(prices)))
    assert result == {"ok": True, "pricing": prices | {"version": current["version"] + 1}}


def assert_invalid(current, candidates):
    # One rollback-only transaction per group. No changes survive even on a validation regression.
    cases = [current | {"models": [item] if item["id"] == "bird35" else [BASE, item]} for item in candidates]
    query = "select public.bird_cloud_pricing('save', value) from jsonb_array_elements(:'cases'::jsonb);"
    responses = sql("begin;" + SERVICE + query + "rollback;", cases=json.dumps(cases)).splitlines()
    for case, response in zip(cases, responses, strict=True):
        assert json.loads(response) == INVALID, case["models"][-1]


def test_catalogue_requires_a_complete_typed_external_route(current):
    fields = ("provider", "remote_model", "context", "vision", "plan_ids", "min_plan")
    assert_invalid(current, [
        *[{k: v for k, v in HF.items() if k != key} for key in fields],
        *[HF | {key: None} for key in fields],
        *[HF | {"context": value} for value in (8191, 1048577, 8192.5, "8192", True)],
        *[HF | {"vision": value} for value in ("false", 1)],
        *[HF | {"id": value} for value in ("ext-", "ext-" + "x" * 37)],
        HF | {"provider": "unknown"}, HF | {"endpoint": "https://example.invalid"}, HF | {"api_key": "test"},
    ])


def test_catalogue_provider_identifiers_have_no_urls_paths_or_credentials(current):
    assert_invalid(current, [
        *[HF | {"remote_model": value} for value in (
            "team/model", "team/model:fastest", "team/model:auto/team", "https://example.invalid/model:hf", "team/model:UPPER",
            "team/../name:hf", "team/name..other:hf", "team/name:hf?query", "équipe/model:hf",
            "A" * 97 + "/B:p", "A/" + "B" * 97 + ":p", "A/B:" + "c" * 49, OVH["remote_model"])],
        *[OVH | {"remote_model": value} for value in (
            "", "https://example.invalid", "Model..2", "Model/3", ".model", "A" * 129, HF["remote_model"])],
    ])


def test_catalogue_plan_allowlists_must_match_the_lowest_offer(current):
    bad = [[], None, "plus", {}, ["plus", "plus"], ["plus", "owner"], ["plus", None], ["plus", 1],
           ["plus", ["max"]], ["plus", "free"], ["max"], ["free", "essential", "plus", "pro", "max", "max"]]
    assert_invalid(current, [
        *[model | {"plan_ids": plans} for model in (BUILTIN, OVH) for plans in bad],
        *[base | {"plan_ids": ["free"], "min_plan": "free"} for base in (BASE, FACTORY)],
        *[model | {field: HF[field]} for model in (BASE, FACTORY, BUILTIN)
          for field in ("provider", "remote_model", "context", "vision")],
        HF | {"min_plan": "max"}, HF | {"cached_input_micros": 1}, HF | {"cost_output_micros": 0},
    ])


def test_complete_partner_catalogue_preserves_plan_selection(current):
    root = Path(__file__).parents[1] / "deploy/catalogue"
    models = [BASE, FACTORY,
              *json.loads((root / "hf-apache-2026-12-14.json").read_text())]
    prices = current | {"models": models, "published": True}
    saved, read = map(json.loads, sql("begin;" + SERVICE + SAVE + READ + "rollback;",
                                     prices=json.dumps(prices)).splitlines())
    assert saved == read == {"ok": True, "pricing": prices | {"version": current["version"] + 1}}


def test_standard_offers_keep_inherited_caps_and_match_the_publication(current):
    root = Path(__file__).parents[1] / "deploy/catalogue"
    align = (root / "align-birdcloud-plans.sql").read_text()
    prices = current | {"published": True, "plans": [
        p | {"price_cents": value} for p, value in zip(current["plans"], [0, 100, 450, 1790, 9500], strict=True)
    ]}
    # Only the temporary database is used. Snapshot any inherited values before the update.
    read = "select jsonb_object_agg(id,to_jsonb(p)) from bird.subscription_plans p;"
    query = "begin;" + read + SERVICE + SAVE + "reset role;" + align + read + align + read + "rollback;"
    original, saved, first, again = map(json.loads, sql(query, prices=json.dumps(prices)).splitlines())
    assert saved["ok"] and first == again
    assert first["anon"] == original["anon"] and first["free"] == original["free"]
    assert first["pro"] == original["pro"] | {"price_cents": 1790, "version": original["pro"]["version"] + 1}
    for plan in prices["plans"]:
        record = first[plan["id"]]
        assert record["price_cents"] == plan["price_cents"] and record["status"] == "active"
        if plan["id"] in {"essential", "plus", "max"}:
            assert record["tier"] == "pro" and record["messages"] >= record["agent"] > 0
    assert json.loads(sql(read)) == original
