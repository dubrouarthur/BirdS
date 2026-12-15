"""Synthetic local tests for the portable Simplified Chinese PDF face."""
import io
import struct
from contextlib import closing

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader

from birds.canvas import pdf_text
from birds.web import pdf_copy, pdf_type
from tests.test_pdf_layout import PROSE, TITLE, _pdf, _text


def test_chinese_readback_wrap_and_embedded_glyphs():
    original = _pdf(TITLE + PROSE)
    plan = pdf_copy.prepare(original, plain=True)
    headline = "企业可持续发展报告"
    paragraph = "欧盟《企业可持续发展报告指令》（CSRD）旨在统一信息披露要求，帮助企业管理自身的可持续发展绩效。"
    output = pdf_copy.render(original, plan, {"p1_b1": headline, "p1_b2": paragraph}, "Chinese")
    page, = PdfReader(io.BytesIO(output), strict=True).pages
    lines = page.extract_text().splitlines()
    assert len(lines) >= 3 and "".join(lines) == headline + paragraph
    assert all(line[0] not in "，。）》" and line[-1] not in "（《" for line in lines)
    assert any("CSRD" in line for line in lines)
    font = page["/Resources"]["/Font"]["/BirdR"]
    assert font["/Encoding"] == "/Identity-H" and "/ToUnicode" in font
    cid = font["/DescendantFonts"][0].get_object()
    metrics, _ = pdf_type.face(False, chinese=True)
    mapping = cid["/CIDToGIDMap"].get_data()
    for char in set(headline + paragraph):
        gid, = struct.unpack_from(">H", mapping, 2 * ord(char))
        assert gid == metrics["chars"][char][0] != 0
    data = cid["/FontDescriptor"]["/FontFile2"].get_data()
    assert 0 < len(data) < 200_000
    assert sum(v for v, in struct.iter_unpack(">I", data)) % (2**32) == 0xB1B0AFBA
    with pdf_text._LOCK, pdfium.PdfDocument(output) as doc, closing(doc[0]) as p, closing(p.get_textpage()) as layer:
        assert "".join(layer.get_text_bounded().split()) == headline + paragraph


def test_distinct_ideographs_are_drawn_and_unknown_glyphs_fail_closed():
    original = _pdf(_text(20, 300, "First"))
    plan = pdf_copy.prepare(original, plain=True)
    images = []
    for character in "城乡":
        output = pdf_copy.render(original, plan, {"p1_b1": character}, "Chinese")
        with pdf_text._LOCK, pdfium.PdfDocument(output) as doc, closing(doc[0]) as page, closing(page.render(3)) as img:
            images.append(img.to_pil().tobytes())
    assert images[0] != images[1]
    with pytest.raises(ValueError, match="unsupported glyphs"):
        pdf_copy.render(original, plan, {"p1_b1": "报告💡"}, "Chinese")
    with pytest.raises(ValueError, match="unsupported glyphs"):
        pdf_copy.render(original, plan, {"p1_b1": "报告"}, "English")


@pytest.mark.parametrize(("language", "translation", "notice"), [
    ("Chinese", "同工同酬法", "未签名译本"),
    ("German", "Gleicher Lohn", "Unsignierte Übersetzung"),
])
def test_localized_notice_on_unsigned_derivative(language, translation, notice):
    original = _pdf(TITLE, mode="signature")
    plan = pdf_copy.prepare(original)
    output = pdf_copy.render(original, plan, {"p1_b1": translation}, language)
    reader = PdfReader(io.BytesIO(output), strict=True)
    text = " ".join(reader.pages[0].extract_text().split())
    assert notice == reader.metadata.title and notice in text and translation in text
    assert "/AcroForm" not in reader.root_object and b"/ByteRange" not in output
