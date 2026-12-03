"""Data cards, audit 4 (03/12/2026): the holidays answer says each date once, the address register's licence is
named on its card, and a public series keeps its source line when « en barres » redraws it."""

from __future__ import annotations

import json

import pytest


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from birds.web.backends import DemoBackend
    from birds.web.server import create_app
    from birds.web.settings import Settings

    app = create_app(Settings(rate_limit=0), demo=DemoBackend(delay=0))
    with TestClient(app) as c:
        yield c


def _answer(c, words: str, lang: str = "fr", history=None) -> dict:
    body = {"messages": [*(history or []), {"role": "user", "content": words}], "lang": lang}
    r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json=body)
    assert r.status_code == 200, r.text[:300]
    evs = [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]
    return next(e for e in reversed(evs) if e.get("type") == "answer")


def test_the_holidays_of_a_year_say_each_date_once(client):
    text = _answer(client, "Jours fériés 2027")["content"]
    assert "1er janvier (1er janvier 2027)" not in text and "1er mai (1er mai 2027)" not in text
    assert "vendredi 1er janvier" in text and "Lundi de Pâques (lundi 29 mars)" in text


def test_the_address_register_names_its_licence(client):
    w = _answer(client, "mets sur une carte : Paris ; Lyon ; Marseille ; Bordeaux")["widgets"][0]
    assert w["provider"] == "ban" and w["provider_license"]["label"] == "Licence Ouverte 2.0"
    assert w["provider_license"]["url"].startswith("https://www.etalab.gouv.fr/")


def test_a_public_series_redrawn_keeps_its_source_line():
    """« En barres » under the World Bank chart: the app sends back its source line (server.ChartIn.data_source),
    chartedit keeps it, and make_chart credits the new version to the same public source."""
    from birds.harness import chartedit
    from birds.web.server import Message

    ds = {"label": "Banque mondiale", "url": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD",
          "license": "CC BY 4.0", "license_url": "https://datacatalog.worldbank.org/public-licenses"}  # fmt: skip
    chart = {"title": "PIB, France, Japon (2010 – 2012)", "type": "line", "columns": ["Année", "France", "Japon"],
             "rows": [["2010", 2646.2, 5811.6], ["2011", 2865.2, 6233.1], ["2012", 2683.8, 6272.4]],
             "source": "data", "data_source": ds}  # fmt: skip
    m = Message(role="assistant", content="PIB, d'après Banque mondiale [1].", chart=chart)
    sent = m.model_dump(exclude_none=True)
    assert sent["chart"]["data_source"]["label"] == "Banque mondiale"
    prev = chartedit.previous_chart([{"role": "user", "content": "PIB France Japon"}, sent])
    assert prev["source"] == "data" and prev["data_source"]["url"] == ds["url"]
    # keys of its own (or a line with no label) never reach the chart
    odd = Message(role="assistant", content="x", chart={**chart, "data_source": {**ds, "onclick": "x"}})
    prev = chartedit.previous_chart([{"role": "user", "content": "PIB"}, odd.model_dump(exclude_none=True)])
    assert "onclick" not in prev["data_source"]
    bare = Message(role="assistant", content="x", chart={**chart, "data_source": {"url": ds["url"]}})
    assert "data_source" not in chartedit.previous_chart([{"role": "user", "content": "PIB"},
                                                          bare.model_dump(exclude_none=True)])  # fmt: skip


@pytest.mark.parametrize(
    "ask",
    [
        "fais un graphique des ventes sans chiffres inventés",
        "graphique de la population, surtout pas de données fictives",
        "fais un graphique des ventes, je veux des vrais chiffres, pas des chiffres bidons",
        "make a chart of GDP, no dummy data please",
        "don't use made-up numbers, chart the GDP of Japan",
        "graphique du nombre de fake news par pays",
        "graphique des personnages imaginaires les plus populaires",
        "chart of mock interview success rates",
        "graphique des faux billets saisis par an (billets factices)",
        "chart the sample of values from my survey",
    ],
)
def test_a_word_of_fiction_that_is_no_ask_for_made_up_figures_draws_nothing(ask):
    """Review of audit 4: a refusal of made-up figures, or a subject that is fake or imaginary, is not « un exemple
    fictif »: figures no one gave are refused, never drawn under an « Exemple fictif » tag."""
    from types import SimpleNamespace

    from birds.harness.guard import ToolError
    from birds.harness.tools.chart import asks_example, make_chart

    assert not asks_example(ask)
    ctx = SimpleNamespace(charts=[], request=ask, message=ask, fetched=[], lang="fr", step_info=None,
                          carried_chart=None, edit_of=None, prior="")  # fmt: skip
    with pytest.raises(ToolError):
        make_chart({"title": "G", "type": "bar", "columns": ["x", "y"], "rows": [["A", 12], ["B", 17]]}, ctx)
    assert not ctx.charts


@pytest.mark.parametrize(
    "ask",
    [
        "fais un graphique avec des données fictives",
        "un exemple fictif de graphique en barres",
        "invente des chiffres et fais un graphique",
        "je n'ai pas de chiffres, invente des données pour un graphique",
        "make a bar chart with dummy data",
        "mock up a bar chart with placeholder values",
        "données d'exemple pour une démo, en camembert",
    ],
)
def test_an_ask_for_made_up_figures_is_read(ask):
    from birds.harness.tools.chart import asks_example

    assert asks_example(ask)


@pytest.mark.parametrize("ask", ["fais un graphique des ventes par trimestre", "graphique du nombre de fake news par pays"])
def test_the_demo_draws_no_figures_no_one_gave(client, ask):
    """Review of audit 4: the demo drew « Part des demandes par type » (made up, tagged « non vérifiés ») for any chart
    ask without figures. As live, it now draws none and offers the ways to a true chart."""
    a = _answer(client, ask)
    assert not a.get("charts")
    assert "Aucun chiffre n'est inventé" in a["content"]
    assert [x["label"] for x in a["demo_next"]] == ["Avec mes chiffres", "PIB France et Japon", "Un exemple fictif"]
    en = _answer(client, "make a chart of quarterly sales", lang="en")
    assert not en.get("charts") and "No figure is made up" in en["content"]


def test_the_demo_example_and_the_previous_answer_are_tagged_as_such(client):
    made_up = _answer(client, "fais un graphique avec des données fictives")
    assert [c["source"] for c in made_up["charts"]] == ["example"]
    hist = [{"role": "user", "content": "Donne les ventes"},
            {"role": "assistant", "content": "Ventes : T1 120, T2 150, T3 90, T4 200."}]  # fmt: skip
    theirs = _answer(client, "mets ça en graphique", history=hist)
    chart = theirs["charts"][0]
    assert chart["source"] == "answer" and [r[1] for r in chart["rows"]] == [120, 150, 90, 200]


def test_an_unrecorded_papers_search_in_the_demo_is_not_said_to_find_nothing(client):
    """« No work found » on lithium batteries would be false: the demo says the search is not in its recording."""
    a = _answer(client, "Find recent papers on lithium batteries", lang="en")
    assert "No work found" not in a["content"] and "not part of the demo recording" in a["content"]


def test_a_public_series_in_english_has_an_english_unit(client):
    """« Md$ » and « % PIB » are French: the English chart says « US$ bn » (review of audit 4)."""
    en = _answer(client, "Chart of the GDP of France and Japan since 2010", lang="en")
    assert en["charts"][0]["unit"] == "US$ bn" and "Md$" not in en["content"]
    fr = _answer(client, "Graphique du PIB de la France et du Japon depuis 2010")
    assert fr["charts"][0]["unit"] == "Md$"
