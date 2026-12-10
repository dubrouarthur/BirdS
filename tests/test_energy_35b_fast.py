"""Bird 35B Fast's energy figures, measured on its own endpoint (docs/measures/energy-35b-fast-2026-12-10.md): a Fast
turn is priced with its own figures, never Bird 35B's nor Bird S 4B's."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import pytest

from birds.harness import models
from birds.web import settings as st

ROOT = Path(__file__).resolve().parents[1]
MEASURE = ROOT / "docs/measures/energy-35b-fast-2026-12-10.json"


def test_fast_figures_follow_from_the_measurement_and_the_sources():
    e = st.ENERGY_35B_FAST
    k = st.HOST_FACTOR * st.PUE_CENTRAL
    # the H200's measured decode share of its TDP (220 / 700 W) applied to this card's 600 W
    assert e["wh_per_1k_out"] == pytest.approx(e["gpu_s_per_1k_out"] * 600 * 220 / 700 * k / 3600, rel=0.03)
    assert e["wh_per_1k_in"] == pytest.approx(e["gpu_s_per_1k_in"] * 450 * k / 3600, rel=0.03)
    for v, (lo, hi) in ((e["wh_per_1k_out"], e["wh_per_1k_out_range"]), (e["wh_per_1k_in"], e["wh_per_1k_in_range"])):
        assert lo < v < hi
    assert e["wh_per_1k_out_range"][1] == pytest.approx(5.63 * 600 * st.HOST_FACTOR * st.PUE_RANGE[1] / 3600, rel=0.03)
    assert e["serving_overhead"] == st.SERVING_OVERHEAD
    assert all(s["url"].startswith("https://") for s in e["sources"]) and len(e["sources"]) >= 4


def test_the_recorded_timings_support_the_constants():
    rows = json.loads(MEASURE.read_text(encoding="utf-8"))["requests"]
    assert len(rows) >= 6 and all(r["cache_n"] == 0 for r in rows)
    decode = statistics.median(r["predicted_per_token_ms"] for r in rows if r["predicted_n"] > 50)
    assert decode == pytest.approx(st.ENERGY_35B_FAST["gpu_s_per_1k_out"], rel=0.03)
    long = [r["prompt_per_token_ms"] for r in rows if r["prompt_n"] > 1000]
    assert statistics.mean(long) == pytest.approx(st.ENERGY_35B_FAST["gpu_s_per_1k_in"], rel=0.05)


def test_a_fast_turn_carries_its_own_figures():
    fast, big, four = (models.spec(k).energy for k in ("bird-35b-fast", "bird-35b", "bird-s-4b"))
    assert (fast["wh_per_1k_out"], fast["wh_per_1k_in"]) == (0.46, 0.023)
    assert fast["sources"] != big["sources"] and fast["wh_per_1k_out"] not in (big["wh_per_1k_out"], four["wh_per_1k_out"])
    cfg = models.energy_config(models.BIRD_35B_FAST)
    assert cfg["energy_model"] == "bird-35b-fast" and cfg["wh_per_1k_out"] == 0.46
    pub = models.energy_public(models.BIRD_35B_FAST)
    assert pub["status"] != "none" and pub["wh_per_1k_out"] == 0.46
