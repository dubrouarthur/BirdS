"""Offline proposals for BirdCloud. No live catalogue, customer records or endpoint settings."""

import io
import json
import re
import sys
from copy import deepcopy

import pytest

from scripts import preview_credit_catalogue as pricing


@pytest.fixture
def snapshot():
    offers = {"free": 0, "essential": 100, "plus": 450, "pro": 1200, "max": 9599}
    plans = [{"id": key, "price_cents": value, "credit_cents": 7, "months": 12 if key == "essential" else 1}
             for key, value in offers.items()]
    base = {"id": "bird35", "enabled": True, "label": "Bird Full", "input_micros": 222000, "output_micros": 1020000,
            "cost_input_micros": 37000, "cost_output_micros": 170000}
    partner = dict(base, id="ext-partner", enabled=False, label="Partenaire", provider="ovh", remote_model="Partner",
                   min_plan="pro", plan_ids=["max", "pro"], context=32768, vision=True, cost_cached_input_micros=1000,
                   cached_input_micros=6000, cost_output_micros=360000)
    return {
        "offers": offers,
        "pricing": {"plans": plans, "topup_cents": 500, "models": [base, partner], "version": 17, "published": True},
        "images": [{"id": "demo", "revision": "a" * 64, "cost_micros": 20000, "price_micros": 120000,
                    "edit_cost_micros": 30000, "edit_price_micros": 180000}],
    }


def test_recalculation_changes_only_the_debits_and_paid_allowances(snapshot):
    before = deepcopy(snapshot)
    after = pricing.proposal(snapshot)
    assert before == snapshot and after["offers"] == before["offers"]
    p = before["pricing"]
    p["models"][0].update(input_micros=61667, output_micros=283334)
    p["models"][1].update(input_micros=61667, output_micros=600000, cached_input_micros=1667)
    for plan, amount in zip(p["plans"], [7, 50, 225, 600, 4799], strict=True):
        plan["credit_cents"] = amount
    before["images"][0].update(price_micros=33334, edit_price_micros=50000)
    assert after == before
    assert pricing.preview(after)["changes"] == []
    result = pricing.preview(snapshot)
    assert result["dry_run"] and result["published"] and result["version"] == 17
    assert len(result["changes"]) == 11 and "Partner" not in json.dumps(result)


@pytest.mark.parametrize("stored", [None, []])
def test_no_stored_route_never_creates_one(snapshot, stored):
    snapshot["images"] = stored
    snapshot["pricing"]["published"] = False
    assert pricing.proposal(snapshot)["images"] == stored
    view = pricing.preview(snapshot)
    assert view["image_settings_stored"] == (stored is not None) and not view["published"]


def test_automatic_routes_remain_automatic(snapshot):
    snapshot["images"][0].update(cost_micros=None, price_micros=None)
    row = pricing.proposal(snapshot)["images"][0]
    assert row["price_micros"] is row["cost_micros"] is None
    assert row["edit_price_micros"] == 50000
    assert pricing.preview(snapshot)["automatic_image_fields"] == [{"id": "demo", "field": "price_micros"}]


@pytest.mark.parametrize("bad", [
    lambda s: s["offers"].update(pro=500),
    lambda s: s["offers"].pop("max"),
    lambda s: s["images"].append(s["images"][0]),
    lambda s: s["images"][0].update(cost_micros=True),
    lambda s: s["images"][0].update(price_micros=None),
    lambda s: s["images"][0].update(cost_micros=100000000),
    lambda s: s["pricing"]["models"][0].update(cost_input_micros=100000000000),
    lambda s: s["pricing"]["models"][1].update(cost_cached_input_micros=None),
    lambda s: (s["offers"].update(essential=1), s["pricing"]["plans"][1].update(price_cents=1)),
])
def test_invalid_or_unrepresentable_suggestions_are_not_partially_exported(snapshot, bad):
    bad(snapshot)
    with pytest.raises(ValueError):
        pricing.preview(snapshot)


def test_cli_has_only_a_read_projection_and_never_echoes_a_rejected_payload(monkeypatch, capsys, snapshot):
    monkeypatch.setattr(sys, "argv", ["preview", "--snapshot-query"])
    assert pricing.main() == 0
    query = capsys.readouterr().out
    assert "bird_cloud_pricing('read'" in query
    assert not re.search(r"\b(save|delete|update|insert|member_subscriptions|key_env|base_url)\b", query, re.I)
    monkeypatch.setattr(sys, "argv", ["preview"])
    snapshot["images"][0]["unexpected"] = "private-example"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(snapshot)))
    assert pricing.main() == 1
    streams = capsys.readouterr()
    assert not streams.out and "private-example" not in streams.err
