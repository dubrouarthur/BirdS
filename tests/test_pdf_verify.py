"""Reopen synthetic, in-memory PDF copies. No customer files or external services."""

import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import NameObject

from birds.web import pdf_type
from birds.web.pdf_verify import verify
from tests.test_pdf_layout import PROSE, TITLE, _dict, _pdf, _text

HEADING = ("Law on equal pay", (120, 66, 273, 85))
PARAGRAPH = ("The same work shall be remunerated at the same rate.", (20, 110, 186, 138))


def _write(writer):
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_unsigned_copy_with_notice_wrapped_lines_artwork_and_one_letter():
    original = _pdf(TITLE + PROSE, mode="signature")
    copy = _pdf("300 20 2 45 re f\n" + TITLE + PROSE + _text(300, 75, "A") + _text(12, 460, "Unsigned copy"))
    plan = [HEADING, PARAGRAPH, ("A", (300, 416, 308, 426)), ("Unsigned copy", (10, 25, 98, 50))]
    assert verify(original, copy, [plan]) is None


def test_type0_unicode_readback_with_accented_and_wrapped_text_on_a_dark_panel():
    writer = PdfWriter()
    page = writer.add_blank_page(400, 500)
    lines = ["Égalité de rémunération", "Αθήνα, 2026 – Article 56Α"]
    font = pdf_type.embed(writer, False, set("".join(lines)))
    page[NameObject("/Resources")] = _dict(Font=_dict(F0=font))
    content = "0.2 g 10 345 180 65 re f 1 g\n" + "".join(
        f"BT /F0 11 Tf 1 0 0 1 20 {390-14*i} Tm <{line.encode('utf-16-be').hex()}> Tj ET\n"
        for i, line in enumerate(lines))
    page[NameObject("/Contents")] = pdf_type.stream(writer, content.encode("ascii"))
    result = _write(writer)
    verify(_pdf(TITLE), result, [[(" ".join(lines), (20, 100, 185, 130))]])
    with pytest.raises(ValueError):
        verify(_pdf(TITLE), result, [[(" ".join(lines).replace("56Α", "56A"), (20, 100, 185, 130))]])


@pytest.mark.parametrize("mode", ["signature", "annot", "active", "field", "unsigned", "action", "orphan", "rotated"])
def test_reject_signed_interactive_or_rotated_copies(mode):
    with pytest.raises(ValueError):
        verify(_pdf(TITLE), _pdf(TITLE, mode=mode), [[HEADING]])


@pytest.mark.parametrize("key", ["mediabox", "cropbox", "orphan-action", "page-action", "signature-data"])
def test_reject_resized_pages_or_embedded_action(key):
    source = _pdf(TITLE)
    writer = PdfWriter(clone_from=io.BytesIO(source))
    if key == "orphan-action":
        writer._add_object(_dict(S="JavaScript"))
    elif key == "page-action":
        writer.pages[0][NameObject("/AA")] = _dict(O=_dict(S="GoTo"))
    elif key == "signature-data":
        writer.root_object[NameObject("/DSS")] = _dict()
    else:
        getattr(writer.pages[0], key).upper_right = (399, 500)
    with pytest.raises(ValueError):
        verify(source, _write(writer), [[HEADING]])


@pytest.mark.parametrize("altered", [
    TITLE + PROSE + _text(30, 120, "Old text"),
    TITLE + PROSE.replace("same work", "samework"),
    TITLE + PROSE.replace("same work", "same time"),
    TITLE, PROSE + TITLE, TITLE + PROSE.replace("20 368", "150 368"),
    TITLE + PROSE.replace("20 368", "20 380"),
    TITLE.replace("420", "400") + PROSE,
    TITLE + PROSE.replace("BT", "BT 3 Tr"),
    TITLE + "1 g " + PROSE,
    TITLE + PROSE + "1 g 0 360 400 17 re f\n",
])
def test_reject_incomplete_invisible_out_of_bounds_or_unexpected_text(altered):
    with pytest.raises(ValueError):
        verify(_pdf(TITLE + PROSE), _pdf(altered), [[HEADING, PARAGRAPH]])


def test_page_count_order_and_malformed_output():
    source = _pdf(TITLE, PROSE)
    for result in (_pdf(TITLE), _pdf(PROSE, TITLE), _pdf(TITLE, ""), b"not PDF", b"%PDF-1.6\n"):
        with pytest.raises(ValueError):
            verify(source, result, [[HEADING], [PARAGRAPH]])
    with pytest.raises(ValueError):
        verify(source, source, [[HEADING]])


def test_full_length_document_reopens_all_34_pages_and_rejects_last_line_change():
    streams, plans = [], []
    for page in range(34):
        lines = [f"Article {page:02d}-{i:02d}. The employer shall give the worker a written statement of paid leave."
                 for i in range(50)]
        streams.append("".join(_text(20, 470-9*i, line, size=7) for i, line in enumerate(lines)))
        plans.append([(" ".join(lines), (19, 20, 386, 480))])
    assert sum(len(plan[0][0]) for plan in plans) > 140_000
    result = _pdf(*streams)
    verify(result, result, plans)
    last, bounds = plans[-1][0]
    plans[-1][0] = (last[:-1] + "!", bounds)
    with pytest.raises(ValueError):
        verify(result, result, plans)
