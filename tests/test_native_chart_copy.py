"""Duplicate a chart slide, then edit the clone in an independent OOXML consumer."""

import base64
import io
import zipfile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from birds.harness import deckcode
from birds.web import native_office
from birds.web import native_slides as ns
from tests.test_native_office import PATH, client, encoded  # noqa: F401
from tests.test_native_slides import _bytes, _package, _parts, _verify_structure, deck  # noqa: F401

COPY = [{"id": "deck", "action": "duplicate", "page": 1}]
BOOK = "ppt/embeddings/Microsoft_Excel_Sheet1.xlsx"
CHART = "ppt/charts/chart1.xml"
LINKS = "ppt/charts/_rels/chart1.xml.rels"
SLIDE = "ppt/slides/_rels/slide1.xml.rels"


def test_http_duplicate_and_reopen_bird_deck(client, deck, monkeypatch):  # noqa: F811
    monkeypatch.setattr(native_office, "_preview", lambda *args: None)
    body = {"name": "Ventes.pptx", "data": encoded(deck)}
    first = client.post(PATH, json=body).json()
    response = client.post(PATH, json={**body, "sha256": first["sha256"], "edits": COPY})
    assert response.status_code == 200
    saved = response.json()
    assert saved["total"] == 3 and deckcode.embedded(base64.b64decode(saved["data"])) is None
    reopened = client.post(PATH, json={**body, "data": saved["data"]}).json()
    assert reopened["sha256"] == saved["sha256"] and reopened["blocks"] == saved["blocks"]
    first, second = [b for b in reopened["blocks"] if b.get("label") == "chart"]
    assert [first["page"], second["page"]] == [1, 2]
    moved = client.post(PATH, json={**body, "data": saved["data"], "sha256": saved["sha256"],
                                    "edits": [{"id": second["id"], "x": 0.2}]})
    assert moved.status_code == 200
    assert [b["x"] for b in moved.json()["blocks"] if b.get("label") == "chart"] == [first["x"], 0.2]


def _data(values):
    data = ChartData()
    data.categories = ["Avril", "Mai"]
    data.add_series("Ventes", values)
    return data


def _deck(count=1):
    p = Presentation()
    slide = p.slides.add_slide(p.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Mes notes"
    for i in range(count):
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1 + 4 * i), Inches(1),
                               Inches(3), Inches(3), _data((2 + i, 3 + i)))
    return _bytes(p)


def _book_value(chart):
    with zipfile.ZipFile(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)) as book:
        sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
        return int(sheet.find(".//{*}c[@r='B2']/{*}v").text)


def test_two_charts_keep_their_own_data_and_notes_through_a_second_save():
    raw = _deck(2)
    out, blocks = ns.process(raw, COPY)
    p = _verify_structure(out, blocks)
    source, clone = p.slides
    assert clone.notes_slide.notes_text_frame.text == "Mes notes"
    assert clone.notes_slide.part.related_part("rId2").slide is clone
    assert clone.notes_slide is not source.notes_slide
    charts = [shape.chart for s in p.slides for shape in s.shapes]
    assert len({c.part.partname for c in charts}) == 4
    assert len({c.part.chart_workbook.xlsx_part.partname for c in charts}) == 4
    assert [_book_value(c) for c in charts] == [2, 3, 2, 3]
    assert [b["page"] for b in blocks if b.get("label") == "chart"] == [1, 1, 2, 2]
    before, after = _parts(raw), _parts(out)
    for name in before:
        if name.startswith(("ppt/charts/", "ppt/embeddings/", "ppt/notesSlides/", "ppt/slides/")):
            assert before[name] == after[name]
    charts[2].replace_data(_data((25, 30)))
    clone.notes_slide.notes_text_frame.text = "Copie"
    saved, fresh = ns.process(_bytes(p), [])
    reopened = _verify_structure(saved, fresh)
    charts = [shape.chart for s in reopened.slides for shape in s.shapes]
    assert [c.series[0].values[0] for c in charts] == [_book_value(c) for c in charts] == [2, 3, 25, 3]
    assert [s.notes_slide.notes_text_frame.text for s in reopened.slides] == ["Mes notes", "Copie"]


