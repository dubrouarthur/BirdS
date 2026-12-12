"""Air quality and pollens (birds/harness/tools/opendata/air.py): the client on real Open-Meteo answers, its card,
its error paths, its routing (catalogue entry, grounding, veto, hint parser), the demo's honesty, the JS card's
unit tests.

``tests/fixtures/openmeteo_air_*.json`` are real answers of air-quality-api.open-meteo.com recorded on 2026-12-09
(Lille, New York, Delhi: one request each, as the tool makes it; ``lyon_may`` is a past window, 11-14 May 2026, asked
with start_date / end_date, which has no ``current`` block: the pollen-season test takes its current hour from the
fixture's own hourly rows and says so).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from birds.harness import Config, Context, air_intents, catalog, guard, opendata_route, toolerrors
from birds.harness import router as R
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import air as A
from birds.harness.tools.opendata import http as odhttp
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_air as B  # noqa: E402

HOST = "air-quality-api.open-meteo.com"


def _fix(name: str) -> dict:
    return json.loads((ROOT / "tests" / "fixtures" / f"openmeteo_air_{name}.json").read_text(encoding="utf-8"))


LILLE, NEW_YORK, DELHI, LYON_MAY = _fix("lille"), _fix("newyork"), _fix("delhi"), _fix("lyon_may")
PLACE = {"name": "Lille", "region": "Hauts-de-France, France", "country_code": "fr", "lat": 50.63, "lon": 3.06}


def _ctx(answer=LILLE, lang="fr", seen=None):
    def rec(u):
        if odhttp.host_of(u) == HOST:
            if seen is not None:
                seen.append(u)
            return answer
        return demo_widgets.recorded(u)  # the geocoder's recorded answer for « Lille »

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["air_quality"](dict(args), ctx), ctx


# ---------------------------------------------------------------- the parser, on real answers


def test_the_fixtures_are_real_answers_with_the_fields_the_tool_asks_for():
    for d in (LILLE, NEW_YORK, DELHI):
        assert set(A.CURRENT.split(",")) <= set(d["current"]) and set(A.HOURLY.split(",")) <= set(d["hourly"])
        assert d["current_units"]["pm2_5"] == "μg/m³" and d["current_units"]["grass_pollen"] == "grains/m³"
        assert d["current_units"]["european_aqi"] == "EAQI" and len(d["hourly"]["time"]) == 96


def test_one_request_built_from_a_fixed_base_on_rounded_coordinates():
    seen: list[str] = []
    _run({"place": "Lille"}, seen=seen)
    (u,) = seen
    assert u.startswith(A.API + "?latitude=") and "timezone=auto" in u and "forecast_days=4" in u
    lat = u.split("latitude=")[1].split("&")[0]
    assert len(lat.split(".")[1]) == 2  # two decimals: a town, never the exact point
    assert HOST in odhttp.HOSTS and odhttp.life_of(u)  # cached (an hourly model), on the fixed host list


def test_the_card_says_the_index_its_band_in_words_and_the_pollutant_that_drives_it():
    w = A.card(PLACE, LILLE)
    assert w["type"] == "air" and w["v"] == 1 and w["at"] == "2026-12-09T17:00" and w["tz"] == "Europe/Paris"
    assert w["place"] == {"name": "Lille", "region": "Hauts-de-France, France", "country_code": "FR", "lat": 50.63,
                          "lon": 3.06}  # fmt: skip
    now = w["now"]
    assert (now["aqi"], now["band"], now["lead"]) == (30, "fair", "nitrogen_dioxide")
    assert [p["key"] for p in now["pollutants"]] == list(A.POLLUTANTS)
    assert now["pollutants"][0] == {"key": "pm2_5", "value": 6.1, "index": 22, "band": "fair"}
    assert w["unit"] == "µg/m³" and w["pollen_unit"] == "grains/m³"


def test_the_outlook_is_24_hours_from_now_and_a_line_per_day():
    w = A.card(PLACE, LILLE)
    assert len(w["hours"]) == 24 and w["hours"][0] == {"t": "2026-12-09T17:00", "aqi": 30, "band": "fair"}
    assert [d["d"] for d in w["days"]] == ["2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"]
    assert w["days"][1] == {"d": "2026-12-10", "min": 18, "max": 24, "band": "fair", "pollen": None}
    # « 21:30 » (Asia/Kolkata) sits in the hour that began at 21:00
    d = A.card(PLACE, DELHI)
    assert d["at"] == "2026-12-09T21:30" and d["hours"][0]["t"] == "2026-12-09T21:00"
    assert (d["now"]["aqi"], d["now"]["band"], d["now"]["lead"]) == (75, "poor", "pm2_5")


@pytest.mark.parametrize("index,want", [(0, "good"), (19.9, "good"), (20, "fair"), (39, "fair"), (40, "moderate"),
                                        (60, "poor"), (80, "very_poor"), (100, "extreme"), (350, "extreme"),
                                        (None, ""), (-1, ""), ("12", ""), (float("nan"), ""), (True, "")])  # fmt: skip
def test_the_bands_are_the_european_index_s(index, want):
    assert A.band(index) == want
    assert set(A.BAND_FR) == set(A.BAND_EN) == {b for _, b in A.BANDS}


def test_pollens_europe_only_said_and_zeros_out_of_season_said():
    assert A.card(PLACE, LILLE)["pollen"] == {"covered": True, "items": []}  # December: modelled, none
    assert A.card(PLACE, NEW_YORK)["pollen"] == {"covered": False, "items": []}  # outside Europe: null everywhere
    assert A.card(PLACE, DELHI)["pollen"]["covered"] is False
    text, _ = _run({"place": "Lille"}, answer=NEW_YORK)
    assert "Europe seulement" in text
    text, _ = _run({"place": "Lille"})
    assert "Aucun pollen modélisé" in text


def test_pollens_in_season_are_concentrations_never_a_risk_level():
    """The past window has no ``current`` block: the current hour is the fixture's own row of 12 May 2026, 14:00."""
    h = LYON_MAY["hourly"]
    i = h["time"].index("2026-05-12T14:00")
    cur = {"time": h["time"][i], "european_aqi": h["european_aqi"][i],
           **{f"{p}_pollen": h[f"{p}_pollen"][i] for p in A.POLLENS}}  # fmt: skip
    w = A.card(PLACE, {**LYON_MAY, "current": cur})
    items = w["pollen"]["items"]
    assert w["pollen"]["covered"] and items and items[0]["key"] == "grass"
    assert items[0]["peak"] >= items[0]["value"] >= 0 and set(items[0]) == {"key", "value", "peak"}
    assert any(d["pollen"] and d["pollen"]["key"] == "grass" for d in w["days"])
    assert w["now"]["pollutants"] == [] and w["now"]["lead"] == ""  # no concentration given: none shown


