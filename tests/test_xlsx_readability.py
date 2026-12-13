"""The generated XLSX must leave room for every line, including in the bold total."""

import pytest
from openpyxl import load_workbook

from birds.canvas.birdsheet import FORMATS, Book
from birds.harness.office import build_xlsx


def test_xlsx_fits_long_headers_and_explicit_breaks_without_changing_the_amount(tmp_path):
    path = tmp_path / "formation.xlsx"
    columns = [
        "Poste",
        "Montant des dépenses engagées au titre des actions de formation du personnel sur le premier semestre, "
        "après déduction des remises et aides régionales (€)",
        "État du dossier\nPièce requise\nResponsable",
    ]
    rows = [
        ["Accompagnement", 785400.02, "À vérifier\nFacture\nÉlise"],
        ["Logiciels", 16900.98, "Validé"],
        ["Total\nSous réserve\nde validation", "=SUM(B2:B3)", "Clôture"],
    ]
    build_xlsx(path, "Budget Formation", columns, rows)
    ws = load_workbook(path).active
    assert ws.row_dimensions[1].height >= 3 * 14 + 6
    for cell in (ws["C1"], ws["C2"], ws["A4"]):
        assert cell.alignment.wrap_text and ws.row_dimensions[cell.row].height >= 3 * 13
    assert ws.column_dimensions["C"].width < 30  # fit the longest line, not all three concatenated
    assert ws.row_dimensions[3].height == 20
    assert ws["B4"].value == "=SUM(B2:B3)" and ws["B4"].font.bold and "€" in ws["B4"].number_format
    assert ws["C2"].value == rows[0][2] and ws["A4"].value == rows[2][0]


def test_xlsx_limits_extreme_heights_and_keeps_short_rows_compact(tmp_path):
    path = tmp_path / "notes.xlsx"
    build_xlsx(path, "Notes", ["Type", "Détails"], [["Bilan", "Note\n" * 100], ["Total", 2]])
    ws = load_workbook(path).active
    assert ws.row_dimensions[1].height == 28 and ws.row_dimensions[3].height == 22
    assert 400 <= ws.row_dimensions[2].height <= 409
    assert ws["B2"].value.count("Note") == 100


def test_birdsheet_table_keeps_line_breaks_and_resolves_named_formulas(tmp_path):
    book = Book("Formation", folder=str(tmp_path))
    sheet = book.sheet("Suivi")
    header = "Dossier\nPièce\nPilote"
    note = "À vérifier\nFacture\nÉlise"
    sheet.table(
        "Budget",
        [header, "Qté", "Montant"],
        [[note, 8, "=[Qté]*2"], ["Validé", 2, "=[Qté]*2"]],
        formats={"Qté": "int", "Montant": "eur2"},
        total=True,
    )
    ws = load_workbook(book.save()).active
    assert ws["B4"].value == header and ws["B5"].value == note
    assert ws["B5"].alignment.wrap_text and ws.column_dimensions["B"].width == len("À vérifier") + 2
    assert ws.row_dimensions[4].height >= 42 and ws.row_dimensions[5].height >= 42
    assert ws.row_dimensions[6].height is None and not ws["D6"].alignment.wrap_text
    assert ws["D5"].value == "=C5*2" and ws["D7"].value == "=SUM(D5:D6)"
    assert ws["D5"].number_format == ws["D7"].number_format == FORMATS["eur2"]
    assert ws.tables["Budget"].ref == "B4:D6"


