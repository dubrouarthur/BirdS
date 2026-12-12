"""The generated XLSX must leave room for every line, including in the bold total."""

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
