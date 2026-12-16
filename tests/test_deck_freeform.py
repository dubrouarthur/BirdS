"""Editable drawings from the same standalone module that ships to the runner."""

import json

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls

from birds.canvas.birddeck import Deck, DeckError
from birds.harness.deckrender import check


def _deck(tmp_path):
    d = Deck("Énergie solaire", folder=str(tmp_path), theme="forest")
    d.cover()
    return d


def test_native_drawing_keeps_coordinates_colours_and_references(tmp_path):
    url = "https://example.org/energie"
    (tmp_path / "sources.json").write_text(json.dumps([{"n": 1, "title": "Bilan solaire", "url": url}]))
    d = _deck(tmp_path)
    slide = d.custom("Du soleil à la maison", source=1, notes="Décrire la conversion.")
    assert slide is d.slides[-1]["_slide"]  # raw python-pptx access is preserved
    names = ("circle", "arrow", "trapezoid", "up_arrow", "triangle", "rect", "oval")
    for i, shape in enumerate(names):
        d.draw(shape, i * 15, 20, 10, 20, color="f0bb24" if i == 0 else "accent")
    d.label("Soleil", 0, 60, 25, 16, align="left")
    d.label("Conversion", 25, 60, 50, 16, color="head", bold=True)
    d.label("Maison", 75, 60, 25, 16, align="right")
    d.save(sources_slide=False)
    saved = Presentation(tmp_path / "out.pptx").slides[1]
    parts = list(saved.shapes)[-10:]
    assert [s.auto_shape_type for s in parts[:7]] == [
        MSO_SHAPE.OVAL, MSO_SHAPE.RIGHT_ARROW, MSO_SHAPE.TRAPEZOID, MSO_SHAPE.UP_ARROW,
        MSO_SHAPE.ISOSCELES_TRIANGLE, MSO_SHAPE.RECTANGLE, MSO_SHAPE.OVAL,
    ]
    assert all(s.fill.type == MSO_FILL.SOLID and "a:alpha" not in s._element.xml for s in parts[:7])
    assert str(parts[0].fill.fore_color.rgb) == "F0BB24"
    assert str(parts[1].fill.fore_color.rgb) == d.c["accent"]
    x, y, w, h = d.area
    assert parts[0].width == parts[0].height
    assert parts[0].left.inches + parts[0].width.inches / 2 == pytest.approx(x + .05 * w, abs=2e-6)
    assert parts[6].width != parts[6].height
    assert parts[6].left.inches + parts[6].width.inches == pytest.approx(x + w)
    assert parts[6].top.inches == pytest.approx(y + .2 * h)
    assert all(s.shape_type == MSO_SHAPE_TYPE.TEXT_BOX for s in parts[7:])
    paras = [s.text_frame.paragraphs[0] for s in parts[7:]]
    assert [p.alignment for p in paras] == [PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.RIGHT]
    font = paras[1].runs[0].font
    assert font.bold and font.size.pt == 20 and str(font.color.rgb) == d.c["head"]
    assert any("Bilan solaire" in s.text for s in saved.shapes if s.has_text_frame)
    assert "Décrire la conversion." in saved.notes_slide.notes_text_frame.text
    assert url in saved.notes_slide.notes_text_frame.text
    manifest = json.loads((tmp_path / "deck.json").read_text())
    boxes = manifest["slides"][1]["boxes"]
    assert [b["text"] for b in boxes if b["role"] == "text"] == ["Soleil", "Conversion", "Maison"]
    assert check((tmp_path / "out.pptx").read_bytes(), manifest, [], "2 slides") == []


@pytest.mark.parametrize("layer", ["front", "behind", "partial", "translucent", "rotated", "hidden", "oval"])
def test_only_a_later_opaque_panel_can_hide_a_label(tmp_path, layer):
    d = _deck(tmp_path)
    slide = d.custom("Trajet de la lumière")
    if layer == "behind":
        d.draw("rect", 25, 30, 50, 45, color="accent")
    d.label("Soleil", 30, 40, 40, 15)
    if layer != "behind":
        d.draw("oval" if layer == "oval" else "rect", 25, 30, 20 if layer == "partial" else 50, 45, color="accent")
        shape = slide.shapes[-1]
        if layer == "translucent":
            fill = shape._element.xpath("./p:spPr/a:solidFill/a:srgbClr")[0]
            fill.append(parse_xml(f'<a:alpha {nsdecls("a")} val="30000"/>'))
        if layer == "rotated":
            shape.rotation = 90
        if layer == "hidden":
            shape._element.xpath("./p:nvSpPr/p:cNvPr")[0].set("hidden", "1")
    d.save()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    issues = check((tmp_path / "out.pptx").read_bytes(), manifest, [], "2 slides")
    if layer == "front":
        issue, = issues
        assert "slide 2" in issue and "Soleil" in issue and "fully hidden" in issue and "before" in issue
        assert "remove the panel" in issue and "contrast" in issue
    else:
        assert issues == []


