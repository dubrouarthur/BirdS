"""Use actual native slide bytes and an untrusted embedded script. Only the opening slide changes."""

import base64
import hashlib
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from birds.canvas import birddeck
from birds.harness import deckcode
from birds.web import native_slides
from birds.web.server import create_app
from birds.web.settings import Settings

API = "/api/office/native"
POSTER = {"id": "deck", "cover": "poster"}


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as test:
        yield test


def _source(tmp_path, monkeypatch, *, photo=False):
    if photo:
        Image.new("RGB", (380, 260), "#c2a748").save(tmp_path / "photo.png")
        (tmp_path / "images.json").write_text(json.dumps(
            [{"id": "img1", "file": "photo.png", "ratio": 380/260, "alt": "Ravioli", "credit": "Studio"}]))
    with monkeypatch.context() as patch:
        patch.setattr(birddeck, "ART_VERSION", 9)
        deck = birddeck.Deck("Ravioli", "Histoire, préparation et variantes d'une pâte farcie millénaire",
                             theme="warm", folder=tmp_path)
        deck.cover(image="img1" if photo else None, kicker="Spécialité culinaire", notes="Introduction")
        deck.bullets("Variantes", ["Sauge et courge.", "Ricotta et épinards."], notes="Garnitures")
        deck.chart("Ventes", "column", ["Avril", "Mai", "Juin"], {"Ventes": [30, 45, 80]},
                   message="Les ventes ont plus que doublé.", source="Registre")
        deck.save(sources_slide=False)
    return (tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text())


def _embed(raw, meta):
    return deckcode.embed(raw, 'raise RuntimeError("never run the embedded code")',
                          {"fp": deckcode.fingerprint(raw), **meta})


def _request(client, raw, *edits):
    return client.post(API, json={"name": "Menu.pptx", "data": base64.b64encode(raw).decode(),
                                  "sha256": hashlib.sha256(raw).hexdigest(), "edits": edits})


def _parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {name: z.read(name) for name in z.namelist()}


def test_four_cover_changes_preserve_content_and_unrelated_parts(client, tmp_path, monkeypatch):
    original, manifest = _source(tmp_path, monkeypatch)
    raw = _embed(original, manifest)
    parts = _parts(original)
    assert any("/embeddings/" in name for name in parts)
    assert set(_request(client, raw).json()["covers"]) == {"auto", "poster", "gallery", "editorial"}
    for style in ("poster", "editorial", "gallery", "auto"):
        response = _request(client, raw, {"id": "deck", "cover": style})
        assert response.status_code == 200
        result = response.json()
        raw = base64.b64decode(result["data"], validate=True)
        assert hashlib.sha256(raw).hexdigest() == result["sha256"]
        assert result["theme"] == "warm" and style not in result["covers"]
        assert not deckcode.embedded(raw)
        current = _parts(raw)
        assert current.keys() == parts.keys()
        assert current["ppt/slides/slide1.xml"] != parts["ppt/slides/slide1.xml"]
        for name, blob in parts.items():
            if name not in (native_slides.TYPES, native_slides.RELS, "ppt/slides/slide1.xml"):
                assert current[name] == blob, name
        pages = Presentation(io.BytesIO(raw)).slides
        assert pages[0].notes_slide.notes_text_frame.text == "Introduction"
        assert pages[1].notes_slide.notes_text_frame.text == "Garnitures"
        assert [s.text for s in pages[0].shapes if s.has_text_frame and s.text] == [
            "Ravioli", "SPÉCIALITÉ CULINAIRE", manifest["subtitle"]]
    assert any(s.name == "Bird · still-life" for s in pages[0].shapes)
    assert any(b.get("thumb") for b in result["blocks"] if b["page"] == 1 and b.get("label") == "group")
    # The inert marker on a revised cover must not authorize overwriting a manual title.
    block = next(b for b in result["blocks"] if b["text"] == "Ravioli")
    manual = _request(client, raw, {"id": block["id"], "text": "Autre titre"}).json()
    assert "covers" not in manual
    assert _request(client, base64.b64decode(manual["data"]), POSTER).status_code == 422