@pytest.mark.parametrize("between", ["adjacent", "text", "wide_table", "below"])
def test_native_charts_keep_distinct_positions_and_original_data(tmp_path, between):
    book = Book("Ventes", folder=str(tmp_path))
    sheet = book.sheet("Suivi")
    sheet.table("Flux", ["Mois", "CA"], [["Mars", 12000], ["Avril", 14000]])
    sheet.chart("column", "Flux", "Mois", "CA")
    if between == "text":
        sheet.text("Les ventes progressent en avril.")
    elif between == "wide_table":
        sheet.table("Autres", ["Ville", "Matin", "Midi", "Soir", "Nuit"], [["Paris", 1, 2, 3, 4]])
    elif between == "below":
        sheet.chart("area", "Flux", "Mois", "CA", where="below")
    sheet.chart("line", "Flux", "Mois", "CA")
    sheet.text("Fin du rapport")
    ws = load_workbook(book.save()).active
    charts = ws._charts
    assert len(charts) == (3 if between == "below" else 2)
    # OpenXML anchors are zero-based. The first chart sits beside B4:C6 in E4.
    first, last = charts[0].anchor._from, charts[-1].anchor._from
    assert (first.col, first.row) == (4, 3) and last.col == first.col
    if between == "below":
        assert charts[1].anchor._from.col == 1
    if between in ("text", "wide_table"):
        assert last.row >= next(c.row for c in ws["B"] if c.value in ("Les ventes progressent en avril.", "Paris"))
    assert all(chart.series[0].val.numRef.f == "'Suivi'!$C$5:$C$6" for chart in charts)
    for chart, stop in zip(charts, [c.anchor._from.row for c in charts[1:]] + [ws.max_row - 1], strict=True):
        start = chart.anchor._from.row
        available = sum(
            ws.row_dimensions[i].height or ws.sheet_format.defaultRowHeight for i in range(start + 1, stop + 1)
        )
        assert available * 12700 > chart.anchor.ext.cy  # points to EMUs, with a gap before the next block


def test_excel_footer_has_room_above_page_edge(tmp_path):
    book = Book("Carnet du port", folder=str(tmp_path))
    book.sheet("Ventes").text("Juin")
    ws = load_workbook(book.save()).active
    assert ws.oddFooter.left.text == "Carnet du port — &A"
    assert ws.oddFooter.right.text == "Page &P / &N"
    assert 0 < ws.page_margins.footer < ws.page_margins.bottom
    assert 72 * (ws.page_margins.bottom - ws.page_margins.footer) >= 1.5 * ws.oddFooter.left.size


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_native_print_layout_counts_wrapped_lines_without_changing_cells(tmp_path, lang):
    book = Book("Maintenance", lang=lang, folder=str(tmp_path))
    sheet = book.sheet("Suivi")
    task = "Intervention" if lang == "fr" else "Work order"
    hours = "Heures" if lang == "fr" else "Hours"
    cost = "Coût" if lang == "fr" else "Cost"
    note = "Préparer les plans\nVérifier la pose\nRanger" if lang == "fr" else "Draw plans\nCheck the fit\nClean up"
    rows = [[f"R{i:03d}", note, 6, f"=[{hours}]*40"] for i in range(36)]
    header = ["Site", task, hours, cost]
    sheet.table("Sites", header, rows, formats={cost: "eur"}, total={cost: "sum"}, widths={task: 30})
    book.sheet("Compact").table("Brief", header, [[r[0], "Maintenance", *r[2:]] for r in rows])
    ws, compact = load_workbook(book.save()).worksheets
    assert ws.sheet_properties.pageSetUpPr.fitToPage
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    assert ws.print_title_rows == "$4:$4" and ws.freeze_panes == "C5"
    assert ws.tables["Sites"].ref == "B4:E40" and ws.column_dimensions["C"].width == 30
    assert ws["C5"].value == note and ws["E40"].value == "=D40*40"
    assert ws["E41"].value == "=SUM(E5:E40)" and compact.page_setup.fitToHeight == 1


def test_long_sheet_repeats_only_the_header_that_applies_to_every_page(tmp_path):
    book = Book("Planning", folder=str(tmp_path))
    rows = [[f"S{i:03d}", 3] for i in range(120)]
    book.sheet("Sites").table("Visites", ["Site", "Durée"], rows)
    mixed = book.sheet("Mixte")
    mixed.table("Planning", ["Site", "Durée"], rows)
    mixed.table("Achats", ["Matériel", "Coût"], [["Bois", 35]])
    single, multiple = load_workbook(book.save()).worksheets
    assert single.print_title_rows == "$4:$4"
    assert multiple.print_title_rows is None


