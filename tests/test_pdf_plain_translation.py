"""Chat translation of synthetic, unsigned PDFs. No network, external document or live model."""
import base64
import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, NameObject, RectangleObject, TextStringObject

from tests.test_pdf_layout import _dict
from tests.test_pdf_text import render, sample
from tests.test_translate_turn import backend_fixture, request_file  # noqa: F401

_LINE = b"BT /F1 9 Tf 25 48 Td (Bilan annuel) Tj ET"
_TAGGED = b"/P << /MCID 0 >> BDC " + _LINE + b" EMC"
_WORDS = {"Électricité verte": "Green energy", "Énergie locale": "Local energy", "Bilan annuel": "Annual report"}


def _word_pdf(*, script=False):
    """Model the link emitted by a word processor, independently of marked content."""
    writer = PdfWriter(clone_from=io.BytesIO(sample(_LINE + b"\n0 0 1 rg 25 46 65 1 re f")))
    writer.add_metadata({"/Producer": "Microsoft Word"})
    action = _dict(S="JavaScript" if script else "URI")
    action[NameObject("/JS" if script else "/URI")] = TextStringObject("void(0)" if script else "https://example.org")
    link = _dict(Type="Annot", Subtype="Link", Rect=RectangleObject([25, 45, 90, 60]), A=action)
    writer.pages[0][NameObject("/Annots")] = ArrayObject([writer._add_object(link)])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.parametrize("word", [False, True], ids=["tagged-logo", "word-passive-link"])
def test_plain_pdf_recomposed_once_with_original_artwork(backend_fixture, monkeypatch, word):  # noqa: F811
    original = _word_pdf() if word else sample(_TAGGED)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en Anglais", "Bilan.pdf", original,
        lambda batch: {key: _WORDS[text] for key, text in batch.items()},
    )
    assert len(calls) == 1 and sorted(calls[0].values()) == sorted(_WORDS)
    assert "recompos" in result["content"].lower()
    file, = result["files"]
    assert file["name"] == "Bilan-EN.pdf"
    data = base64.b64decode(file["data"])
    page, = PdfReader(io.BytesIO(data), strict=True).pages
    assert list(page.mediabox) == [0, 0, 380, 240]
    assert page.extract_text().splitlines() == ["Green energy", "Local energy", "2025", "Annual report"]
    assert "/Annots" not in page and b"example.org" not in data
    assert len(page.images) == 1
    logo = (596, 40, 716, 160)  # Original 60 pt square, rendered at 2x.
    assert render(original).crop(logo).tobytes() == render(data).crop(logo).tobytes()
    if word:
        assert render(original).getpixel((80, 387))[:3] == (0, 0, 255)
        assert render(data).getpixel((80, 387))[:3] == (255, 255, 255)


@pytest.mark.parametrize("case", ["actual-text", "script", "hidden", "covered", "no-contrast"])
def test_ambiguous_or_hidden_pdf_stays_local(backend_fixture, monkeypatch, case):  # noqa: F811
    if case == "script":
        source = _word_pdf(script=True)
    elif case == "actual-text":
        source = sample(_TAGGED.replace(b"/MCID 0", b"/MCID 0 /ActualText (Other text)"))
    elif case == "no-contrast":
        source = sample(b"0 0 0 rg 20 40 22 22 re f 1 1 1 rg " + _TAGGED)
    elif case == "hidden":
        source = sample(_TAGGED.replace(b"BT ", b"BT 3 Tr "))
    else:
        source = sample(_TAGGED + b"\n1 1 1 rg 20 42 100 20 re f")
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en Anglais", "Bilan.pdf", source,
        lambda _: pytest.fail("Unsafe PDF should fail preflight before sending any text to the model"),
    )
    assert not calls and not result.get("files")


