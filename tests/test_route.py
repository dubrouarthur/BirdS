"""Road routes (route_travel, birds/harness/tools/opendata/route.py): the pure parts (polyline, simplification, road
names, the legs folded from the service's steps), the parser on the bench set, grounding and vetoes, the tool on
answers recorded live (IGN Géoplateforme and the map's geocoders: birds/web/demo_data/route.json), the bike estimate
said as one, the ends abroad, the card's widget and the scripted demo."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from birds.harness import Config, Context, catalog
from birds.harness import router as R
from birds.harness.coerce import coerce_args
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import route as RT
from birds.web import backends, demo_widgets, opendata_demo
from birds.web.widgets import build_widgets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_route as BR  # noqa: E402


def _ctx(lang="fr", request=""):
    ctx = Context(config=Config(workspace=Path(tempfile.gettempdir()), audit_file=None), http=None, lang=lang,
                  request=request)  # fmt: skip
    ctx.recorded = demo_widgets.recorded
    return ctx


def _run(args, lang="fr", request=""):
    ctx = _ctx(lang, request)
    return RT.route_travel(dict(args), ctx), ctx


# ---------------------------------------------------------------- pure parts


def test_polyline_decoding_is_googles_reference_example():
    pts = RT.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert pts == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    with pytest.raises(ValueError):
        RT.decode_polyline("_p~iF~ps|U_ulL")  # a latitude without its longitude


def test_simplify_keeps_the_ends_and_fits_the_budget():
    line = [(48.0 + i * 0.001, 2.0 + (0.0005 if i % 2 else 0.0)) for i in range(3000)]
    out = RT.simplify(line, 200)
    assert out[0] == line[0] and out[-1] == line[-1] and 2 <= len(out) <= 200
    assert RT.simplify(line[:50], 200) == line[:50]


@pytest.mark.parametrize(
    "raw,name",
    [("R DE LA COUTELLERIE", "Rue de la Coutellerie"), ("QU DE GESVRES", "Quai de Gesvres"), ("A6", "A6"),
     ("Autoroute du Soleil", "Autoroute du Soleil"), ("AV D'ITALIE", "Avenue d'Italie"), ("D 906", "D 906"),
     ("BD SAINT-GERMAIN/R DU BAC", "Boulevard Saint-Germain"), ("", "")],
)  # fmt: skip
def test_road_names_are_written_as_people_read_them(raw, name):
    assert RT.road_name(raw) == name


def test_legs_fold_consecutive_steps_and_keep_the_first_the_last_and_the_longest():
    def step(name, d):
        return {"attributes": {"name": name}, "distance": d}

    steps = [step("R DE LA PAIX", 200), step("", 50), step("A6", 100_000), step("", 300), step("A6", 250_000),
             step("N7", 2_000), step("A7", 90_000), step("PL BELLECOUR", 80), "junk", {"distance": "x"}]  # fmt: skip
    got = RT.legs(steps, 442_630)
    assert [x["road"] for x in got] == ["Rue de la Paix", "A6", "A7", "Place Bellecour"]  # N7: under 1.5 % of the trip
    assert got[1]["distance_m"] == 350_000  # the unnamed link breaks no road and counts on none
    assert RT.legs([], 10) == [] and RT.legs(None, 10) == []


@pytest.mark.parametrize("word,mode", [("voiture", "car"), ("à pied", "pedestrian"), ("walking", "pedestrian"),
                                       ("en vélo", "bike"), ("bike", "bike"), ("train", ""), ("", "")])  # fmt: skip
def test_modes_are_read_from_words_or_dropped(word, mode):
    assert RT.mode_of(word) == mode


def test_a_model_s_argument_names_and_mode_words_are_read():
    schema = {"properties": {}}
    args, _ = coerce_args("route_travel", {"origin": "Paris", "destination": "Lyon", "transport": "en voiture"}, schema)
    assert args == {"from": "Paris", "to": "Lyon", "mode": "car"}
    args, _ = coerce_args("route_travel", {"from": "Paris", "to": "Lyon", "mode": "fusée"}, schema)
    assert args == {"from": "Paris", "to": "Lyon"}


# ---------------------------------------------------------------- choice: parser (a hint), catalogue, grounding, vetoes


@pytest.mark.parametrize("item", BR.ROUTE_YES, ids=[q for q, _ in BR.ROUTE_YES])
def test_the_parser_starts_every_route_ask(item):
    assert BR.started(item)


@pytest.mark.parametrize("q", BR.ROUTE_NO)
def test_the_parser_stays_silent_on_plans_journeys_transit_and_writing(q):
    assert not BR.touched(q)


def test_the_catalogue_offers_route_travel_with_grounded_examples():
    m = catalog.BY_NAME["route_travel"]
    assert m.family == "maps" and m.kind == catalog.PREFILL
    for words, args in m.examples:
        clean, why = catalog.check_args("route_travel", args)
        assert clean is not None, why
        assert not R.ground(R.Call("route_travel", clean), words, ""), words
        assert not R.veto_reason(R.Call("route_travel", clean), words), words
    assert "route_travel" in R.available_names(Config(workspace=Path(".")))


@pytest.mark.parametrize(
    "args,text",
    [({"from": "Paris", "to": "Marseille"}, "combien de temps Paris-Lyon en voiture ?"),
     ({"from": "Paris", "to": "Lyon", "mode": "bike"}, "combien de temps Paris-Lyon ?"),
     ({"from": "Lille", "to": "Arras"}, "quel temps fait-il à Lyon ?")],
)  # fmt: skip
def test_an_end_or_a_mode_the_user_did_not_say_is_refused(args, text):
    assert R.ground(R.Call("route_travel", args), text, "")


@pytest.mark.parametrize("text", ["combien de temps en train de Paris à Lyon ?", "trajet Paris Lyon en TGV",
                                  "rédige la feuille de route du projet Paris Lyon",
                                  "comment optimiser les tournées entre Paris et Lyon ?"])  # fmt: skip
def test_the_veto_blocks_transit_and_metaphors_even_from_the_model(text):
    assert R.veto_reason(R.Call("route_travel", {"from": "Paris", "to": "Lyon"}), text)


def test_a_router_only_ask_is_grounded_and_not_vetoed():
    for q, want in BR.ROUTE_ROUTER_YES:
        assert not BR.touched(q)  # the parser leaves it to the model
        assert not R.veto_reason(R.Call("route_travel", want), q), q
        assert not R.ground(R.Call("route_travel", want), q, ""), q


# ---------------------------------------------------------------- the tool on recorded answers


def test_a_car_route_gives_the_service_s_figures_the_line_and_the_main_roads():
    text, ctx = _run({"from": "Paris", "to": "Lyon", "mode": "car"})
    w = ctx.step_info["widget"]
    assert (w["type"], w["mode"], w["estimated"], w["auto_mode"]) == ("route", "car", False, False)
    assert 440_000 < w["distance_m"] < 480_000 and 4 * 3600 < w["duration_s"] < 5.5 * 3600
    assert w["straight_m"] < w["distance_m"] and 2 <= len(w["line"]) <= RT.MAX_POINTS
    la0, lo0, la1, lo1 = w["bbox"]
    assert all(la0 <= la <= la1 and lo0 <= lo <= lo1 for la, lo in w["line"])
    assert "Autoroute du Soleil" in [x["road"] for x in w["legs"]] and len(w["legs"]) <= RT.MAX_LEGS
    assert w["source"]["url"].startswith("https://geoservices.ign.fr/") and w["license"]["label"] == "Licence Ouverte 2.0"
    assert w["osm"].startswith("https://www.openstreetmap.org/directions?engine=fossgis_osrm_car")
    assert RT.fmt_duration(w["duration_s"], "fr") in text and RT.fmt_km(w["distance_m"], "fr") in text
    assert "hors trafic" in text and "Autoroute du Soleil" in text and "[1]" in text
    assert len(json.dumps(w)) < 12_000


def test_a_bike_time_is_an_estimate_and_says_so():
    text, ctx = _run({"from": "Nantes", "to": "Saint-Nazaire", "mode": "bike"})
    w = ctx.step_info["widget"]
    assert w["estimated"] and w["speed_kmh"] == RT.BIKE_KMH
    assert w["duration_s"] == round(w["distance_m"] / (RT.BIKE_KMH / 3.6))
    assert "ESTIMÉE" in text and "estimation" in text
    en, _ = _run({"from": "Paris", "to": "Lyon", "mode": "bike"}, "en")
    assert "ESTIMATED" in en


def test_no_mode_said_a_short_trip_is_walked_and_a_long_one_driven():
    _, near = _run({"from": "Louvre", "to": "gare de Lyon", "mode": "pedestrian"})
    assert near.step_info["widget"]["mode"] == "pedestrian"
    _, far = _run({"from": "Paris", "to": "Lyon"})
    assert far.step_info["widget"]["mode"] == "car" and far.step_info["widget"]["auto_mode"]


def test_an_end_abroad_gets_the_straight_line_only_and_no_card():
    text, ctx = _run({"from": "Lille", "to": "Bruxelles"})
    assert "widget" not in ctx.step_info and "vol d'oiseau" in text and "n'invente aucune durée" in text


def test_missing_or_equal_ends_ask_the_user():
    with pytest.raises(ToolError, match="both needed"):
        _run({"from": "Paris"})
    with pytest.raises(ToolError, match="same place"):
        _run({"from": "Paris", "to": "paris"})


def test_a_place_read_in_an_attached_file_is_never_geocoded():
    ctx = _ctx(request="calcule le trajet du contrat")
    ctx.attached = True
    with pytest.raises(ToolError, match="attached file"):
        RT.route_travel({"from": "12 rue des Lilas, Roubaix", "to": "Lille"}, ctx)


def test_the_route_host_is_allowed_and_has_its_own_rate_lane():
    from birds.harness import geo
    from birds.harness.tools.opendata import http

    assert "data.geopf.fr" in http.HOSTS and geo.INTERVALS[RT.LANE] >= 1.0


# ---------------------------------------------------------------- the card and the demo


def test_the_route_card_goes_through_build_widgets_with_its_map():
    _, ctx = _run({"from": "Paris", "to": "Lyon", "mode": "car"})
    step = SimpleNamespace(tool="route_travel", info=ctx.step_info, error=None)
    (w,) = build_widgets([step], "combien de temps Paris-Lyon en voiture ?", "fr", None, b"k")
    assert w["type"] == "route" and w["from"]["name"] == "Paris" and w["legs"]


def test_the_scripted_demo_answers_route_asks_from_its_recording():
    assert backends.widget_scenario("combien de temps Paris-Lyon en voiture ?") == "opendata"
    assert backends.widget_scenario("rédige la feuille de route du projet") != "opendata"
    charts: list = []
    _, info, _ = demo_widgets.run_tool("route_travel", {"from": "Paris", "to": "Lyon", "mode": "car"}, "fr", charts)
    text, titles = opendata_demo.answer("route_travel", [info["widget"]], charts, info, "fr")
    assert "**Paris**" in text and "**Lyon**" in text and "[1]" in text and RT.PAGE in titles
    _, info, _ = demo_widgets.run_tool("route_travel", {"from": "Paris", "to": "Lyon", "mode": "bike"}, "en", charts)
    assert "estimate" in opendata_demo.answer("route_travel", [info["widget"]], charts, info, "en")[0]