def test_native_print_titles_skip_key_figures_and_keep_explicit_print_choices(tmp_path):
    book = Book("Planning", folder=str(tmp_path))
    rows = [[f"S{i:03d}", 3] for i in range(120)]
    overview = book.sheet("Suivi")
    overview.kpis([("Durée totale", "=SUM(Visites[Durée])", "hours")])
    overview.table("Visites", ["Site", "Durée"], rows)
    custom = book.sheet("Détail")
    custom.table("Annexe", ["Site", "Durée"], rows)
    custom.ws.print_title_rows = "1:2"
    custom.ws.page_setup.orientation = "landscape"
    custom.ws.page_setup.fitToWidth = 2
    custom.ws.page_setup.fitToHeight = 1
    summary, detail = load_workbook(book.save()).worksheets
    assert summary.print_title_rows == "$7:$7" and summary["B7"].value == "Site"
    assert summary["B5"].value == "=SUM($C$8:$C$127)"
    assert detail.print_title_rows == "$1:$2" and detail.page_setup.orientation == "landscape"
    assert detail.page_setup.fitToWidth == 2 and detail.page_setup.fitToHeight == 1


def test_multiline_input_notes_paginate_with_their_own_headings(tmp_path):
    book = Book("Hypothèses", folder=str(tmp_path))
    book.inputs("Taux", [(f"taux_{i}", f"Service {i}", .02, "pct", "Taux fixe\nAnnuel\nHors taxes") for i in range(24)])
    ws = load_workbook(book.save()).active
    assert ws.page_setup.fitToHeight == 0 and ws.print_title_rows == "$4:$4"
    assert ws["C28"].value == .02 and ws["D28"].value == "Taux fixe\nAnnuel\nHors taxes"


def test_birdsheet_wraps_in_requested_width_without_shrinking_other_tables(tmp_path):
    book = Book("Suivi", folder=str(tmp_path))
    sheet = book.sheet("Travaux")
    sheet.table("Flux", ["Site", "CA"], [["Paris", 12000]], widths={"CA": 28}, formats={"CA": "eur"})
    header = "Justificatifs à joindre lors de la validation des frais de déplacement"
    note = "Conserver les originaux et adresser la copie à la comptabilité"
    sheet.table(
        "Suivi",
        [header, "État"],
        [[note, "Déposé"], ["Texte\n" * 100, "En attente"]],
        widths={header: 18, "État": 10},
    )
    ws = load_workbook(book.save()).active
    assert ws.column_dimensions["B"].width == 18 and ws.column_dimensions["C"].width == 28
    assert ws["C5"].value == 12000 and ws["C5"].number_format == FORMATS["eur"]
    assert ws["B8"].value == header and ws.row_dimensions[8].height > 42
    assert ws["B9"].value == note and ws["B9"].alignment.wrap_text and ws.row_dimensions[9].height > 42
    assert 400 <= ws.row_dimensions[10].height <= 409 and ws["B10"].value.count("Texte") == 100


def test_birdsheet_wraps_at_auto_width_and_accepts_multiline_formula_references(tmp_path):
    book = Book("Budget", folder=str(tmp_path))
    sheet = book.sheet("Budget")
    amount = (
        "Montant des dépenses engagées au titre des actions de formation du personnel sur le premier semestre, "
        "après déduction des remises et aides régionales (€)"
    )
    qty = "Quantité\nvalidée"
    sheet.table(
        "Projet",
        ["Poste", qty, amount],
        [["Supports", 10, f"=[{qty}]*2"], ["Logiciels", 15, f"=[{qty}]*2"]],
        formats={qty: "int", amount: "eur2"},
        total=True,
    )
    ws = load_workbook(book.save()).active
    assert ws.column_dimensions["D"].width == 48 and ws.row_dimensions[4].height > 56
    assert ws["C4"].value == qty and ws["D4"].value == amount
    assert ws["D5"].value == "=C5*2" and ws["D7"].value == "=SUM(D5:D6)"
