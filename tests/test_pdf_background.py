"""Only synthetic documents. Verify both the PDF internals and rendered ink."""
import io
from dataclasses import replace

import pypdfium2 as pdfium
import pytest
from PIL import ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, NameObject

from birds.web import pdf_layout
from birds.web.pdf_background import background
from tests.test_pdf_layout import PROSE, TITLE, _dict, _pdf, _text
from tests.test_pdf_text import render, sample


def _bytes(writer):
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _clean(data):
    doc = PdfReader(io.BytesIO(data), strict=True)
    assert set(doc.root_object) == {"/Pages", "/Type"}
    assert "/Info" not in doc.trailer and "/Prev" not in doc.trailer
    assert not any(token in data for token in (
        b"/Annots", b"/Sig", b"/Widget", b"/DSS", b"/AcroForm", b"/Metadata", b"/JavaScript",
        b"/EmbeddedFile", b"/StructTreeRoot", b"/Font", b"/ByteRange", b"private",
    ))
    with pdfium.PdfDocument(data) as view:
        for i, page in enumerate(doc.pages):
            assert not page.extract_text()
            assert not any(op in (b"BT", b"Tj", b"TJ", b"'", b'"', b"BDC") for _, op in page.get_contents().operations)
            layer = view[i].get_textpage()
            assert not layer.count_chars()
            layer.close()
    return doc


def test_separate_unsigned_background_has_no_widgets_metadata_or_hidden_strings():
    drawing = "q 0.1 0.7 0.5 rg 20 50 80 20 re f Q\n"
    source = _pdf(drawing + TITLE, PROSE, mode="signature")
    pages = pdf_layout.extract(source)
    writer = PdfWriter(clone_from=io.BytesIO(source))
    widget = writer.pages[-1]["/Annots"][0].get_object()
    widget[NameObject("/AP")] = _dict(N=writer.pages[0].raw_get("/Contents"))
    writer.add_metadata({"/Author": "private-author"})
    writer.add_attachment("private.txt", b"private-attachment")
    writer.root_object[NameObject("/OpenAction")] = _dict(S="JavaScript", JS="private_action")
    writer.root_object[NameObject("/DSS")] = _dict(Certs=ArrayObject())
    # Test the cleaner separately from layout extraction, which rejects hidden ink and active files.
    hidden = DecodedStreamObject()
    hidden.set_data(
        b"/Span << /ActualText (private) >> BDC BT /F0 9 Tf 3 Tr 20 180 Td "
        b"(private) Tj [(private) -1 (22344)] TJ (private) ' 4 2 (private) \" ET EMC\n"
    )
    page = writer.pages[0]
    page[NameObject("/Contents")] = ArrayObject([page.raw_get("/Contents"), writer._add_object(hidden)])
    raw = _bytes(writer)
    result = background(raw, pages)
    out = _clean(result)
    assert len(out.pages) == 2 and pages[1].signatures
    assert all(list(p.mediabox) == [0, 0, 400, 500] for p in out.pages)
    assert b"private" not in out.pages[0].get_contents().get_data()
    assert render(result).tobytes() == render(_pdf(drawing)).tobytes()
    assert "/AcroForm" in PdfReader(io.BytesIO(raw)).root_object  # the input remains signed


def test_images_and_paths_are_drawn_and_all_ordinary_numbers_removed():
    raw = sample(b"BT /F1 9 Tf 25 48 Td (Additional words on this page.) Tj ET\n")
    result = background(raw, pdf_layout.extract(raw))
    out = _clean(result)
    assert len(out.pages[0].images) == 1
    assert ImageChops.difference(render(sample(scan=True)), render(result)).getbbox() is None


def test_symbolic_art_is_transparent_not_searchable_and_reused_across_pages():
    contents = "0.1 0.5 0.2 rg " + _text(50, 460, "A", 1, 27) + PROSE
    writer = PdfWriter(clone_from=io.BytesIO(_pdf(contents, contents)))
    font = writer.pages[0]["/Resources"]["/Font"]["/F1"]
    font[NameObject("/BaseFont")] = NameObject("/Symbol")
    del font["/Encoding"]
    raw = _bytes(writer)
    pages = pdf_layout.extract(raw)
    assert all(len(p.protected) == 1 for p in pages)
    result = background(raw, pages)
    out = _clean(result)
    references = [p["/Resources"]["/XObject"].raw_get("/I0") for p in out.pages]
    assert references[0].idnum == references[1].idnum
    assert "/SMask" in references[0].get_object()
    symbol = render(result).crop((70, 0, 160, 110))
    assert symbol.getextrema()[0][0] < 100 and symbol.getextrema()[0][1] == 255


def test_never_copy_ordinary_text_as_art_or_guess_unsupported_clipping():
    raw = _pdf(PROSE)
    page, = pdf_layout.extract(raw)
    for data, layout in (
        (raw, replace(page, width=401)),
        (raw, replace(page, protected=[page.blocks[0].box])),
        (_pdf("4 Tr " + PROSE), page),
        (_pdf(PROSE + "q\n"), page),
    ):
        with pytest.raises(ValueError):
            background(data, [layout])
