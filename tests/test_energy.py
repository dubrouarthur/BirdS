"""L'heure verte (birds/harness/tools/opendata/energy.py): the éCO2mix client on a schema sample, its card (verdict,
mix, the 24 h curve, the estimated greener slot), its routing (catalogue entry, veto, hint parser, bench family), the
brief's « L'énergie aujourd'hui », the demo's honesty, the JS card's unit tests.

ODRÉ was unreachable from the development sandbox: ``tests/fixtures/eco2mix_national_tr_sample.json`` is a schema
sample (marked so), never shown as real results.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from birds.harness import Config, Context, catalog, opendata_route
from birds.harness import router as R
from birds.harness.cachepolicy import HOST_KIND, KINDS
from birds.harness.energy_intents import energy as intent
from birds.harness.energy_intents import veto, when_of
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import energy as E
from birds.harness.tools.opendata import http as odhttp
from birds.harness.tools.opendata.brief import energy_section
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_energy as B  # noqa: E402

FIX = json.loads((ROOT / "tests" / "fixtures" / "eco2mix_national_tr_sample.json").read_text(encoding="utf-8"))
ROWS = FIX["rows"]  # the export endpoint answers a plain JSON list
P = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 4, 11, 20, tzinfo=P)


def _ctx(data=ROWS, lang="fr", seen=None, now=NOW):
    def rec(u):
        if odhttp.host_of(u) == "odre.opendatasoft.com":
            if seen is not None:
                seen.append(u)
            return data
        return demo_widgets.recorded(u)

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    ctx.now = now
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["energy_now"](dict(args), ctx), ctx


def test_the_fixture_says_it_is_a_schema_sample_not_a_recording():
    assert "NOT A RECORDING" in FIX["_note"]
    assert not (ROOT / "birds" / "web" / "demo_data" / "energy.json").exists()


def test_one_odre_request_built_from_a_fixed_base_for_the_past_week():
    seen: list[str] = []
    _run({"when": "next"}, seen=seen)
    (u,) = seen
    assert u.startswith(E.API + "?")
    assert "taux_co2" in u and "2026-11-27" in u and "Europe%2FParis" in u
    assert "odre.opendatasoft.com" in odhttp.HOSTS


def test_the_cache_is_shared_and_lasts_fifteen_minutes():
    assert HOST_KIND["odre.opendatasoft.com"] == "energy"
    assert KINDS["energy"].ttl == 15 * 60


def test_the_card_shows_the_measure_the_verdict_the_mix_and_the_estimated_slot():
    text, ctx = _run({"when": "next"})
    w = ctx.step_info["widget"]
    assert w["type"] == "energy" and w["scope"] == "france" and w["when"] == "next"
    n = w["now"]
    assert n["co2"] == 33 and n["verdict"] == "usual" and n["at"] == "2026-12-04T10:30" and n["lag_min"] == 50
    assert (w["week"]["min"], w["week"]["max"]) == (18, 62)
    shares = sum(p["share"] for p in n["mix"]["parts"])
    assert abs(shares - 1) < 0.01 and n["mix"]["low_carbon_share"] > 0.9
    s = w["slot"]
    assert s["estimate"] and s["better"] and s["start"] == "2026-12-04T12:00" and s["end"] == "2026-12-04T14:00"
    assert s["co2"] < n["co2"] and s["vs_now_pct"] <= -10
    assert len(w["curve"]) >= 24 and all(p["t"] <= n["at"] for p in w["curve"])
    assert all(p["t"] > n["at"] for p in w["estimate"])
    assert w["source"]["label"] == "RTE éCO2mix · ODRÉ" and "Licence Ouverte" in w["license"]["label"]
    assert "33 g CO₂/kWh" in text and "ESTIMÉ" in text and "[1]" in text


def test_the_model_is_told_the_mix_is_the_grid_s_never_bird_s_and_to_add_no_figure():
    fr, _ = _run({"when": "next"})
    en, _ = _run({"when": "next"}, lang="en")
    assert "pas l'électricité de Bird" in fr and "sans chiffre ajouté" in fr and "pas une prévision de RTE" in fr
    assert "not Bird's own electricity" in en and "no added figure" in en and "not an RTE forecast" in en


@pytest.mark.parametrize("when,first,last", [("tonight", "2026-12-04T18:00", "2026-12-05T08:00"),
                                             ("today", "2026-12-04T12:00", "2026-12-05T00:00"),
                                             ("tomorrow", "2026-12-05T00:00", "2026-12-06T00:00"),
                                             ("next", "2026-12-04T12:00", "2026-12-05T12:00")])  # fmt: skip
def test_the_slot_is_looked_for_in_the_asked_window(when, first, last):
    a, b = E.window(when, NOW)
    assert (E._iso(a), E._iso(b)) == (first, last)
    w = E.card(ROWS, NOW, "fr", when)
    if w["slot"]:
        assert first <= w["slot"]["start"] and w["slot"]["end"] <= last


def test_tonight_asked_after_midnight_is_what_is_left_of_the_night():
    a, b = E.window("tonight", datetime(2026, 12, 4, 2, 10, tzinfo=P))
    assert (a.hour, b.hour, a.date() == b.date()) == (3, 8, True)


@pytest.mark.parametrize("rank,want", [(0.0, "green"), (0.33, "green"), (0.5, "usual"), (0.9, "higher"),
                                       (None, "unknown")])  # fmt: skip
def test_the_verdict_is_the_rank_among_the_week_s_hours(rank, want):
    assert E.verdict(rank) == want


def test_no_recent_point_says_so_and_shows_no_card():
    with pytest.raises(ToolError):
        _run({"when": "next"}, data=[])
    stale = NOW + timedelta(days=3)
    assert E.card(ROWS, stale, "fr") is None


def test_hostile_rows_are_skipped_not_trusted():
    rows = [dict(r) for r in ROWS]
    rows[-1] = {**rows[-1], "taux_co2": "<script>", "nucleaire": "NaN"}
    w = E.card(rows, NOW, "fr")
    assert w is not None and isinstance(w["now"]["co2"], int)


def test_another_host_is_refused():
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), "https://example.org/api/explore/v2.1/catalog/datasets/eco2mix-national-tr/exports/json")


def test_the_card_passes_the_server_s_widget_gate():
    assert "energy" in opendata_widgets.TYPES
    _, ctx = _run({"when": "next"})
    w = opendata_widgets.prepare(json.loads(json.dumps(ctx.step_info["widget"])), b"k" * 32)
    assert w["type"] == "energy"


def test_the_demo_never_invents_a_measure_it_did_not_record():
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang="fr")
    ctx.recorded = demo_widgets.recorded
    ctx.now = NOW
    with pytest.raises(ToolError):
        OPENDATA_TOOLS["energy_now"]({"when": "next"}, ctx)


def test_the_demo_sentence_is_written_from_the_card():
    _, ctx = _run({"when": "next"})
    w = ctx.step_info["widget"]
    text, titles = opendata_demo.answer("energy_now", [w], [], {}, "fr")
    assert "**33 g de CO₂ par kWh**" in text and "12 h" in text and "[1]" in text
    assert titles == {E.PAGE: E.SOURCE["label"]}
    en, _ = opendata_demo.answer("energy_now", [w], [], {}, "en")
    assert "33 g of CO₂ per kWh" in en and "12 pm" in en


# ---------------------------------------------------------------- the morning brief


def test_the_brief_section_shows_the_day_s_greener_slot():
    sec = energy_section(_ctx(now=datetime(2026, 12, 4, 7, 40, tzinfo=P)), datetime(2026, 12, 4, 7, 40, tzinfo=P),
                         "fr", {"cc": "FR", "region": "Auvergne-Rhône-Alpes"}, False)  # fmt: skip
    assert sec["ok"] and sec["slot"]["better"] and sec["slot"]["start"].startswith("2026-12-04")
    assert sec["source"]["label"].startswith("RTE éCO2mix") and len(sec["curve"]) <= 24


@pytest.mark.parametrize("place", [{"cc": "BE", "region": ""}, {"cc": "FR", "region": "La Réunion"},
                                   {"cc": "FR", "region": "Corse"}])  # fmt: skip
def test_the_brief_shows_no_energy_where_the_national_mix_is_not_the_grid_s(place):
    assert energy_section(_ctx(), NOW, "fr", place, False) == {"ok": False, "why": "country"}


def test_the_brief_says_unavailable_calmly():
    sec = energy_section(_ctx(data=[]), NOW, "fr", {"cc": "FR", "region": ""}, False)
    assert sec == {"ok": False, "why": "unavailable"}


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_examples():
    m = catalog.BY_NAME["energy_now"]
    assert m.family == "energy" and m.available and "energy_now" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- energy_now(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("energy_now", args)
        assert ok is not None and ok.get("when") in E.WHENS, why
        assert opendata_route.veto_reason(R.Call("energy_now", ok), words) == "", words


@pytest.mark.parametrize("q", ["la robe verte est-elle jolie ?", "je suis plein d'énergie ce matin",
                               "Bird consomme combien d'énergie ?", "prix de l'électricité en heures creuses",
                               "rédige un article sur le mix électrique français",
                               "combien rapportent des panneaux solaires ?"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert veto(q) or opendata_route.veto_reason(R.Call("energy_now", {"when": "next"}), q) != ""


@pytest.mark.parametrize("q,want", [("l'électricité est-elle verte en ce moment ?", "next"),
                                    ("quand lancer ma machine ce soir ?", "tonight"),
                                    ("quand lancer mon calcul demain pour une électricité bas carbone ?", "tomorrow"),
                                    ("is the French grid green right now?", "next")])  # fmt: skip
def test_the_hint_parser_reads_the_window(q, want):
    got = intent(q, "fr")
    assert got is not None and got.tool == "energy_now" and got.args["when"] == want
    assert when_of(q) == want


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.ENERGY_YES)
    assert not [q for q in B.ENERGY_NO if B.touched(q)]


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "energy_now" in OPENDATA_NAMES and json.loads(OPENDATA_EXAMPLES["energy_now"]) == {"when": "tonight"}
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "energy_now"]
    assert schema["function"]["parameters"]["required"] == ["when"]
    fr, en = OPENDATA_TEXT["energy_now"]
    assert "éCO2mix" in fr and "éCO2mix" in en


def test_energy_node_unit_tests():
    """tests/js/energy.test.mjs: strings parity, lines, copy, the card and the brief section under the tiny DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "energy.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
