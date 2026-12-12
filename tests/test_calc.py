"""Calculator card (birds.harness.calc): exact results from the user's own words, and no false triggers."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from test_crew import Tok

from birds.harness import Agent, Config, calc
from birds.harness.agent import Hooks
from birds.web.widgets import build_widgets


def facts(q, lang="fr"):
    return calc.facts_for(q, lang)


@pytest.mark.parametrize(("expression", "lang", "value"), [
    ("713 × 431", "fr", "307 303"),
    ("Calcule 713*431 =", "fr", "307 303"),
    ("12,50 x 4", "fr", "50"),
    ("0,1 + 0,2", "fr", "0,3"),
    ("0.125 * 16", "fr", "2"),
    ("−1,200 + 400", "en", "-800"),
    ("2 400 000 × 0,18", "fr", "432 000"),
    ("−7 − 2", "fr", "-9"),
    ("What is 1,200 / 8?", "en", "150"),
    ("1 ÷ 3", "fr", "1/3"),
    ("0.0075 * 2", "en", "0.015"),
])
def test_explicit_calculator_arithmetic(expression, lang, value):
    w, result = calc.tool_facts(expression, lang)
    assert w["kind"] == "arithmetic" and not w["inputs"]
    assert w["rows"][0]["value"] == value and value in result


@pytest.mark.parametrize("expression", ["1 / 0", "7 ** 4", "2 * 3 + 4", "2026-12-12", "f(32) + 10",
                                        "print(2 * 2)", "2 * " + "9" * 50, "Rédige un rapport sur 18 % de 100."])
def test_explicit_calculator_does_not_run_code_or_partially_read_an_expression(expression):
    assert calc.tool_facts(expression) == (None, "")


def test_explicit_percentage_keeps_the_existing_editable_card_without_changing_passive_detection():
    for expr, lang, value in [("18 % de 2 400 000 euros", "fr", "432 000 €"), ("5% of 1,200", "en", "60")]:
        w, result = calc.tool_facts(expr, lang)
        assert w["kind"] == "percent_of" and w["inputs"] and value in result
        assert calc.facts_for(expr, lang) == (None, "")
    assert calc.facts_for("713 × 431") == (None, "")


@pytest.mark.parametrize(
    "q, want",
    [
        ("combien font 15 % de 240 ?", "36"),
        ("calcule la TVA sur 1 200 € HT", "1 440 €"),
        ("1 440 € TTC en HT ?", "1 200 €"),
        ("quel est le prix TTC de 250 € HT à 5,5 % ?", "263,75 €"),
        ("j'ai acheté 80 € et vendu 120 €, quelle marge ?", "33,33 %"),
        ("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", "1 159,92 €"),
        ("emprunt de 150k sur 15 ans à 4 %, quelle mensualité ?", "1 109,53 €"),
        ("convertis 5 miles en km", "8,0467 km"),
        ("30 °C en °F", "86 °F"),
        ("combien de pieds dans 3 mètres ?", "9,8425 ft"),
        ("2,5 Go en Mo", "2 500 Mo"),
        ("augmentation de 3 % sur un salaire de 2 500 €, combien ça fait ?", "2 575 €"),
        ("remise de 15 % sur 89,90 €, ça fait combien ?", "76,42 €"),
        ("quelle est la variation entre 120 et 150 ?", "25 %"),
        ("quel pourcentage représente 45 sur 180 ?", "25 %"),
        ("1500 + 12 % = ?", "1 680"),
        ("convert 10 pounds to kg", "4,5359 kg"),
    ],
)
def test_exact_results(q, want):
    w, f = facts(q)
    assert w and w["type"] == "calc", q
    assert want in f, (q, f)



@pytest.mark.parametrize(
    "q, lang, want",
    [  # thousands separators read in the user's language: « 1,200 » is twelve hundred in English, 1.2 in French
        ("What is the monthly payment on a 300,000 € loan over 25 years at 4%?", "en", "Monthly payment: 1,583.51 €"),
        ("What is 15% of 1,200?", "en", "15% of 1,200: 180."),
        ("Bought at 1,000 €, sold at 1,500 €, what is the margin?", "en", "Margin: 500 €"),
        ("What is 10% of 1,250,000.50?", "en", "125,000.05"),
        ("What is 15% of 2.5?", "en", "0.38"),
        ("mensualité d'un prêt de 1.250.000 € sur 25 ans à 4 %", "fr", "Mensualité : 6\u202f597,96\u202f€"),
        ("combien font 10 % de 1,250,000 ?", "fr", "125\u202f000"),
        ("combien font 50 % de 1,5 ?", "fr", "0,75"),
        ("combien font 10 % de 1.234,5 ?", "fr", "123,45"),
    ],
)
def test_thousands_separators_follow_the_language(q, lang, want):
    w, f = facts(q, lang)
    assert w and w["type"] == "calc", q
    assert want in f, (q, f)


def test_number_reads_grouping_by_language():
    assert calc.number("1,200", "en") == 1200 and calc.number("1,200", "fr") == Decimal("1.2")
    assert calc.number("1.250.000", "fr") == calc.number("1.250.000", "en") == 1250000
    assert calc.number("1,250,000", "fr") == 1250000 and calc.number("1,200.50", "en") == Decimal("1200.50")
    assert calc.number("3,5", "en") == Decimal("3.5") and calc.number("1.5", "en") == Decimal("1.5")


@pytest.mark.parametrize(
    "q",
    [
        "rédige un mail annonçant une hausse de 5 % des prix",
        "quel est le taux de TVA en France ?",
        "explique la marge brute",
        "fais un graphique : janvier 120, février 135",
        "convertis 100 dollars en euros",
        "réunion à 14h en salle 3",
        "on a 12 % de croissance cette année",
        "je vends ma voiture 5000 €",
        "envoie 3 docs en pdf",
        "écris 10 lignes en python",
        "fais une présentation sur la marge de 2024",
        "le prêt de 3 salles est validé",
    ],
)
def test_no_false_triggers(q):
    assert facts(q) == (None, "")


def test_loan_is_exact_and_card_is_editable():
    got = calc.detect("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %")
    res = calc.compute(got)
    r = Decimal("0.035") / 12
    assert res["payment"] == Decimal(200000) * r / (1 - (1 + r) ** -240)
    w = calc.card(got, "fr")
    assert [i["key"] for i in w["inputs"]] == ["principal", "years", "rate"]
    assert [i["value"] for i in w["inputs"]] == ["200000", "20", "3.5"]
    assert w["rows"][0]["main"] and len(json.dumps(w)) < 2000
    en = calc.card(got, "en")
    assert en["rows"][0]["value"] == "1,159.92 €" and en["title"] == "Loan: monthly payment"


def test_vat_rate_assumed_is_said():
    w, _ = facts("calcule la TVA sur 1 200 € HT")
    assert "20 %" in w["note"]
    w, _ = facts("quel est le prix TTC de 250 € HT à 5,5 % ?")
    assert w["note"] == ""


class Once:
    def __init__(self, text):
        self.text, self.prompts = text, []

    def generate(self, prompt, max_tokens, stop, **_):
        self.prompts.append(prompt)
        return {"text": self.text, "prompt_tokens": 10, "completion_tokens": 10, "seconds": 0.01}


def test_agent_gives_the_model_the_results_and_the_ui_the_card(tmp_path):
    llm = Once("La mensualité est de 1 159,92 €.")
    a = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None), hooks=Hooks())
    run = a.run("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", lang="fr")
    p = json.loads(llm.prompts[0])
    assert "Mensualité : 1 159,92 €" in p["messages"][-1]["content"]
    assert "web_search" not in p["tools"]
    assert [w["type"] for w in run.widgets] == ["calc"]
    assert [w["type"] for w in build_widgets(run.steps, "", "fr", None, b"x", extra=run.widgets)] == ["calc"]


def test_ordinary_turn_keeps_the_tool_block(tmp_path):
    llm = Once("Bonjour !")
    a = Agent(llm, Tok(), Config(workspace=tmp_path, audit_file=None), hooks=Hooks())
    run = a.run("rédige un mail annonçant une hausse de 5 % des prix", lang="fr")
    p = json.loads(llm.prompts[0])
    assert "Note de Bird" not in p["messages"][-1]["content"] and not run.widgets