def test_the_card_is_small_and_passes_the_server_s_widget_gate():
    assert "air" in opendata_widgets.TYPES
    for d in (LILLE, NEW_YORK, DELHI):
        w = A.card(PLACE, d)
        assert len(json.dumps(w, ensure_ascii=False).encode()) <= 8000
        got = opendata_widgets.prepare(json.loads(json.dumps(w)), b"k" * 32)
        assert got["type"] == "air" and got["source"]["label"] == "Open-Meteo.com"
    w = A.card(PLACE, LILLE)
    assert w["license"]["label"] == "CC BY 4.0" and "CAMS" in w["provider"]["label"]


def test_a_broken_or_hostile_answer_shows_nothing_or_plain_capped_text():
    assert A.card(PLACE, {}) is None and A.card(PLACE, {"current": {}, "hourly": {}}) is None
    assert A.card(PLACE, {"error": True, "reason": "Latitude must be in range of -90 to 90°."}) is None
    assert A.card(PLACE, {**LILLE, "current": {**LILLE["current"], "european_aqi": None}}) is None
    assert A.card(PLACE, {**LILLE, "current": {**LILLE["current"], "time": "<script>"}}) is None
    bad = {**LILLE, "timezone": "<img src=x onerror=1>" * 20,
           "current": {**LILLE["current"], "pm2_5": "<b>9</b>", "pm10": float("inf"), "european_aqi_ozone": "x"}}
    w = A.card({**PLACE, "name": "<script>x</script>" * 30}, bad)
    assert "<" not in w["tz"] and len(w["tz"]) <= 40 and "<" not in w["place"]["name"] and len(w["place"]["name"]) <= 80
    assert [p["key"] for p in w["now"]["pollutants"]] == ["nitrogen_dioxide", "ozone"]
    assert w["now"]["pollutants"][1]["band"] == ""  # no sub-index: no band, never a guess


