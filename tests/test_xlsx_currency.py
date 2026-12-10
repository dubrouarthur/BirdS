"""A column whose header names its currency shows its figures as amounts in the file (live 10/12/2026,
docs_session_eval s3-t1: a budget « Prévu (€) / Réel (€) » rendered « 1,930 » with no € sign)."""

from __future__ import annotations

from openpyxl import load_workbook

from birds.harness import office


def test_the_header_currency_formats_plain_figures_and_their_totals(tmp_path):
    path = tmp_path / "budget.xlsx"
    office.build_xlsx(path, "Budget", ["Poste", "Prévu (€)", "Réel (€)", "Quantité"],
                      [["Loyer", 800, "800", 1], ["Courses", 400, 455.5, 3], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)",
                                                                              "=SUM(D2:D3)"]], {}, "fr")  # fmt: skip
    ws = load_workbook(path).active
    assert "€" in ws["B2"].number_format and "€" in ws["C3"].number_format and "€" in ws["B4"].number_format
    assert "€" not in ws["D2"].number_format and "€" not in ws["D4"].number_format


def test_ids_years_and_shares_keep_their_format():
    assert office.typed_cell(2024, "Année (€)")[1] == "0"
    assert office.typed_cell("12 %", "Écart (€)")[1] == "0 %"
    assert office.typed_cell(12, "Quantité")[1] == "#,##0"
    assert office.typed_cell(9.5, "Cost ($)")[1] == '#,##0.00 "$"'


def test_rates_counts_and_multiples_are_not_amounts():
    """Review 10/12/2026: « Taux EUR/USD » showed 1.08 $, « Nb de dollars levés (M) » 12 $."""
    for head in ("Taux EUR/USD", "Nb de dollars levés (M)", "Prix (€/kWh)", "CA (M€)", "Budget (k€)",
                 "Millions d'euros"):
        fmt = office.typed_cell(1.08, head)[1]
        assert "€" not in fmt and "$" not in fmt, head
    assert office.typed_cell(1930, "Dépenses (EUR)")[1] == '#,##0 "€"'
