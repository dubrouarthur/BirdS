"""Heritage artwork survives export, a thumbnail and source replay. No images are fetched."""
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck, deck_directions
from birds.harness import deckcode, deckrender
from birds.web import native_slides


@pytest.mark.parametrize("title,subtitle,art", [
    ("Paris à l’aube", "La tour Eiffel dans l’histoire du paysage parisien", "eiffel"),
    ("Les demeures de la Renaissance", "Les châteaux de la Loire et leurs jardins", "chateau"),
    ("Le patrimoine gothique", "Entre lumière et structure", "rose-window"),
    ("Les cathédrales gothiques", "De la voûte au vitrail", "rose-window"),
    ("Les vitraux de la cathédrale", "Lire la lumière à travers le verre", "rose-window"),
    ("Gothic architecture", "How light shapes the interior", "rose-window"),
])
def test_native_landmark_can_be_reopened(tmp_path, title, subtitle, art):
    d = birddeck.Deck(title, subtitle, theme="auto", folder=tmp_path)
    d.cover(kicker="Patrimoine")
    d.bullets("Lire une façade", [("La forme", "Observer le contour."), ("Le détail", "Identifier les matériaux.")])
    d.save(sources_slide=False)
    data = (tmp_path / "out.pptx").read_bytes()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    assert manifest["slides"][0]["illustration"] == art
    assert not deckrender.check(data, manifest, [], suggestions=[])
    cover = Presentation(tmp_path / "out.pptx").slides[0]
    assert cover.shapes.title.text == title
    assert not any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in cover.shapes)
    if art == "rose-window":
        rose, = [s for s in cover.shapes if s.name == "Bird · rosette"]
        assert rose.left + rose.width < cover.shapes.title.left and len(rose.shapes) == 20
    original, blocks = native_slides.process(data, [])
    assert original == data
    thumbs = [b.get("thumb") for b in blocks if b["page"] == 1 and b.get("label") == "group"]
    assert thumbs and all(thumbs)


@pytest.mark.parametrize("title,subtitle", [
    ("Le château d’eau", "La distribution de l’eau"),
    ("Les châteaux de sable", "Le long de la plage"),
    ("Le roman gothique", "La littérature fantastique"),
    ("Le viaduc", "Une comparaison avec la tour Eiffel"),
    ("Gustave Eiffel", "Un ingénieur et ses ponts"),
])
def test_no_incidental_landmark(title, subtitle):
    d = birddeck.Deck(title, subtitle, theme="auto")
    d.cover()
    assert not d.slides[0].get("illustration")


def test_a_previous_file_or_an_explicit_composition_wins(tmp_path, monkeypatch):
    Image.new("RGB", (580, 780), "purple").save(tmp_path / "art.png")
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "art.png", "credit": "Test CC BY"}]))
    for motif, kwargs in [("none", {}), ("waves", {}), ("auto", {"layout": "editorial"}), ("auto", {"image": "img1"})]:
        d = birddeck.Deck("Le patrimoine gothique", theme="auto", motif=motif, folder=tmp_path)
        d.cover(**kwargs)
        assert not d.slides[0].get("illustration")
        if "image" in kwargs:
            assert any(s.shape_type == MSO_SHAPE_TYPE.PICTURE for s in d.prs.slides[0].shapes)
    monkeypatch.setattr(birddeck, "ART_VERSION", 11)
    d = birddeck.Deck("Le patrimoine gothique", theme="auto")
    d.cover()
    assert d.theme == "copper" and not d.slides[0].get("illustration")


@pytest.mark.parametrize("topic", ["La tour Eiffel", "Les châteaux de la Loire", "Le patrimoine gothique"])
def test_open_creation_brief_avoids_paper_only_default_without_overriding_the_person(topic):
    ask = f"Fais une présentation sur {topic.lower()}"
    script = f'''from birddeck import Deck
d = Deck("{topic}", theme="print", motif="none")
d.cover(layout="editorial")
d.bullets("Architecture", ["Observer les matériaux."])
d.save()'''
    revised = deckcode.finish_draft(SimpleNamespace(request=ask), script)
    assert 'layout="auto"' in revised and 'motif="auto"' in revised
    assert 'd.bullets("Architecture", ["Observer les matériaux."])' in revised
    assert not deckcode.check(revised)
    assert "garde l’illustration native" in deck_directions.suggest(ask, "fr", native=True)
    for extra in (" avec un fond blanc", " sans image", " dans le style de mon modèle", " en couverture typographique"):
        assert deckcode.finish_draft(SimpleNamespace(request=ask + extra), script) == script
    for key in ("office", "active_draft", "office_photos", "images", "generated_pictures"):
        assert deckcode.finish_draft(SimpleNamespace(request=ask, **{key: [object()]}), script) == script
    explicit = script.replace("d.cover(", 'd.cover(image="img1", ')
    assert deckcode.finish_draft(SimpleNamespace(request=ask), explicit) == explicit
