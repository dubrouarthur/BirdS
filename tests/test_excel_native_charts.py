"""Reopen native chat workbooks to check chart space, page scaling and formatted totals."""

import re
import shutil
import subprocess

import pytest
from openpyxl import load_workbook
from openpyxl.utils.units import cm_to_EMU
from pypdf import PdfReader

from birds.canvas.birdsheet import FORMATS, Book


def _budget(folder, count, wrapped=False, where="right"):
    book = Book("Budget industriel", folder=str(folder))
    sheet = book.sheet("Budget")
    columns = ["Site", "Volume", "Prix", "Budget"]
    rows = [[f"Site {i}", 427 + i, 794854.35 + i, "=[Volume]*[Prix]"] for i in range(count)]
    if wrapped:
        columns.append("Motif")
        for row in rows:
            row.append("Installation de nouveaux équipements de climatisation pour le service comptabilité "
                       "au premier étage du bâtiment administratif.")
    sheet.table("Projets", columns, rows, formats={"Volume": "int", "Prix": "eur2", "Budget": "eur2"},
                widths={"Motif": 32}, total={"Budget": "sum"})
    sheet.chart("bar", "Projets", "Site", "Budget", title="Budget par site", where=where)
    sheet.table("Bilan", ["Année", "Enveloppe"], [[2027, "=SUM(Projets[Budget])"]], formats={"Enveloppe": "eur2"})
    return load_workbook(book.save()).active


def test_native_amounts_fit_after_recalculation_and_bar_labels_have_space(tmp_path):
    ws = _budget(tmp_path, 12)
    last = ws.max_row
    assert ws["E5"].value == "=C5*D5"
    assert ws["E17"].value == "=SUM(E5:E16)"
    assert ws[f"C{last}"].value == "=SUM($E$5:$E$16)"
    for cell in (ws["E5"], ws["E17"], ws[f"C{last}"]):
        assert cell.number_format == FORMATS["eur2"]
        assert cell.alignment.shrink_to_fit and ws.column_dimensions[cell.column_letter].width >= 16
    chart, = ws._charts
    assert chart.series[0].val.numRef.f == "'Budget'!$E$5:$E$16"
    assert chart.x_axis.tickLblSkip == 1 and chart.anchor.ext.cy > cm_to_EMU(8.5)
    available = sum(ws.row_dimensions[i].height or ws.sheet_format.defaultRowHeight
                    for i in range(chart.anchor._from.row + 1, last - 1))
    assert available * 12700 > chart.anchor.ext.cy
    assert ws.page_setup.fitToHeight == 1 and not ws.row_breaks.brk


def test_chart_does_not_force_wrapped_rows_into_one_unreadable_page(tmp_path):
    ws = _budget(tmp_path, 24, wrapped=True, where="below")
    assert ws["F5"].alignment.wrap_text and ws.row_dimensions[5].height > 56
    assert ws["F4"].alignment.indent == ws["F5"].alignment.indent == 1
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    assert ws["E29"].value == "=SUM(E5:E28)"
    chart, = ws._charts
    assert chart.anchor._from.row > 29 and chart.series[0].val.numRef.f == "'Budget'!$E$5:$E$28"
    assert [b.id for b in ws.row_breaks.brk] == [chart.anchor._from.row - 1]
    assert chart.x_axis.txPr.p[0].pPr.defRPr.latin.typeface == "Arial"
    assert ws.print_title_rows is None  # The second table has different headers.


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice is not installed")
def test_calc_render_has_the_recalculated_total_and_all_bars_on_the_same_page(tmp_path):
    _budget(tmp_path, 24, wrapped=True, where="below")
    subprocess.run(
        ["soffice", "--headless", "--norestore", f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}",
         "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "out.xlsx")],
        capture_output=True, timeout=60, check=True,
    )
    pages = [page.extract_text() for page in PdfReader(tmp_path / "out.pdf").pages]
    assert len(pages) > 1 and not any("###" in page for page in pages)
    # Accept both decimal separators and ignore the locale's group separator.
    cents = str(sum((427 + i) * (79485435 + i * 100) for i in range(24)))
    assert sum(re.sub(r"\D", "", page).count(cents) for page in pages) == 2  # Total and summary.
    chart_page, = [page for page in pages if "Budget par site" in page]
    assert set(re.findall(r"^Site (\d+)\s*$", chart_page, re.M)) == {str(i) for i in range(24)}
