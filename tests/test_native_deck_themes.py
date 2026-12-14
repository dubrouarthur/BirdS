"""Palette changes through the two real native PowerPoint editing boundaries."""

import base64
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from birds.canvas import birddeck, officemap
from birds.harness import deckcode
from birds.web.server import create_app
from birds.web.settings import Settings

API = "/api/office/native"


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(rate_limit=0, demo_delay=0))) as c:
        yield c


def _deck(folder, theme, *, extra=False):
    if extra:
        Image.new("RGB", (380, 260), "#b04070").save(folder / "exhibit.png")
        (folder / "images.json").write_text(json.dumps([{"id": "img1", "file": "exhibit.png", "ratio": 380/260,
                                                        "alt": "Les ateliers", "credit": "Studio"}]))
    deck = birddeck.Deck("La fabrique", theme=theme, folder=folder)
    deck.cover(kicker="Production", notes="Les ateliers ouvrent en septembre.")
    deck.bullets("Les objectifs", ["Concevoir les modèles.", "Former les techniciens."], notes="Le budget reste à valider.")
    if extra:
        deck.image_text("Accueillir les visiteurs", "img1", text="Les équipes assurent les visites le vendredi.")
        deck.chart("Visites des ateliers", "column", ["Avril", "Mai", "Juin"], {"Entrées": [30, 45, 80]},
                   message="La fréquentation a plus que doublé depuis avril.", source="Registre des visites")
    deck.save(sources_slide=False)
    return (folder / "out.pptx").read_bytes()


def _body(raw):
    return {"name": "La fabrique.pptx", "data": base64.b64encode(raw).decode()}


def _parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {key: z.read(key) for key in z.namelist()}


def _geometry(raw):
    doc = Presentation(io.BytesIO(raw))
    return [(page.slide_id, [(shape.shape_id, shape.left, shape.top, shape.width, shape.height,
                              shape.text if shape.has_text_frame else None) for shape in page.shapes])
            for page in doc.slides]


@pytest.mark.parametrize("base", birddeck.THEMES)
def test_chat_recognises_all_native_palettes_including_short_decks(tmp_path, base):
    raw = _deck(tmp_path, base)
    assert officemap.bird_look(Presentation(io.BytesIO(raw))) == base
    new = "prism" if base != "prism" else "lagoon"
    out, log = officemap.apply(raw, "Report.pptx", [{"op": "set_theme", "theme": new}])
    if base == "night":
        assert log[0].startswith("refused")
        return
    assert out and log[0].startswith(f"set_theme theme {base} -> {new}:")
    assert officemap.bird_look(Presentation(io.BytesIO(out))) == new
    assert _geometry(out) == _geometry(raw)


def test_native_two_theme_edits_preserve_photos_charts_notes_and_geometry(client, tmp_path):
    original = _deck(tmp_path, "prism", extra=True)
    raw = deckcode.embed(original, "never run", {"theme": "prism"})
    parts = _parts(original)
    assert any("/media/" in name for name in parts)
    assert any("/notesSlides/" in name for name in parts)
    assert any("/embeddings/" in name for name in parts)
    state = client.post(API, json=_body(raw)).json()
    assert state["theme"] == "prism"
    for new in ("modern", "alpine"):
        change = {"id": "deck", "theme": new}
        response = client.post(API, json={**_body(raw), "sha256": state["sha256"], "edits": [change]})
        assert response.status_code == 200
        result = response.json()
        assert result["theme"] == new
        raw = base64.b64decode(result["data"], validate=True)
        assert _geometry(raw) == _geometry(original)
        assert deckcode.embedded(raw) is None
        current = _parts(raw)
        assert current.keys() == parts.keys()
        for name, blob in parts.items():
            if not name.startswith(("ppt/slides/slide", "ppt/charts/chart")) and name not in (
                    "[Content_Types].xml", "ppt/_rels/presentation.xml.rels"):
                assert current[name] == blob, name
        assert current["ppt/charts/chart1.xml"] != parts["ppt/charts/chart1.xml"]
        assert current["ppt/slides/slide1.xml"] != parts["ppt/slides/slide1.xml"]
        state = client.post(API, json=_body(raw)).json()
        assert state["theme"] == new and state["blocks"] == result["blocks"]
        assert state["sha256"] == result["sha256"]
        assert officemap.bird_look(Presentation(io.BytesIO(raw))) == new


def test_native_requires_bird_origin_matches_and_an_isolated_edit(client, tmp_path):
    raw = _deck(tmp_path, "lagoon")
    state = client.post(API, json=_body(raw)).json()
    assert state["theme"] == "lagoon"
    op = {"id": "deck", "theme": "prism"}
    for edits in ([op, {"id": state["blocks"][0]["id"], "color": "#000000"}], [{**op, "page": 1}],
                  [{**op, "theme": "unknown"}], [{**op, "theme": "night"}], [{**op, "theme": "lagoon"}]):
        assert client.post(API, json={**_body(raw), "sha256": state["sha256"], "edits": edits}).status_code == 422
    assert client.post(API, json={**_body(raw), "sha256": "0"*64, "edits": [op]}).status_code == 409
    # A third-party file using the exact same colours must not expose the command.
    p = Presentation(io.BytesIO(raw))
    p.core_properties.author = "Studio"
    out = io.BytesIO()
    p.save(out)
    body = _body(out.getvalue())
    other = client.post(API, json=body).json()
    assert "theme" not in other
    assert client.post(API, json={**body, "sha256": other["sha256"], "edits": [op]}).status_code == 422
    dark = _body(_deck(tmp_path, "night"))
    first = client.post(API, json=dark).json()
    assert first["theme"] == "night"
    assert client.post(API, json={**dark, "sha256": first["sha256"], "edits": [op]}).status_code == 422

@pytest.mark.parametrize('motif', ['horizon', 'facets', 'rosette', 'engraving', 'track', 'routes', 'vessel'])
def test_edited_native_designs_show_their_actual_art_in_the_editor(tmp_path, motif):
    from birds.web.native_slides import process

    deck = birddeck.Deck('La fabrique', theme='prism', motif=motif, folder=tmp_path)
    deck.cover()
    deck.bullets('Les objectifs', ['Concevoir les modèles.', 'Former les techniciens.'])
    deck.save(sources_slide=False)
    raw = (tmp_path / 'out.pptx').read_bytes()
    _, initial = process(raw, [])
    after, revised = process(raw, [{'id': 'deck', 'theme': 'dune'}])
    thumbs = [next(b.get('thumb') for b in blocks if b.get('label') == 'group') for blocks in (initial, revised)]
    assert all(thumbs) and thumbs[0] != thumbs[1]
    assert _geometry(after) == _geometry(raw)
