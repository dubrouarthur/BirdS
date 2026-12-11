"""Bird 35B's energy figures, measured on its own endpoint (docs/measures/energy-35b-2026-12-10.md), and the rule that
a Bird 35B turn is never priced with Bird S 4B's figures: usage event, Consommation panel, footprint, API."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from birds.harness import meter, models
from birds.harness.config import Config
from birds.harness.llm import FakeClient
from birds.web import models_web
from birds.web import settings as st
from birds.web.backends import HarnessBackend
from birds.web.server import build_server_backend, create_app, harness_config
from birds.web.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
MEASURE = ROOT / "docs/measures/energy-35b-2026-12-10.json"
FOUR = (st.WH_PER_1K_OUT, st.WH_PER_1K_IN)


class _Tok:
    def apply_chat_template(self, messages, tools=None, **kw):
        return json.dumps({"messages": messages, "kw": {k: v for k, v in kw.items() if k != "tokenize"}})


def _sse(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


# ---------------------------------------------------------------- the figures and their derivation


def test_35b_figures_follow_from_the_measurement_and_the_sources():
    e = st.ENERGY_35B
    k = st.HOST_FACTOR * st.PUE_CENTRAL
    # central: GPU s per token x power x host x PUE / 3 600 (J -> Wh), per 1 000 tokens
    assert e["wh_per_1k_out"] == pytest.approx(e["gpu_s_per_1k_out"] * 220 * k / 3600, rel=0.03)
    assert e["wh_per_1k_in"] == pytest.approx(e["gpu_s_per_1k_in"] * 525 * k / 3600, rel=0.03)
    lo, hi = e["wh_per_1k_out_range"]
    assert lo == pytest.approx(0.64 * 300 * st.HOST_FACTOR * st.PUE_RANGE[0] / 3600, rel=0.03)
    assert hi == pytest.approx(4.37 * 300 * st.HOST_FACTOR * st.PUE_RANGE[1] / 3600, rel=0.03)
    assert lo < e["wh_per_1k_out"] < hi and e["wh_per_1k_in_range"][0] < e["wh_per_1k_in"] < e["wh_per_1k_in_range"][1]
    # Google: (0.14 accelerators + 0.06 host CPU/DRAM) / 0.14; idle machines (0.02) not attributed
    assert st.HOST_FACTOR == pytest.approx((0.14 + 0.06) / 0.14, abs=0.01)
    assert e["serving_overhead"] == st.SERVING_OVERHEAD == 1.64  # one boundary for both models
    assert all(s["url"].startswith("https://") for s in e["sources"]) and len(e["sources"]) >= 4


def test_the_recorded_measurement_supports_the_constants():
    """The raw /metrics deltas kept in the repository give the GPU times the constants use (network excluded)."""
    runs = json.loads(MEASURE.read_text(encoding="utf-8"))["runs"]
    rows = [x for r in runs for x in r["rows"]]
    clean = [x for x in rows if x["phase"] == "sequential" and not x["foreign"]]
    assert len(clean) >= 10
    step = [x["server"]["itl_s"] / x["server"]["itl_n"] for x in clean if x["out"] >= 256]
    alone = sum(step) / len(step)
    assert alone == pytest.approx(0.00437, rel=0.03)  # 4.37 ms per output token, one request alone
    tokens = sum(x["server"]["prompt_tokens"] - x["server"]["cached_tokens"] for x in clean)
    prefill = sum(x["server"]["prefill_s"] for x in clean) / tokens
    assert prefill * 1000 == pytest.approx(st.ENERGY_35B["gpu_s_per_1k_in"], rel=0.05)
    # network + the endpoint's router: client wall time minus the server's own e2e latency, never counted
    net = [x["wall_s"] - x["server"]["e2e_s"] for x in clean]
    assert all(0.05 < n < 0.5 for n in net)
    # two requests together (the endpoint's observed mean concurrency): ~2.8 ms of card time per output token
    two = next(x for x in rows if x["phase"] == "batch" and x["n"] == 2 and not x["foreign"])
    per = two["server"]["itl_s"] / two["server"]["itl_n"] / (two["server"]["generation_tokens"] / two["server"]["steps"])
    assert per * 1000 == pytest.approx(st.ENERGY_35B["gpu_s_per_1k_out"], rel=0.05)


def test_spec_fills_each_model_with_its_own_figures():
    four, big = models.spec("bird-s-4b").energy, models.spec("bird-35b").energy
    assert (four["wh_per_1k_out"], four["wh_per_1k_in"]) == FOUR
    assert (big["wh_per_1k_out"], big["wh_per_1k_in"]) == (0.28, 0.0058)
    assert big["sources"] != four["sources"] and big["measured"] == "2026-12-10"
    pub = models.energy_public(models.BIRD_35B)
    assert pub["status"] == "estimated" and pub["wh_per_1k_out_range"] == [0.083, 0.65]
    assert pub["gpu"].startswith("NVIDIA H200") and pub["active_params_b"] == 3.0


def test_energy_config_of_the_35b_never_carries_the_4b_figures_or_card():
    cfg = models.energy_config(models.BIRD_35B)
    assert (cfg["wh_per_1k_out"], cfg["wh_per_1k_in"]) == (0.28, 0.0058) != FOUR
    assert cfg["energy_model"] == "bird-35b" and cfg["serving_overhead"] == 1.64
    assert cfg["gpu_watts"] is None and cfg["wh_per_1k_tokens"] is None  # the 4B's L4 and calibration stay its own
    Config(workspace=".", **cfg)  # every key is a real Config field


# ---------------------------------------------------------------- every path a 35B turn can take


def test_extra_backend_of_the_35b_uses_its_figures():
    s = Settings.from_env({"BIRD_BASE_URL": "https://a.example.org", "BIRD_MODEL_35B_BASE_URL": "https://b.example.org"})
    cfg = models_web.build_extra(s, harness_config, lambda s: None)["bird-35b"].config
    assert (cfg["wh_per_1k_out"], cfg["wh_per_1k_in"], cfg["energy_model"]) == (0.28, 0.0058, "bird-35b")


def test_default_backend_serving_the_35b_uses_its_figures_not_the_4b():
    """BIRD_SERVED_MODEL=bird-35b (a Bird local installed with it): before 10/12/2026 its turns were priced with the
    4B's 0.10 / 0.006 Wh per 1 000 tokens."""
    s = Settings.from_env({"BIRD_BASE_URL": "https://a.example.org", "BIRD_SERVED_MODEL": "bird-35b"})
    b = build_server_backend(s)
    assert b.model_key == "bird-35b"
    assert (b.config["wh_per_1k_out"], b.config["energy_model"]) == (0.28, "bird-35b")
    four = build_server_backend(Settings.from_env({"BIRD_BASE_URL": "https://a.example.org"}))
    assert (four.config["wh_per_1k_out"], four.config["energy_model"]) == (FOUR[0], "bird-s-4b")


