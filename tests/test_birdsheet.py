"""birdsheet (birds/canvas/birdsheet.py): Bird's Excel library for make_excel (docs/CANVAS.md § 27). A workbook a
person works with: named inputs the formulas read, real Excel tables whose formulas are written with column names,
totals in formulas, number formats, conditional formats, native charts, key figures; LibreOffice recalculates it
with no error; every problem comes back at once, with the cell and the fix."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import openpyxl
import pytest

from birds.canvas import birddeck, birdsheet
from birds.canvas.birdsheet import Book, BookError

MOIS = ["Janvier", "Février", "Mars", "Avril"]


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_inputs_keep_units_in_the_number_format_and_notes_as_text(tmp_path, lang):
    b = Book("Budget", lang=lang, folder=str(tmp_path))
    notes = ["Exemple", "Example", "=Prix hors taxes", "", "Taux\n2027", "Temps de déplacement " * 4]
    formats = ["eur", "eur2", "keur", "pct", "pct0", "hours"]
    b.inputs("Budget", [(f"valeur_{fmt}", fmt, 0.5, fmt, note)
                        for fmt, note in zip(formats, notes, strict=True)])
    ws = openpyxl.load_workbook(b.save())["Budget"]
    for row, (fmt, note) in enumerate(zip(formats, notes, strict=True), 5):
        assert ws[f"C{row}"].value == 0.5
        assert ws[f"C{row}"].number_format == birdsheet.FORMATS[fmt]
        assert ws[f"D{row}"].value == (note or None)
        assert ws[f"D{row}"].data_type != "f"
    assert ws["D4"].value == "Note"
    assert ws["D10"].alignment.wrap_text
    assert ws.row_dimensions[9].height > ws.row_dimensions[5].height
    assert ws.row_dimensions[10].height > ws.row_dimensions[5].height


def _large_inputs(tmp_path):
    b = Book("Plan de financement", folder=str(tmp_path))
    b.inputs("Hypothèses", [
        ("enveloppe", "Enveloppe initiale", 123456789012.34, "eur2", "Budget du groupe"),
        ("ajustement", "Ajustement", -98765432109.25, "eur2", "Engagement antérieur"),
        ("disponible", "Solde disponible", "=enveloppe+ajustement", "eur2", "Hors taxes"),
        ("scenario", "Scénario", "Ouverture des agences\nValidation régionale", "text", "Décision du comité"),
    ])
    return Path(b.save())


def test_inputs_fit_large_amounts_and_multiline_values_without_losing_names(tmp_path):
    wb = openpyxl.load_workbook(_large_inputs(tmp_path))
    ws = wb["Hypothèses"]
    assert ws.column_dimensions["C"].width >= len("123 456 789 012,34 €")
    assert ws["C5"].value == 123456789012.34 and ws["C6"].value == -98765432109.25
    assert ws["C7"].value == "=enveloppe+ajustement" and ws["C7"].alignment.shrink_to_fit
    assert all(ws[f"C{r}"].number_format == birdsheet.FORMATS["eur2"] for r in (5, 6, 7))
    assert wb.defined_names["enveloppe"].attr_text == "'Hypothèses'!$C$5"
    assert ws["C8"].alignment.wrap_text and ws.row_dimensions[8].height >= 32


@pytest.mark.parametrize(("amount", "width"), [(1500, 16), (-98765432109.25, 24)])
def test_inputs_size_the_value_column_for_currency_only_when_needed(tmp_path, amount, width):
    b = Book("Budget", folder=str(tmp_path))
    b.inputs("Budget", [("reserve", "Réserve", amount, "eur2")])
    ws = openpyxl.load_workbook(b.save()).active
    assert ws.column_dimensions["C"].width == width
    assert ws["C5"].alignment.shrink_to_fit and ws.row_dimensions[5].height == 20


@pytest.mark.skipif(not shutil.which("soffice") or not shutil.which("pdftotext"), reason="Needs Calc and pdftotext")
def test_inputs_are_legible_after_recalculation_and_printing(tmp_path):
    source = _large_inputs(tmp_path)
    subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
                    "--convert-to", "pdf", "--outdir", str(tmp_path), str(source)],
                   capture_output=True, timeout=120, check=True)
    text = subprocess.check_output(["pdftotext", "-layout", str(source.with_suffix(".pdf")), "-"],
                                   encoding="utf-8", timeout=10)
    assert "###" not in text
    digits = re.sub(r"\D", "", text)  # grouping and decimal separators depend on the Calc locale
    assert all(value in digits for value in ("12345678901234", "9876543210925", "2469135690309"))
    assert "Ouverture des agences" in text and "Validation régionale" in text


def _book(folder) -> Book:
    b = Book("Plan de ventes 2027", theme="modern", folder=str(folder))
    syn = b.sheet("Synthèse", title="Le plan en un coup d'œil")
    b.inputs("Hypothèses", [("prix_unitaire", "Prix unitaire", 12.5, "eur2", "exemple à remplacer"),
                            ("taux_tva", "Taux de TVA", 0.2, "pct"), ("charges", "Charges fixes mensuelles", 900, "eur")])
    v = b.sheet("Ventes", title="Ventes par mois", note="Quantités estimées ; montants en euros")
    rows = [[m, q, "=[Quantité]*prix_unitaire", "=[CA HT]*(1+taux_tva)", "=[CA HT]-charges"]
            for m, q in zip(MOIS, [40, 90, 120, 60], strict=True)]
    v.table("Ventes", ["Mois", "Quantité", "CA HT", "CA TTC", "Résultat"], rows,
            formats={"Quantité": "int", "CA HT": "eur", "CA TTC": "eur", "Résultat": "eur"}, total=True,
            highlight={"Résultat": "negative"})
    v.chart("column", "Ventes", x="Mois", y=["CA HT"], title="Le printemps porte les ventes")
    v.chart("line", "Ventes", x="Mois", y="Résultat", title="Résultat mensuel", where="below")
    syn.kpis([("CA HT de la période", "=SUM(Ventes[CA HT])", "eur"), ("Mois en perte", '=COUNTIF(Ventes[Résultat],"<0")',
                                                                         "int")])
    syn.text("Le résultat devient positif dès 72 unités vendues par mois.")
    return b


@pytest.mark.parametrize(("theme", "accent"), [
    ("modern", "006A76"), ("corporate", "713B80"), ("warm", "953D29"), ("forest", "FFE007")])
def test_optional_brand_keeps_native_chart_and_protects_contrast(tmp_path, theme, accent):
    from birds.canvas import birddoc

    before = birdsheet.THEMES[theme].copy()
    b = Book("Bilan", theme=theme, accent="#" + accent.lower(), folder=str(tmp_path))
    sheet = b.sheet("Ventes")
    sheet.kpis([("Ventes", 3, "int")])
    sheet.table("Flux", ["Mois", "Qté"], [["Mai", 1], ["Juin", 2]], formats={"Qté": "int"})
    sheet.chart("column", "Flux", x="Mois", y=["Qté"], title="Quantité par mois")
    ws = openpyxl.load_workbook(b.save())["Ventes"]
    assert ws["B4"].border.top.color.rgb.endswith(accent)
    series = ws._charts[0].series[0]
    assert series.graphicalProperties.solidFill.srgbClr == b.accent_ink
    assert birddeck._contrast(b.accent_ink, "FFFFFF") >= 4.5
    if accent != "FFE007":
        assert b.accent_ink == birddoc.Doc("Bilan", theme=theme, accent=accent).c["accent"]
        assert b.accent_ink == birddeck.Deck("Bilan", theme=theme, accent=accent).c["accent"]
    assert before == birdsheet.THEMES[theme] == Book("Autre", theme=theme).c


def test_formulas_are_written_with_names_tables_and_totals(tmp_path):
    out = _book(tmp_path).save()
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Synthèse", "Hypothèses", "Ventes"]
    assert {"prix_unitaire", "taux_tva", "charges"} <= set(wb.defined_names)
    ws = wb["Ventes"]
    assert "Ventes" in ws.tables
    flat = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert any("prix_unitaire" in f for f in flat) and any("SUM(" in f for f in flat)  # rows and the total row
    assert not any("[" in f for f in flat if "Ventes[" not in f)  # [Col] became a cell reference
    assert len(ws._charts) == 2 and ws.conditional_formatting  # native charts, the negative results in red
    assert ws.freeze_panes
    kpi = [c.value for row in wb["Synthèse"].iter_rows() for c in row if isinstance(c.value, str)
           and c.value.startswith("=")]  # fmt: skip
    assert kpi and all("'Ventes'!" in f or "Ventes!" in f for f in kpi)  # Table[Col]: an absolute range


@pytest.mark.parametrize("theme", birdsheet.THEMES)
def test_kpis_fit_long_labels_without_narrowing_the_table_above(tmp_path, theme):
    b = Book("Suivi", theme=theme, folder=str(tmp_path))
    s = b.sheet("Suivi")
    s.table("Flux", ["Région", "Mois", "Chiffre d’affaires"], [["Paris", "Mai", 1142000], ["Lyon", "Mai", 987500]],
            formats={"Chiffre d’affaires": "eur"}, total=True)
    label = "Chiffre d’affaires consolidé de la période après déduction des remises"
    s.kpis([(label, "=SUM(Flux[Chiffre d’affaires])", "eur"), ("Évolution", 0.185, "pct")])
    ws = openpyxl.load_workbook(b.save())["Suivi"]
    assert ws.column_dimensions["D"].width >= len("Chiffre d’affaires") + 3
    assert ws["D5"].value == 1142000 and ws["D7"].value == "=SUM(D5:D6)"
    assert ws["B11"].value == "=SUM($D$5:$D$6)" and ws["B11"].number_format == birdsheet.FORMATS["eur"]
    assert ws["E11"].value == 0.185 and ws["E11"].number_format == birdsheet.FORMATS["pct"]
    assert ws["B10"].value == label and ws["B10"].alignment.wrap_text and ws.row_dimensions[10].height > 30
    assert ws["B11"].alignment.shrink_to_fit and ws["B11"].font.sz > ws["B10"].font.sz
    colors = birdsheet.THEMES[theme]
    assert ws["B10"].border.top.color.rgb.endswith(colors["accent"])
    assert ws["B10"].fill.fgColor.rgb.endswith(colors["soft"])
    assert ws["B11"].fill.fgColor.rgb.endswith(colors["tint"])


def test_kpi_gap_is_narrow_only_when_not_used_by_a_later_table(tmp_path):
    b = Book("Suivi", folder=str(tmp_path))
    s = b.sheet("Synthèse")
    s.kpis([("Marge\naprès\ncharges", 10, "eur"), ("Taux", 0.5, "pct")])
    t = b.sheet("Détail")
    t.kpis([("Marge", 10, "eur"), ("Taux", 0.5, "pct")])
    t.table("Flux", ["Nom", "Code", "Qté"], [["A", "B", 1]])
    wb = openpyxl.load_workbook(b.save())
    assert wb["Synthèse"].row_dimensions[4].height > 40 and wb["Détail"].row_dimensions[4].height == 24
    assert wb["Synthèse"].column_dimensions["D"].width == 2.5
    assert wb["Détail"].column_dimensions["D"].width >= 10


def test_yearly_dashboard_opens_in_chat_with_twelve_months_and_twelve_live_indicators(tmp_path):
    from birds.harness.workbook import made

    book = Book("Suivi annuel", folder=str(tmp_path))
    summary = book.sheet("Synthèse")
    indicators = []
    for month in range(1, 13):
        name = f"Mois {month:02}"
        table = f"Ventes_{month:02}"
        book.sheet(name).table(table, ["Lot", "Coût", "Quantité", "Total"],
                               [[n, month + 1, n, "=[Coût]*[Quantité]"] for n in range(1, 8)],
                               formats={"Total": "eur"}, total={"Total": "sum"})
        indicators.append((name, f"=SUM({table}[Total])", "eur"))
    summary.kpis(indicators)
    summary.text("Suivi par mois")
    out = book.save()
    wb = openpyxl.load_workbook(out)
    assert len(wb.sheetnames) == 13
    assert wb["Synthèse"]["B13"].value == "Suivi par mois"
    checked = made.open_checked(Path(out))
    assert not made.check(checked)
    assert len(made.book_card(checked, lang="fr", tool="make_excel")["sheets"]) == 13
    for i, (label, _, _) in enumerate(indicators):
        row, col = 4 + i // 4 * 3, 2 + i % 4 * 3
        assert wb["Synthèse"].cell(row, col).value == label
        assert wb["Synthèse"].cell(row + 1, col).data_type == "f"
        assert checked.value("Synthèse", row + 1, col) == (i + 2) * 28


def test_indicator_rows_balance_and_next_table_remains_editable(tmp_path):
    book = Book("Suivi", folder=str(tmp_path))
    sheet = book.sheet("Suivi")
    sheet.kpis([(f"Mesure {i}", i) for i in range(1, 6)])
    sheet.table("Flux", ["Région", "Montant"], [["Paris", 20], ["Lyon", 30]])
    ws = openpyxl.load_workbook(book.save())["Suivi"]
    assert [ws[k].value for k in ("B5", "E5", "H5", "B8", "E8")] == [1, 2, 3, 4, 5]
    assert ws.tables["Flux"].ref == "B10:C12" and ws["C12"].value == 30


def test_sheet_limit_matches_reader_and_does_not_silently_drop_sheets(tmp_path):
    from birds.harness.workbook.model import MAX_SHEETS

    assert birdsheet.MAX["sheets"] == MAX_SHEETS
    book = Book("Détails", folder=str(tmp_path))
    for i in range(MAX_SHEETS + 1):
        book.sheet(f"Feuille {i}")
    with pytest.raises(BookError, match=f"at most {MAX_SHEETS} sheets"):
        book.save()
    assert not (tmp_path / "out.xlsx").exists()


def test_table_budget_counts_cells_and_keeps_last_row_in_total(tmp_path):
    book = Book("Suivi", folder=str(tmp_path))
    sheet = book.sheet("Détail")
    sheet.table("Flux", ["Article", "Montant"], [[f"Produit {i}", i] for i in range(1, 601)], total={"Montant": "sum"})
    ws = openpyxl.load_workbook(book.save())["Détail"]
    assert ws.tables["Flux"].ref == "B4:C604" and ws["C604"].value == 600
    assert ws["C605"].value == "=SUM(C5:C604)"


def test_table_over_cell_budget_is_not_truncated(tmp_path):
    book = Book("Suivi", folder=str(tmp_path))
    book.sheet("Détail").table("Flux", [f"Mesure {j}" for j in range(20)], [[1] * 20] * 401)
    with pytest.raises(BookError, match="8000 data cells"):
        book.save()
    assert not (tmp_path / "out.xlsx").exists()


def test_every_problem_comes_back_at_once_with_its_cell(tmp_path):
    b = Book("Suivi", folder=str(tmp_path))
    b.inputs("Hypothèses", [("A1", "Taux", 0.1, "pct"), ("loyer", "Loyer", "1 200 €", "eur"),
                            ("inutile", "Jamais lu", 3, "int")])
    s = b.sheet("Détail", title="Détail")
    s.table("Lignes", ["Mois", "Montant"], [["Janvier", "=[Montant]*coef"], ["Février", "12 €"]],
            formats={"Montant": "eur", "Autre": "int"})
    s.chart("pie", "Lignes", x="Mois", y=["Montant", "Mois"])
    with pytest.raises(BookError) as e:
        b.save()
    text = str(e.value)
    assert "not like a cell" in text and "is text" in text and "never used" not in text  # unused: a warning only
    assert "coef" in text and "not a column" in text and "one column of numbers" in text
    assert text.count("\n") >= 4


def test_the_usual_slips_are_read_as_meant_and_an_unused_input_is_only_said(tmp_path):
    import json

    b = Book("Plan", folder=str(tmp_path))
    b.inputs("Hypothèses", [("prix", "Prix", 10, "eur"), ("taux_tva", "TVA", 0.2, "pct"), ("inutile", "x", 3, "int")])
    s = b.sheet("Ventes", title="Ventes")
    # an input written like a column, a formula written without its « = »
    s.table("V", ["Mois", "Qté", "CA", "TTC"], [["Janvier", 3, "[Qté]*[prix]", "=[CA]*(1+[taux_tva])"]],
            formats={"Qté": "int", "CA": "eur", "TTC": "eur"})
    out = b.save()
    ws = openpyxl.load_workbook(out)["Ventes"]
    flat = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert any(f.endswith("*prix") for f in flat) and any("(1+taux_tva)" in f for f in flat)
    man = json.loads((tmp_path / "book.json").read_text())
    assert man["warnings"] == ["input « inutile » is never used by a formula: use it in a formula, or remove it"]


def test_the_workbook_palettes_are_the_decks():
    for name, deck in birddeck.THEMES.items():
        if name == "night":
            continue  # a sheet's cells stay light in « night »
        for k in ("ink", "head", "accent", "muted", "soft", "tint", "hair", "chart"):
            assert birdsheet.THEMES[name][k] == deck[k], (name, k)


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not here")
def test_libreoffice_recalculates_every_formula_without_an_error(tmp_path):
    out = Path(_book(tmp_path).save())
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation=file://{tmp}/lo",
                        "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", tmp, str(out)],
                       capture_output=True, timeout=120, check=False)  # fmt: skip
        wb = openpyxl.load_workbook(Path(tmp) / out.name, data_only=True)
    values = [c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
    assert not [v for v in values if isinstance(v, str) and v.startswith("#")]
    ventes = wb["Ventes"]
    ca = [c.value for row in ventes.iter_rows() for c in row if isinstance(c.value, (int, float))]
    assert 500.0 in ca and 1500.0 in ca  # 40 × 12,5 and 120 × 12,5
    syn = [c.value for row in wb["Synthèse"].iter_rows() for c in row if isinstance(c.value, (int, float))]
    assert 3875.0 in syn and 2 in syn  # the period's CA, the months in loss (40 and 60 units)


def test_a_cell_address_in_a_row_formula_goes_back_once_per_table(tmp_path):
    # live 12/12/2026 (after 2): « =SUM(B2:E2) » in a table starting on row 5 summed the wrong row: 0 € of charges
    b = Book("Charges", folder=str(tmp_path))
    s = b.sheet("Charges", title="Charges")
    s.table("C", ["Mois", "Loyer", "Énergie", "Total"], [["Janvier", 900, 120, "=SUM(B2:C2)"],
                                                          ["Février", 900, 140, "=SUM(B3:C3)"]])
    with pytest.raises(BookError) as e:
        b.save()
    assert str(e.value).count("name a cell address") == 1 and "2 formula(s) of table C" in str(e.value)
    ok = Book("Charges", folder=str(tmp_path))
    v = ok.sheet("Ventes", title="Ventes")
    v.table("Ventes", ["Mois", "CA"], [["Janvier", 1000], ["Février", 1200]])
    c = ok.sheet("Charges", title="Charges")
    c.table("C", ["Mois", "Loyer", "Énergie", "Total", "Part du CA"],
            [[m, 900, 120, "=SUM([Loyer]:[Énergie])", "=[Total]/Ventes[@CA]"] for m in ("Janvier", "Février")],
            formats={"Part du CA": "pct"})
    ws = openpyxl.load_workbook(ok.save())["Charges"]
    flat = [x.value for row in ws.iter_rows() for x in row if isinstance(x.value, str) and x.value.startswith("=")]
    assert "=SUM(C5:D5)" in flat and any("'Ventes'!C" in f for f in flat)


def test_a_column_written_without_its_brackets_is_named_with_its_fix_accents_included(tmp_path):
    # live 12/12/2026 (tableur): « =Réalisé-Prévu » passed the check and LibreOffice gave #NAME? in 26 cells: three
    # rounds and no workbook for « un tableau de suivi du budget mensuel d'une association »
    b = Book("Budget", folder=str(tmp_path))
    s = b.sheet("Suivi", title="Suivi")
    s.table("Budget", ["Mois", "Prévu", "Réalisé", "Écart"], [["Janvier", 1500, 1400, "=Réalisé-Prévu"],
                                                              ["Février", 1500, 1600, "=[Réalisé]-[Prévu]"]])
    with pytest.raises(BookError) as e:
        b.save()
    said = str(e.value)
    assert "« Réalisé » in '=Réalisé-Prévu'" in said and "write [Réalisé] for this row's Réalisé" in said
    assert "write [Prévu] for this row's Prévu" in said and "Suivi!E6" not in said  # the bracketed row is fine


def test_excels_this_row_and_a_sheet_named_with_spaces_are_read_as_meant(tmp_path):
    # live 12/12/2026 (tableur): « =[@Quantité]*[@Prix unitaire] » refused twice (no workbook for a bike shop's
    # stock), and a summary of the sheet « Ventes par mois » refused for « par » (no workbook for the owner's prompt)
    b = Book("Stock", folder=str(tmp_path))
    s = b.sheet("Stock par article", title="Stock")
    s.table("Stock", ["Article", "Quantité", "Prix unitaire", "Valeur"],
            [["VTT", 18, 780, "=[@Quantité]*[@Prix unitaire]"], ["Casque", 60, 35, '=[@Quantité]*[@"Prix unitaire"]']],
            formats={"Valeur": "eur"}, total=True)
    r = b.sheet("Synthèse", title="Synthèse", first=True)
    r.kpis([("Valeur du stock", "=SUM(Stock[Valeur])", "eur")])
    wb = openpyxl.load_workbook(b.save())
    flat = [c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row
            if isinstance(c.value, str) and c.value.startswith("=")]  # fmt: skip
    assert "=C5*D5" in flat and "=C6*D6" in flat
    assert any(f.startswith("=SUM('Stock par article'!$E$5:$E$6") for f in flat), flat


def test_references_survive_apostrophes_and_literal_brackets_in_formulas(tmp_path):
    b = Book("Suivi", folder=str(tmp_path))
    b.inputs("Prix d'achat", [("pu_ht", "Prix HT", 5, "eur")])
    v = b.sheet("Ventes d'été")
    v.table("Ventes", ["Mois", "Qté", "CA", "État"], [
        ["Mai", 3, "=[Qté]*pu_ht", '=IF([Qté]>0,"[Qté] ""ok""","(")'],
        ["Juin", 0, "=[Qté]*pu_ht", '=IF([Qté]=0,"[à revoir]","")'],
    ])
    r = b.sheet("Synthèse")
    r.kpis([("CA", "=SUM(Ventes[CA])", "eur")])
    r.table("Recap", ["Mois", "CA"], [["Mai", "=Ventes[@CA]"]])
    wb = openpyxl.load_workbook(b.save())
    assert wb.defined_names["pu_ht"].attr_text == "'Prix d''achat'!$C$5"
    assert wb["Ventes d'été"]["E5"].value == '=IF(C5>0,"[Qté] ""ok""","(")'
    assert wb["Ventes d'été"]["E6"].value == '=IF(C6=0,"[à revoir]","")'
    formulas = [c.value for row in wb["Synthèse"].iter_rows() for c in row if c.data_type == "f"]
    assert formulas == ["=SUM('Ventes d''été'!$D$5:$D$6)", "='Ventes d''été'!D5"]
