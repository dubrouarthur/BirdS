"""Tools pass 02/12/2026: every card names its source AND its licence (company, currency, places), the company card
names its NAF activity, the demo's prose writes dates as the cards do (« 20 novembre 2026 », « samedi 1er mai »),
a card the recording does not hold offers cards of the same tool, and the places fallback speaks the reader's words.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from birds.web import demo_widgets, opendata_demo

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.web.server import create_app
from birds.web.settings import Settings
from birds.web.widgets import build_widgets

NOW = "2026-12-02T09:00:00+00:00"


@pytest.fixture(scope="module")
def client():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing_secret=b"k" * 32, signing="configured"))
    with TestClient(app) as c:
        yield c


def turn(client, text: str, lang: str = "fr") -> dict:
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "lang": lang})
    assert r.status_code == 200, r.text
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    return next(e for e in events if e["type"] == "answer")


def widget(tool, args, lang="fr"):
    _, info, _ = demo_widgets.run_tool(tool, args, lang)
    return build_widgets([SimpleNamespace(tool=tool, info=info, error=None)], "", lang, NOW, b"k")


def test_company_card_has_licence_and_naf_label():
    w = widget("find_company", {"name": "Airbus"})[0]
    assert w["license"]["label"] == "Licence Ouverte 2.0" and w["license"]["url"].startswith("https://www.etalab.gouv.fr")
    assert w["naf"] == "30.30Z" and w["naf_label"] == "Construction aéronautique et spatiale"
    assert len(w["candidates"]) == 3  # namesakes, each opened in Bird by its SIREN
    en = widget("find_company", {"name": "Airbus"}, "en")[0]
    assert en["naf_label"] == "Manufacture of air and spacecraft and related machinery"
    assert en["license"]["label"].startswith("Open Licence 2.0")


def test_naf_label_falls_back_on_the_section_never_invented():
    from birds.harness.tools.company import naf_label

    assert naf_label("35.3B", "D", "fr").startswith("Production et distribution d'électricité")
    assert naf_label("45.21", "G", "en").startswith("Wholesale and retail trade")
    assert naf_label("99.99Z", "", "fr") == ""


def test_a_namesake_siren_opens_its_own_recorded_card():
    w = widget("find_company", {"name": "302609607"})[0]
    assert w["siren"] == "302609607"
    assert widget("find_company", {"name": "999999999"}) == []  # never another company's card


def test_fx_and_places_cards_carry_their_licence():
    fx = widget("convert_currency", {"amount": 250, "from": "EUR", "to": "USD"})[0]
    assert fx["license"]["url"].startswith("https://www.ecb.europa.eu/") and "source citée" in fx["license"]["label"]
    pl = widget("find_places", {"query": "restaurant", "near": "gare de Lyon"})[0]
    assert pl["license"] == {"label": "ODbL", "url": "https://opendatacommons.org/licenses/odbl/"}


def test_demo_days_are_written_as_the_cards_write_them():
    assert opendata_demo.day_text("2027-05-01", "fr") == "1er mai 2027"
    assert opendata_demo.day_text("2027-05-08", "fr") == "8 mai 2027"
    assert opendata_demo.day_text("2027-05-01", "en") == "May 1, 2027"
    assert opendata_demo._day("2027-05-01", "fr", year=False, weekday=True) == "samedi 1er mai"


def test_month_holidays_name_the_weekday_without_repeating_the_date(client):
    a = turn(client, "jours fériés de mai 2027")
    assert "**samedi 1er mai**" in a["content"] and "**samedi 8 mai**" in a["content"]
    assert "(1 mai 2027)" not in a["content"] and "1er mai (" not in a["content"]
    assert "**Ascension** (jeudi 6 mai)" in a["content"]


def test_fx_prose_never_shows_an_iso_date(client):
    a = turn(client, "convertis 250 euros en dollars")
    assert "BCE du 20 novembre 2026" in a["content"]
    assert "2026-11-20" not in a["content"]


def test_recorded_asks_offer_the_same_tool_first():
    route = opendata_demo.recorded_asks("route_travel", "fr")
    assert route[0][0] == "Paris → Lyon en voiture" and len(route) <= 3
    water = opendata_demo.recorded_asks("water_quality", "fr")
    assert "Roubaix" in water[0][0]  # the recorded town, not « PIB France et Japon »
    assert opendata_demo.recorded_asks("get_statistics", "en")[0][0] == "GDP of France and Japan"


@pytest.mark.parametrize("ask", ["itinéraire en voiture de Lyon à Lille"])
def test_an_unrecorded_route_offers_recorded_routes(client, ask):
    a = turn(client, ask)
    nxt = [c["label"] for c in a.get("demo_next") or []]
    # the demo holds no Lyon → Lille route: the chips are routes the recording holds
    assert nxt[:2] == ["Paris → Lyon en voiture", "Nantes → Saint-Nazaire à vélo"], nxt


def test_places_fallback_speaks_the_readers_words(client):
    a = turn(client, "boulangeries près de la place Bellecour")
    assert "En démo" in a["content"]
    assert "bakery" not in a["content"] and "« boulangeries »" in a["content"]


def test_pictures_carry_their_subject_for_the_chips(client):
    a = turn(client, "photos du Mont-Saint-Michel")
    assert a["web_images"] and a.get("picture_subject") == "Mont-Saint-Michel"
