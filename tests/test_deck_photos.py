"""The result must survive a native chat edit and remain editable in PowerPoint."""
import io
import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas.birddeck import Deck, DeckError
from birds.harness import deckcode, deckrender
from birds.web.native_slides import process


def _scene(folder, **meta):
    for i, size in enumerate([(720, 240), (300, 600)], 1):
        Image.new("RGB", size, "#184F42" if i == 1 else "#E86918").save(folder / f"{i}.png")
    (folder / "images.json").write_text(json.dumps([
        dict(id="img1", file="1.png", alt="La baie", credit="Vue de la baie", **meta),
        dict(id="img2", file="2.png", alt="Le chemin"),
    ]))
    deck = Deck("La baie", folder=str(folder), theme="forest")
    deck.cover()
    deck.custom("Deux points de vue", notes="Comparer les cadrages.")
    return deck


def test_independent_pictures_keep_bytes_credits_crops_and_editable_copy(tmp_path):
    deck = _scene(tmp_path)
    deck.photo("img1", 0, 0, 46, 75, fit="cover", focus=(0, 50))
    deck.photo("img2", 53, 0, 47, 75, fit="cover", focus=(50, 100))
    deck.label("Avant", 0, 80, 46, 18)
    deck.label("Après", 53, 80, 47, 18)
    deck.save(sources_slide=False)
    data = (tmp_path / "out.pptx").read_bytes()
    report = json.loads((tmp_path / "deck.json").read_text())
    assert not deckrender.check(data, report, [], suggestions=[])
    _, blocks = process(data, [])
    pictures = [b for b in blocks if b["kind"] == "image"]
    assert len(pictures) == 2 and all(b["thumb"] for b in pictures)
    label = next(b for b in blocks if b["text"] == "Après")
    revised, _ = process(data, [{"id": label["id"], "text": "À marée basse"}])
    slide = Presentation(io.BytesIO(revised)).slides[1]
    a, b = [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert a.image.blob == (tmp_path / "1.png").read_bytes()
    assert b.image.blob == (tmp_path / "2.png").read_bytes()
    assert a.crop_left == b.crop_bottom == 0
    assert a.crop_right == pytest.approx(1 - a.width / a.height / 3, abs=1e-5)
    assert b.crop_top == pytest.approx(1 - 0.5 * b.height / b.width, abs=1e-5)
    assert a._element.nvPicPr.cNvPr.get("descr") == "La baie"
    assert "Vue de la baie" in slide.notes_slide.notes_text_frame.text
    assert "Comparer les cadrages." in slide.notes_slide.notes_text_frame.text
    assert any(s.has_text_frame and s.text == "À marée basse" for s in slide.shapes)


@pytest.mark.parametrize("meta", [{}, {"kind": "map"}, {"kind": "chart"}, {"logo": True}])
def test_whole_picture_default_and_no_trimming_information(tmp_path, meta):
    deck = _scene(tmp_path, **meta)
    pic = deck.photo("img1", 0, 0, 30, 95, fit="cover" if meta else "contain")
    assert pic.width / pic.height == pytest.approx(3, abs=1e-5)
    assert not any((pic.crop_left, pic.crop_right, pic.crop_top, pic.crop_bottom))
    deck.save()


@pytest.mark.parametrize("options", [dict(image="absent"), dict(image=""), dict(image="img2", focus=(50, 135)),
                                     dict(image="img1", fit="stretch"), dict(image="img1", h=1)])
def test_bad_photos_fail_before_output(tmp_path, options):
    deck = _scene(tmp_path)
    deck.photo(x=0, y=0, w=45, **{"h": 80, **options})
    with pytest.raises(DeckError):
        deck.save()
    assert not (tmp_path / "out.pptx").exists()


def test_free_text_measured_instead_of_truncated(tmp_path):
    deck = Deck("Lecture", folder=str(tmp_path))
    deck.cover()
    deck.custom("Texte complet")
    text = ("Texte libre avec des caractères accentués. " * 7).strip()
    deck.label(text, 0, 0, 96, 95, size=18, align="left")
    deck.save()
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    assert slide.shapes[-1].text == text
    assert text in slide.notes_slide.notes_text_frame.text


def test_native_caption_clear_of_picture_and_direct_notes_survive(tmp_path):
    deck = _scene(tmp_path)
    slide = deck.prs.slides[1]
    slide.notes_slide.notes_text_frame.text = "Observer les deux points de vue."
    pic = deck.photo("img1", 0, 0, 48, 100, caption="La baie")
    deck.photo("img2", 52, 0, 48, 100, caption="Les remparts")
    deck.save(sources_slide=False)
    opened = Presentation(tmp_path / "out.pptx").slides[1]
    title = next(s for s in opened.shapes if s.has_text_frame and s.text == "La baie")
    assert title.top > pic.top + pic.height
    credit = next(s for s in opened.shapes if s.has_text_frame and s.text == "Vue de la baie")
    assert title.top > credit.top + credit.height
    assert opened.notes_slide.notes_text_frame.text == "Observer les deux points de vue.\nVue de la baie"


def test_white_on_white_label_in_empty_photo_margin_regains_contrast(tmp_path):
    from birds.canvas.birddeck import _contrast

    deck = _scene(tmp_path)
    deck.photo("img1", 0, 0, 50, 80)
    label = deck.label("La baie", 0, 88, 50, 12, color="FFFFFF")
    deck.draw("rect", 50, 88, 50, 12, color="000000")
    other = deck.label("Les remparts", 50, 88, 50, 12, color="FFFFFF")
    assert _contrast(str(label.text_frame.paragraphs[0].runs[0].font.color.rgb), deck.c["bg"]) >= 4.5
    assert str(other.text_frame.paragraphs[0].runs[0].font.color.rgb) == "FFFFFF"


def test_user_picture_names_only_resolve_in_the_actual_photo_call():
    code = 'd.custom("été.png")\nd.photo("été.png", 0,0,45,95)\nd.photo(image="generated", x=50,y=0,w=50,h=90)'
    pics = [({"alias": "été.png", "id": "img3"}, b""), ({"generated": True, "id": "img4"}, b"")]
    assert deckcode.bind_aliases(code, pics) == code.replace('photo("été.png"', 'photo("img3"').replace("generated", "img4")
    assert deckcode.bind_aliases(code, pics, word=True) == code
