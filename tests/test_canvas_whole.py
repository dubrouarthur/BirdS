"""Whole-deliverable requests on an open deck or document (scripts/bench_canvas_whole.py, family « canvas_whole »).

Owner's report of 02/12/2026: « ajoute des images » on a 5-slide deck answered « I left the deck as it was »."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bench_canvas_whole as W  # noqa: E402

from birds.canvas import pictures  # noqa: E402
from birds.harness import office_media as om  # noqa: E402
from birds.web import canvas_web  # noqa: E402


@pytest.mark.parametrize("case", W.CASES, ids=[f"{c[1]}:{c[0]}" for c in W.CASES])
def test_a_whole_deliverable_request_ends_in_a_real_change(case):
    words, kind, want = case
    assert W.outcome(words, kind) == want


def _finder(found):
    def find(query, exclude, mid):
        found.append(query)
        return om.Media(id=mid, kind="web", data=b"\x89PNG", fmt="png", w=800, h=500, alt=query, title=query,
                        credit=f"Photo : {query.title()} — CC BY-SA 4.0 — Wikimedia Commons",
                        licence="CC BY-SA 4.0", source=f"https://commons.wikimedia.org/wiki/File:{len(found)}.jpg")  # fmt: skip

    return find


def test_add_pictures_on_the_live_deck_the_model_chooses_the_slides_and_the_answer_gives_the_credits(monkeypatch):
    """The owner's deck through the web stack: the model answers the picture plan (one structured call), the
    harness searches, places, credits; a new version, no patch, no « I left the deck as it was »."""
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _canvas_body, _chat

    searched: list[str] = []
    monkeypatch.setattr(canvas_web, "_finder", lambda *a, **k: _finder(searched))
    plan = {"header": "Gerard Larcher", "sections": [
        {"n": 2, "query": "Rambouillet town hall", "caption": "La mairie de Rambouillet"},
        {"n": 3, "query": "Luxembourg palace Senate", "caption": "Le palais du Luxembourg, siège du Sénat"},
        {"n": 4, "query": "statistics chart", "caption": "Chiffres"},
    ]}  # fmt: skip
    from birds.canvas import codekit

    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("hybrid", ""))  # a live endpoint: Bird decides
    app, llm = _app([json.dumps(plan, ensure_ascii=False)[len(pictures.PREFIX) :]])
    with TestClient(app) as client:
        events = _chat(client, "ajoute des images", canvas=_canvas_body(copy.deepcopy(W.LARCHER)))
    assert len(llm.prompts) == 1 and "[Images]" in llm.prompts[0]  # the model chose; it wrote no patch
    # « statistics chart » is refused by the check (never a photo for figures): three searches
    assert sorted(searched) == ["Gerard Larcher", "Luxembourg palace Senate", "Rambouillet town hall"]
    final = [e for e in events if e["type"] == "canvas"][-1]
    doc = final["doc"]
    assert final["phase"] == "final" and final["base"] == 2
    assert doc["cover"]["media"] and [b["id"] for b in doc["blocks"] if any(
        p.get("t") == "image" for p in b["parts"])] == ["b2", "b3"]  # fmt: skip
    media = [m for e in events if e["type"] == "canvas_media" for m in e["media"]]
    assert len(media) == 3 and all(m["credit"] for m in media)
    answer = next(e for e in events if e["type"] == "answer")
    text = answer["content"]
    assert "3 images libres de droits ajoutées" in text
    assert "Diapositive 3 « Maire de Rambouillet » : Photo : Rambouillet Town Hall — CC BY-SA 4.0" in text
    assert "laissé" not in text and "left the deck" not in text
    assert answer["canvas"]["version"] == 3


def test_nothing_found_leaves_the_deck_as_it_was_and_says_why(monkeypatch):
    from fastapi.testclient import TestClient

    from tests.test_canvas import _app, _canvas_body, _chat

    monkeypatch.setattr(canvas_web, "_finder", lambda *a, **k: (lambda q, ex, mid: None))
    app, _ = _app(["{}"])
    with TestClient(app) as client:
        events = _chat(client, "illustre la présentation", canvas=_canvas_body(copy.deepcopy(W.LARCHER)))
    assert not [e for e in events if e["type"] == "canvas" and e.get("phase") == "final"]
    answer = next(e for e in events if e["type"] == "answer")
    text = answer["content"]
    assert "aucune image libre de droits" in text and "rien n'a changé" in text


def test_the_titles_stand_in_and_skip_what_shows_nothing():
    doc = copy.deepcopy(W.LARCHER)
    n = pictures.plan(doc, "fr", None, None, asked=True)
    with_pic = [b["title"] for b in doc["blocks"] if any(p.get("t") == "image" for p in b["parts"])]
    assert n == 1 + len(with_pic) and "Chiffres clés" not in with_pic and "Conclusion" not in with_pic
    assert doc["cover"]["query"]