# ---------------------------------------------------------------- the tool: text for the model, error paths


def test_the_tool_text_holds_the_exact_facts_the_source_and_the_non_medical_note():
    text, ctx = _run({"place": "Lille"})
    assert ctx.step_info["widget"]["type"] == "air" and ctx.step_info["found"] == 1
    assert "indice européen 30" in text and "« moyen »" in text and "dioxyde d'azote" in text
    assert "pas une mesure de station ni un avis médical" in text and "n'ajoute aucun chiffre ni conseil de santé" in text
    assert ctx.sources == [A.PAGE]
    en, _ = _run({"place": "Lille"}, lang="en")
    assert "European index 30" in en and "'fair'" in en and "nor medical advice" in en


def test_no_index_an_unknown_place_and_an_empty_one_say_so_and_show_no_card():
    text, ctx = _run({"place": "Lille"}, answer={"current": {"time": "2026-12-09T17:00"}, "hourly": {}})
    assert "widget" not in ctx.step_info and "n'invente aucun chiffre" in text
    with pytest.raises(ToolError):
        _run({"place": " "})


class _Fetch:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, http, cfg, url, **kw):
        self.calls.append(url)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return 200, "application/json", json.dumps(a).encode(), {}


@pytest.fixture
def live_ctx(monkeypatch):
    from birds.harness import geo

    monkeypatch.setattr(geo.POLICY, "wait_turn", lambda host: None)
    monkeypatch.setattr(geo.POLICY, "sleep", lambda s: None)
    return Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None, geo_cache_dir=None),
                   http=object(), lang="fr")  # fmt: skip


@pytest.mark.parametrize("errors,calls,match", [
    ([ToolError("HTTP 429"), ToolError("HTTP 429")], 2, "busy"),
    ([ToolError("HTTP 503"), ToolError("HTTP 502")], 2, "HTTP 502"),
    ([ToolError("the service could not be reached (ReadTimeout)")], 1, "Timeout"),
    ([ToolError("HTTP 400")], 1, "HTTP 400"),
])  # fmt: skip
def test_a_429_a_5xx_and_a_timeout_end_in_a_calm_error_never_a_card(monkeypatch, live_ctx, errors, calls, match):
    f = _Fetch(errors)
    monkeypatch.setattr(guard, "fetch_bytes", f)
    with pytest.raises(ToolError, match=match) as e:
        A.fetch(live_ctx, 11.11 + calls, 22.22 + len(match))  # its own cache key
    assert len(f.calls) == calls
    for lang in ("fr", "en"):
        said = toolerrors.describe("air_quality", "error", str(e.value), lang)
        assert said and "Open-Meteo" in json.dumps(said, ensure_ascii=False)


def test_one_failed_try_is_retried_and_the_answer_cached(monkeypatch, live_ctx):
    f = _Fetch([ToolError("HTTP 503"), LILLE])
    monkeypatch.setattr(guard, "fetch_bytes", f)
    assert A.fetch(live_ctx, 50.6312, 3.0612)["current"]["european_aqi"] == 30
    assert A.fetch(live_ctx, 50.6349, 3.0649)["current"]["european_aqi"] == 30  # the same rounded point: no request
    assert len(f.calls) == 2


def test_another_host_is_refused():
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), "https://example.org/v1/air-quality?latitude=1&longitude=2")


def test_a_place_read_in_an_attached_file_is_never_looked_up():
    ctx = _ctx()
    ctx.attached, ctx.request = True, "résume ce document"
    with pytest.raises(ToolError, match="attached file"):
        OPENDATA_TOOLS["air_quality"]({"place": "Lille"}, ctx)


# ---------------------------------------------------------------- the demo: only what was recorded


