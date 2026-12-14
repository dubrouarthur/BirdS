"""Synthetic layouts only. No external files, credentials, renderers or translation calls."""

from dataclasses import replace

import pytest

from birds.web import pdf_layout, pdf_segments
from tests.test_pdf_layout import _pdf, _text


def _b(text, x, y, width, *, align="left", size=10, height=8, bold=False):
    return pdf_layout.Block(text, x, y, x + width, y + height, size, bold, (0, 0, 0),
                            align, size * 1.2, y + 7, 1, "Example", False)


def _verified(page):
    rows = pdf_segments.blocks(page)
    boxes = pdf_segments.zones(page)
    assert len(rows) == len(boxes)
    for i, (b, (x0, y0, x1, y1)) in enumerate(zip(rows, boxes, strict=True)):
        assert 0 <= x0 <= b.x0 < b.x1 <= x1 <= page.width
        assert 0 <= y0 <= b.y0 < b.y1 <= y1 <= page.height
        for a, top, c, bottom in boxes[:i] + page.protected + page.signatures:
            assert x1 <= a or x0 >= c or y1 <= top or y0 >= bottom
    return rows, boxes


def test_native_extraction_keeps_numbers_and_does_not_interleave_columns():
    raw = _pdf(_text(360, 460, "17") + _text(20, 380, "North") + _text(20, 360, "150")
               + _text(210, 380, "South") + _text(210, 360, "42"), mode="signature")
    (page,) = pdf_layout.extract(raw)
    rows, boxes = _verified(page)
    assert page.signatures and [b.text for b in rows] == ["17", "North", "150", "South", "42"]
    assert rows[1].x1 < boxes[1][2] < rows[3].x0
    assert rows[3].x1 < boxes[3][2]


def test_logo_and_barcode_stay_in_background_but_an_unprotected_initial_is_text():
    logo = _b("W", 135, 10, 30, size=32, height=30)
    code = _b("123456789", 210, 165, 70, size=8, height=24)
    initial = _b("A", 20, 80, 20, size=24, height=22)
    page = pdf_layout.Page(300, 200, [logo, _b("Report", 128, 43, 44, align="center"),
                                      initial, _b("Notes", 20, 170, 35), code], [logo.box, code.box])
    rows, boxes = _verified(page)
    assert [b.text for b in rows] == ["Report", "A", "Notes"]
    assert boxes[0][1] > logo.y1 and boxes[-1][2] < code.x0
    assert page.blocks[0] is logo and page.blocks[-1] is code


def test_keep_header_sides_separate_and_reuse_space_only_inside_the_column():
    page = pdf_layout.Page(480, 450, [
        _b("Week", 18, 30, 55), _b("Record", 207, 27, 66, align="center"),
        _b("201", 430, 30, 22, align="right"),
        _b("Department", 18, 80, 108), _b("Name", 18, 95, 55, bold=True),
        _b("Team", 170, 80, 55), _b("Name", 170, 95, 60, bold=True),
        _b("Department", 320, 80, 115), _b("Name", 320, 95, 60, bold=True),
        _b("Unpaired", 170, 133, 52), _b("Full line", 18, 173, 415),
    ])
    _, boxes = _verified(page)
    assert boxes[0][2] < boxes[1][0] < boxes[1][2] < boxes[2][0]
    assert boxes[3][2] < 170 and boxes[5][2] < 320
    assert 265 < boxes[9][2] < 320
    assert boxes[10][2] >= 433


def test_bottom_notes_have_a_common_right_edge_and_keep_both_styles_of_last_line():
    source = [_b("Town hall", 105, 320, 90), _b("Postal address", 65, 332, 130),
              _b("Office", 83, 344, 55), _b("Helpdesk", 140, 344, 55, bold=True)]
    page = pdf_layout.Page(360, 375, source)
    rows, boxes = _verified(page)
    assert all(b.align == "right" for b in rows)
    assert [replace(b, align="left") for b in rows] == source
    assert rows[-1].bold and not rows[-2].bold
    assert boxes[-2][2] < boxes[-1][0]


def test_reject_ambiguous_overlap_instead_of_dropping_a_number_or_repainting_a_signature():
    b = _b("7", 25, 30, 12, size=25)
    for page in [pdf_layout.Page(120, 80, [b, _b("Other", 35, 29, 34)]),
                 pdf_layout.Page(120, 80, [b], [b.box], [b.box])]:
        with pytest.raises(ValueError, match="overlapping"):
            pdf_segments.zones(page)