def test_explicit_workbook_content_type_and_non_sequential_names():
    parts = _parts(_deck())
    types = ET.fromstring(parts[ns.TYPES])
    node = types.find("{*}Default[@Extension='xlsx']")
    mime = node.get("ContentType")
    types.remove(node)
    ET.SubElement(types, ns.CT + "Override", PartName="/" + BOOK, ContentType=mime)
    parts[ns.TYPES] = ns._bytes(types)
    parts["ppt/embeddings/Microsoft_Excel_Sheet2.xlsx"] = parts[BOOK]
    out, blocks = ns.process(_package(parts), COPY)
    p = _verify_structure(out, blocks)
    chart = p.slides[1].shapes[0].chart
    book = str(chart.part.chart_workbook.xlsx_part.partname)
    assert book.lstrip("/") not in parts
    types = ET.fromstring(_parts(out)[ns.TYPES])
    assert [t.get("ContentType") for t in types if t.get("PartName") == book] == [mime]


def test_chart_copy_respects_the_cumulative_workbook_budget(monkeypatch):
    # This is an additional copy budget, independent of the endpoint's input and output checks.
    size = sum(len(part) for part in _parts(_parts(_deck())[BOOK]).values())
    monkeypatch.setattr(native_office, "ZIP_MAX_BYTES", size * 2)
    ns.process(_deck(), COPY)
    with pytest.raises(ValueError):
        ns.process(_deck(2), COPY)


@pytest.mark.parametrize("problem", ["external_chart", "external_book", "wrong_type", "extra_rel", "bad_id",
                                    "missing_rel", "missing_book", "bad_book", "invalid_mime", "wrong_part",
                                    "orphan_ref", "nonlocal", "duplicate_id", "missing_chart_rel"])
def test_unsupported_chart_dependencies_are_refused(problem):
    parts = _parts(_deck())
    target = SLIDE if problem == "external_chart" else LINKS
    rels = ET.fromstring(parts[target])
    link = rels[-1]
    if problem.startswith("external"):
        link.set("TargetMode", "External")
        link.set("Target", "https://example.invalid/data.xlsx")
    elif problem == "extra_rel":
        ns._link(rels, CHART, "image", "ppt/media/image1.png")
    elif problem == "wrong_type":
        link.set("Type", ns.R[1:-1] + "/image")
    elif problem == "bad_id":
        link.set("Id", "missing")
    elif problem == "missing_rel":
        rels.remove(link)
    elif problem == "missing_book":
        del parts[BOOK]
    elif problem == "bad_book":
        parts[BOOK] = b"invalid"
    elif problem == "invalid_mime":
        parts[ns.TYPES] = parts[ns.TYPES].replace(b"drawingml.chart+xml", b"other+xml")
    elif problem == "wrong_part":
        link.set("Target", "../notesSlides/notesSlide1.xml")
    elif problem == "orphan_ref":
        chart = ET.fromstring(parts[CHART])
        chart.set(ns.R + "embed", "missing")
        parts[CHART] = ns._bytes(chart)
    elif problem == "nonlocal":
        link.set("Target", "//" + BOOK)
    elif problem == "duplicate_id":
        slide = ET.fromstring(parts[SLIDE])
        slide[0].set("Id", slide[-1].get("Id"))
        parts[SLIDE] = ns._bytes(slide)
    elif problem == "missing_chart_rel":
        slide = ET.fromstring(parts[SLIDE])
        slide.remove(slide[-1])
        parts[SLIDE] = ns._bytes(slide)
    parts[target] = ns._bytes(rels)
    with pytest.raises(ValueError):
        ns.process(_package(parts), COPY)
