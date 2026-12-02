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
            "weather": "weather", "mail": "mail", "search": "entity", "code": "code", "brief": "brief"}  # fmt: skip


@pytest.mark.parametrize(("lang", "key", "text"), templates())
def test_each_template_starts_its_module(client, lang, key, text):
    assert key in EXPECTED, key
    got = module_of(turn(client, text, lang))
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
    events = turn(client, "Graphique du chômage en France et en Allemagne depuis 2015", "fr")
    answer = next(e for e in events if e["type"] == "answer")
    assert answer["charts"] and "Eurostat" in answer["content"]
    steps = [e for e in turn(client, "Qui était Marie Curie ?", "fr") if e["type"] == "step"]
    assert steps and steps[0]["tool"] == "lookup_entity" and steps[0]["arguments"] == {"name": "Marie Curie"}


def test_the_demo_writes_a_single_function_in_the_chat():
    assert pick_scenario("Écris une fonction Python qui vérifie qu'un IBAN est valide") == "function"
    assert pick_scenario("Write a Python function that checks an IBAN is valid") == "function"
    assert pick_scenario("Bonjour, qui es-tu ?") == "plain"