def _app_35b():
    s = Settings(rate_limit=0, model_choice=True)
    big_cfg = {**harness_config(s), **models.BIRD_35B.config(), **models.energy_config(models.BIRD_35B)}
    four = HarnessBackend(FakeClient(["Réponse du 4B."] * 4), _Tok(), model="bird-s-4b", config=harness_config(s))
    four.model_key = "bird-s-4b"
    big_llm = FakeClient(["Réponse du 35B, assez longue pour compter des jetons."] * 4)
    big_llm.model_spec = models.BIRD_35B
    big = HarnessBackend(big_llm, models.tokenizer_for(_Tok(), models.BIRD_35B), model="bird-35b", config=big_cfg)
    big.model_key = "bird-35b"
    app = create_app(s, server_backend=four)
    app.state.hosted.extra["bird-35b"] = big

    class _Up:
        value = "ready"

        def get(self):
            return self.value

        def note(self, v):
            self.value = v

    app.state.hosted.status["bird-35b"] = _Up()
    return app


def test_a_35b_turn_usage_event_carries_its_own_figures():
    app = _app_35b()
    with TestClient(app) as c:
        ev = _sse(c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}],
                                            "model": "bird-35b"}))  # fmt: skip
        health = c.get("/api/health").json()
    u = next(e for e in ev if e["type"] == "usage")
    assert u["model_id"] == "bird-35b" and u["energy_method"] == "tokens"
    b = u["energy_basis"]
    assert (b["wh_per_1k_out"], b["wh_per_1k_in"], b["model"]) == (0.28, 0.0058, "bird-35b")
    tin, tout = u["prompt_tokens"] - (u.get("cached_tokens") or 0), u["completion_tokens"]
    assert u["energy_wh"] == pytest.approx(tin / 1000 * 0.0058 + tout / 1000 * 0.28, abs=1e-6)
    assert b["low_wh"] < u["energy_wh"] < b["high_wh"] and b["serving_overhead"] == 1.64
    # its share of the card's busy time, from the measured GPU seconds per token: never the HTTP stream's time
    assert b["gpu_seconds"] == pytest.approx(tin / 1000 * 0.024 + tout / 1000 * 2.8, abs=1e-3)
    # the Consommation panel's list: the 35B's own figures and sources, the 4B keeps its own
    listed = {m["id"]: m["energy"] for m in health["models"]}
    assert listed["bird-35b"]["wh_per_1k_out"] == 0.28 and listed["bird-35b"]["measured"] == "2026-12-10"
    assert listed["bird-s-4b"]["wh_per_1k_out"] == FOUR[0] and "measured" not in listed["bird-s-4b"]


