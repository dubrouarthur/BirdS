"""Offline ADES schema examples. No network or user files."""

from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from birds.harness import groundwater_intents as hints
from birds.harness.guard import ToolError
from birds.harness.tools.opendata import groundwater as gw

TODAY = date(2026, 12, 15)
TOWN = {"nom": "Lille", "code": "59350", "centre": {"coordinates": [3.0468, 50.6311]}}
SITE = {"bss_id": "BSS000AAAA", "nom_commune": "Lille", "x": 3.07, "y": 50.63, "date_fin_mesure": "2026-12-10"}
READING = {"bss_id": SITE["bss_id"], "date_mesure": "2026-12-12", "niveau_nappe_eau": 15.72,
           "profondeur_nappe": 7.28, "statut": "Donnée brute", "qualification": "Non qualifié"}


def context(*, towns=None, stations=None, readings=None, lang="fr"):
    seen = []

    def recorded(url):
        seen.append(url)
        if url.startswith("https://geo.api.gouv.fr/communes?"):
            return [TOWN] if towns is None else towns
        if url.startswith(gw.API + "/stations?"):
            return {"data": [SITE] if stations is None else stations}
        assert url.startswith(gw.API + "/chroniques?")
        return {"data": [READING] if readings is None else readings}

    return SimpleNamespace(today=TODAY, lang=lang, sources=[], recorded=recorded, seen=seen)


def run(ctx):
    return gw.groundwater_level({"commune": "Lille"}, ctx)


def test_only_public_station_ids_and_bounded_data_go_to_hubeau():
    ctx = context()
    text = run(ctx)
    assert ctx.step_info["found"] == 1 and len(ctx.seen) == 3
    assert ctx.sources == [ctx.seen[-1]] and "[1]" in text
    assert all("Lille" not in u for u in ctx.seen[1:])
    bbox = parse_qs(urlsplit(ctx.seen[1]).query)
    assert "bbox" in bbox and bbox["size"] == ["1000"] and bbox["date_recherche"] == ["2026-11-15"]
    query = parse_qs(urlsplit(ctx.seen[-1]).query)
    assert query["bss_id"] == [SITE["bss_id"]] and query["date_debut_mesure"] == ["2026-11-15"]
    assert query["date_fin_mesure"] == ["2026-12-16"]
    assert query["size"] == ["100"] and "nom_producteur" not in query["fields"][0]
    for fact in ("15,72 m NGF", "7,28 m par rapport au repère", "provisoire", "2026-12-12", SITE["bss_id"]):
        assert fact in text


def test_nearest_recent_station_usable_observations_only_never_fabricate_missing_depth():
    stations = [dict(SITE, bss_id="BSS000BBBB", x=3.12), SITE]
    obs = [dict(READING, bss_id="BSS000BBBB", date_mesure="2026-12-13"),
           dict(READING, date_mesure="2026-12-06"), dict(READING, date_mesure="2026-12-11",
           niveau_nappe_eau=-1.05, profondeur_nappe=None, statut="Donnée contrôlée niveau 1", qualification="Correcte"),
           dict(READING, qualification="Incorrecte"), dict(READING, date_mesure="2026-12-16")]
    text = run(context(stations=stations, readings=obs, lang="en"))
    assert "checked" in text and "2026-12-11" in text and "-1.05 m NGF" in text
    assert "depth" not in text and "BSS000BBBB" not in text


def test_no_credible_observations_means_no_level_even_with_another_stations_data():
    rows = [dict(READING, **bad) for bad in [
        {"qualification": "Incertaine"}, {"statut": "Rejetée"}, {"bss_id": "BSS000OTHER"},
        {"date_mesure": "2026-11-14"}, {"date_mesure": "2026-13-40"},
        {"profondeur_nappe": True, "niveau_nappe_eau": float("inf")},
        {"profondeur_nappe": -9999, "niveau_nappe_eau": float("nan")},
    ]]
    ctx = context(readings=rows)
    assert "pas de relevé exploitable" in run(ctx)
    assert ctx.step_info["found"] == 0 and ctx.sources == [gw.PAGE]


