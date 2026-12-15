"""Verify the native authoring directions actually offered to Bird and Qwen Code, offline."""

import re
from types import SimpleNamespace

import pytest
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from birds.canvas import birddeck, birddoc, birdsheet, tokens
from birds.engine import catalog, skills
from birds.harness import agentfirst

THEMES = ("atlas", "iris", "print", "rosewood", "tide", "citron", "sienna")
WRITERS = {"make_deck": "bird-deck", "make_word": "bird-word", "make_excel": "bird-excel"}


@pytest.mark.parametrize("theme", THEMES)
def test_suggested_palette_is_accepted_by_all_three_native_constructors(theme, tmp_path):
    files = [writer("Bilan", theme=theme, folder=str(tmp_path))
             for writer in (birddeck.Deck, birddoc.Doc, birdsheet.Book)]
    assert all(f.theme == theme and not f.problems for f in files)
    for role in ("head", "ink", "accent"):
        assert len({f.c[role] for f in files}) == 1


@pytest.mark.parametrize("theme", ["citron", "sienna"])
def test_native_palette_contrast_on_paper_tinted_cells_and_dark_covers(theme):
    p = birddeck.THEMES[theme]
    for surface in (p["bg"], p["soft"], p["tint"], "FFFFFF"):
        for role in ("head", "ink", "accent", "muted"):
            assert tokens.contrast(p[role], surface) >= 4.5, (theme, role, surface)
    for colour in (p["on-dark"], p["accent2"], "FFFFFF"):
        assert tokens.contrast(colour, p["dark"]) >= 4.5
    series = p["chart"].split(",")
    assert len(set(series)) == 6 and series[0] == p["accent"]
    assert all(tokens.contrast(colour, p["bg"]) >= 3 for colour in series)


@pytest.mark.parametrize(("theme", "motif"), [("citron", "track"), ("sienna", "vessel")])
def test_native_exports_keep_the_palette_and_the_editable_illustration(tmp_path, theme, motif):
    p = birddeck.THEMES[theme]
    deck = birddeck.Deck("Atelier", theme=theme, motif=motif, folder=str(tmp_path))
    deck.cover()
    deck.save()
    slide = Presentation(tmp_path / "out.pptx").slides[0]
    assert p["dark"] in slide._element.xml and p["accent2"] in slide._element.xml
    art, = (s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP)
    assert art.name == f"Bird · {motif}" and len(art.shapes) > 1
    assert all("a:cubicBezTo" in path._element.xml for path in art.shapes)
    assert slide.shapes.title.left + slide.shapes.title.width < art.left
    assert birddeck.Deck("Atelier", theme=theme).motif != "vessel"

    doc = birddoc.Doc("Atelier", kind="memo", theme=theme, folder=str(tmp_path))
    doc.heading("Le matériel")
    doc.para("Chaque participant dispose de son propre matériel.")
    doc.save()
    heading = Document(tmp_path / "out.docx").styles["Heading 1"].font
    assert str(heading.color.rgb) == p["head"]
    assert (heading.name == "Times New Roman") == (theme == "sienna")

    book = birdsheet.Book("Atelier", theme=theme, folder=str(tmp_path))
    book.sheet("Suivi").kpis([("Places réservées", 15), ("Places libres", 3)])
    book.save()
    sheet = load_workbook(tmp_path / "out.xlsx")["Suivi"]
    assert sheet["B1"].font.color.rgb.endswith(p["head"])
    assert sheet["B4"].border.top.color.rgb.endswith(p["accent"])
    assert sheet["B4"].fill.fgColor.rgb.endswith(p["soft"])


def test_new_directions_leave_existing_defaults_and_explicit_choices_alone():
    for writer in (birddeck.Deck, birddoc.Doc, birdsheet.Book):
        assert writer("Note").theme == "corporate"
    assert birddeck.Deck("Note").motif == "routes"
    assert birddeck.Deck("Note", theme="citron", motif="none").motif == "none"
    assert not birddoc.Doc("Note", theme="sienna", serif=False).serif


