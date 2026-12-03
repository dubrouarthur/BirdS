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