def test_distance_and_station_filter_including_untrusted_provider_strings():
    stations = [dict(SITE, **bad) for bad in [
        {"nom_commune": "<b>danger</b>"}, {"bss_id": "BSS&other=1"}, {"x": 3.24, "y": 50.75},
        {"y": float("inf")}, {"date_fin_mesure": "2000-01-01"}, {"date_fin_mesure": "2026-12-16"},
    ]]
    ctx = context(stations=stations)
    assert "pas de relevé exploitable" in run(ctx) and len(ctx.seen) == 2


def test_no_fuzzy_or_ambiguous_municipality_and_no_unusable_upstream_page():
    for towns in ([], [dict(TOWN, nom="Lillers")], [TOWN, dict(TOWN, code="12345")]):
        ctx = context(towns=towns)
        assert "introuvable ou ambiguë" in run(ctx) and len(ctx.seen) == 1
    with pytest.raises(ToolError, match="incomplete"):
        run(context(readings="error"))


@pytest.mark.parametrize("name", ["", "8 rue des Prés", "https://example.org", "A" * 81, "Lyon&size=1000"])
def test_bad_names_never_leave_the_process(name):
    ctx = context()
    with pytest.raises(ToolError):
        gw.groundwater_level({"commune": name}, ctx)
    assert not ctx.seen


@pytest.mark.parametrize(("words", "name"), [
    ("Niveau de la nappe phréatique à Lille", "Lille"),
    ("Niveau piézométrique à Rouen", "Rouen"),
    ("Niveau actuel des nappes à Nantes", "Nantes"),
    ("What is the water table depth in Lille?", "Lille"),
    ("Groundwater levels near Lyon", "Lyon"),
    ("Niveau des nappes phréatiques d’Angers", "Angers"),
    ("Niveau de la nappe phréatique au Havre", "Le Havre"),
])
def test_hint_and_grounding(words, name):
    intent = hints.groundwater(words)
    assert intent.tool == "groundwater_level" and intent.args == {"commune": name}
    assert not hints.grounded(intent.args, words)
    assert hints.grounded({"commune": "Nice"}, words)


@pytest.mark.parametrize("words", [
    "Niveau de la nappe de pétrole à Lyon", "Groundwater level at 123 Main Street, Lille",
    "Groundwater levels near Berlin", "Niveau de l'eau de la Loire à Tours",
    "Quelle qualité pour l'eau du robinet à Lille ?", "Écris un article sur le niveau des nappes phréatiques à Lyon",
    "Historique du niveau de la nappe phréatique à Rouen", "Niveau de la nappe phréatique à Lille en 2025",
    "Risque de remontée du niveau de la nappe phréatique à Lille", "Groundwater level forecast in Lyon",
    "Niveau de la nappe phréatique au 7 rue des Prés à Lille", "Explique le niveau des nappes phréatiques",
])
def test_not_a_local_reading(words):
    assert hints.groundwater(words) is None
    assert hints.veto(words)

def test_the_registered_tool_routes_in_both_languages_and_ignores_attachment_content():
    from birds.harness import catalog, opendata_intents, opendata_route
    from birds.harness.router import Call
    from birds.harness.tools.opendata import OPENDATA_TOOLS

    name = "groundwater_level"
    assert OPENDATA_TOOLS[name] is gw.groundwater_level
    for words, args in catalog.BY_NAME[name].examples:
        intent, = opendata_intents.detect(words)
        assert intent.tool == name and intent.args == args
        assert opendata_intents.detect(words, attached=True)[0].args is None
        call = Call(name, args)
        assert not opendata_route.ground(call, words, "")
        assert not opendata_route.veto_reason(call, words)
