"""Editable tables and dark content slides produced by the chat's make_slides tool."""

import pytest
from pptx import Presentation
from pptx.enum.text import PP_ALIGN

from birds.canvas import birddeck, tokens
from birds.harness import office
from birds.harness.tools.files import make_slides
from tests.test_office_edit_tools import ctx_for

OPERATIONS = [
    "Site | Responsable | Action prioritaire | Mesure de suivi | Échéance",
    "Lille | Direction logistique | Renégocier les tournées hebdomadaires avec nos transporteurs "
    "| Coût par palette expédiée | 15 janvier",
    "Nantes | Direction des opérations | Tester le regroupement des petites commandes sur les créneaux "
    "les moins chargés | Nombre de colis par tournée | 31 janvier",
    "Strasbourg | Contrôle de gestion | Mettre en place une alerte en cas de dépassement des objectifs "
    "| Écart moyen au budget | 8 février",
    "Marseille | Achats et approvisionnement | Stabiliser les tarifs du dernier kilomètre avant le pic "
    "de la saison | Part des trajets à tarif fixe | 28 février",
]


def _deck(tmp_path, slides, *, theme="corporate", exact=True):
    ctx = ctx_for(tmp_path)
    ctx.request = "Prépare le comité logistique. Conserve les tableaux modifiables."
    ctx.deck_options = {"theme": theme}
    if exact:
        ctx.deck_options["total"] = len(slides) + 1
    result = make_slides({"title": "Réseau logistique", "subtitle": "Comité de pilotage", "slides": slides}, ctx)
    deck = Presentation(tmp_path / ctx.files[-1])
    if exact:
        assert f"exactly the {len(slides) + 1} slides" in result
        assert len(deck.slides) == len(slides) + 1
    return deck.slides, ctx.step_info["preview"]["slides"]


def _table(slide):
    frame, = (shape for shape in slide.shapes if shape.has_table)
    assert frame.top + frame.height <= office._BOT
    assert frame.width == office._CW
    return frame.table


@pytest.mark.parametrize("theme", ["corporate", "night"])
def test_logistics_names_dates_and_headings_fit_without_breaking_words(tmp_path, theme):
    slides, preview = _deck(tmp_path, [
        {"title": "Indicateurs", "bullets": ["Marge : 8,6 %", "Coût annuel : 1,62 M€"]},
        {"title": "Mesures correctives", "bullets": OPERATIONS},
        {"title": "Décisions", "bullets": ["1. Valider le périmètre", "2. Réserver les créneaux", "3. Lancer le test"]},
    ], theme=theme)
    palette = office.THEMES[theme]
    for slide in list(slides)[1:]:
        for shape in slide.shapes:
            if not shape.has_text_frame or not shape.text:
                continue
            bg = str(shape.fill.fore_color.rgb) if shape.fill.type and shape.fill.type.name == "SOLID" else palette["BG"]
            for p in shape.text_frame.paragraphs:
                for run in p.runs:
                    assert tokens.contrast(str(run.font.color.rgb), bg) >= 4.5, run.text

    table = _table(slides[2])
    grid, = (s["tb"] for s in preview[2]["shapes"] if "tb" in s)
    assert grid["s"] >= 12
    assert grid["cw"] == [round(c.width / 9525, 1) for c in table.columns]
    assert grid["rh"] == [round(r.height / 9525, 1) for r in table.rows]
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells):
            font = cell.text_frame.paragraphs[0].runs[0].font
            assert cell.text == OPERATIONS[i].split(" | ")[j] == grid["rows"][i][j]["t"]
            assert tokens.contrast(str(font.color.rgb), str(cell.fill.fore_color.rgb)) >= 4.5
            assert cell._tc.xpath("./a:tcPr/a:lnL/a:noFill")
            if j in (0, 4):
                inner = table.columns[j].width - cell.margin_left - cell.margin_right
                assert birddeck.text_width(cell.text, font.size.pt, font.bold) * office._IN <= inner


def test_explicit_slide_count_keeps_eight_short_rows_and_emphasizes_the_total(tmp_path):
    rows = ["Site | Volume | Budget"] + [f"Agence {i} | {i} | {10 * i}" for i in range(1, 8)]
    rows.append("Total | 28 | 280")
    slides, preview = _deck(tmp_path, [{"title": "Commandes", "bullets": rows}])
    table = _table(slides[1])
    assert len(table.rows) == 9
    grid, = (s["tb"] for s in preview[1]["shapes"] if "tb" in s)
    for j, cell in enumerate(table.rows[8].cells):
        p = cell.text_frame.paragraphs[0]
        assert p.runs[0].font.bold and grid["rows"][8][j]["b"] == 1
        assert p.alignment == (PP_ALIGN.RIGHT if j else PP_ALIGN.LEFT)
        assert cell.text == rows[-1].split(" | ")[j]


def test_dense_table_repeats_headers_without_losing_text_in_notes_or_chat(tmp_path):
    detail = ("Revoir la composition des tournées avec les équipes locales et confirmer les économies "
              "à la clôture du prochain trimestre avant de signer les avenants.")
    rows = ["Secteur | Responsable | Mesure retenue | Échéance"] + [
        f"Zone {i} | Direction des opérations | {detail} | {i} février" for i in range(1, 8)]
    slides, preview = _deck(tmp_path, [{"title": "Actions", "bullets": rows}], exact=False)
    pages = []
    for slide, page in zip(slides, preview, strict=True):
        if not any(shape.has_table for shape in slide.shapes):
            continue
        table = _table(slide)
        grid, = (s["tb"] for s in page["shapes"] if "tb" in s)
        visible = [" | ".join(c.text for c in row.cells) for row in table.rows]
        assert visible[0] == rows[0] and grid["s"] >= 12
        assert visible == slide.notes_slide.notes_text_frame.text.splitlines()
        assert visible == [" | ".join(c["t"] for c in row) for row in grid["rows"]]
        pages.append(visible[1:])
    assert len(pages) > 1 and [r for page in pages for r in page] == rows[1:]
