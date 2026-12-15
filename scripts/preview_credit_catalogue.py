"""Offline BirdCloud rate review. No database client, writes, credentials or provider calls.

Use --snapshot-query to print the SELECT for a private administrative console.
Pipe its single JSON value to this script. Only the five standard plans and rate
fields are needed. Never commit a private snapshot. The proposal keeps the
current version for optimistic concurrency. Publishing is a separate operation.

Prices are monthly cents including VAT, even with annual billing. Allowances
are hundredths of a credit. Costs are microeuros excluding VAT. Debits are
microcredits per million tokens or output megapixel. Both margins are advisory.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Annotated

from pydantic import Field

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from birds.harness.imagegen import MAX_ENDPOINTS, MAX_RATE_MICROS, RATE_PAIRS
from birds.web.cloud_pricing import PlanID, StoredPrice, StrictRecord
from birds.web.credit_pricing import suggested_allowance, suggested_debit

SNAPSHOT_QUERY = """select jsonb_build_object(
  'pricing', public.bird_cloud_pricing('read', '{}'::jsonb)->'pricing',
  'offers', (select jsonb_object_agg(id,price_cents) from bird.subscription_plans
             where status='active' and id in ('free','essential','plus','pro','max')),
  'images', case when s.value is null then null else (select coalesce(jsonb_agg(jsonb_build_object(
     'id', ep->'id',
     'revision', encode(sha256(convert_to((ep - 'price_micros' - 'edit_price_micros')::text, 'UTF8')), 'hex'),
     'cost_micros', ep->'cost_micros', 'price_micros', ep->'price_micros',
     'edit_cost_micros', ep->'edit_cost_micros', 'edit_price_micros', ep->'edit_price_micros'
  ) order by n), '[]'::jsonb) from jsonb_array_elements(s.value) with ordinality as x(ep,n)) end
) as snapshot from (select (select value from bird.app_settings where key='image_endpoints') as value) s;"""
# An absent row means the deployment may supply defaults. Never create an override.
ImageRate = Annotated[int, Field(ge=1, le=MAX_RATE_MICROS)]


class Image(StrictRecord):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    cost_micros: ImageRate | None
    price_micros: ImageRate | None
    edit_cost_micros: ImageRate | None
    edit_price_micros: ImageRate | None


class Snapshot(StrictRecord):
    pricing: StoredPrice
    offers: dict[PlanID, int]
    images: list[Image] | None = Field(max_length=MAX_ENDPOINTS)


def proposal(snapshot: dict) -> dict:
    """Return a new projection with only suggested debits and paid allowances changed."""
    data = Snapshot.model_validate(snapshot)
    if {p.id: p.price_cents for p in data.pricing.plans} != data.offers:
        raise ValueError("published and subscription prices disagree")
    if len({r.id for r in data.images or []}) != len(data.images or []):
        raise ValueError("duplicate image endpoint")
    result = copy.deepcopy(snapshot)
    for row in result["pricing"]["models"]:
        for key in ("input_micros", "output_micros", "cached_input_micros"):
            if key in row:
                row[key] = suggested_debit(row["cost_" + key])
    for plan in result["pricing"]["plans"]:
        if plan["id"] != "free":
            plan["credit_cents"] = suggested_allowance(plan["price_cents"])
    for row in result["images"] or []:
        for cost, price in RATE_PAIRS:
            if (row[cost] is None) != (row[price] is None):
                raise ValueError("incomplete image rate")
            if row[cost] is not None:
                row[price] = suggested_debit(row[cost])
    Snapshot.model_validate(result)  # includes the production bounds on credits, debit and cache
    return result


def preview(snapshot: dict) -> dict:
    candidate = proposal(snapshot)
    book = snapshot["pricing"]
    changes = []
    for group in ("plans", "models", "images"):
        initial, updated = (s["images"] if group == "images" else s["pricing"][group] for s in (snapshot, candidate))
        for before, after in zip(initial or [], updated or [], strict=True):
            for key, value in before.items():
                if after[key] != value:
                    changes.append({"group": group, "id": before["id"], "field": key, "before": value, "after": after[key]})
    automatic = [{"id": row["id"], "field": price} for row in candidate["images"] or []
                 for _, price in RATE_PAIRS if row[price] is None]
    return {"dry_run": True, "version": book["version"], "published": book["published"],
            "changes": changes, "automatic_image_fields": automatic, "image_settings_stored": snapshot["images"] is not None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-query", action="store_true", help="Print the read-only projection and exit.")
    args = parser.parse_args()
    if args.snapshot_query:
        print(SNAPSHOT_QUERY)
        return 0
    try:
        data = json.load(sys.stdin)
        print(json.dumps(preview(data), ensure_ascii=False, indent=2))
    except (ValueError, RecursionError):
        print("Invalid snapshot, mismatched plan prices or suggestion outside catalogue bounds.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
