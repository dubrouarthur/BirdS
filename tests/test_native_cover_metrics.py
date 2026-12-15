"""Public native-editor regressions, with the original presentation and no model calls."""
import io
import json
import zipfile

import pytest
from pptx import Presentation
from pptx.util import Inches

from birds.canvas import birddeck
from birds.harness import deckcode
from birds.web import native_cover, native_slides

TITLE = "Le verre en boucle"
REVISION = "Le verre réemployé"


def _source(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(birddeck, "ART_VERSION", 10)
        d = birddeck.Deck(TITLE, "Pilote de réemploi en atelier", theme="prism", folder=tmp_path)
        d.cover(kicker="Bilan semestriel")
        d.chart("Collecte", "column", ["Avril", "Mai", "Juin"],
                {"Collectées": [42, 61, 73], "Réemployées": [32, 45, 68]})
        d.save(sources_slide=False)
    return (tmp_path / "out.pptx").read_bytes(), json.loads((tmp_path / "deck.json").read_text())


def _options(raw, meta):
    raw = deckcode.embed(raw, "# Fixture", {**meta, "fp": deckcode.fingerprint(raw)})
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        dims, names = native_slides._slides(z)
        return set(native_cover.options(z, raw, dims, names, native_slides.bird_theme(z, names)))


def test_pillow_advance_rounding_does_not_hide_the_three_styles(tmp_path, monkeypatch):
    raw, meta = _source(tmp_path, monkeypatch)
    expected = {"editorial", "gallery", "poster"}
    assert _options(raw, meta) == expected
    # Observed difference from BASIC vs RAQM with Liberation Sans Bold at 74 pt.
    measure = birddeck._balanced_width
    monkeypatch.setattr(birddeck, "_balanced_width", lambda *args: measure(*args) + 4465 / 914400)
    assert _options(raw, meta) == expected


@pytest.mark.parametrize(("which", "offset", "change_manifest"), [
    ("width", .005, False), ("width", .05, True), ("left", .005, True),
    ("height", .005, True), ("art", .005, True),
])
def test_manifest_or_geometry_disagreement_keeps_an_edited_cover_protected(
        tmp_path, monkeypatch, which, offset, change_manifest):
    raw, meta = _source(tmp_path, monkeypatch)
    deck = Presentation(io.BytesIO(raw))
    slide = deck.slides[0]
    if which == "art":
        group = next(s for s in slide.shapes if s.name == "Bird · facets")
        group.left += Inches(offset)
    else:
        setattr(slide.shapes.title, which, getattr(slide.shapes.title, which) + Inches(offset))
        if change_manifest:
            box = next(b for b in meta["slides"][0]["boxes"] if b["role"] == "title")
            box[{"left": "x", "height": "h", "width": "w"}[which]] = round(getattr(slide.shapes.title, which).inches, 3)
    buf = io.BytesIO()
    deck.save(buf)
    assert not _options(buf.getvalue(), meta)


def test_edited_bird_title_refits_both_lines_and_spacing_without_moving_artwork(tmp_path, monkeypatch):
    raw, _ = _source(tmp_path, monkeypatch)
    _, blocks = native_slides.process(raw, [])
    title = next(b for b in blocks if b.get("text") == TITLE)
    edited, blocks = native_slides.process(raw, [{"id": title["id"], "page": 1, "text": REVISION}])
    revised = next(b for b in blocks if b.get("text") == REVISION)
    assert all(title[k] == revised[k] for k in ("x", "y", "w", "h"))
    assert 60 < revised["size"] < title["size"] == 74
    assert native_slides.process(edited, [])[1] == blocks
    shapes = Presentation(io.BytesIO(edited)).slides[0].shapes
    p = shapes.title.text_frame.paragraphs[0]
    assert p.line_spacing.pt == pytest.approx(revised["size"] * birddeck.LINE)
    assert 2 * p.line_spacing.pt <= shapes.title.height.pt
    assert birddeck.wrap(REVISION, shapes.title.width.inches, revised["size"], True) == ["Le verre", "réemployé"]
    with zipfile.ZipFile(io.BytesIO(edited)) as saved, zipfile.ZipFile(io.BytesIO(raw)) as original:
        for name in original.namelist():
            if name != "ppt/slides/slide1.xml":
                assert saved.read(name) == original.read(name)


@pytest.mark.parametrize("mode", ["explicit", "imported", "shorter", "mixed", "position"])
def test_dont_override_imported_decks_or_user_typography(tmp_path, monkeypatch, mode):
    raw, _ = _source(tmp_path, monkeypatch)
    edit = {"text": REVISION}
    if mode in ("imported", "mixed"):
        doc = Presentation(io.BytesIO(raw))
        if mode == "imported":
            doc.core_properties.author = "Studio"
        else:
            p = doc.slides[0].shapes.title.text_frame.paragraphs[0]
            p.runs[0].text = "Le verre"
            r = p.add_run()
            r.text = " en boucle"
            r.font.italic = True
        buf = io.BytesIO()
        doc.save(buf)
        raw = buf.getvalue()
    elif mode == "shorter":
        edit["text"] = "Verre"
    elif mode == "explicit":
        edit["size"] = 73
    elif mode == "position":
        edit["x"] = .50
    _, blocks = native_slides.process(raw, [])
    edit["id"] = next(b["id"] for b in blocks if b.get("text") == TITLE)
    revised, _ = native_slides.process(raw, [edit])
    p = Presentation(io.BytesIO(revised)).slides[0].shapes.title.text_frame.paragraphs[0]
    assert p.runs[0].font.size.pt == (73 if mode == "explicit" else 74)
