"""Editable drawings from the same standalone module that ships to the runner."""

import json

import pytest
from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN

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
