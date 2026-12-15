"""Small, synthetic PDFs. No live model, third-party file, network or rendered pixels."""

import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
)

from birds.canvas import pdf_text
from birds.web import pdf_layout
from tests.test_pdf_text import sample


def _dict(**values):
    return DictionaryObject({NameObject("/" + k): NameObject("/" + v) if isinstance(v, str) else v
                             for k, v in values.items()})


def _pdf(*streams, mode=None):
    writer = PdfWriter()
    names = ["Helvetica", "Helvetica-Bold", "Times-Italic", "Courier"]
    fonts = _dict(**{f"F{i}": writer._add_object(_dict(Type="Font", Subtype="Type1", BaseFont=font,
                                                       Encoding="WinAnsiEncoding"))
                     for i, font in enumerate(names)})
    for raw in streams:
        page = writer.add_blank_page(400, 500)
        stream = DecodedStreamObject()
        stream.set_data(raw.encode("cp1252"))
        page[NameObject("/Contents")] = writer._add_object(stream.flate_encode())
        page[NameObject("/Resources")] = _dict(Font=fonts)
    if mode in ("field", "signature", "annot", "active", "unsigned", "orphan"):
        widget = _dict(Type="Annot", Subtype="Widget", FT="Sig", Rect=RectangleObject([10, 450, 98, 475]))
        if mode == "field":
            widget[NameObject("/FT")] = NameObject("/Tx")
        if mode == "active":
            widget[NameObject("/AA")] = _dict()
        if mode != "unsigned":
            # Never a cryptographic fixture. Only the location of a widget matters here.
            widget[NameObject("/V")] = _dict(Type="Sig", Contents=ByteStringObject(b"test"),
                                               ByteRange=ArrayObject(map(NumberObject, (0, 5, 10, 2))))
        refs = ArrayObject([writer._add_object(widget)])
        if mode != "orphan":
            page[NameObject("/Annots")] = refs
        if mode != "annot":
            writer.root_object[NameObject("/AcroForm")] = _dict(Fields=refs)
    if mode == "action":
        writer.root_object[NameObject("/OpenAction")] = _dict()
    if mode == "rotated":
        page.rotate(90)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _text(x, y, text, font=0, size=10):
    return f"BT /F{font} {size} Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET\n"


TITLE = _text(120, 420, "Law on equal pay", 1, 18)
PROSE = _text(20, 380, "The same work shall be remunerated") + _text(20, 368, "at the same rate.")
LAST = _text(30, 200, "Signature of the Minister", 2)


def test_geometry_font_style_page_order_and_no_missing_text():
    raw = _pdf("0.1 0.3 0.9 rg " + TITLE + "0 g " + PROSE, LAST + _text(320, 30, "Code", 3))
    first, last = pdf_layout.extract(raw)
    assert (first.width, first.height) == (400, 500)
    heading, para = first.blocks
    assert (heading.text, heading.font, heading.bold, heading.italic, heading.size) == (
        "Law on equal pay", "Helvetica-Bold", True, False, 18)
    assert heading.color == pytest.approx((26, 77, 230), abs=1)
    assert 119 <= heading.x0 <= 123 and heading.y0 < heading.baseline == 80
    assert para.lines == 2 and para.baseline == 120 and para.leading == 12
    assert para.text == "The same work shall be remunerated at the same rate."
    assert para.font == "Helvetica" and not para.bold and para.color == (0, 0, 0)
    assert heading.y1 < para.y0 and para.y1 > 131
    sign, code = last.blocks
    assert sign.italic and sign.font == "Times-Italic" and sign.text == "Signature of the Minister"
    assert code.font == "Courier" and code.align == "right" and code.text == "Code"
    assert not last.protected and not first.signatures
    assert [first, last] == pdf_layout.extract(raw)


def test_adjacent_runs_versus_columns_and_distinct_list_items():
    raw = _pdf("BT /F0 1 Tf 11 0 0 11 20 430 Tm (Pay ) Tj (gap) Tj ET\n"
               + _text(227, 430, "Other column", size=11)
               + _text(20, 370, "1. A separate numbered paragraph with details.")
               + _text(20, 358, "2. A second numbered paragraph.")
               + _text(20, 320, "Plain ") + _text(47, 320, "bold", 1))
    page, = pdf_layout.extract(raw)
    assert [b.text for b in page.blocks] == [
        "Pay gap", "Other column", "1. A separate numbered paragraph with details.",
        "2. A second numbered paragraph.", "Plain", "bold",
    ]
    assert page.blocks[0].size == 11 and page.blocks[0].x1 < page.blocks[1].x0
    assert page.blocks[-1].bold


def test_signature_rectangle_kept_separate_no_credential_or_native_edit():
    raw = _pdf(TITLE, mode="signature")
    page, = pdf_layout.extract(raw)
    assert page.protected == page.signatures == [(10, 25, 98, 50)]
    assert [b.text for b in page.blocks] == ["Law on equal pay"]
    with pytest.raises(ValueError):
        pdf_text.map_text(raw)


@pytest.mark.parametrize("mode", ["field", "active", "unsigned", "orphan", "annot", "action", "rotated"])
def test_unsupported_pages_reject_the_whole_document(mode):
    with pytest.raises(ValueError):
        pdf_layout.extract(_pdf(PROSE, TITLE, mode=mode))


def test_disallowed_content_and_scans_are_never_returned_as_prose():
    grid = "".join(f"{x} {y} {w} {h} re f\n" for n in (30, 50, 70)
                   for x, y, w, h in ((n, 10, 1, 90), (10, n, 90, 1)))
    table = "".join(_text(x, y, "1234.50") for y in (190, 160, 130) for x in (20, 180))
    fragments = "".join(_text(20, y, "A") for y in range(120, 480, 20))
    for raw in (b"not a document", b"%PDF-1.6\ninvalid", sample(scan=True), sample(encrypted=True),
                _pdf(TITLE, ""), _pdf("3 Tr " + TITLE), _pdf(_text(-10, 30, "outside")),
                _pdf(grid + TITLE), _pdf(table), _pdf(fragments)):
        with pytest.raises(ValueError):
            pdf_layout.extract(raw)


def test_bounds_apply_across_pages_before_returning_anything(monkeypatch):
    with pytest.raises(ValueError):
        pdf_layout.extract(_pdf(*([TITLE] * 65)))
    monkeypatch.setattr(pdf_layout, "_MAX_CHARS", 25)
    with pytest.raises(ValueError):
        pdf_layout.extract(_pdf(TITLE, TITLE))
    monkeypatch.setattr(pdf_layout, "_MAX_OBJECTS", 1)
    with pytest.raises(ValueError):
        pdf_layout.extract(_pdf(PROSE))


def test_shared_pdfium_lock_and_parallel_reads(monkeypatch):
    raw = _pdf(PROSE)
    original = pdf_layout._extract

    def inside_lock(blob, *, plain=False):
        assert pdf_text._LOCK.locked()
        return original(blob, plain=plain)

    monkeypatch.setattr(pdf_layout, "_extract", inside_lock)
    with ThreadPoolExecutor(max_workers=4) as pool:
        requests = [pool.submit(pdf_layout.extract, raw, plain=bool(i % 2)) for i in range(10)]
        copies = [request.result() for request in requests]
    assert all(c == copies[i % 2] for i, c in enumerate(copies))
    assert copies[0][0].blocks and copies[1][0].blocks
