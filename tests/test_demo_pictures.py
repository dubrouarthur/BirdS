"""« Montre-moi des photos du Mont-Saint-Michel » in demo mode (UX lot 2, 29/11/2026): before, the generic « Je suis
Bird » answer and no picture; now the recorded free-licence pictures, each with its author, licence and source page,
served from static/demo (never a third-party host), or, for another subject, an honest line. No network, no model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from birds.web.backends import pick_scenario
from birds.web.server import create_app
from birds.web.settings import Settings

STATIC = Path(__file__).resolve().parents[1] / "birds" / "web" / "static"


@pytest.fixture(scope="module")
def client():
    app = create_app(Settings(demo_delay=0.0, rate_limit=0, signing_secret=b"k" * 32, signing="configured"))
    with TestClient(app) as c:
        yield c


def answer(client, text: str, lang: str) -> dict:
    r = client.post("/api/chat", json={"messages": [{"role": "user", "content": text}], "lang": lang})
    assert r.status_code == 200, r.text
    events = [json.loads(f[6:]) for f in r.text.split("\n\n") if f.startswith("data: ")]
    return next(e for e in events if e["type"] == "answer")


@pytest.mark.parametrize(
    "text",
    ["Montre-moi des photos du Mont-Saint-Michel", "Show me pictures of Mont-Saint-Michel", "une photo de chaton"],
)
def test_a_picture_ask_is_the_pictures_scenario(text):
    assert pick_scenario(text) == "pictures"


@pytest.mark.parametrize(
    "text", ["Cherche des sources sur les petits modèles", "Fais une présentation avec des photos"]
)
def test_other_asks_keep_their_scenario(text):
    assert pick_scenario(text) != "pictures"


@pytest.mark.parametrize(
    ("text", "lang"),
    [("Montre-moi des photos du Mont-Saint-Michel", "fr"), ("Show me pictures of Mont-Saint-Michel", "en")],
)
def test_recorded_pictures_are_credited_and_served_here(client, text, lang):
    got = answer(client, text, lang)
    pics = got["web_images"]
    assert len(pics) == 3
    for p in pics:
        assert p["free"] and p["licence"] and p["credit"].count(" — ") == 2
        assert p["src"].startswith("/static/demo/") and (STATIC / p["src"].removeprefix("/static/")).is_file()
        assert p["page"].startswith("https://www.flickr.com/photos/")
    assert "Je suis" not in got["content"] and "I am" not in got["content"]
    served = client.get(pics[0]["src"])
    assert served.status_code == 200 and served.headers["content-type"] == "image/webp"


def test_another_subject_says_what_the_demo_holds(client):
    got = answer(client, "Montre-moi une photo de la tour Eiffel", "fr")
    assert got["web_images"] == []
    assert "tour Eiffel" in got["content"] and "licence libre" in got["content"]