def test_the_demo_shows_its_recording_and_never_invents_another_town():
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    ctx.recorded = demo_widgets.recorded
    OPENDATA_TOOLS["air_quality"]({"place": "Lille"}, ctx)
    w = ctx.step_info["widget"]
    assert w["type"] == "air" and w["place"]["name"] == "Lille"
    text, titles = opendata_demo.answer("air_quality", [w], [], {}, "fr")
    assert "**Lille**" in text and "indice européen" in text and "pas un avis médical" in text and "[1]" in text
    assert titles == {A.PAGE: A.SOURCE["label"]}
    en, _ = opendata_demo.answer("air_quality", [w], [], {}, "en")
    assert "European index" in en and "not medical advice" in en
    text, _ = opendata_demo.answer("air_quality", [], [], {}, "fr")
    assert "enregistrement de démonstration" in text
    ctx2 = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    ctx2.recorded = lambda u: None if odhttp.host_of(u) == HOST else demo_widgets.recorded(u)
    with pytest.raises(ToolError):  # a point that was not recorded: a failure, never another town's figures
        OPENDATA_TOOLS["air_quality"]({"place": "Lille"}, ctx2)


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["air_quality"]
    assert m.family == "air" and m.available and "air_quality" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- air_quality(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("air_quality", args)
        assert ok is not None, why
        call = R.Call("air_quality", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_place_the_user_did_not_name():
    assert opendata_route.ground(R.Call("air_quality", {"place": "Lyon"}), "qualité de l'air à Lille", "") != ""
    assert opendata_route.ground(R.Call("air_quality", {"place": "Lille"}), "qualité de l'air à lille ?", "") == ""


@pytest.mark.parametrize("q", ["qualité de l'air intérieur dans les bureaux à Paris", "billet Air France pour Lyon",
                               "que prendre contre l'allergie au pollen à Lyon ?", "ville la plus polluée de France",
                               "rédige un article sur la qualité de l'air à Lyon", "météo à Lyon demain",
                               "pollution de l'eau à Brest", "c'est quoi les PM2,5 ?"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert opendata_route.veto_reason(R.Call("air_quality", {"place": "Lyon"}), q) != ""


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.AIR_YES)
    assert not [q for q in B.AIR_NO if B.touched(q)]
    assert all(B.not_vetoed(it) for it in B.AIR_YES + B.AIR_ROUTER_YES)
    assert all(B.vetoed(q) for q in B.AIR_NO)
    assert not [q for q, _ in B.AIR_ROUTER_YES if B.touched(q)]  # router-only: the parser stays silent


@pytest.mark.parametrize(
    "q,want",
    [("qualité de l'air à La Rochelle ce week-end", "La Rochelle"), ("pollens à Nantes cette semaine", "Nantes"),
     ("air quality in Paris today", "Paris"), ("Grenoble : pic de pollution ?", "Grenoble"),
     ("qualité de l'air Lyon", "Lyon"), ("qualité de l'air chez moi", ""), ("air quality today", "")],
)  # fmt: skip
def test_the_place_is_read_from_the_words(q, want):
    assert air_intents.place_in(q) == want


def test_the_air_card_wins_over_the_weather_and_the_map_for_the_same_words():
    from birds.harness import intents, opendata_intents

    for q, lang in (("qualité de l'air à Paris demain", "fr"), ("air quality in Paris today", "en")):
        got = opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)
        assert got[0].tool == "air_quality" and got[0].args == {"place": "Paris"}
        assert [i.tool for i in got if i.args] == ["air_quality"]


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "air_quality" in OPENDATA_NAMES and json.loads(OPENDATA_EXAMPLES["air_quality"]) == {"place": "Lyon"}
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "air_quality"]
    assert schema["function"]["parameters"]["required"] == ["place"]
    fr, en = OPENDATA_TEXT["air_quality"]
    assert "Open-Meteo" in fr and "Open-Meteo" in en


def test_air_node_unit_tests():
    """tests/js/air.test.mjs: strings parity, bands in words, lines, copy, the card under the tiny DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "air.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]


@pytest.mark.parametrize("images_enabled", [False, True])
def test_air_quality_is_held_on_a_hosted_deployment_until_the_operator_opens_it(monkeypatch, images_enabled):
    from birds.harness import imagegen
    from birds.tools import PRODUCT_TOOL_NAMES
    from birds.web.server import harness_config
    from birds.web.settings import Settings

    monkeypatch.setattr(imagegen, "configured", lambda: images_enabled)
    assert Settings.from_env({}).air_quality is False
    held = harness_config(Settings.from_env({}))
    assert "air_quality" not in held["allowed_tools"] and "natural_risks" in held["allowed_tools"]
    opened = harness_config(Settings.from_env({"BIRD_AIR_QUALITY": "1"}))
    assert set(opened.get("allowed_tools", PRODUCT_TOOL_NAMES)) == set(held["allowed_tools"]) | {"air_quality"}
    if images_enabled:
        assert "allowed_tools" not in opened
    else:
        assert "generate_image" not in opened["allowed_tools"]