def test_text_cut_by_its_clip_stays_in_the_picture_and_never_reaches_the_model(backend_fixture, monkeypatch):  # noqa: F811
    # Only part of the line shows through the clip: the copy keeps those pixels and reads nothing of it.
    source = sample(b"q 20 40 22 22 re W n " + _TAGGED + b" Q")
    seen = []

    def model(batch):
        seen.extend(batch.values())
        return {key: _WORDS.get(text, text) for key, text in batch.items()}

    result, _ = request_file(backend_fixture, monkeypatch, "Traduis en Anglais", "Bilan.pdf", source, model)
    assert seen and "Bilan annuel" not in seen
    file, = result["files"]
    assert "Bilan annuel" not in PdfReader(io.BytesIO(base64.b64decode(file["data"]))).pages[0].extract_text()
    assert "restés tels quels" in result["content"]


def test_white_pagination_on_dark_footer_survives_as_artwork():
    from birds.web import pdf_copy

    original = sample(_TAGGED + b" 0 0 0 rg 0 0 380 20 re f 1 1 1 rg BT /F1 8 Tf 180 3 Td (1) Tj ET")
    plan = pdf_copy.prepare(original, plain=True)
    assert "1" not in plan.mapping.values()
    rebuilt = pdf_copy.render(original, plan, {k: _WORDS[t] for k, t in plan.mapping.items() if t in _WORDS}, "English")
    footer = (350, 452, 390, 480)
    before, after = (render(doc).crop(footer) for doc in (original, rebuilt))
    assert before.convert("L").getextrema() == (0, 255)
    assert after.tobytes() == before.tobytes()


def test_font_missing_glyph_reuses_validated_translation_only_once(backend_fixture, monkeypatch):  # noqa: F811
    from tests.test_pdf_layout import _pdf, _text

    # A thin space or an arrow is not a WinAnsi glyph. Bird's own face contains the arrow.
    original = _pdf(_text(24, 230, "Ventes en hausse"))
    english = "Sales ↑"
    result, calls = request_file(
        backend_fixture, monkeypatch, "Translate to English", "Report.pdf", original,
        lambda batch: dict.fromkeys(batch, english),
    )
    assert len(calls) == 1
    file, = result["files"]
    page, = PdfReader(io.BytesIO(base64.b64decode(file["data"]))).pages
    assert page.extract_text().strip() == english
    assert "signature" not in result["content"]


def test_rebuilt_pdf_keeps_the_source_wording_of_a_block_that_cannot_fit(backend_fixture, monkeypatch):  # noqa: F811
    # Owner decision of 16 December 2026: one block without room no longer withholds the document.
    source = sample(_TAGGED)
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en anglais", "Rapport.pdf", source,
        lambda batch: {k: "annual" * 100 if v == "Bilan annuel" else _WORDS[v] for k, v in batch.items()},
    )
    assert len(calls) == 2 and list(calls[1].values()) == ["Bilan annuel"]  # one correction request, never a loop
    file, = result["files"]
    text = PdfReader(io.BytesIO(base64.b64decode(file["data"]))).pages[0].extract_text()
    assert "Bilan annuel" in text and "annualannual" not in text and "Green energy" in text
    assert "À relire : un passage est resté dans la langue d’origine, page 1." in result["content"]
    assert "signée" not in result["content"]


def test_word_positioned_trailing_space_is_not_a_clipped_letter():
    from birds.web import pdf_layout
    from tests.test_pdf_layout import _pdf

    def document(last):
        return _pdf(f"/P << /MCID 0 >> BDC BT /F0 12 Tf 315 240 Td [(Article) -6100 ({last})] TJ ET EMC")

    with pytest.raises(ValueError, match="clipped"):
        pdf_layout.extract(document(" "))
    page, = pdf_layout.extract(document(" "), plain=True)
    block, = page.blocks
    assert block.text == "Article" and 315 < block.x1 < 350
    with pytest.raises(ValueError, match="clipped"):
        pdf_layout.extract(document("A "), plain=True)


def test_recomposed_paragraph_respects_the_original_vertical_border():
    from birds.web import pdf_layout, pdf_segments
    from tests.test_pdf_layout import _pdf, _text

    source = _pdf("230 180 1 90 re f\n" + _text(40, 220, "Texte court"))
    page, = pdf_layout.extract(source, plain=True)
    zone, = pdf_segments.zones(page)
    assert 218 <= zone[2] <= 230
