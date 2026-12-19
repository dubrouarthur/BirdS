"""Conservative Office delivery checks."""

import json

import pytest
from docx import Document
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from birds import office_check


def inspect_file(obj, tmp_path, capsys, ext, ok, *args):
    path = tmp_path / ("PRIVATE." + ext)
    obj.save(path)
    assert office_check.main([str(path), *args]) == int(not ok)
    logs = capsys.readouterr()
    assert not logs.err and "PRIVATE" not in logs.out
    assert json.loads(logs.out)["code"] == ("ok" if ok else "incomplete")


@pytest.mark.parametrize(
    "hidden,mixed,ok",
    [
        (True, False, False),
        (False, False, True),
        (True, True, True),
    ],
)
def test_hidden_cell(tmp_path, capsys, hidden, mixed, ok):
    doc = Document()
    p = doc.add_table(1, 1).cell(0, 0).paragraphs[0]
    p.add_run("PRIVATE").font.hidden = hidden
    if mixed:
        p.add_run("Visible")
    inspect_file(doc, tmp_path, capsys, "docx", ok, "--tables", "1")


@pytest.mark.parametrize(
    "expr,ok",
    [
        ("=#REF!", False),
        ('="#REF!"', True),
        ("=IFERROR(#REF!,0)", True),
        ('=IF(A2="#REF!",1,0)', True),
        ("=LET(a,1,a+2)", True),
    ],
)
def test_direct_ref(tmp_path, capsys, expr, ok):
    book = Workbook()
    book.active["A1"] = expr
    inspect_file(book, tmp_path, capsys, "xlsx", ok)


@pytest.mark.parametrize(
    "value,formula,ok",
    [
        (0, None, True),
        ("=1+2", None, True),
        (None, None, False),
        ("Title", None, False),
        (0, "'Absent'!A1", False),
        (None, "NamedRange", True),
        (None, "'[1]Sheet'!A1", True),
        (0, "'O''Brien'!A1", True),
    ],
)
def test_simple_range(tmp_path, capsys, value, formula, ok):
    book = Workbook()
    tab = book.active
    tab.title = "O'Brien"
    tab["A1"] = value
    chart = BarChart()
    chart.add_data(Reference(tab, min_col=1, min_row=1, max_row=1))
    if formula:
        chart.series[0].val.numRef.f = formula
    tab.add_chart(chart, "B1")
    inspect_file(book, tmp_path, capsys, "xlsx", ok, "--charts", "1")