def test_require_matching_manifest_exact_geometry_and_only_managed_objects(client, tmp_path, monkeypatch):
    source, meta = _source(tmp_path, monkeypatch)
    raw = _embed(source, meta)
    for edits in ([{**POSTER, "theme": "prism"}], [{**POSTER, "cover": "custom"}],
                  [POSTER, {"id": "s1:0", "text": "Ravioli"}]):
        assert _request(client, raw, *edits).status_code == 422
    rejected = [source, _embed(source, {**meta, "fp": "0"*24}), _embed(source, {**meta, "title": "Pâtes"}),
                _embed(*_source(tmp_path, monkeypatch, photo=True))]
    for change in ("resize", "extra", "move"):
        doc = Presentation(io.BytesIO(source))
        if change == "extra":
            doc.slides[0].shapes.add_textbox(*[Inches(1)]*4).text = "Annotation à préserver"
        elif change == "move":
            doc.slides[0].shapes.title.left = Inches(2)
        else:
            doc.slide_width = Inches(10)
        buf = io.BytesIO()
        doc.save(buf)
        rejected.append(_embed(buf.getvalue(), meta))  # even when the fingerprint was recomputed
    for payload in rejected:
        inspection = _request(client, payload)
        assert inspection.status_code == 200 and "covers" not in inspection.json()
        assert _request(client, payload, POSTER).status_code == 422


def test_fontless_server_accepts_only_original_text_bounds(client, tmp_path, monkeypatch):
    raw = _embed(*_source(tmp_path, monkeypatch))
    monkeypatch.setattr(birddeck, "_font", lambda *a, **k: None)
    assert _request(client, raw, POSTER).status_code == 200


def test_editor_without_system_fonts_matches_the_runners_serif_cover(client, tmp_path, monkeypatch):
    # A real v10 food cover with a 110-pt serif title. Estimating widths
    # instead changes it to 100-pt Arial and makes its cover menu disappear.
    d = birddeck.Deck("Ravioli", "Le bilan du semestre", theme="warm", folder=tmp_path)
    d.cover(kicker="ATELIER")
    d.bullets("Menu", ["Sauge et courge.", "Ricotta et épinards."])
    d.save(sources_slide=False)
    raw = _embed((tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text()))
    monkeypatch.setattr(birddeck, "_FONT_FILES", {True: (), False: ()})
    monkeypatch.setattr(birddeck, "_fonts", {})
    assert "poster" in _request(client, raw).json()["covers"]
    saved = _request(client, raw, POSTER).json()
    assert "gallery" in saved["covers"]
    raw = base64.b64decode(saved["data"])
    assert _request(client, raw, {"id": "deck", "cover": "gallery"}).status_code == 200


@pytest.mark.parametrize("title,subtitle", [
    ("La tour Eiffel", "Histoire et construction"),
    ("Les vitraux de la cathédrale", "Lire la lumière à travers le verre"),
    ("Paris à l’aube", "La tour Eiffel dans l’histoire du paysage parisien"),
])
@pytest.mark.parametrize("version", [11, birddeck.ART_VERSION])
def test_illustrated_cover_menu_survives_new_art_and_preserves_other_pages(
    client, tmp_path, monkeypatch, title, subtitle, version,
):
    with monkeypatch.context() as patch:
        patch.setattr(birddeck, "ART_VERSION", version)
        deck = birddeck.Deck(title, subtitle, theme="auto", folder=tmp_path)
        deck.cover(kicker="Patrimoine")
        deck.bullets("Lire une façade", [("La forme", "Observer le contour."), ("Le détail", "Les matériaux.")])
        deck.save(sources_slide=False)
    raw = _embed((tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text()))
    styles = _request(client, raw).json()["covers"]
    assert styles
    style = next(k for k in styles if k != "auto")
    result = _request(client, raw, {"id": "deck", "cover": style}).json()
    new = base64.b64decode(result["data"])
    assert _parts(raw)["ppt/slides/slide2.xml"] == _parts(new)["ppt/slides/slide2.xml"]
    assert "auto" in _request(client, new).json()["covers"]