@pytest.mark.parametrize("kind", ["chart", "table"])
def test_native_edit_can_mask_an_entire_graphic_without_changing_the_manifest(tmp_path, kind):
    d = _deck(tmp_path)
    if kind == "chart":
        d.chart("Production solaire", "bar", ["Mars", "Avril"], {"Production": [10, 20]}, unit="MWh")
    else:
        d.table("Production solaire", ["Mois", "MWh"], [["Mars", "10"], ["Avril", "20"]])
    d.save()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    path = tmp_path / "out.pptx"
    assert check(path.read_bytes(), manifest, [], "2 slides") == []
    prs = Presentation(path)
    shapes = prs.slides[1].shapes
    graphic = next(sh for sh in shapes if sh.has_chart or sh.has_table)
    panel = shapes.add_shape(MSO_SHAPE.RECTANGLE, graphic.left, graphic.top, graphic.width, graphic.height)
    panel.fill.solid()
    panel.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
    prs.save(path)
    issues = check(path.read_bytes(), manifest, [], "2 slides", previous=manifest)
    assert any(f"the {kind} at" in issue and "fully hidden" in issue for issue in issues)


def test_auto_notes_minimum_size_and_overlap_detection(tmp_path):
    d = _deck(tmp_path)
    d.custom("Trajet de la lumière")
    d.draw("rect", 0, 0, 100, 100, color="tint")
    d.label("Soleil", 0, 0, 80, 5, size=34)
    d.label("Panneau", 10, 0, 80, 5)
    d.save()
    manifest = json.loads((tmp_path / "deck.json").read_text())
    slide = manifest["slides"][1]
    assert all(t in slide["notes"] for t in ("Soleil", "Panneau"))
    assert [b["pt"] for b in slide["boxes"] if b["role"] == "text"] == [14, 14]
    issues = check((tmp_path / "out.pptx").read_bytes(), manifest, [], "2 slides")
    assert any("texts overlap" in issue and "Soleil" in issue and "Panneau" in issue for issue in issues)


@pytest.mark.parametrize("method,args,options,match", [
    ("draw", ("oval", -1, 0, 10, 10), {}, "0–100"),
    ("draw", ("circle", 80, 0, 21, 20), {}, "0–100"),
    ("draw", ("triangle", 0, 0, float("nan"), 10), {}, "0–100"),
    ("draw", ("star", 0, 0, 10, 10), {}, "shape"),
    ("draw", ("rect", 0, 0, 10, 10), {"color": "chart"}, "RRGGBB"),
    ("label", ("Panneau", 0, 0, 80, 20), {"color": "112233ff"}, "RRGGBB"),
    ("label", ("Panneau", 0, 0, 80, 20), {"align": "top"}, "align"),
    ("label", ("Panneau", 0, 0, 80, 20), {"size": 12}, "14"),
    ("label", ("Panneau", 0, 0, 80, 0), {}, "0–100"),
    ("label", ("Panneau", 0, 0, 80, 2), {}, "does not fit"),
    ("label", ("Panneau", 0, 0, 1, 100), {}, "widen"),
    ("label", ("…", 0, 0, 80, 20), {}, "placeholder"),
    ("label", ("Lumière [1]", 0, 0, 80, 20), {}, "source=1"),
])
def test_invalid_drawing_is_refused_at_save(tmp_path, method, args, options, match):
    d = _deck(tmp_path)
    d.custom("Trajet de la lumière")
    getattr(d, method)(*args, **options)
    with pytest.raises(DeckError, match=match):
        d.save()
    assert not (tmp_path / "out.pptx").exists()


def test_requested_contact_slide_and_real_comparisons_are_fine(tmp_path):
    from birds.harness.deckrender import editorial_issues

    d = _deck(tmp_path)
    d.two_columns("Deux choix possibles", ("Autoconsommer", ["Alimenter la maison"]),
                  ("Revendre", ["Injecter dans le réseau"]))
    d.closing("Pour continuer", ["Adresse du siège : 5, rue des Lilas", "https://example.org"])
    d.save()
    meta = json.loads((tmp_path / "deck.json").read_text())
    assert not editorial_issues(meta, "Termine avec les coordonnées.")
    assert len(editorial_issues(meta)) == 1


def test_drawing_never_reuses_previous_custom_slide(tmp_path):
    d = _deck(tmp_path)
    d.custom("Trajet de la lumière")
    d.bullets("Applications", ["Éclairage", "Chauffage"])
    sizes = [len(s.shapes) for s in d.prs.slides]
    d.draw("rect", 10, 10, 30, 20)
    d.label("Panneau", 10, 10, 30, 20)
    assert sizes == [len(s.shapes) for s in d.prs.slides]
    with pytest.raises(DeckError, match=r"d\.custom"):
        d.save()
