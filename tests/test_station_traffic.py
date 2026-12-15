"""SNCF Gares & Connexions, Fréquentation en gares (ODbL). Offline extracts of the public 2025 fields."""

import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from birds.harness import Config, Context, catalog, guard, intents, opendata_intents, opendata_route, router
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import OPENDATA_TOOLS, stations
from birds.opendata_schemas import OPENDATA_EXAMPLES, OPENDATA_TEXT

LYON = {"nom_gare": "Lyon Part Dieu", "total_voyageurs_2025": 47278206.0,
        "total_voyageurs_non_voyageurs_2025": 63037607.0}


def _run(rows, station="Lyon Part-Dieu", *, lang="fr", request="", attached=False, count=None):
    ctx = Context(config=Config(workspace=Path("."), audit_file=None), http=None, lang=lang)
    ctx.today = date(2026, 12, 1)
    ctx.request, ctx.attached = request, attached
    urls = []

    def recorded(url):
        urls.append(url)
        return {"results": rows, "total_count": len(rows) if count is None else count}

    ctx.recorded = recorded
    text = OPENDATA_TOOLS["station_traffic"]({"station": station}, ctx)
    assert len(urls) == 1
    assert ctx.sources == [stations.PAGE] and "[1]" in text and "ODbL" in text
    return text, ctx.step_info, urls[0]


def test_query_and_passenger_column():
    text, info, url = _run([LYON], request="Fréquentation de la gare de Lyon Part-Dieu en 2025 ?")
    assert url.split("?")[0] == stations.API
    assert parse_qs(urlsplit(url).query) == {"where": ['search(nom_gare,"lyon part dieu")'], "limit": ["12"]}
    assert info["found"] == 1 and info["year"] == 2025
    assert "47 278 206" in text and "63 037 607" not in text
    assert "montées et descentes" in text and "hors RATP" in text and "2015–2024" in text
    en, _, _ = _run([LYON], lang="en")
    assert "47,278,206 passenger boardings and alightings" in en and "Transfers count twice" in en


def test_english_train_station_and_named_paris_terminus():
    assert opendata_intents.detect("Passengers at Nantes train station in 2025?")[0].args == {"station": "Nantes"}
    assert opendata_intents.detect("Fréquentation de la gare de Lyon ?")[0].args == {"station": "gare de Lyon"}


def test_ambiguous_stations_truncation_other_period_and_no_match_report_no_count():
    for rows, count, req in [([LYON, {**LYON, "nom_gare": "Lyon Perrache"}], 2, ""),
                             ([LYON], 16, ""), ([], 0, ""), ([LYON], 1, "Gare de Lyon en 2024")]:
        text, info, _ = _run(rows, "Lyon", request=req, count=count)
        assert info["found"] == 0 and "47 278 206" not in text


@pytest.mark.parametrize("value", [True, -1, 0.3, None, "22", float("inf"), float("nan"), 10**12])
def test_invalid_figures_rejected(value):
    with pytest.raises(ToolError):
        _run([{**LYON, "total_voyageurs_2025": value}])


def test_invalid_queries_and_oversized_results_rejected():
    for query in ["", "A"*81, "foo.com", 'x") or 1=1', "10 rue des Lilas"]:
        with pytest.raises(ToolError, match="station"):
            _run([], query)
    with pytest.raises(ToolError, match="type the station"):
        _run([], attached=True, request="Analyse la pièce jointe.")
    with pytest.raises(ToolError, match="list"):
        _run([LYON] * 13)


@pytest.mark.parametrize("tool", ["groundwater_level", "station_traffic"])
def test_tools_registered_and_examples_grounded(tool):
    assert tool in guard.EXTERNAL_TOOLS and tool in OPENDATA_TOOLS and all(OPENDATA_TEXT[tool])
    assert catalog.check_args(tool, json.loads(OPENDATA_EXAMPLES[tool]))[0]
    for words, args in catalog.BY_NAME[tool].examples:
        call = router.Call(tool, args)
        got = opendata_intents.merge(intents.detect(words), words)[0]
        assert got.tool == tool and got.args == args
        assert opendata_route.ground(call, words, "") == opendata_route.veto_reason(call, words) == ""
        assert opendata_route.ground(call, "Paris", "")


@pytest.mark.parametrize("question", [
    "Quel est le prochain train en gare de Nantes ?", "Fréquentation de la gare de Nantes aujourd’hui ?",
    "Écris un rapport sur la fréquentation de la gare de Nantes.", "Passenger delays at Nantes station",
    "Fréquentation de la gare de Bruxelles", "How many passengers at London station today?",
    "Fréquentation de la gare de Nantes en 2024",
])
def test_station_false_triggers(question):
    assert all(i.tool != "station_traffic" for i in opendata_intents.detect(question))
    assert opendata_route.veto_reason(router.Call("station_traffic", {"station": "Nantes"}), question)
