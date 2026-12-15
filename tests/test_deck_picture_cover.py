"""One previous illustration, a full-height cover and no invented data."""
import io
import json
import shutil

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckcode, deckrender, imagegen
from birds.harness.tools.actions import MADE_DIR
from tests.test_deckcode import _ctx, _Run, cfg  # noqa: F401

REQUEST = (
    "Réutilise exactement cette illustration du tour précédent pour la couverture d’une mini-présentation PPTX "
    "modifiable de 3 diapositives en français, au format 16:9. Titre « Paris à l’aube ». Composition éditoriale "
    "très soignée, affiche pleine hauteur à droite et titre à gauche, palette bleu nuit, corail et or. "
    "Puis une diapositive sur la silhouette de la Tour et une dernière sur ses reflets dans la Seine. "
    "Insère l’image originale sans la recadrer dans le fichier, aucune nouvelle génération ni recherche d’image. "
    "Vérifie le rendu et livre un seul fichier .pptx."
)
KICKER = "Affiche de voyage et promenade le long des quais de Seine"
SCRIPT = f'''from birddeck import Deck
d = Deck("Paris à l’aube", theme="night", accent="FF826A")
d.cover(image="generated", layout="right", kicker="{KICKER}")
d.bullets("La silhouette de la Tour", [
    ("La base", "Les arches s’ouvrent au-dessus du quai."),
    ("Le sommet", "La flèche se détache sur le ciel clair.")])
d.two_columns("Les reflets dans la Seine", ("Dans le ciel", ["La lumière or dessine un disque."]),
              ("Sur l’eau", ["La surface du fleuve fragmente les tons de corail."]))
d.save(sources_slide=False)
'''


def test_visual_brief_has_no_missing_business_figure():
    assert not deckrender.missing_figures(REQUEST, {})
    hint = deckrender.draft_hint(REQUEST)
    assert 'd.cover(image="generated", layout="right")' in hint and "exactly 3" in hint.lower()
    assert deckrender.structure_problems(REQUEST, {"slides": [{}, {}]})
    assert not deckrender.structure_problems(REQUEST, {"slides": [{}, {}, {}]})
    assert "generated" not in deckrender.draft_hint("Ne réutilise pas la précédente illustration en couverture.")
    assert 'layout="right"' not in deckrender.draft_hint("Reuse the previous artwork for the cover.")
    assert deckrender.missing_figures(REQUEST + " La marge est de 16 %.", {}) == ["16 %"]
    assert deckrender.missing_figures("Présente le score final 16:9. Le coût était de 24 €.", {}) == ["16", "24 €"]


@pytest.mark.parametrize("brief", ["Une présentation au format 16 : 9", "Make 3 slides in 16:9 format",
                                   "Use an aspect ratio of 16:10", "Slides 16/9"])
def test_widescreen_is_not_a_missing_value(brief):
    assert not deckrender.missing_figures(brief, {})


def test_dominant_poster_ink_is_not_the_background_and_real_spills_still_count():
    slide = Image.new("RGB", (960, 540), "#0C1120")
    slide.paste("#DE735A", (420, 0, 960, 540))
    boxes = [{"x": deckrender.SLIDE_W - 7.5, "y": 0, "w": 7.5, "h": 7.5}]
    for spill in (False, True):
        if spill:
            slide.paste("white", (50, 180, 350, 240))
        data = io.BytesIO()
        slide.save(data, "JPEG")
        assert (deckrender._ink_outside(data.getvalue(), boxes) > .004) == spill


@pytest.mark.parametrize("custom_first", [False, True])
def test_opening_mistakes_explain_how_to_keep_the_photo_on_the_cover(tmp_path, custom_first):
    d = birddeck.Deck("La lumière", folder=tmp_path)
    if custom_first:
        d.custom("La lumière")
        d.label("Sur les quais", 10, 10, 50, 25)
    else:
        d.cover()
        d.photo("img1", 50, 0, 50, 100)
    with pytest.raises(birddeck.DeckError) as err:
        d.save()
    assert 'd.cover(image="img1", layout="right")' in str(err.value)
    assert 'image="generated"' in str(err.value)
    assert not (tmp_path / "out.pptx").exists()


def _inspect(data):
    doc = Presentation(io.BytesIO(data))
    first = doc.slides[0]
    pic, = [s for s in first.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    title = first.shapes.title
    kicker, = [s for s in first.shapes if s.has_text_frame and s.text == KICKER.upper()]
    assert title.text == "Paris à l’aube" and title.left + title.width < pic.left
    assert kicker.top + kicker.height < title.top and kicker.left + kicker.width < pic.left
    assert pic.height == doc.slide_height and pic.top == 0
    assert abs(pic.left + pic.width - doc.slide_width) <= 1
    assert not any([pic.crop_top, pic.crop_bottom, pic.crop_left, pic.crop_right])
    assert pic.image.size == (1024, 1024)
    assert b"PRIVATE-DRAFT-93084" not in pic.image.blob


def test_excessive_cover_copy_still_fails_with_specific_repair(tmp_path):
    Image.new("RGB", (1024, 1024), "#DE735A").save(tmp_path / "picture.jpg")
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "picture.jpg"}]))
    deck = birddeck.Deck("Paris à l’aube", theme="night", folder=tmp_path)
    deck.cover(image="img1", layout="right", kicker="Un long voyage sur les quais. " * 9)
    with pytest.raises(birddeck.DeckError, match="keeping the title, image and layout"):
        deck.save()


@pytest.mark.parametrize(("layout", "theme"), [("right", "print"), ("auto", "night")])
def test_square_picture_and_long_kicker_fit_without_rewriting_the_copy(tmp_path, layout, theme):
    assert birddeck.text_width(KICKER.upper(), 14, True) > 6.6
    Image.new("RGB", (1024, 1024), "#DE735A").save(tmp_path / "picture.jpg")
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": "picture.jpg"}]))
    deck = birddeck.Deck("Paris à l’aube", theme=theme, folder=tmp_path)
    deck.cover(image="img1", layout=layout, kicker=KICKER)
    deck.save()
    _inspect((tmp_path / "out.pptx").read_bytes())


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice required")
def test_reuse_previous_illustration_one_deck_one_attempt(cfg, tmp_path):  # noqa: F811
    original = io.BytesIO()
    Image.new("RGB", (1024, 1024), "#DE735A").save(original, "JPEG")
    eid = "b9c74453"
    image, _, _ = imagegen.encode(original.getvalue(), {
        "bird": imagegen.META_VERSION, "id": eid, "version": 1, "prompt": "PRIVATE-DRAFT-93084",
        "title": "Paris à l’aube", "ai_generated": True,
    })
    folder = tmp_path / MADE_DIR / "0001"
    folder.mkdir(parents=True)
    (folder / imagegen.file_name(eid, 1)).write_bytes(image)
    ctx = _ctx(cfg, tmp_path, REQUEST)
    deckcode.run(None, {"code": SCRIPT}, _Run(), ctx)
    assert len(ctx.files) == 1
    info = ctx.step_info["deck"]
    assert info["rendered"] and info["checked"] and not info["defects"] and info["slides"] == 3
    data = (tmp_path / ctx.files[0]).read_bytes()
    _inspect(data)
    assert not deckcode.package_problems(data)
    script, manifest = deckcode.embedded(data)
    assert 'image="img1"' in script and 'layout="right"' in script
    assert len(manifest["pictures"]) == 1
    assert not deckrender.missing_figures(REQUEST, manifest)
