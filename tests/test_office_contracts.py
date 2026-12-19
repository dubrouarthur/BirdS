"""Exercise native package requirements through the offline checker."""
import json
import socket
import zipfile

import pytest
from docx import Document
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from birds import office_check


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("No network or extraction allowed")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(zipfile.ZipFile, "extract", forbidden)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", forbidden)


def check(path, capsys, *args, ok=True):
    original = path.read_bytes()
    status = office_check.main([str(path), *args])
    logs = capsys.readouterr()
    assert not logs.err and "PRIVATE" not in logs.out
    verdict = json.loads(logs.out)
    assert status == int(not ok) and verdict["ok"] is ok
    assert verdict["code"] == ("ok" if ok else "incomplete")
    assert path.read_bytes() == original


def test_native_chart_in_nested_group_and_slide_count(tmp_path, capsys):
    path = tmp_path / "PRIVATE.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "PRIVATE chart"
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape().shapes.add_group_shape()
    data = CategoryChartData()
    data.categories = ["PRIVATE"]
    data.add_series("PRIVATE", [0])
    group.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(4), Inches(3), data)
    deck.save(path)
    check(path, capsys, "--slides", "2", "--charts", "1")
    check(path, capsys, "--slides", "1", ok=False)
    check(path, capsys, "--slides", "3", ok=False)
    check(path, capsys, "--charts", "2", ok=False)


@pytest.mark.parametrize("placeholder", [True, False])
def test_placeholder_or_empty_series_does_not_count(tmp_path, capsys, placeholder):
    path = tmp_path / "PRIVATE.pptx"
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[0])
    page.shapes.title.text = "Graphique"
    if not placeholder:
        data = CategoryChartData()
        data.categories = ["PRIVATE"]
        data.add_series("PRIVATE", [42])
        data.add_series("PRIVATE empty", [None])
        page.shapes.add_chart(XL_CHART_TYPE.LINE, 0, 0, Inches(4), Inches(3), data)
    deck.save(path)
    check(path, capsys)
    check(path, capsys, "--charts", "1", ok=False)


def test_native_body_tables_only(tmp_path, capsys):
    path = tmp_path / "PRIVATE.docx"
    doc = Document()
    doc.add_paragraph("PRIVATE Table")
    doc.sections[0].header.add_table(1, 1, Inches(1)).cell(0, 0).text = "PRIVATE"
    cell = doc.add_table(1, 1).cell(0, 0)
    cell.text = "  \u200b\ufeff"
    doc.save(path)
    check(path, capsys)
    check(path, capsys, "--tables", "1", ok=False)
    cell.add_table(1, 1).cell(0, 0).text = "0"
    doc.save(path)
    check(path, capsys, "--tables", "1")
    check(path, capsys, "--tables", "2", ok=False)
    doc.add_table(1, 1).cell(0, 0).text = "PRIVATE"
    doc.save(path)
    check(path, capsys, "--tables", "2")


@pytest.mark.parametrize("ext,option,value", [
    ("pptx", "--tables", "1"), ("pptx", "--slides", "0"), ("pptx", "--charts", "-1"),
    ("xlsx", "--slides", "1"), ("docx", "--tables", "1001"), ("docx", "--slides", "1"),
])
def test_invalid_contract_is_private(ext, option, value, capsys):
    with pytest.raises(SystemExit) as exc:
        office_check.main(["PRIVATE." + ext, option, value])
    assert exc.value.code == 2 and "PRIVATE" not in capsys.readouterr().err
