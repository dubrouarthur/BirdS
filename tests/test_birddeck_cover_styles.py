"""Author-directed opening slides remain editable and preserve the original palette."""
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck
from birds.harness import deckcode, deckrender


def _read(deck, folder):
    deck.bullets("L’itinéraire", ["Le départ se fait au musée.", "Le parcours se termine au jardin."])
    deck.save(sources_slide=False)
    data = folder / "out.pptx"
    info = json.loads((folder / "deck.json").read_text())
    assert not deckrender.check(data.read_bytes(), info, [], suggestions=[])
    slide = Presentation(data).slides[0]
    assert slide.shapes.title.text == deck.title
    return slide


@pytest.mark.parametrize("theme", ["dune", "orchid", "atlas", "corporate"])
def test_gallery_keeps_the_native_art_clear_of_long_titles(tmp_path, theme):
    d = birddeck.Deck("Les grandes routes de la soie en Asie centrale",
                      "De Samarcande à Boukhara par la vallée du Zeravchan", theme=theme, folder=tmp_path)
    d.cover(layout="gallery", kicker="Atlas historique", notes="Présenter le trajet.")
    slide = _read(d, tmp_path)
    plate, = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
    assert plate.name == f"Bird · {birddeck.MOTIFS[theme]}"
    assert plate.left > 0 and plate.left + plate.width < slide.shapes.title.left
    assert "Présenter le trajet." in slide.notes_slide.notes_text_frame.text


@pytest.mark.parametrize("layout", ["editorial", "poster"])
@pytest.mark.parametrize("accent", ["FDF8E0", "121827"])
def test_typographic_covers_keep_brand_and_contrast(tmp_path, accent, layout):
    deck = birddeck.Deck("Une ville au bord de la mer", "La reconquête des quais",
                         theme="lagoon", accent=accent, folder=tmp_path)
    deck.cover(layout=layout, kicker="Architecture")
    slide = _read(deck, tmp_path)
    assert not any(s.shape_type == MSO_SHAPE_TYPE.GROUP for s in slide.shapes)
    bg = accent if layout == "poster" else deck.c["bg"]
    assert str(slide.shapes[1].fill.fore_color.rgb) == bg
    for shape in slide.shapes:
        if shape.has_text_frame and shape.text:
            ink = str(shape.text_frame.paragraphs[0].runs[0].font.color.rgb)
            assert birddeck._contrast(ink, bg) >= 4.5


@pytest.mark.parametrize("layout", ["gallery", "poster"])
def test_explicit_picture_keeps_priority_and_credit(tmp_path, layout):
    photo = tmp_path / "example.png"
    Image.new("RGB", (850, 420), "olive").save(photo)
    credit = "Promenade le long des quais, collection du musée"
    (tmp_path / "images.json").write_text(json.dumps([{"id": "img1", "file": photo.name, "credit": credit}]))
    deck = birddeck.Deck("Les jardins", "Une promenade au fil de l’eau", theme="atlas", folder=tmp_path)
    deck.cover(image="img1", layout=layout)
    slide = _read(deck, tmp_path)
    pic, = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert pic.image.blob == photo.read_bytes()
    assert not any((pic.crop_left, pic.crop_right, pic.crop_top, pic.crop_bottom))
    assert credit in slide.notes_slide.notes_text_frame.text
    caption, = [s for s in slide.shapes if s.has_text_frame and s.text == credit]
    if layout == "gallery":
        assert caption.top > pic.top + pic.height
        assert pic.left + pic.width < slide.shapes.title.left


def test_only_requested_illustrations_override_a_typographic_cover():
    ctx = SimpleNamespace(office_photos=[SimpleNamespace(title="Les jardins")], request="Fais les diapositives.")
    for layout in birddeck.COVER_LAYOUTS:
        assert layout in deckcode.GUIDE
        code = f'from birddeck import Deck\nd=Deck("Les jardins")\nd.cover(layout="{layout}")\nd.save()'
        assert ('image="img1"' in deckcode.finish_draft(ctx, code)) == (layout in ("auto", "gallery", "right"))
    ctx.office_illustration, ctx.generated_pictures = True, ["photo"]
    assert 'image="generated"' in deckcode.finish_draft(ctx, code)


def test_typo_has_an_actionable_message(tmp_path):
    deck = birddeck.Deck("Le grand jardin", folder=tmp_path)
    deck.cover(layout="exposition")
    with pytest.raises(birddeck.DeckError, match="auto, gallery, editorial, poster"):
        deck.save()
