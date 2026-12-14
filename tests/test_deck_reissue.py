"""Reissuing a chart changes its embedded Excel timestamps but not its data."""
import io
import re
import zipfile

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from birds.harness import deckcode


def _replace(data, path, transform):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as original, zipfile.ZipFile(out, "w") as updated:
        assert path in original.namelist()
        for item in original.infolist():
            raw = original.read(item)
            updated.writestr(item, transform(raw) if item.filename == path else raw)
    return out.getvalue()


def test_chart_reissues_compare_embedded_values_and_notes():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["Paris", "Lyon"]
    data.add_series("Budget", [457, 620])
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(5), Inches(3), data)
    slide.notes_slide.notes_text_frame.text = "Notes de test"
    out = io.BytesIO()
    deck.save(out)
    original = out.getvalue()
    workbook = "ppt/embeddings/Microsoft_Excel_Sheet1.xlsx"

    def key(data, name="budget-2.pptx", code="deck = Deck('Budget')", **metadata):
        manifest = {"title": "Budget", "fp": deckcode.fingerprint(data), "seconds": 1.2, **metadata}
        return deckcode.reissue_key(name, deckcode.embed(data, code, manifest))

    def redated(xlsx):
        return _replace(xlsx, "docProps/core.xml", lambda raw: re.sub(
            rb"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", b"2020-03-01T10:00:00Z", raw))

    reissued = _replace(original, workbook, redated)
    first = key(original, "budget.pptx")
    assert first and deckcode.fingerprint(original) != deckcode.fingerprint(reissued)
    assert key(reissued) == first
    # A retry may recover a missing render, get different JPEG bytes, or receive new design advice.
    assert key(reissued, preview_keys=["d123456789abc"]) == first
    assert key(reissued, preview_keys=["d987654321abc"], design_suggestions=["Use a photo"]) == first
    assert key(original, design_suggestions=["Use a photo"]) == first
    assert key(original, defects=["overlap"]) != first
    changed = _replace(reissued, workbook, lambda xlsx: _replace(
        xlsx, "xl/worksheets/sheet1.xml", lambda raw: raw.replace(b">457<", b">458<")))
    notes = _replace(reissued, "ppt/notesSlides/notesSlide1.xml", lambda raw: raw.replace(b"Notes", b"Infos"))
    assert key(changed) and key(changed) != first
    assert key(notes) and key(notes) != first
    assert key(original, code="# different editable source") != first
    assert key(original, "budget-v2.pptx") is None
    assert key(original, "copie.pptx") is None
