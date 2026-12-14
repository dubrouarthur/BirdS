"""One catalogue and the same manual selection from the web canvas to the Office package."""

import io

import pytest
from docx import Document
from pptx import Presentation
from pydantic import ValidationError

from birds.canvas import deck_pptx, docx_round, dsl, export, images, intent, officemap, patch, tokens
from birds.harness import agentfirst, office, personal
from birds.web import canvas_web, server
from birds.web.workspace.api import DefaultsPrefs

BASES = ("corporate", "modern", "warm", "forest", "night", "atlas", "iris", "print", "rosewood", "tide",
         "citron", "sienna", "lagoon", "alpine", "dune", "prism", "signal", "linen", "orchid", "copper")


def _manual(name, kind):
    item = dsl.parse("---\ntitle: Rapport\n---\n# Résultats\nLes chiffres sont vérifiés.\n# Horizon\n- Juin", kind)
    item["theme"] = name
    # The browser sends the new name, not a fully trusted server palette.
    item["look"] = {"theme": "old"}
    item["gridpal"] = {"theme": "old"}
    return export.validated(item)


def test_one_catalogue_for_legacy_and_new_designs():
    assert tokens.BASES == dsl.THEMES == dsl.DECK_THEMES == officemap.LOOKS == personal.DECK_THEMES == BASES
    for table in (tokens.PRESETS, office.THEMES, office.THEME_NAMES, deck_pptx.PALETTES, images._PALETTES):
        assert tuple(table) == BASES
    assert tokens.TOKENS_SCHEMA["properties"]["base"]["enum"] == list(BASES)
    assert agentfirst.DECK_OPTIONS["theme"]["enum"] == list(BASES)
    assert intent.schema(dsl.empty("deck"))["properties"]["style"]["properties"]["base"]["enum"] == ["", *BASES]
    assert _manual("fake", "doc")["theme"] is None
    with pytest.raises(ValidationError):
        canvas_web.ImageIn(query="a", theme="fake")
    for cls in (DefaultsPrefs, server.HintsIn):
        with pytest.raises(ValidationError):
            cls(theme_deck="fake")


@pytest.mark.parametrize("base", BASES)
def test_selected_palette_survives_menu_dsl_preferences_and_preview(base):
    item = _manual(base, "deck")
    assert item["theme"] == base
    assert dsl.parse(dsl.to_dsl(item), "deck")["theme"] == base
    assert canvas_web.ImageIn(query="a", theme=base).theme == base
    assert server.HintsIn(theme_deck=base).theme_deck == DefaultsPrefs(theme_deck=base).theme_deck == base
    if base != "corporate":
        assert personal.clean_hints({"theme_deck": base}) == {"theme_deck": base}
    for lang, name in tokens.THEME_NAMES[base].items():
        assert dsl.theme_of(name) == base
        request = f"Passe au thème {name}" if lang == "fr" else f"Use the {name} theme"
        ops, _ = patch.direct_ops(request, item)
        assert ops == [{"op": "theme", "theme": base}]
        if base in BASES[5:]:
            assert office.pick_theme(request) == base
    item["blocks"][0]["layout"] = "grid"
    item["tokens"] = {"font_body": "Inter"}
    snapshot = canvas_web.public(item)
    assert snapshot["look"]["theme"] == base
    assert snapshot["look"]["vars"]["--d-accent"] == "#" + tokens.PRESETS[base]["deck"]["accent"].lower()
    assert snapshot["gridpal"] == {"theme": base, "p": deck_pptx.PALETTES[base]}


@pytest.mark.parametrize("base", BASES)
def test_presentation_and_word_reopen_in_selected_palette(base):
    preset = tokens.PRESETS[base]
    deck = _manual(base, "deck")
    data, _, _ = export.export(deck, "pptx")
    slides = Presentation(io.BytesIO(data))
    assert str(slides.slide_master.background.fill.fore_color.rgb) == preset["deck"]["bg"]
    assert officemap.bird_look(slides) == base
    assert slides.slides[0].shapes.title.text_frame.paragraphs[0].runs[0].font.name == tokens.office_font(preset["head_font"])
    for item in (deck, _manual(base, "doc")):
        data, _, _ = export.export(item, "docx")
        word = Document(io.BytesIO(data))
        colour = tokens.word_c(tokens.resolve({"base": base})[0])
        assert str(word.styles["Heading 2"].font.color.rgb) == colour["BLUE"]
        assert word.styles["Heading 1"].font.name == tokens.office_font(preset["head_font"])
        assert tokens.contrast(str(word.styles["Normal"].font.color.rgb), "FFFFFF") >= 4.5
        assert docx_round.read(data)[0].get("theme") == base


def test_retheme_reopened_word_file_preserves_content_and_external_docs():
    original, _, _ = export.export(_manual("rosewood", "doc"), "docx")
    doc, _ = docx_round.read(original)
    doc["theme"] = "lagoon"
    updated, report = docx_round.patch(original, doc)
    assert report.verified
    assert docx_round.read(updated)[0]["theme"] == "lagoon"
    before, after = (Document(io.BytesIO(v)) for v in (original, updated))
    assert [p.text for p in after.paragraphs] == [p.text for p in before.paragraphs]
    assert after.styles["Heading 1"].font.name == "Calibri"

    external = Document()
    external.add_heading("Rapport", 1)
    external.add_paragraph("Texte de la personne.")
    output = io.BytesIO()
    external.save(output)
    assert not docx_round.read(output.getvalue())[0].get("theme")


def test_press_and_signal_in_the_subject_do_not_select_a_theme():
    item = _manual("night", "deck")
    assert patch.direct_ops("Change the design of my press release", item) is None
    assert patch.direct_ops("Change le style du signal lumineux", item) is None


def test_long_sheet_note_and_explanation_do_not_widen_the_printed_table(tmp_path):
    from openpyxl import load_workbook

    from birds.canvas.birdsheet import Book

    book = Book("Activité", theme="lagoon", folder=str(tmp_path))
    note = "Préparation des ateliers. " * 7
    sheet = book.sheet("Bilan", note=note)
    sheet.text(note)
    sheet.table("Flux", ["Atelier", "Budget", "Places"], [["Couture", 2000, 44]])
    ws = load_workbook(book.save()).active
    for row in (2, 4):
        assert ws[f"B{row}"].value == note
        assert ws[f"B{row}"].alignment.wrap_text
        assert ws.row_dimensions[row].height > 30
    assert ws.tables["Flux"].ref == "B6:D7"
