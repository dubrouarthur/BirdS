"""Chat audit 4 (2026-12-03): the demo answers « quelle heure » with the time (never a meeting slot), in the language
the person writes in; English cards carry English units and holiday names."""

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


def _answer(c, words: str, lang: str = "fr", tz: str = "Europe/Paris") -> dict:
    body = {"messages": [{"role": "user", "content": words}], "lang": lang, "tz": tz}
    r = c.post("/api/chat", headers={"X-Bird-Mode": "demo"}, json=body)
    evs = [json.loads(ln[5:]) for ln in r.text.splitlines() if ln.startswith("data:") and ln[5:].strip().startswith("{")]
    return next(e for e in reversed(evs) if e.get("type") == "answer")


def test_what_time_is_it_gives_the_time_not_a_slot(client):
    a = _answer(client, "Quelle heure est-il à Tokyo ?")
    assert a["content"].startswith("Il est **"), a["content"]
    assert "à Tokyo (" in a["content"] and "de plus qu'à Paris" in a["content"]
    assert "Créneau" not in a["content"]
    w = next(w for w in a["widgets"] if w["type"] == "clock")
    assert w["mode"] == "time"


def test_a_slot_ask_still_gives_the_slot(client):
    a = _answer(client, "Trouve un créneau commun entre Paris et Tokyo")
    assert "réneau" in a["content"] and not a["content"].startswith("Il est")


def test_the_demo_answers_in_the_language_of_the_message(client):
    a = _answer(client, "convert 100 euros to dollars", lang="fr")
    assert "at the" in a["content"] or "rate" in a["content"], a["content"]
    assert "au taux" not in a["content"]
    b = _answer(client, "convertis 100 euros en dollars", lang="fr")
    assert "au taux" in b["content"] or "taux" in b["content"], b["content"]


def test_the_time_in_english_reads_well(client):
    a = _answer(client, "what time is it in New York?", lang="en")
    assert "behind Paris" in a["content"] and "behind of" not in a["content"], a["content"]


def test_a_photo_ask_the_demo_has_no_recording_for_points_to_one_it_has(client):
    a = _answer(client, "Montre-moi des photos d'Unesco")
    assert "Mont-Saint-Michel" in a["content"]
    assert a["demo_next"] == [{"label": "Photos du Mont-Saint-Michel", "prompt": "Montre-moi des photos du Mont-Saint-Michel"}]


def test_english_cards_carry_english_units_and_holiday_names(client):
    gdp = _answer(client, "Compare the GDP of France and Japan since 2010", lang="en")
    assert "US$ bn" in gdp["content"] and "Md$" not in gdp["content"]
    assert all("Md$" not in json.dumps(c) for c in gdp.get("charts") or [])
    brief = _answer(client, "My morning brief for Lyon", lang="en")
    assert "Christmas Day" in brief["content"] and "Jour de Noël" not in brief["content"]
    cal = _answer(client, "Public holidays 2026 in France", lang="en")
    assert "New Year's Day" in cal["content"] and "1er janvier" not in cal["content"]
    w = next(w for w in cal["widgets"] if w["type"] == "calendar")
    assert any(h["name"] == "Jour de Noël" and h["alt"] == "Christmas Day" for h in w["holidays"])  # official name kept
    fr = _answer(client, "Jours fériés 2026")
    wf = next(w for w in fr["widgets"] if w["type"] == "calendar")
    assert "1er janvier" in fr["content"] and all(not h["alt"] for h in wf["holidays"])


def test_the_first_frame_is_in_the_browsers_language(client):
    from birds.web.assets import page_lang

    assert page_lang(None) == "fr" and page_lang("") == "fr" and page_lang("*") == "fr"
    assert page_lang("en-US,en;q=0.9") == "en"
    assert page_lang("en-GB,fr;q=0.5") == "fr"  # any French: French (core.js detectLang)
    assert page_lang("de-DE") == "en"
    fr = client.get("/")
    assert "Accept-Language" in fr.headers["vary"]
    assert '<html lang="fr"' in fr.text and "Écrivez à Bird" in fr.text
    en = client.get("/", headers={"Accept-Language": "en-US,en;q=0.9"})
    assert '<html lang="en"' in en.text and 'placeholder="Write to Bird…"' in en.text
    assert "<title>Bird — small model, real work</title>" in en.text
    assert 'data-i18n-placeholder="composer.placeholder"' in en.text  # the keys stay for app.js
    assert "Par quoi commençons" not in en.text


def test_a_holiday_named_by_its_date_is_not_followed_by_the_same_date(client):
    # review of audit 4: « Les premiers : 1er janvier (1er janvier 2026) » read twice the same day
    fr = _answer(client, "Combien de jours fériés en 2026 ?")
    assert "1er janvier (jeudi)" in fr["content"], fr["content"]
    assert "1er janvier (1er janvier" not in fr["content"] and "1er mai (1er mai" not in fr["content"]
    assert "Lundi de Pâques (6 avril 2026)" in fr["content"] or "lundi de Pâques (6 avril 2026)" in fr["content"]
