"""Continuity in demo mode (docs/UX.md, lot 2): every next step the demo offers under a canvas turn makes a new
version of the artifact. A chip that ends in « En mode démo, je sais… » is a dead end, never offered."""

import json

import pytest
from fastapi.testclient import TestClient

from birds.harness import nextsteps
from birds.web.server import Settings, create_app

CREATE = {
    ("deck", "fr"): "Fais une présentation sur le télétravail en 2026",
    ("doc", "fr"): "Rédige un rapport sur la mobilité douce à Lyon",
    ("code", "fr"): "Crée une page web pour un club de vélo",
    ("deck", "en"): "Make a presentation about remote work in 2026",
    ("doc", "en"): "Write a report on cycling in Lyon",
    ("code", "en"): "Create a web page for a cycling club",
}
# the chips followups.js offers under a demo page (from canvas_web.ref hints): the demo scripts each of them
CODE = {
    "fr": [
        "Améliore l'affichage de la page sur mobile.",
        "Ajoute un mode sombre automatique à la page.",
        "Rends la page accessible au clavier et aux lecteurs d'écran.",
        "Ajoute des animations douces à la page.",
        "Ajoute un peu d'interaction en JavaScript à la page.",
    ],
    "en": [
        "Improve the page's layout on mobile.",
        "Add an automatic dark mode to the page.",
        "Improve the page's keyboard and screen reader access.",
        "Add subtle animations to the page.",
        "Add some JavaScript interaction to the page.",
    ],
}


def _events(r):
    return [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]


def _final(events):
    return next((e for e in events if e["type"] == "canvas" and e.get("phase") == "final"), None)


def _chips(kind, lang):
    if kind == "code":
        return CODE[lang]
    return [x["prompt"] for x in nextsteps.demo(kind, lang)]


CASES = [(k, lg, p) for (k, lg) in CREATE for p in _chips(k, lg)]


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


@pytest.mark.parametrize(("kind", "lang", "prompt"), CASES, ids=[f"{k}-{lg}-{p[:24]}" for k, lg, p in CASES])
def test_every_demo_chip_makes_a_new_version(client, kind, lang, prompt):
    ask = CREATE[(kind, lang)]
    first = _events(client.post("/api/chat", json={"messages": [{"role": "user", "content": ask}], "lang": lang}))
    made = _final(first)
    assert made, f"{ask!r} opened no canvas"
    answer = next(e["content"] for e in first if e["type"] == "answer")
    canvas = {"aid": made["aid"], "version": made.get("version", 1), "doc": made["doc"], "open": True}
    second = _events(client.post("/api/chat", json={
        "messages": [{"role": "user", "content": ask}, {"role": "assistant", "content": answer},
                     {"role": "user", "content": prompt}],
        "lang": lang, "canvas": canvas}))  # fmt: skip
    edited = _final(second)
    said = next((e["content"] for e in second if e["type"] == "answer"), "")
    assert edited, f"{prompt!r} made no new version: {said[:120]!r}"
    assert edited["aid"] == made["aid"] and edited["doc"] != made["doc"]
    assert "En mode démo, je sais" not in said and "In demo mode I can" not in said


def test_demo_offers_chips_for_a_chart_and_a_web_search():
    for kind in ("chart", "search"):
        for lang in ("fr", "en"):
            assert len(nextsteps.demo(kind, lang)) >= 2
