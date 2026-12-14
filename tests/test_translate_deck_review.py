"""A translated PowerPoint copy must disclose what remains in the source language."""

import base64
import io
from copy import deepcopy

import pytest
from lxml import etree
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches

from birds.canvas import pptx_text
from tests import test_office_backend
from tests.test_pptx_text import TRANSLATED, _deck, _package, _parts
from tests.test_translate_turn import request_file

backend_fixture = test_office_backend.backend


def _save(prs):
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize(("prompt", "labels", "slide"), [
    ("Traduis cette présentation en anglais", "libellés de graphique liés aux données", "diapositive 1"),
    ("Translate this deck into English", "chart labels linked to data", "slide 1"),
])
def test_chat_reports_preserved_chart_labels_and_reopens_the_editable_copy(
    backend_fixture, monkeypatch, prompt, labels, slide,
):
    original = _deck()
    translations = {k.strip(): v.strip() for k, v in TRANSLATED.items()}
    result, calls = request_file(
        backend_fixture, monkeypatch, prompt, "Ventes.pptx", original,
        lambda batch: {k: translations.get(v, v) for k, v in batch.items()},
    )
    assert len(calls) == 1
    assert {"Janvier", "Février", "Chiffre d’affaires"}.isdisjoint(calls[0].values())
    (attachment,) = result["files"]
    data = base64.b64decode(attachment["data"])
    before, after = _parts(original), _parts(data)
    assert before.keys() == after.keys()
    assert {name for name in after if after[name] != before[name]} == {
        "ppt/slides/slide1.xml", "ppt/slides/slide2.xml",
        "ppt/charts/chart1.xml", "ppt/notesSlides/notesSlide1.xml",
    }
    assert after["ppt/charts/chart1.xml"] == before["ppt/charts/chart1.xml"].replace(
        b">Ventes mensuelles<", b">Monthly sales<",
    )
    prs = Presentation(io.BytesIO(data))
    first = prs.slides[0]
    assert first.shapes[0].text == "Annual results"
    assert first.shapes[1].shapes[0].text == "See the summary\vFigures & analysis"
    table = first.shapes[2].table
    assert [[cell.text for cell in row.cells] for row in table.rows] == [["Quarter", "Sales"], ["T1", "125"]]
    assert first.shapes[3].image.blob == before["ppt/media/image1.png"]
    chart = first.shapes[4].chart
    assert chart.chart_title.text_frame.text == "Monthly sales"
    assert chart.series[0].values == (40.0, 85.0)
    assert chart.series[0].name == "Chiffre d’affaires"
    assert [category.label for category in chart.plots[0].categories] == ["Janvier", "Février"]
    assert first.notes_slide.notes_text_frame.text == "Present the results\nAnswer questions"
    assert prs.slides[1].shapes[0].text == "Sales"
    message = result["content"].lower()
    assert labels in message and "images" in message and slide in message
    assert "janvier" not in message and "février" not in message


@pytest.mark.parametrize("with_page_number", [True, False])
def test_scan_is_described_without_sending_pixels_or_creating_a_file(backend_fixture, monkeypatch, with_page_number):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    png = io.BytesIO()
    image = Image.new("RGB", (200, 80), "white")
    ImageDraw.Draw(image).text((12, 12), "Source only", fill="black")
    image.save(png, "PNG")
    slide.shapes.add_picture(png, Inches(1), Inches(1))
    if with_page_number:
        slide.shapes.add_textbox(Inches(1), Inches(6), Inches(1), Inches(1)).text = "1"
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en français", "Scan.pptx", _save(doc), lambda batch: batch,
    )
    assert not calls and not result.get("files")
    assert "image" in result["content"].lower() and "diapositive 1" in result["content"]
    assert "original est intact" in result["content"]


def test_review_tracks_shared_charts_in_presentation_order_and_ignores_hidden_objects():
    doc = Presentation(io.BytesIO(_deck()))
    first, second = doc.slides
    chart = first.shapes[4]
    clone = deepcopy(chart._element)
    rel = second.part.relate_to(chart.chart.part, RT.CHART)
    clone.find(".//" + pptx_text.C + "chart").set(pptx_text.R + "id", rel)
    second.shapes._spTree.append(clone)
    first.shapes[3]._element.nvPicPr.cNvPr.set("hidden", "1")
    review = {}
    mapping = pptx_text.map_text(_save(doc), preserved=review)
    assert review == {"chart": {1, 2}}
    assert list(mapping.values()).count("Ventes mensuelles") == 1
    chart._element.nvGraphicFramePr.cNvPr.set("hidden", "1")
    review = {}
    pptx_text.map_text(_save(doc), preserved=review)
    assert review == {"chart": {2}}


def test_literal_chart_labels_need_no_workbook_warning():
    parts = _parts(_deck())
    chart = "ppt/charts/chart1.xml"
    root = etree.fromstring(parts[chart])
    # Use literal labels, keeping the numeric values linked to the workbook.
    c = pptx_text.C
    tx = root.find(f".//{c}ser/{c}tx")
    tx.clear()
    etree.SubElement(tx, c + "v").text = "Ventes"
    cat = root.find(f".//{c}ser/{c}cat")
    cache = cat.find(f"{c}strRef/{c}strCache")
    cache.tag = c + "strLit"
    cat.replace(cat[0], cache)
    parts[chart] = etree.tostring(root)
    review = {}
    values = pptx_text.map_text(_package(parts), preserved=review)
    assert {"Ventes mensuelles", "Janvier", "Février"} <= set(values.values())
    assert review == {"image": {1}}


def test_smartart_reference_is_flagged_on_the_displayed_slide_only():
    parts = _parts(_deck())
    slide = "ppt/slides/slide1.xml"
    root = etree.fromstring(parts[slide])
    ref = root.find(".//" + pptx_text.C + "chart")
    frame = ref.getparent()
    frame.set("uri", pptx_text.DGM[1:-1])
    frame.replace(ref, etree.Element(pptx_text.DGM + "relIds", {pptx_text.R + "dm": "diagramData"}))
    parts[slide] = etree.tostring(root)
    review = {}
    values = pptx_text.map_text(_package(parts), preserved=review)
    assert "Ventes mensuelles" not in values.values()
    assert review == {"image": {1}, "smartart": {1}}
