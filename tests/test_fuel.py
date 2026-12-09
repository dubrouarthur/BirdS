"""fuel_prices: the cheapest stations for one fuel near a French commune, postcode or address, from the government's
open data « Prix des carburants en France, flux instantané » (birds/harness/tools/opendata/fuel.py).

NOT recorded answers: tests/fixtures/fuel_gazole_sample.json is a hand-written sample in the dataset's published
shape (scripts/opendata_samples.py; the session that wrote the tool had no route to data.economie.gouv.fr). What is
tested here is what the tool does with that shape: the ranking, the day each price was declared, the old prices said
in words, the stations that stopped declaring left out, the request built from fixed parts only, the honest demo
(its sample says it is one), the routing hints and vetoes. No network: the dataset answers through ``ctx.recorded``.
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
from urllib.parse import parse_qs, urlsplit

import pytest

from birds.harness import Config, Context, catalog, fuel_intents, opendata_route, toolerrors
from birds.harness import router as R
from birds.harness.guard import Blocked, ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS
from birds.harness.tools.opendata import fuel as F
from birds.harness.tools.opendata import http as odhttp
from birds.web import demo_widgets, opendata_demo, opendata_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bench_fuel as B  # noqa: E402

HOST = "data.economie.gouv.fr"
TODAY = date(2026, 12, 9)
SAMPLE = json.loads((ROOT / "tests" / "fixtures" / "fuel_gazole_sample.json").read_text(encoding="utf-8"))
ROUBAIX = {"kind": "commune", "label": "Roubaix", "postcode": "", "lat": 50.689, "lon": 3.184}
EMPTY = {"total_count": 0, "results": []}


def _ctx(lang="fr", seen=None, answer=None):
    def rec(u):
        if odhttp.host_of(u) == HOST:
            if seen is not None:
                seen.append(u)
            return answer(u) if answer is not None else SAMPLE
        return demo_widgets.recorded(u)  # geo.api.gouv.fr (Roubaix), recorded

    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang)
    ctx.recorded = rec
    ctx.today = TODAY
    return ctx


def _run(args, **kw):
    ctx = _ctx(**kw)
    return OPENDATA_TOOLS["fuel_prices"](dict(args), ctx), ctx


def _where(u: str) -> str:
    return parse_qs(urlsplit(u).query)["where"][0]


# ---------------------------------------------------------------- the card, on the dataset's shape


def test_the_fixture_is_a_labelled_sample_in_the_shape_the_tool_reads():
    assert "hand-written" in SAMPLE["bird_fixture_note"] and "not a recorded answer" in SAMPLE["bird_fixture_note"]
    assert SAMPLE["total_count"] == len(SAMPLE["results"]) == 7
    for r in SAMPLE["results"]:
        assert {"id", "adresse", "ville", "cp", "geom", "gazole_prix", "gazole_maj"} <= set(r)
        assert isinstance(r["gazole_prix"], float) and r["gazole_maj"].endswith("+00:00")


def test_the_card_ranks_by_price_with_the_day_each_price_was_declared():
    w = F.card(ROUBAIX, "gazole", SAMPLE, TODAY, radius=10)
    assert w["type"] == "fuel" and w["fuel"] == {"key": "gazole", "label": "Gazole"} and w["radius_km"] == 10
    assert w["total"] == 7 and w["ranked"] == 6 and w["stale"] == 1 and len(w["stations"]) == F.SHOWN == 5
    assert [s["price"] for s in w["stations"]] == sorted(s["price"] for s in w["stations"])
    first = w["stations"][0]
    assert first == {"id": "99000001", "address": "1 avenue de l'Exemple", "city": "Roubaix", "postcode": "59100", "price": 1.629,
                     "updated": "2026-12-09", "age_days": 0, "old": False, "distance_km": first["distance_km"], "auto24": True}  # fmt: skip
    assert 0 < first["distance_km"] < 2
    assert w["source"] == F.SOURCE and w["license"] == F.LICENSE and w["official"] == F.OFFICIAL and w["asof"] == "2026-12-09"
    assert w["sample"] is False and w["assumed"] is False  # a fixture note is not the demo's sample flag


def test_an_old_price_is_flagged_and_a_station_that_stopped_declaring_is_never_the_cheapest():
    w = F.card(ROUBAIX, "gazole", SAMPLE, TODAY, radius=10)
    # the lowest price of the table (1.599) was declared on 15 October: counted, said, never ranked
    assert min(r["gazole_prix"] for r in SAMPLE["results"]) == 1.599 and all(s["price"] != 1.599 for s in w["stations"])
    old = [s for s in w["stations"] if s["old"]]
    assert [(s["updated"], s["age_days"]) for s in old] == [("2026-12-02", 7)]
    assert all(s["age_days"] <= F.OLD_DAYS for s in w["stations"] if not s["old"])
    assert "TOURCOING" not in json.dumps(w) and any(s["city"] == "Tourcoing" for s in w["stations"])


def test_a_broken_or_hostile_answer_shows_nothing_or_plain_capped_text():
    assert F.card(ROUBAIX, "gazole", None, TODAY) is None and F.card(ROUBAIX, "gazole", {"results": "x"}, TODAY) is None
    assert F.card(ROUBAIX, "kerosene", SAMPLE, TODAY) is None
    ok = {"id": 1, "adresse": "<img src=x>" + "a" * 200, "ville": "X", "cp": "591001", "gazole_prix": "1,70",
          "gazole_maj": "2026-12-09T08:00:00+00:00", "latitude": "5069410", "longitude": "319001"}  # fmt: skip
    bad = {"total_count": True, "results": [
        ok, dict(ok), "x", None,  # a duplicate id, rows that are not records
        {**ok, "id": 2, "gazole_prix": True}, {**ok, "id": 3, "gazole_prix": "NaN"}, {**ok, "id": 4, "gazole_prix": 17.0},
        {**ok, "id": 5, "gazole_prix": 0.0}, {**ok, "id": 6, "gazole_maj": "hier"}, {**ok, "id": 7, "gazole_maj": None},
        {**ok, "id": 8, "gazole_prix": 1.5, "latitude": None, "geom": "x"}]}  # fmt: skip
    w = F.card({**ROUBAIX, "label": "<b>R</b>" + "x" * 300}, "gazole", bad, TODAY, radius=10)
    assert [(s["id"], s["price"]) for s in w["stations"]] == [("8", 1.5), ("1", 1.7)] and w["stale"] == 2
    assert w["stations"][0]["distance_km"] is None  # no point: no distance, never a zero
    assert 0 < w["stations"][1]["distance_km"] < 2  # latitude / longitude in 1e-5 degrees when geom is absent
    assert len(w["stations"][1]["address"]) <= 90 and w["stations"][1]["postcode"] == "59100"
    assert len(w["place"]["label"]) <= 120 and w["total"] == len(bad["results"])


def test_the_fuel_is_read_from_its_usual_names():
    for words, key in [("gazole", "gazole"), ("Diesel", "gazole"), ("gasoil", "gazole"), ("SP95-E10", "e10"), ("sp95 e10", "e10"),
                       ("E10", "e10"), ("SP95", "sp95"), ("sans plomb 95", "sp95"), ("SP98", "sp98"), ("sans-plomb 98", "sp98"),
                       ("E85", "e85"), ("superéthanol", "e85"), ("GPL", "gplc"), ("LPG", "gplc"), ("essence", "e10"),
                       ("petrol", "e10"), ("", ""), ("hydrogène", ""), (None, "")]:  # fmt: skip
        assert F.fuel_key(words) == key, words


# ---------------------------------------------------------------- the requests: fixed parts only


def test_a_commune_is_asked_in_one_request_around_its_centre_cheapest_first():
    seen: list[str] = []
    text, ctx = _run({"place": "Roubaix", "fuel": "gazole"}, seen=seen)
    assert len(seen) == 1 and seen[0].startswith(F.API + "?")
    q = parse_qs(urlsplit(seen[0]).query)
    assert q["where"] == ["distance(geom, geom'POINT(3.184 50.689)', 10km) and gazole_prix is not null"]
    assert q["order_by"] == ["gazole_prix"] and q["limit"] == [str(F.LIMIT)] and "gazole_maj" in q["select"][0]
    w = ctx.step_info["widget"]
    assert w["place"]["label"] == "Roubaix" and w["fuel"]["key"] == "gazole" and not w["assumed"]
    assert "1,629 €/L" in text and "prix déclaré le 2026-12-09" in text and "prix ancien : déclaré il y a 7 jours" in text
    assert "1 station écartée du classement" in text and "ni l'enseigne ni le nom" in text and "n'en invente aucun" in text
    assert "[1]" in text and ctx.sources and F.PAGE in json.dumps(ctx.sources)


def test_a_postcode_is_asked_as_it_is_without_the_geocoder():
    seen: list[str] = []
    text, ctx = _run({"place": "59100", "fuel": "SP98"}, seen=seen, answer=lambda u: {"total_count": 1, "results": [
        {"id": 5, "adresse": "1 rue A", "ville": "ROUBAIX", "cp": "59100", "sp98_prix": 1.8, "sp98_maj": "2026-12-09T07:00:00+00:00"}]})  # fmt: skip
    assert len(seen) == 1 and _where(seen[0]) == 'cp="59100" and sp98_prix is not null'
    w = ctx.step_info["widget"]
    assert w["place"] == {"kind": "postcode", "label": "59100", "postcode": "59100"} and w["radius_km"] is None
    assert w["stations"][0]["distance_km"] is None and "le code postal 59100" in text and "1,800 €/L" in text


def test_an_address_leaves_for_the_dataset_as_a_point_rounded_to_about_100_m_and_never_as_words():
    place = {"kind": "address", "label": "12 Rue de la République 69002 Lyon", "postcode": "", "lat": 45.76412, "lon": 4.83571}
    u = F.query_url(place, "e10")
    assert _where(u) == "distance(geom, geom'POINT(4.836 45.764)', 10km) and e10_prix is not null"
    assert "publique" not in u and "Lyon" not in u
    assert "within_distance(geom" in _where(F.query_url(place, "e10", 25, "within_distance")) and "25km" in F.query_url(place, "e10", 25)


def test_no_fuel_named_shows_gazole_and_says_it_was_assumed():
    text, ctx = _run({"place": "Roubaix"})
    assert ctx.step_info["widget"]["assumed"] is True and ctx.step_info["widget"]["fuel"]["key"] == F.DEFAULT_FUEL == "gazole"
    assert "n'a pas nommé de carburant" in text
    en, ctx = _run({"place": "Roubaix", "fuel": "diesel"}, lang="en")
    assert en.startswith("Diesel (gazole) prices declared by the stations within 10 km around Roubaix")
    assert "€1.629/L" in en and "old price: declared 7 days ago" in en and "The user named no fuel" not in en


def test_an_empty_circle_is_asked_once_wider_and_never_further():
    seen: list[str] = []
    text, ctx = _run({"place": "Roubaix", "fuel": "e85"}, seen=seen, answer=lambda u: EMPTY)
    assert [("10km" in _where(u), "25km" in _where(u)) for u in seen] == [(True, False), (False, True)]
    assert "widget" not in ctx.step_info and "aucune station ne déclare ce carburant" in text and "n'invente aucun prix" in text
    assert F.OFFICIAL in text
    seen.clear()
    text, ctx = _run({"place": "Roubaix"}, seen=seen, answer=lambda u: EMPTY if "10km" in u else SAMPLE)
    assert len(seen) == 2 and ctx.step_info["widget"]["radius_km"] == 25 and "25 km autour de Roubaix" in text


def test_only_stale_prices_show_no_card_and_say_why():
    stale = {"total_count": 1, "results": [SAMPLE["results"][0]]}  # declared on 15 October
    text, ctx = _run({"place": "Roubaix"}, answer=lambda u: stale)
    assert "widget" not in ctx.step_info and "1 station n'a déclaré aucun prix depuis plus de 30 jours" in text


def test_the_other_spelling_of_the_circle_is_tried_on_http_400_only():
    seen: list[str] = []

    def answer(u):
        if "within_distance" not in u:
            raise ToolError("HTTP 400 Bad Request")
        return SAMPLE

    _, ctx = _run({"place": "Roubaix"}, seen=seen, answer=answer)
    assert len(seen) == 2 and _where(seen[1]).startswith("within_distance(geom, geom'POINT(3.184 50.689)', 10km)")
    assert ctx.step_info["widget"]["ranked"] == 6

    def down(u):
        raise ToolError("HTTP 503 Service Unavailable")

    seen.clear()
    with pytest.raises(ToolError):
        _run({"place": "Roubaix"}, seen=seen, answer=down)
    assert len(seen) == 1


def test_an_unknown_place_and_an_empty_place_say_so_and_show_no_card():
    text, ctx = _run({"place": "Zzyzxville"}, answer=lambda u: pytest.fail("no request for an unknown commune"))
    assert "Aucune commune ni adresse française" in text and "widget" not in ctx.step_info and "n'invente aucun prix" in text
    with pytest.raises(ToolError):
        _run({"place": " "})


def test_a_failure_is_a_calm_error_never_a_card_and_another_host_is_refused():
    with pytest.raises(ToolError):  # the service not recorded / down: never « no station »
        _run({"place": "Roubaix"}, answer=lambda u: None)
    with pytest.raises(ToolError):
        _run({"place": "Roubaix"}, answer=lambda u: {"error_code": "ODSQLError"})
    assert HOST in odhttp.HOSTS and "fuel_prices" in json.dumps(vars(toolerrors), default=str, ensure_ascii=False)
    with pytest.raises(Blocked):
        odhttp.get(_ctx(), f"https://{HOST}.evil.example/api/explore/v2.1/catalog/datasets/x/records")
    from birds.harness import cachepolicy, outbound

    assert (HOST, "opendata") in outbound._SUFFIXES  # counted with the other open-data hosts
    assert cachepolicy.kind_of_url(F.API) == "fuel" and cachepolicy.KINDS["fuel"].ttl == 600  # ten minutes, as the feed


def test_a_place_read_in_an_attached_file_is_never_looked_up():
    ctx = _ctx()
    ctx.attached, ctx.request = True, "résume ce document"
    with pytest.raises(ToolError):
        OPENDATA_TOOLS["fuel_prices"]({"place": "Roubaix"}, ctx)
    ctx.request = "prix du gazole à Roubaix"
    assert "1,629" in OPENDATA_TOOLS["fuel_prices"]({"place": "Roubaix", "fuel": "gazole"}, ctx)


# ---------------------------------------------------------------- the demo: a sample that says it is one


def test_the_demo_shows_a_sample_that_says_it_is_one_and_never_invents_another_place():
    text, info, sources = demo_widgets.run_tool("fuel_prices", {"place": "Roubaix", "fuel": "gazole"}, "fr")
    w = info["widget"]
    assert w["sample"] is True and w["asof"] == demo_widgets.SAMPLES_DAY and len(w["stations"]) == 5
    assert all("Exemple" in s["address"] for s in w["stations"])  # no real address behind a made-up price
    fr, titles = opendata_demo.answer("fuel_prices", [w], [], {}, "fr")
    assert "**1,629 €/L**" in fr and "exemple fictif" in fr and "pas les données réelles" in fr and "[1]" in fr
    assert "Un des prix de la fiche est ancien" in fr and titles == {F.PAGE: F.SOURCE["label"]}
    en, _ = opendata_demo.answer("fuel_prices", [w], [], {}, "en")
    assert "made-up sample" in en and "**€1.629/L**" in en and "Cheapest diesel (gazole) within 10 km around Roubaix" in en
    for fuel in ("e10", "sp95", "sp98", "e85", "gplc"):
        assert demo_widgets.run_tool("fuel_prices", {"place": "Roubaix", "fuel": fuel}, "fr")[1]["widget"]["sample"] is True
    with pytest.raises(ToolError):  # a place the sample does not hold: a failure, never invented prices
        demo_widgets.run_tool("fuel_prices", {"place": "59000", "fuel": "gazole"}, "fr")
    data = json.loads((ROOT / "birds" / "web" / "demo_data" / "fuel.json").read_text(encoding="utf-8"))
    assert data and all(v.get("bird_sample") is True for v in data.values())


# ---------------------------------------------------------------- routing: the model decides, hints and vetoes


def test_the_catalogue_offers_the_module_with_valid_grounded_examples():
    m = catalog.BY_NAME["fuel_prices"]
    assert m.family == "fuel" and m.available and "fuel_prices" in R.available_names(Config(workspace=Path(".")))
    for lang in ("fr", "en"):
        assert "- fuel_prices(" in catalog.text(lang)
    assert m.examples
    for words, args in m.examples:
        ok, why = catalog.check_args("fuel_prices", args)
        assert ok is not None, why
        call = R.Call("fuel_prices", ok)
        assert opendata_route.ground(call, words, "") == "", words
        assert opendata_route.veto_reason(call, words) == "", words


def test_grounding_refuses_a_place_or_a_fuel_the_user_did_not_name():
    assert opendata_route.ground(R.Call("fuel_prices", {"place": "Lyon", "fuel": "gazole"}), "prix du gazole à Marseille", "") != ""
    assert opendata_route.ground(R.Call("fuel_prices", {"place": "44100"}), "prix du gazole dans le 44000", "") != ""
    assert opendata_route.ground(R.Call("fuel_prices", {"place": "Lyon", "fuel": "sp98"}), "prix du gazole à Lyon", "") != ""
    assert opendata_route.ground(R.Call("fuel_prices", {"place": "lyon", "fuel": "diesel"}), "prix du gazole à Lyon", "") == ""


@pytest.mark.parametrize("q", ["historique du prix du gazole à Lyon", "prix moyen du gazole en France", "prix du fioul à Rennes",
                               "pourquoi le prix de l'essence augmente ?", "cheapest diesel in London", "c'est quoi le SP95-E10 ?",
                               "rédige un article sur le prix de l'essence à Marseille", "météo à Lille demain",
                               "combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €"])  # fmt: skip
def test_the_veto_blocks_the_known_look_alikes_even_when_the_model_proposes_them(q):
    assert opendata_route.veto_reason(R.Call("fuel_prices", {"place": "Lille"}), q) != ""


def test_the_bench_family_passes_whole():
    assert all(B.started(it) for it in B.FUEL_YES)
    assert not [q for q in B.FUEL_NO + B.FUEL_PARSER_NO if B.touched(q)]
    assert all(B.not_vetoed(it) for it in B.FUEL_YES + B.FUEL_ROUTER_YES)
    assert all(B.vetoed(q) for q in B.FUEL_NO)
    assert not [q for q, _ in B.FUEL_ROUTER_YES if B.touched(q)]  # router-only: the parser stays silent


def test_native_asks_never_start_a_file_job_of_bird_runner():
    import bench_filejob

    assert not [q for q, _ in B.FUEL_YES + B.FUEL_ROUTER_YES if bench_filejob.touched(q)]


@pytest.mark.parametrize(
    "q,place,fuel",
    [("prix du gazole à Nîmes", "Nîmes", "gazole"), ("station la moins chère près de Nantes pour du SP95", "Nantes", "sp95"),
     ("prix du diesel dans le 44000", "44000", "gazole"), ("prix des carburants à Roubaix", "Roubaix", ""),
     ("cheapest E85 in 44000", "44000", "e85"), ("prix du gazole aujourd'hui", "", "gazole")],
)  # fmt: skip
def test_the_place_and_the_fuel_are_read_from_the_words(q, place, fuel):
    assert fuel_intents.place_in(q) == place and fuel_intents.fuel_in(q) == fuel


def test_the_training_mix_teaches_the_family_apart_from_the_bench():
    import random

    import build_tools_mix as M

    rows = list(M.fuel(random.Random(3)))
    yes = [r for r in rows if r[4]["modules"]]
    assert "fuel_prices" in M.NATIVE and "fuel" in M.FAMILY_SHARE and M.fuel in M.FAMILIES
    assert len(yes) > 40 and len(rows) - len(yes) == len(M.FU_NEG)
    bench = {q for q, _ in B.FUEL_YES + B.FUEL_ROUTER_YES} | set(B.FUEL_NO) | set(B.FUEL_PARSER_NO)
    assert not bench & {r[2] for r in rows}  # the evaluation set is never taught
    for _, _, text, _, lab in yes:
        (m,) = lab["modules"]
        assert m["tool"] == "fuel_prices" and opendata_route.veto_reason(R.Call("fuel_prices", m["args"]), text) == "", text
        assert opendata_route.ground(R.Call("fuel_prices", m["args"]), text, "") == "", text
    for _, _, text, _, _ in rows[len(yes):]:
        assert not B.touched(text), text


def test_the_schema_and_settings_text_are_there_in_both_languages():
    from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_NAMES, OPENDATA_SCHEMAS, OPENDATA_TEXT

    assert "fuel_prices" in OPENDATA_NAMES and "place" in json.loads(OPENDATA_EXAMPLES["fuel_prices"])
    (schema,) = [s for s in OPENDATA_SCHEMAS if s["function"]["name"] == "fuel_prices"]
    assert schema["function"]["parameters"]["required"] == ["place"]
    fr, en = OPENDATA_TEXT["fuel_prices"]
    assert "carburant" in fr and "fuel" in en.lower() and "fuel" in opendata_widgets.TYPES


def test_fuel_node_unit_tests():
    """tests/js/fuel.test.mjs: strings parity, the stations in text, the old price in words, copy, the card's DOM."""
    if shutil.which("node") is None:
        pytest.skip("Node not installed")
    r = subprocess.run(["node", "--test", str(ROOT / "tests" / "js" / "fuel.test.mjs")], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "CI": "1"})  # fmt: skip
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]
