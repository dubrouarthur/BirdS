"""Everyday calculators (birds/harness/daily.py): read in the user's words, computed exactly, recomputed by the
harness for the card's fields (POST /api/calc)."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from birds.harness import calc, daily
from birds.web.server import create_app
from tests.test_web import settings


@pytest.mark.parametrize("ask,lang,kind,want", [
    ("quel est mon besoin calorique ? homme, 80 kg, 1,80 m, 35 ans", "fr", "energy", "Dépense quotidienne estimée : 2 106 kcal/jour"),
    ("métabolisme de base femme 60 kg 165 cm 28 ans modérément active", "fr", "energy", "Métabolisme de base (au repos) : 1 330 kcal/jour"),
    ("daily calorie needs for a woman, 65 kg, 170 cm, 40 years old", "en", "energy", "Basal metabolic rate (at rest): 1,352 kcal/day"),
    ("ma fréquence cardiaque max à 40 ans ?", "fr", "heart", "Fréquence cardiaque maximale estimée : 180 bpm"),
    ("heart rate zones for a 30 year old", "en", "heart", "Zone 2: easy endurance (60–70%): 112 – 131 bpm"),
    ("si je place 10 000 € à 3 % pendant 10 ans, combien j'aurai ?", "fr", "savings", "Capital final : 13 439,16 € ; Total versé : 10 000 €"),
    ("j'épargne 200 € par mois à 4 % pendant 20 ans", "fr", "savings", "Total versé : 48 000 €"),
    ("investing 5,000 $ at 5% for 15 years with 100 $ per month", "en", "savings", "Total paid in: 23,000 $"),
    ("on partage une addition de 86,40 € à 4", "fr", "split", "Part de chacun : 21,60 €"),
    ("split a 120 $ bill between 5 people with a 15% tip", "en", "split", "Each person pays: 27.60 $ ; Tip: 18 $ ; Total to pay: 138 $"),
    ("combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €", "fr", "fuel", "Coût du trajet : 54,11 € ; Carburant consommé : 29,3 L"),
    ("fuel cost for 300 km at 7 l/100km, 1.70 € per litre", "en", "fuel", "Cost of the trip: 35.70 €"),
    ("quelle allure pour 10 km en 50 min ?", "fr", "pace", "Allure : 5:00 min/km ; Vitesse moyenne : 12 km/h"),
    ("j'ai couru un semi en 1h45, quelle allure ?", "fr", "pace", "Marathon à cette allure : 3 h 30 min 00 s"),
    ("pace for a marathon in 3:45:00", "en", "pace", "Pace: 5:20 min/km ; Average speed: 11.25 km/h"),
])  # fmt: skip
def test_values(ask, lang, kind, want):
    w, facts = calc.facts_for(ask, lang)
    assert w["kind"] == kind and w["remote"] is True and want in facts.replace("\u202f", " ").replace("\xa0", " ")
    assert w["rows"][0]["main"] and w["formula"]


@pytest.mark.parametrize("ask", [
    "combien de calories dans une pomme ?", "c'est quoi les intérêts composés ?", "je cours 10 km chaque dimanche",
    "on était 4 au restaurant hier", "ma voiture consomme 6,5 L/100",
    "besoin calorique pour 80 kg, 1,80 m, 35 ans",  # no sex given: never guessed
    "fréquence cardiaque max ?", "placer 10 000 € pendant 10 ans", "partage 86 € équitablement",
    "trajet de 450 km à 6,5 L/100", "allure pour 10 km ?", "rédige un mail sur mon épargne de 200 € par mois à 4 % sur 20 ans",
])  # fmt: skip
def test_no_card_without_every_value(ask):
    got = calc.detect(ask)
    assert got is None or got["kind"] not in daily.KINDS


def test_other_calculators_keep_their_asks():
    assert calc.detect("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %")["kind"] == "loan"
    assert calc.detect("quel est mon IMC pour 70 kg et 1,75 m ?")["kind"] == "bmi"
    assert calc.detect("5 km en miles")["kind"] == "unit"


def test_health_cards_state_source_and_limits():
    w, _ = calc.facts_for("besoin calorique d'une femme de 60 kg, 1,65 m, 30 ans", "fr")
    assert "Mifflin" in w["source"] and "professionnel de santé" in w["note"] and "par défaut" in w["note"]
    assert [i["key"] for i in w["inputs"]] == ["sex", "kg", "cm", "age", "activity"]
    assert w["inputs"][0]["type"] == "select" and len(w["inputs"][4]["options"]) == 5
    w, _ = calc.facts_for("zones cardiaques pour 52 ans", "fr")
    assert "Tanaka" in w["source"] and "médecin" in w["note"] and len(w["rows"]) == 6


def test_sums():
    r = daily.compute(daily.from_values("savings", {"capital": "0", "monthly": "100", "rate": "0", "years": "2"}))
    assert r["final"] == Decimal(2400) and r["interest"] == 0
    r = daily.compute(daily.from_values("energy", {"sex": "m", "kg": "70", "cm": "175", "age": "30", "activity": "moderate"}))
    assert r["bmr"] == Decimal("1648.75") and r["need"] == Decimal("1648.75") * Decimal("1.55")
    r = daily.compute(daily.from_values("pace", {"km": "42.195", "h": "4", "min": "0", "s": "0"}))
    assert daily.clock(r["per_km"], short=True) == "5:41" and daily.clock(r["marathon"]) == "4 h 00 min 00 s"


@pytest.mark.parametrize("kind,values", [
    ("energy", {"sex": "x", "kg": "70", "cm": "175", "age": "30", "activity": "light"}),
    ("energy", {"sex": "m", "kg": "7000", "cm": "175", "age": "30", "activity": "light"}),
    ("energy", {"sex": "m", "kg": "70", "cm": "175", "age": "30.5", "activity": "light"}),
    ("heart", {"age": "abc"}), ("heart", {}), ("split", {"total": "80", "people": "1", "tip": "0"}),
    ("split", {"total": "80", "people": "2.5", "tip": "0"}), ("fuel", {"km": "NaN", "conso": "6", "price": "2"}),
    ("fuel", {"km": "1e400", "conso": "6", "price": "2"}), ("pace", {"km": "10", "h": "0", "min": "0", "s": "0"}),
    ("savings", {"capital": "0", "monthly": "0", "rate": "3", "years": "10"}), ("nope", {"a": "1"}),
])  # fmt: skip
def test_bad_values_are_refused(kind, values):
    assert daily.from_values(kind, values) is None


def test_route():
    client = TestClient(create_app(settings()))
    r = client.post("/api/calc", json={"kind": "split", "values": {"total": "90", "people": "3", "tip": "10"}, "lang": "en"})
    assert r.status_code == 200 and r.json()["card"]["rows"][0] == {"label": "Each person pays", "value": "33 €", "main": True}
    r = client.post("/api/calc", json={"kind": "split", "values": {"total": "90", "people": "0", "tip": "10"}})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "calc_unreadable"
    assert client.post("/api/calc", json={"kind": "loan", "values": {}}).status_code == 422
    assert client.post("/api/calc", json={"kind": "heart", "values": {"age": "4" * 30}}).status_code == 422
