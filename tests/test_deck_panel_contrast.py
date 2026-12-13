"""Reopen native slides to check the ink PowerPoint will paint against each panel."""
import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls

from birds.canvas.birddeck import Deck, _contrast
from birds.harness.deckrender import check


def _scene(tmp_path, lang="fr", theme="corporate"):
    Image.new("RGB", (580, 280), "#161B32").save(tmp_path / "bay.png")
    (tmp_path / "images.json").write_text(json.dumps([
        {"id": "bay", "file": "bay.png", "credit": "Studio Delta", "alt": "Delta"}
    ]))
    deck = Deck("Delta", lang=lang, theme=theme, folder=str(tmp_path))
    deck.cover()
    deck.custom("Sunset" if lang == "en" else "Au couchant")
    return deck


def _ink(shape):
    return str(shape.text_frame.paragraphs[0].runs[0].font.color.rgb)


@pytest.mark.parametrize("theme,lang,caption", [
    ("corporate", "fr", "Le fleuve au couchant"),
    ("night", "en", "Sunset on the river"),
])
def test_native_caption_credit_and_label_follow_visible_panel(tmp_path, theme, lang, caption):
    d = _scene(tmp_path, lang, theme)
    d.draw("rect", 0, 0, 100, 100, color="bg")
    d.draw("rect", 2, 0, 96, 100, color="ink")
    d.photo("bay", 2, 0, 96, 80, caption=caption)
    d.label("Delta", 2, 82, 96, 16, size=16)
    d.save(sources_slide=False)
    slide = Presentation(tmp_path / "out.pptx").slides[1]
    shapes = {s.text: s for s in slide.shapes if s.has_text_frame}
    for text in (caption, "Studio Delta", "Delta"):
        assert _contrast(_ink(shapes[text]), d.c["ink"]) >= 4.5
    pic = next(s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert pic.image.blob == (tmp_path / "bay.png").read_bytes()
    assert pic.top + pic.height < shapes["Studio Delta"].top < shapes[caption].top
    assert "Studio Delta" in slide.notes_slide.notes_text_frame.text
    data = (tmp_path / "out.pptx").read_bytes()
    assert check(data, json.loads((tmp_path / "deck.json").read_text()), [], suggestions=[]) == []


def test_preserve_requested_ink_over_unknown_or_partial_surfaces(tmp_path):
    d = _scene(tmp_path)
    d.draw("rect", 0, 0, 100, 100, color="FFFFFF")
    picture = d.photo("bay", 0, 0, 40, 100, fit="cover")
    # A picture may have a solid frame fill behind its pixels. It is still an unknown surface.
    picture.element.spPr.append(
        parse_xml(f'<a:solidFill {nsdecls("a")}><a:srgbClr val="FFFFFF"/></a:solidFill>')
    )
    d.draw("rect", 52, 0, 12, 100, color="000000")
    panel = d.draw("rect", 70, 0, 30, 100, color="FFFFFF")
    panel.element.xpath("./p:spPr/a:solidFill/a:srgbClr")[0].append(
        parse_xml(f'<a:alpha {nsdecls("a")} val="40000"/>')
    )
    for x, word in ((8, "Photo"), (45, "Bord"), (75, "Voile")):
        assert _ink(d.label(word, x, 30, 20, 40, color="FAFAFA")) == "FAFAFA"
    assert _ink(d.label("Repère", 44, 80, 8, 18, color="123456", size=16)) == "123456"
