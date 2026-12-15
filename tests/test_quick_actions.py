"""The quick actions of the home screen (birds/web/static/quick-actions.js), evaluated end to end on the demo server:
each template, as the starter or « / » puts it in the message box, in FR and EN, starts the module it promises
(the code canvas, a deck, a document, a chart, a map, a forecast, a draft, a sourced search, a function in the
chat). The templates are read from i18n.js itself. Lot 1 of the UX audit, 28/11/2026. No network, no model."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.harness import intents
from birds.web.backends import pick_scenario
from birds.web.server import create_app
from birds.web.settings import Settings

I18N = Path(__file__).resolve().parents[1] / "birds" / "web" / "static" / "i18n.js"


def templates() -> list[tuple[str, str, str]]:
    src = I18N.read_text(encoding="utf-8")
    en_at = src.index("  en: {")
    return [
        (lang, key, text)
        for lang, part in (("fr", src[:en_at]), ("en", src[en_at:]))
        for key, text in re.findall(r'"qa\.(\w+)\.tpl": "((?:[^"\\]|\\.)*)"', part)
    ]


@pytest.fixture(scope="module")
def client():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing_secret=b"k" * 32, signing="configured"))
    with TestClient(app) as c:
        yield c


def turn(client, text: str, lang: str) -> list[dict]:
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "lang": lang})
    assert r.status_code == 200, r.text
    return [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]


def module_of(events: list[dict]) -> str:
    """What the turn produced, in the words of the catalogue."""
    canvas = [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    if canvas:
        return {"code": "site", "deck": "deck", "doc": "doc"}.get(canvas[-1].get("kind"), canvas[-1].get("kind"))
    answer = next((e for e in events if e["type"] == "answer"), None) or {}
    kinds = {w.get("type") for w in answer.get("widgets") or []} | {
        w.get("type") for e in events if e["type"] == "widget" for w in e.get("widgets") or []
    }
    if "entity" in kinds or any(e["type"] == "step" and e.get("tool") == "lookup_entity" for e in events):
        # the Wikipedia card (entity.js); the demo replays only recorded pages, an unrecorded figure says so
        return "entity"
    if "recipe" in kinds:
        return "recipe"  # the recipe card (recipe.js), from the demo's own recipe pages
    if "brief" in kinds:
        return "brief"  # the morning brief (brief.js): its own card, the weather inside it
    if "places" in kinds:
        return "map"
    if "weather" in kinds:
        return "weather"
    if answer.get("charts"):
        return "chart"
    if answer.get("draft_email"):
        return "mail"
    if re.search(r"```(?:python|javascript)", answer.get("content") or ""):
        return "code"
    if answer.get("sources"):
        return "search"
    return "plain"


EXPECTED = {"site": "site", "deck": "deck", "doc": "doc", "cr": "doc", "chart": "chart", "map": "map",
            "weather": "weather", "mail": "mail", "search": "entity", "code": "code", "brief": "brief",
            # « Tableur »: its request waits while the file picker opens; sent without a file, an ordinary answer
            # (with the file, the workbook module's audit: tests/test_workbook_api.py)
            "sheet": "plain", "kpi": "plain", "recipe": "recipe"}  # fmt: skip


@pytest.mark.parametrize(("lang", "key", "text"), templates())
def test_each_template_starts_its_module(client, lang, key, text):
    assert key in EXPECTED, key
    events = turn(client, text, lang)
    if key == "kpi":
        # The picker may have been cancelled. Never invent a dataset, web app or deck.
        answer = next(e for e in events if e["type"] == "answer")
        assert not answer.get("files") and "CSV" in answer["content"]
        assert not any(e["type"] in {"canvas", "error"} for e in events)
    got = module_of(events)
    assert got == EXPECTED[key], f"{lang} {key}: « {text} » gave {got}"


def test_a_site_for_a_business_in_a_town_is_a_page_not_a_map():
    for q in ("Crée un mini-site vitrine pour ma boulangerie à Lyon", "Build a small website for my bakery in Lyon"):
        assert not [i for i in intents.detect(q, False, "fr") if i.tool == "find_places"], q
    # the guard is narrow: a map ask still is one
    assert any(i.tool == "find_places" and i.args for i in intents.detect("boulangeries près de la gare de Lyon"))


def test_the_home_examples_lean_on_public_sources(client):
    """The large cards ask about public subjects (02/12/2026, owner): a figure of history opens its Wikipedia card,
    the chart draws an official series (Eurostat), the deck, page and document are about a real subject; never a
    bare web search, never figures the model would have to make up."""
    src = I18N.read_text(encoding="utf-8")
    en_at = src.index("  en: {")
    for part in (src[:en_at], src[en_at:]):
        tpl = dict(re.findall(r'"qa\.(\w+)\.tpl": "((?:[^"\\]|\\.)*)"', part))
        assert not re.search(r"(?i)\b(?:web|cherche|search)\b", tpl["search"]), tpl["search"]
        assert not re.search(r"\d+\s*,\s*[TQ]\d", tpl["chart"]), tpl["chart"]  # no figures to type in
        assert tpl["chart"].lower().count("pib") + tpl["chart"].lower().count("gdp") == 1  # one series, both langs
    for lang, ask, src in (("fr", "Graphique du PIB de la France et du Japon depuis 2010", "Banque mondiale"),
                           ("en", "Chart the GDP of France and Japan since 2010", "World Bank")):  # fmt: skip
        answer = next(e for e in turn(client, ask, lang) if e["type"] == "answer")
        assert answer["charts"] and src in answer["content"], (lang, answer["content"])
    steps = [e for e in turn(client, "Qui était Marie Curie ?", "fr") if e["type"] == "step"]
    assert steps and steps[0]["tool"] == "lookup_entity" and steps[0]["arguments"] == {"name": "Marie Curie"}


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_an_entry_the_demo_did_not_record_is_never_a_dead_end(client, lang):
    """Not in the recording (Wikipedia was out of reach when the examples were set): the demo says which source the
    real model reads (Wikipedia, never « official ») and offers cards it does hold, one click away."""
    ask = "Qui était Marie Curie ?" if lang == "fr" else "Who was Marie Curie?"
    answer = next(e for e in turn(client, ask, lang) if e["type"] == "answer")
    assert "Wikip" in answer["content"] and "official" not in answer["content"] and "officielle" not in answer["content"]
    nxt = answer.get("demo_next") or []
    assert 2 <= len(nxt) <= 3
    for chip in nxt:  # every chip opens a recorded card or chart
        a = next(e for e in turn(client, chip["prompt"], lang) if e["type"] == "answer")
        assert a["widgets"] or a["charts"], chip


@pytest.mark.parametrize(("lang", "ask", "words"), [
    ("fr", "Fais une présentation sur la tour Eiffel", ("1889", "Gustave Eiffel", "330 m")),
    ("en", "Make a presentation about the Eiffel Tower", ("1889", "Gustave Eiffel", "330 m")),
    ("fr", "Rédige une note de synthèse sur la Révolution française", ("14 juillet 1789", "Bastille", "Directoire")),
    ("en", "Write a short report on the French Revolution", ("14 July 1789", "Bastille", "Directory")),
    ("fr", "Crée un mini-site sur les châteaux de la Loire", ("Chambord", "Chenonceau", "Unesco")),
    ("en", "Build a mini-site about the castles of the Loire Valley", ("Chambord", "Chenonceau", "Unesco")),
])  # fmt: skip
def test_the_public_subject_examples_get_content_about_their_subject_in_the_demo(client, lang, ask, words):
    """The home examples' demo content is about the subject, in the chat's language, and says it is scripted: never
    the generic business pilot (review 02/12/2026)."""
    canvas = [e for e in turn(client, ask, lang) if e["type"] == "canvas" and e.get("phase") == "final"][-1]
    text = json.dumps(canvas["doc"], ensure_ascii=False)
    for w in words:
        assert w in text, (ask, w)
    for business in ("pilote", "pilot", "équipes pilotes", "Les usages progressent"):
        assert business not in text, (ask, business)
    assert ("scripté" if lang == "fr" else "scripted") in text


def test_the_english_demo_report_is_written_in_english(client):
    canvas = [e for e in turn(client, "Write a report on the sales team's CRM project", "en")
              if e["type"] == "canvas" and e.get("phase") == "final"][-1]  # fmt: skip
    text = json.dumps(canvas["doc"], ensure_ascii=False)
    assert "Summary" in text and "Synthèse" not in text and "Ce rapport" not in text


def test_the_demo_writes_a_single_function_in_the_chat():
    assert pick_scenario("Écris une fonction Python qui vérifie qu'un IBAN est valide") == "function"
    assert pick_scenario("Write a Python function that checks an IBAN is valid") == "function"
    assert pick_scenario("Bonjour, qui es-tu ?") == "plain"
