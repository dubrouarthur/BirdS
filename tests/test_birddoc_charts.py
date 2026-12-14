"""Editable Word charts, checked against their actual related workbook after reopening."""

import io
import json

import pytest
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm
from openpyxl import load_workbook
from pptx.chart.chart import Chart
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml import parse_xml

from birds.canvas.birddoc import Doc, DocError, insert_chart
from birds.harness import doccode


def _parts(doc, idx=0):
    refs = doc.element.xpath(".//c:chart")
    chart = doc.part.related_parts[refs[idx].get(qn("r:id"))]
    xml = parse_xml(chart.blob)
    workbook = chart.related_parts[xml.xpath("./c:externalData/@r:id")[0]]
    return xml, workbook.blob


def _values(ser, field, sheet):
    """Follow the chart's c:f link and compare with its cache, including literal category/series names."""
    ref = ser.xpath(f"./c:{field}/c:numRef|./c:{field}/c:strRef")[0]
    sheet_name, address = ref.findtext(qn("c:f")).split("!")
    assert sheet_name == sheet.title
    cells = sheet[address] if ":" in address else [(sheet[address],)]
    assert all(c.data_type != "f" and c.hyperlink is None for (c,) in cells)
    values = [c.value for (c,) in cells]
    cached = [v.text for v in ref.iter(qn("c:v"))]
    if ref.find(qn("c:numCache")) is not None:
        cached = [float(v) for v in cached]
    assert values == cached
    return values


@pytest.mark.parametrize("kind,chart_type", [
    ("area", "AREA"), ("stacked_area", "AREA_STACKED"), ("percent_area", "AREA_STACKED_100"),
    ("stacked_bar", "BAR_STACKED"), ("percent_bar", "BAR_STACKED_100"),
    ("percent_column", "COLUMN_STACKED_100"), ("radar", "RADAR_MARKERS"), ("radar_filled", "RADAR_FILLED"),
    ("scatter", "XY_SCATTER"), ("bubble", "BUBBLE"),
])
def test_native_chart_data_is_editable_after_word_reopen(tmp_path, kind, chart_type):
    assert kind in doccode.GUIDE_WORD
    xy = kind in ("scatter", "bubble")
    categories = [-5.5, 0, 0.1, 21] if xy else ["=1+1", "https://example.org", "Est", "Sud"]
    values = {"=1+1": [9, 4, 6, 8], "R&D": [11, 6, 4, 24]}
    sizes = {"=1+1": [2, 1, 4, 5], "R&D": [1, 5, 10, 2]} if kind == "bubble" else None
    d = Doc("Rapport", kind="memo", folder=str(tmp_path))
    d.chart(kind, categories, values, title="Ventes régionales", unit="€", sizes=sizes)
    saved = Document(d.save())
    assert len(saved.inline_shapes) == 1
    edited = io.BytesIO()
    saved.save(edited)
    assert not doccode.package_problems(edited.getvalue(), "docx")
    xml, book = _parts(Document(edited))
    assert Chart(xml, None).chart_type == getattr(XL_CHART_TYPE, chart_type)
    assert set(xml.xpath(".//c:axId/@val")) == set(xml.xpath(".//c:crossAx/@val")) == {"1", "2"}
    assert not xml.xpath(".//c:radarChart/c:ser/c:smooth")
    if xy:
        assert not xml.xpath(".//c:catAx")
        assert xml.xpath(".//c:valAx/c:numFmt/@formatCode") == ["General", '#,##0 "€"']
    if kind.startswith("percent_"):
        assert xml.xpath(".//c:valAx/c:numFmt/@formatCode") == ["0%"]
        assert xml.xpath(".//c:grouping/@val") == ["percentStacked"]
    sheet = load_workbook(io.BytesIO(book)).active
    for ser, (name, ys) in zip(xml.xpath(".//c:ser"), values.items(), strict=True):
        assert _values(ser, "tx", sheet) == [name]
        assert _values(ser, "xVal" if xy else "cat", sheet) == categories
        assert _values(ser, "yVal" if xy else "val", sheet) == ys
        if sizes:
            assert _values(ser, "bubbleSize", sheet) == sizes[name]
    block = next(b for b in json.loads((tmp_path / "doc.json").read_text())["blocks"] if b["kind"] == "chart")
    assert block["categories"] == categories and block["series"] == values and block.get("sizes") == sizes


@pytest.mark.parametrize("kind,categories,values,sizes,error", [
    ("scatter", ["1", "2"], [1, 2], None, "numeric X"),
    ("scatter", [1, True], [1, 2], None, "numeric X"),
    ("scatter", [1, float("inf")], [1, 2], None, "numeric X"),
    ("area", ["A", "B"], [float("nan"), 2], None, "numbers only"),
    ("radar", ["A", "B"], [1, 2], None, "three categories"),
    ("radar_filled", ["A", "B", "C"], [2, 3, -1], None, "nonnegative"),
    ("percent_area", ["A", "B"], [0, 1], None, "positive total"),
    ("percent_bar", ["A", "B"], [2, -1], None, "nonnegative"),
    ("bubble", [1, 2], [1, 2], None, "needs sizes"),
    ("bubble", [1, 2], [1, 2], {"V": [0, 2]}, "positive"),
    ("bubble", [1, 2], [1, 2], {"V": [3]}, "positive"),
    ("line", ["A", "B"], [1, 2], {"V": [3, 5]}, "only for bubble"),
])
def test_invalid_chart_values_report_a_correction_without_publishing(tmp_path, kind, categories, values, sizes, error):
    d = Doc("Bilan", kind="memo", folder=str(tmp_path))
    d.chart(kind, categories, {"V": values}, sizes=sizes)
    with pytest.raises(DocError, match=error):
        d.save()
    assert not (tmp_path / "out.docx").exists()


def test_adding_a_chart_to_an_import_keeps_previous_parts_and_unique_drawing_ids():
    doc = Document()
    insert_chart(doc, doc.add_paragraph(), "column", ["A", "B"], {"V": [1, 2]}, "Évolution", "%", Cm(14), Cm(6))
    original = io.BytesIO()
    doc.save(original)
    imported = Document(original)
    xml, book = _parts(imported)
    insert_chart(imported, imported.add_paragraph(), "scatter", [1, 3], {"V": [12, 4]}, "Prix", "€", Cm(14), Cm(8))
    result = io.BytesIO()
    imported.save(result)
    updated = Document(result)
    assert len(set(updated.element.xpath(".//wp:docPr/@id"))) == 2
    before_xml, before_book = _parts(updated)
    assert (before_xml.xml, before_book) == (xml.xml, book)
    new_xml, new_book = _parts(updated, 1)
    assert Chart(new_xml, None).chart_type == XL_CHART_TYPE.XY_SCATTER
    assert load_workbook(io.BytesIO(new_book)).active["B2"].value == 12