@pytest.mark.parametrize("lang", skills.LANGS)
def test_native_tools_and_localised_skills_offer_distinct_optional_compositions(lang, tmp_path):
    parents = {catalog.PARENT[name] for name in WRITERS}
    meta = agentfirst.schemas([], canvas=False, deck=True, docs=True)
    agent = SimpleNamespace(_allowed=lambda: parents, tools=[], _meta=meta)
    ctx = SimpleNamespace(deck_native=True, docs_native=True)
    tools = catalog.build(agent, ctx, {"mode": "work-docs", "tools": parents})
    descriptions = {t.name: t.mcp(lang)["description"] for t in tools if t.name in WRITERS}
    assert descriptions.keys() == WRITERS.keys()
    assert sum(map(len, descriptions.values())) < 18000  # cached native writer descriptions, characters
    examples = set()
    for name, description in descriptions.items():
        offered = "mcp__bird__" + name
        guides = skills.materialize(tmp_path / name, "work-docs", lang, [offered], machine=False)
        assert [p.parent.name for p in guides] == [WRITERS[name]]
        guide = guides[0].read_text(encoding="utf-8")
        assert offered in guide and len(guide) < 2600
        if name == "make_deck":
            assert "d.bullets" in guide and "pass the full list in order" in description
        assert "Optional theme=" in description and "Preserve branding on edits" in description
        assert ("facultatifs" in guide and "Préserve la charte" in guide if lang == "fr"
                else "Optional" in guide and "Preserve branding" in guide)
        for theme in THEMES:
            found = re.search(rf"\b{theme} \([^)]+?, ([^)]+)\)", description)
            assert found and found[1] not in examples
            examples.add(found[1])
            assert re.search(rf"\b{theme} \([^)]+\)", guide)


def test_native_deck_limits_and_revision_target_match_the_writer(tmp_path):
    from birds.harness import deckcode, deckrender

    fn = deckcode.schema()["function"]
    guide = fn["description"]
    assert "Respect the requested order and total including cover and closing" in guide
    assert "Let the evidence guide the length" in guide
    for prompt in (guide, agentfirst.SLIDES_NEW):
        assert not re.search(r"(at least \d+|\d+ to \d+) (?:content )?slides", prompt, re.I)
    assert "Keep requested wording and complete lists visible" in guide
    bullets = next(line for line in guide.splitlines() if line.startswith("d.bullets("))
    assert "repeating layouts unless comparing like items" in guide
    assert "Never assume a year" in guide
    timeline = next(line for line in guide.splitlines() if line.startswith("d.timeline("))
    assert "One event per row" in timeline and "Verify each date-event pair in its source" in timeline
    assert "Long lists may span slides" in bullets
    assert not re.search(r"\d+\s*(?:-|to|items?)", bullets)
    brief = "Crée un bilan en 2 diapositives. Termine par une recommandation pour T3."
    hint = deckrender.draft_hint(brief)
    assert "T3" in hint and "d.bullets" in hint
    slides = [{"layout": "cover"}, {"layout": "chart"}, {"layout": "closing"}]
    fixes = [*deckrender.structure_problems(brief, {"slides": slides}),
             *deckrender.structure_problems(brief, {"slides": slides[:2]})]
    assert len(fixes) == 2 and all("T3" in fix for fix in fixes)
    for instruction in (guide, hint, *fixes):
        assert not re.search(r"Word limits|\d+\s+words?\b", instruction, re.I)
    assert "Omit path" in fn["parameters"]["properties"]["replace"]["description"]
    deck = birddeck.Deck("Arbres de Noël", folder=str(tmp_path))
    deck.source(1, "Exemple", "https://example.org")
    deck.cover(source=2)
    with pytest.raises(birddeck.DeckError, match=r"source 2 is unknown .*sources: 1.*Never invent a URL"):
        deck.save()


@pytest.mark.parametrize("keyword", ["title", "subtitle"])
def test_failed_cover_points_to_the_right_method(keyword, tmp_path):
    from birds.harness import deckcode

    deck = birddeck.Deck("Arbres de Noël", folder=str(tmp_path))
    with pytest.raises(TypeError) as err:
        deck.cover(**{keyword: "Quel arbre choisir ?"})
    hint = deckcode.error_of(f"TypeError: {err.value}")
    assert "Deck(title" in hint and "d.cover()" in hint
