"""Energy labels of a French commune or postcode (birds/harness/tools/opendata/dpe.py): the client on real ADEME
aggregates, its card, privacy (an aggregate only, never an address, nothing under the minimum count), its error
paths, its routing (catalogue entry, grounding, veto, hint parser), the demo's honesty, the JS card's unit tests.

``tests/fixtures/ademe_dpe_*.json`` are real answers of data.ademe.fr/data-fair/api/v1/datasets/dpe03existant
recorded on 2026-12-09: ``values_agg`` on ``etiquette_dpe`` and ``simple_metrics_agg`` for Roubaix (INSEE 59512),
Lille, the arrondissements of Paris, the postcodes 75011 and 48000, a commune with 3 diagnostics (48031), one with 33
(48004) and an unknown code. The commune is found with the demo's real recording of geo.api.gouv.fr (Roubaix).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

from birds.harness import Config, Context, catalog, dpe_intents, opendata_route, toolerrors
from birds.harness import router as R
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import dpe as D
from birds.harness.tools.opendata import http as odhttp
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_dpe as B  # noqa: E402

HOST = "data.ademe.fr"
TODAY = date(2026, 12, 9)
CODES = {"59512": "roubaix", "75011": "75011", "48000": "48000", "48031": "48031", "48004": "48004", "99999": "none"}


def _fix(kind: str, name: str) -> dict:
    return json.loads((ROOT / "tests" / "fixtures" / f"ademe_dpe_{kind}_{name}.json").read_text(encoding="utf-8"))


def _ctx(lang="fr", seen=None, answer=None):
    def rec(u):
        if odhttp.host_of(u) == HOST:
            if seen is not None:
                seen.append(u)
            if answer is not None:
                return answer(u)
            name = next(v for k, v in CODES.items() if k in u)
            return _fix("names" if "nom_commune_ban" in u else "labels" if "values_agg" in u else "metrics", name)
        return demo_widgets.recorded(u)  # geo.api.gouv.fr (Roubaix), recorded

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    ctx.today = TODAY
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["energy_label"](dict(args), ctx), ctx


ROUBAIX = {"kind": "commune", "label": "Roubaix", "insee": "59512", "postcode": ""}

# ---------------------------------------------------------------- the card, on real aggregates


def test_the_fixtures_are_real_aggregates_with_the_shape_the_tool_reads():
    labels, metrics = _fix("labels", "roubaix"), _fix("metrics", "roubaix")
    assert labels["total"] == 27985 and {a["value"] for a in labels["aggs"]} == set("ABCDEFG")
    assert sum(a["total"] for a in labels["aggs"]) == labels["total"]
    m = metrics["metrics"]
    assert set(m) == {"conso_5_usages_par_m2_ep", "emission_ges_5_usages_par_m2", "date_etablissement_dpe"}
    assert any(p["key"] == 50 for p in m["conso_5_usages_par_m2_ep"]["percentiles"])
    assert _fix("labels", "none")["total"] == 0 and _fix("labels", "none")["aggs"] == []


def test_the_card_holds_the_seven_labels_their_shares_the_sieves_and_the_medians():
    w = D.card(ROUBAIX, _fix("labels", "roubaix"), _fix("metrics", "roubaix"), TODAY)
    assert w["type"] == "dpe" and w["total"] == 27985 and not w["small"]
    assert [r["k"] for r in w["labels"]] == list("ABCDEFG")
    by = {r["k"]: r for r in w["labels"]}
    assert by["C"] == {"k": "C", "n": 11809, "pct": 42.2} and by["A"]["n"] == 61 and w["top"] == "C"
    assert sum(r["n"] for r in w["labels"]) == w["total"] and abs(sum(r["pct"] for r in w["labels"]) - 100) < 0.5
    assert w["sieves"] == {"n": 1296 + 589, "pct": 6.7}
    assert isinstance(w["median"]["conso"], int) and 100 < w["median"]["conso"] < 300  # ADEME's approximate median, whole
    assert isinstance(w["median"]["ges"], int) and 5 < w["median"]["ges"] < 60
    assert w["period"]["from"] == "2021-07-01" and w["period"]["to"].startswith("2026-")
    assert w["source"]["url"] == D.PAGE and "Licence Ouverte" in w["license"]["label"] and w["asof"] == "2026-12-09"
    assert len(json.dumps(w, ensure_ascii=False).encode()) < 1500
    got = opendata_widgets.prepare(json.loads(json.dumps(w)), b"k" * 32)  # the server's widget gate
    assert got["type"] == "dpe" and got["labels"] == w["labels"]


def test_under_the_minimum_count_the_card_gives_no_figure_at_all():
    labels = _fix("labels", "48031")
    assert 0 < labels["total"] < D.MIN_TOTAL == 30
    w = D.card({"kind": "commune", "label": "X", "insee": "48031", "postcode": ""}, labels, {}, TODAY)
    assert w["small"] is True and w["total"] is None and w["min_total"] == 30
    assert not {"labels", "top", "sieves", "median", "period"} & set(w)  # not even the count of a handful of dwellings
    assert opendata_widgets.prepare(json.loads(json.dumps(w)), b"k" * 32)["small"] is True
    just = D.card({"kind": "commune", "label": "Y", "insee": "48004", "postcode": ""}, _fix("labels", "48004"), _fix("metrics", "48004"), TODAY)
    assert just["small"] is False and just["total"] == 33


def test_a_small_place_is_never_asked_for_its_medians():
    seen: list[str] = []
    text, ctx = _run({"place": "48031"}, seen=seen)
    assert len(seen) == 1 and "values_agg" in seen[0] and "simple_metrics_agg" not in "".join(seen)
    w = ctx.step_info["widget"]
    assert w["small"] and ctx.step_info["found"] == 0 and "Moins de 30" in text and "aucun chiffre" in text
    assert not any(ch.isdigit() for ch in text.replace("30", "").replace("48031", "").replace("[1]", ""))


def test_a_broken_or_hostile_answer_shows_nothing_or_plain_capped_text():
    assert D.card(ROUBAIX, None, {}, TODAY) is None and D.card(ROUBAIX, {"aggs": "x"}, {}, TODAY) is None
    bad = {"total": 99, "aggs": [{"value": "<img src=x>", "total": 50}, {"value": "c", "total": 40}, {"value": "D", "total": True},
                                 {"value": "E", "total": -4}, "x", {"value": "B", "total": "9"}]}  # fmt: skip
    w = D.card({**ROUBAIX, "label": "<b>Rou</b>" + "x" * 200}, bad, {"metrics": {"conso_5_usages_par_m2_ep": {"percentiles": [{"key": 50, "value": "NaN"}]}}}, TODAY)
    assert w["total"] == 40 and {r["k"]: r["n"] for r in w["labels"]}["C"] == 40 and w["median"] == {"conso": None, "ges": None}
    assert len(w["place"]["label"]) <= 80 and w["period"] == {"from": "", "to": ""}


# ---------------------------------------------------------------- the requests: aggregates only


def test_a_commune_is_asked_by_its_insee_code_in_two_aggregate_requests():
    seen: list[str] = []
    text, ctx = _run({"place": "Roubaix"}, seen=seen)
    assert len(seen) == 2 and all(u.startswith(f"{D.API}/") for u in seen)
    assert "values_agg?field=etiquette_dpe&size=0" in seen[0] and "code_insee_ban_eq=59512" in seen[0]
    assert "simple_metrics_agg" in seen[1] and "code_insee_ban_eq=59512" in seen[1]
    assert not any("/lines" in u or "adresse" in u or "&q=" in u or "?q=" in u for u in seen)  # never a line of the dataset, never an address
    w = ctx.step_info["widget"]
    assert w["place"]["label"] == "Roubaix" and ctx.step_info["found"] == 27985 and ctx.step_info["label"] == "ADEME"
    text = text.replace("\u202f", " ")
    assert "27 985" in text and "C" in text and "6,7" in text and "[1]" in text and "pas tout le parc" in text
    assert "Ne donne jamais le DPE d'une adresse" in text and ctx.sources == [D.PAGE]


def test_a_postcode_is_asked_as_it_is_and_names_its_communes_without_the_geocoder():
    seen: list[str] = []
    text, ctx = _run({"place": "75011"}, seen=seen, lang="en")
    assert len(seen) == 3 and all("code_postal_ban_eq=75011" in u for u in seen) and "nom_commune_ban" in seen[2]
    w = ctx.step_info["widget"]
    assert w["place"]["kind"] == "postcode" and w["place"]["communes"] == ["Paris"] and w["place"]["more"] == 0
    assert "postcode 75011 (Paris)" in text and "not the whole housing stock" in text
    _, ctx = _run({"place": "48000"})
    p = ctx.step_info["widget"]["place"]
    assert p["communes"][0] == "Mende" and len(p["communes"]) == 3 and p["more"] > 0


def test_paris_lyon_and_marseille_are_asked_by_their_arrondissements():
    flt = D.scope_filter({"kind": "commune", "insee": "75056", "postcode": ""})
    assert flt == {"code_insee_ban_in": ",".join(str(c) for c in range(75101, 75121))}
    assert len(D.scope_filter({"kind": "commune", "insee": "69123", "postcode": ""})["code_insee_ban_in"].split(",")) == 9
    assert len(D.scope_filter({"kind": "commune", "insee": "13055", "postcode": ""})["code_insee_ban_in"].split(",")) == 16
    assert D.scope_filter(ROUBAIX) == {"code_insee_ban_eq": "59512"}
    w = D.card({"kind": "commune", "label": "Paris", "insee": "75056", "postcode": ""}, _fix("labels", "paris"), _fix("metrics", "paris"), TODAY)
    assert w["total"] > 500_000  # the 419 lines filed under 75056 alone would be a false picture


@pytest.mark.parametrize("place", ["12 rue de la Paix 75002 Paris", "20 avenue de Ségur 75007 Paris", "3 bis chemin des Vignes, Roubaix"])
def test_an_address_is_refused_before_any_request(place):
    seen: list[str] = []
    ctx = _ctx(seen=seen)
    ctx.recorded = lambda u: seen.append(u)  # any request at all would be recorded here
    text = OPENDATA_TOOLS["energy_label"]({"place": place}, ctx)
    assert seen == [] and "widget" not in ctx.step_info and ctx.step_info["found"] == 0
    assert "jamais le DPE d'un logement précis" in text and "aucune étiquette" in text


def test_no_diagnostic_an_unknown_commune_and_an_empty_place_say_so_and_show_no_card():
    text, ctx = _run({"place": "99999"})
    assert "aucun diagnostic" in text and "widget" not in ctx.step_info and "n'invente aucun chiffre" in text
    text, ctx = _run({"place": "Zzyzxville"}, answer=lambda u: pytest.fail("no request for an unknown commune"))
    assert "Aucune commune française" in text and "widget" not in ctx.step_info
    with pytest.raises(ToolError):
        _run({"place": " "})


def test_a_failure_is_a_calm_error_never_a_card_and_another_host_is_refused():
    with pytest.raises(ToolError):  # the service not recorded / down: never « no diagnostic »
        _run({"place": "Roubaix"}, answer=lambda u: None)
    assert "data.ademe.fr" in odhttp.HOSTS and "ADEME" in json.dumps(vars(toolerrors), default=str, ensure_ascii=False)
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), "https://data.ademe.fr.evil.example/data-fair/api/v1/datasets/dpe03existant/values_agg")
    from birds.harness import outbound

    assert ("data.ademe.fr", "opendata") in outbound._SUFFIXES  # counted with the other open-data hosts


def test_a_place_read_in_an_attached_file_is_never_looked_up():
    ctx = _ctx()
    ctx.attached, ctx.request = True, "résume ce document"
    with pytest.raises(ToolError):
        OPENDATA_TOOLS["energy_label"]({"place": "Roubaix"}, ctx)
    ctx.request = "étiquettes énergie à Roubaix"
    assert "27\u202f985" in OPENDATA_TOOLS["energy_label"]({"place": "Roubaix"}, ctx)


# ---------------------------------------------------------------- the demo


def test_the_demo_shows_its_recordings_and_never_invents_another_place():
    def run(place, lang="fr"):
        ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
        ctx.recorded = demo_widgets.recorded
        OPENDATA_TOOLS["energy_label"]({"place": place}, ctx)
        return ctx.step_info.get("widget")

    town, code = run("Roubaix"), run("75011")
    assert town["total"] == 27985 and code["place"]["communes"] == ["Paris"]
    text, titles = opendata_demo.answer("energy_label", [town], [], {}, "fr")
    assert "**Roubaix**" in text and "27 985" in text and "**C**" in text and "pas tout le parc" in text and "[1]" in text
    assert titles == {D.PAGE: D.SOURCE["label"]}
    en, _ = opendata_demo.answer("energy_label", [code], [], {}, "en")
    assert "postcode **75011**" in en and "not the whole housing stock" in en
    small = D.card({"kind": "commune", "label": "X", "insee": "48031", "postcode": ""}, _fix("labels", "48031"), {}, TODAY)
    assert "moins de 30" in opendata_demo.answer("energy_label", [small], [], {}, "fr")[0]
    assert "enregistrement de démonstration" in opendata_demo.answer("energy_label", [], [], {}, "fr")[0]
    with pytest.raises(ToolError):  # a commune that was not recorded: a failure, never invented figures
        run("59000")


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["energy_label"]
    assert m.family == "dpe" and m.available and "energy_label" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- energy_label(" in catalog.text(lang)
    for words, args in m.examples:
        ok, why = catalog.check_args("energy_label", args)
        assert ok is not None, why
        call = R.Call("energy_label", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_place_the_user_did_not_name():
    assert opendata_route.ground(R.Call("energy_label", {"place": "Lyon"}), "étiquettes DPE à Marseille", "") != ""
    assert opendata_route.ground(R.Call("energy_label", {"place": "75012"}), "étiquettes énergie dans le 75011", "") != ""
    assert opendata_route.ground(R.Call("energy_label", {"place": "marseille"}), "étiquettes DPE à Marseille", "") == ""


@pytest.mark.parametrize("q", ["DPE du 12 rue de la Paix 75002 Paris", "mon DPE est F, puis-je louer ?", "retrouve le DPE 2159E0123456A",
                               "combien coûte un DPE ?", "étiquette énergie d'un frigo", "EPC ratings in London",
                               "analyse ce CSV de DPE et fais un graphique par étiquette", "météo à Lille demain"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert opendata_route.veto_reason(R.Call("energy_label", {"place": "Lille"}), q) != ""


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.DPE_YES)
    assert not [q for q in B.DPE_NO if B.touched(q)]
    assert all(B.not_vetoed(it) for it in B.DPE_YES + B.DPE_ROUTER_YES)
    assert all(B.vetoed(q) for q in B.DPE_NO)
    assert not [q for q, _ in B.DPE_ROUTER_YES if B.touched(q)]  # router-only: the parser stays silent


def test_native_asks_never_start_a_file_job_of_bird_runner():
    import bench_filejob

    assert not [q for q, _ in B.DPE_YES + B.DPE_ROUTER_YES if bench_filejob.touched(q)]


@pytest.mark.parametrize(
    "q,want",
    [("étiquettes DPE à Nîmes", "Nîmes"), ("passoires énergétiques dans le 13001", "13001"), ("DPE moyen à Roubaix", "Roubaix"),
     ("energy labels in Roubaix", "Roubaix"), ("DPE du 12 rue de la Paix 75002 Paris", ""), ("combien coûte un DPE ?", "")],
)  # fmt: skip
def test_the_place_is_read_from_the_words(q, want):
    assert dpe_intents.place_in(q) == want


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "energy_label" in OPENDATA_NAMES and "place" in json.loads(OPENDATA_EXAMPLES["energy_label"])
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "energy_label"]
    assert schema["function"]["parameters"]["required"] == ["place"]
    fr, en = OPENDATA_TEXT["energy_label"]
    assert "ADEME" in fr and "ADEME" in en and "dpe" in opendata_widgets.TYPES


def test_dpe_node_unit_tests():
    """tests/js/dpe.test.mjs: strings parity, the bars in text and colour, the small state, copy, the card's DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "dpe.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
