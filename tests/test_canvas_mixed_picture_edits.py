"""A picture edit is one part of a page revision, not a second version or an early answer."""

import json

import pytest
from fastapi.testclient import TestClient

from birds.canvas import codekit, images
from birds.web import canvas_web
from tests.test_canvas import _app, _canvas_body, _chat
from tests.test_canvas_code_create_pictures import _media, _page, _with_pictures
from tests.test_canvas_site_restyle import MIXED


def _edit(monkeypatch, words, *, reading=None, found=True):
    searches = []

    def search(query, _fetch, exclude, mid, *args, **kwargs):
        searches.append((query, exclude))
        return _media(query, mid, n=7) if found else None

    monkeypatch.setattr(images, "search_web", search)
    monkeypatch.setattr(codekit, "resolve_mode", lambda *a, **k: ("rules", ""))
    if reading:
        monkeypatch.setattr(canvas_web, "code_picture_edit", lambda *a: reading)
    doc = _with_pictures()
    # The model changed the theme and wording but left the original pictures in place.
    page = _page(doc).replace("<body>", '<body style="background:#E8590C">').replace(
        "<h1>Biarritz</h1>", "<h1>La côte</h1><p>Un nouveau guide.</p>")
    app, model = _app(["```html index.html\n" + page + "\n```"])
    lang = "en" if words.startswith(("Change", "Remove", "Add")) else "fr"
    with TestClient(app) as client:
        events = _chat(client, words, lang=lang, canvas=_canvas_body(doc))
    assert model.prompts
    prompt = json.loads(model.prompts[0])["messages"][-1]["content"]
    assert words in prompt
    if not found:
        assert "keep the page as it is" not in prompt and "garde la page telle quelle" not in prompt
    final, = [e for e in events if e["type"] == "canvas" and e["phase"] == "final"]
    answer = next(e for e in events if e["type"] == "answer")
    assert final["base"] == 2 and answer["canvas"]["version"] == 3
    html = _page(final["doc"])
    assert "#E8590C" in html and "Un nouveau guide." in html
    return html, searches, answer["content"]


@pytest.mark.parametrize("words", [
    "Mets tout le site en orange et retire les photos",
    "Retire les photos et réécris l’introduction",
    "Remove all pictures and rewrite the title",
])
def test_removing_photos_does_not_skip_the_other_edits(monkeypatch, words):
    html, searches, _ = _edit(monkeypatch, words)
    assert not searches
    assert "<img" not in html and 'data-bird="credits"' not in html


@pytest.mark.parametrize("found", [True, False])
def test_replacement_does_not_end_the_turn_even_when_the_photo_search_fails(monkeypatch, found):
    html, searches, said = _edit(monkeypatch, "Change the top picture and rewrite the title", found=found)
    assert searches and "images/grande-plage.jpg" in html
    if found:
        assert "images/biarritz.jpg" not in html and "images/biarritz-2.jpg" in html
        assert "Photo 1 — CC BY 2.0" not in html and "Jean Dupont" in html
    else:
        assert "images/biarritz.jpg" in html and ("aucune image" in said or "no free-licence" in said)


@pytest.mark.parametrize("op", ["replace", "remove"])
def test_mixed_addition_misread_as_a_destructive_edit_never_drops_existing_images(monkeypatch, op):
    html, searches, _ = _edit(monkeypatch, MIXED, reading={"op": op, "target": "all", "subject": ""})
    assert "images/biarritz.jpg" in html and "images/grande-plage.jpg" in html
    assert searches and html.count("<img") >= 3


def test_missing_new_pictures_do_not_block_text_and_style_edits(monkeypatch):
    html, searches, said = _edit(monkeypatch, MIXED, found=False)
    assert searches and html.count("<img") == 2 and "aucune image" in said


def test_mixed_removal_misread_as_a_replacement_never_fetches_pictures(monkeypatch):
    html, searches, _ = _edit(monkeypatch, "Remove all pictures and rewrite the title",
                              reading={"op": "replace", "target": "hero", "subject": ""})
    assert not searches and "<img" not in html
