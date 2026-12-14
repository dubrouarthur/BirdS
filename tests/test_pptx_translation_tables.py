"""Reopen translated native tables and check the rest of the imported file byte for byte."""

import base64
import io

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from birds.canvas import pptx_text
from tests import test_office_backend
from tests.test_pptx_text import _deck, _parts
from tests.test_translate_turn import request_file

backend_fixture = test_office_backend.backend
HEADER = "Croissance des ventes"


def _report(*, width=158, height=33, merge=None, inset=None, face="Liberation Sans", line=None):
    prs = Presentation(io.BytesIO(_deck()))
    table = prs.slides[0].shapes[2].table
    table.columns[0].width, table.rows[0].height = Pt(width), Pt(height)
    cell = table.cell(0, 0)
    if merge:
        other = table.cell(*merge)
        other.text = ""
        cell.merge(other)
    if inset is not None:
        cell.margin_left = cell.margin_right = Pt(inset)
    cell.text = "Sales growth"
    p = cell.text_frame.paragraphs[0]
    if line:
        p.line_spacing = line if isinstance(line, float) else Pt(line)
        p.space_before = p.space_after = Pt(0)
    font = p.runs[0].font
    font.name, font.size, font.bold = face, Pt(17), True
    font.color.rgb = RGBColor.from_string("152840")
    stream = io.BytesIO()
    prs.save(stream)
    return stream.getvalue()


def _translate(data, label=HEADER):
    key, = (k for k, v in pptx_text.map_text(data).items() if v == "Sales growth")
    review = set()
    result = pptx_text.replace_text(data, {key: label}, review_slides=review)
    cell = Presentation(io.BytesIO(result)).slides[0].shapes[2].table.cell(0, 0)
    assert cell.text == label
    return result, cell.text_frame.paragraphs[0].runs[0].font.size.pt, review


def test_translation_prevents_a_native_table_pushing_data_under_the_footer():
    # In Impress the wrapped 17 pt translation raised a 33 pt row to 48.05 pt.
    # At 13 pt the label fits on one line and all data retain their original positions.
    source = _report()
    result, size, review = _translate(source)
    assert size == 13 and not review
    expected = _parts(source)
    part = "ppt/slides/slide1.xml"
    expected[part] = expected[part].replace(b"Sales growth", HEADER.encode()).replace(b'sz="1700"', b'sz="1300"')
    # The complete comparison includes the group, hyperlink, picture, chart,
    # embedded workbook, other cells, notes, masters, layouts and themes.
    assert _parts(result) == expected


@pytest.mark.parametrize("options", [
    {"merge": (0, 1)},  # A wide header spanning both columns.
    {"merge": (1, 0)},  # A tall cell with space for two lines.
    {"height": 50},
    {"width": 190, "inset": 2},
    {"line": 1.5},  # Custom spacing is not equivalent to the default.
    {"face": "Custom Corporate Font"},  # Never guess metrics from an unknown typeface.
])
def test_do_not_shrink_fitting_cells_or_guess_the_width_of_unknown_fonts(options):
    source = _report(**options)
    result, size, review = _translate(source)
    assert size == 17 and not review
    expected = _parts(source)
    part = "ppt/slides/slide1.xml"
    expected[part] = expected[part].replace(b"Sales growth", HEADER.encode())
    assert _parts(result) == expected


def test_explicit_margins_and_line_height_override_table_defaults():
    _, size, review = _translate(_report(width=190, height=50, inset=16, line=23, face="Arial"))
    assert 12 <= size < 17 and not review


def test_unreadable_fit_preserves_the_full_text_and_marks_the_slide_for_review():
    _, size, review = _translate(_report(), "Croissance des ventes nettes des filiales internationales")
    assert size == 17 and review == {1}


@pytest.mark.parametrize(("label", "size", "warning"), [
    (HEADER, 13, False),
    ("Croissance des ventes nettes des filiales internationales", 17, True),
])
def test_chat_followup_with_explicit_single_spacing_returns_one_editable_copy(
    backend_fixture, monkeypatch, label, size, warning,
):
    source = _report(line=1.0)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis-la en français.", "Bilan.pptx", source,
        lambda batch: {k: label if v == "Sales growth" else v for k, v in batch.items()}, previous=True,
    )
    assert len(calls) == 1
    attachment, = result["files"]
    slide = Presentation(io.BytesIO(base64.b64decode(attachment["data"]))).slides[0]
    cell = slide.shapes[2].table.cell(0, 0)
    assert cell.text == label and cell.text_frame.paragraphs[0].runs[0].font.size.pt == size
    assert ("Le texte risque de dépasser du cadre sur la diapositive 1." in result["content"]) is warning