def test_a_4b_turn_keeps_the_4b_figures():
    app = _app_35b()
    with TestClient(app) as c:
        ev = _sse(c.post("/api/chat", json={"messages": [{"role": "user", "content": "Bonjour"}],
                                            "model": "bird-s-4b"}))  # fmt: skip
    u = next(e for e in ev if e["type"] == "usage")
    assert u["model_id"] == "bird-s-4b"
    assert (u["energy_basis"]["wh_per_1k_out"], u["energy_basis"]["model"]) == (FOUR[0], "bird-s-4b")
    assert u["energy_basis"]["gpu_seconds"] is None  # not measured on the 4B: the stream's time stays, labelled


# ---------------------------------------------------------------- the meter never counts network time as GPU time


def test_meter_gpu_share_and_power_time_label():
    u = [{"prompt_tokens": 10_000, "completion_tokens": 500, "cached_tokens": 4_000, "busy_seconds": 9.0}]
    base = {"wall_seconds": 30, "tool_calls": 2, "bytes_fetched": 0, "measured_wh": None}
    opts = meter.energy_options(Config(workspace=".", **models.energy_config(models.BIRD_35B)))
    rep = meter.report(u, **base, **opts)
    # 6 000 uncached input + 500 output tokens; the 4 000 cached ones skip prefill
    assert rep["energy_wh"] == pytest.approx(6 * 0.0058 + 0.5 * 0.28, abs=1e-6)
    assert rep["energy_basis"]["gpu_seconds"] == pytest.approx(6 * 0.024 + 0.5 * 2.8, abs=1e-3)  # not the 9 s
    assert "bird-35b figures" in rep["energy_source"]
    pt = meter.estimate_power_time(72.0, 9.0)
    assert "network and queue included" in pt["energy_source"] and pt["energy_source"].startswith("upper bound")


def test_measure_script_never_writes_the_endpoint_or_a_key():
    raw = MEASURE.read_text(encoding="utf-8")
    assert "endpoints.huggingface.cloud" not in raw and "Bearer" not in raw and "hf_" not in raw
