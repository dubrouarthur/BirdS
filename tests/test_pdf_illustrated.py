"""Synthetic illustrated spreads, shadow titles, and translation of a translated file."""
import base64
import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, RectangleObject

from birds.web import pdf_illustrated
from tests.test_pdf_layout import _dict, _pdf, _text
from tests.test_pdf_text import render
from tests.test_translate_turn import backend_fixture, request_file  # noqa: F401


def _spread(extra="", nested="", *, mode=None):
    raw = _pdf("q /Illustration Do Q\n" + _text(20, 400, "Rapport annuel", 1, 21)
               + _text(21, 401, "Rapport annuel", 1, 21)
               + _text(22, 370, "Voici nos ventes") + _text(22, 358, "en 2025.")
               + "BT /F0 11 Tf 0 1 -1 0 368 52 Tm (Legende) Tj ET\n" + extra,
               _text(30, 200, "Suite du rapport"), mode=mode)
    writer = PdfWriter(clone_from=io.BytesIO(raw))
    resources = writer.pages[0]["/Resources"]
    obj = DecodedStreamObject()
    obj.update(_dict(Type="XObject", Subtype="Form", BBox=RectangleObject([0, 0, 400, 500]),
                     Resources=_dict(Font=resources["/Font"])))
    obj.set_data(("0 0.6 1 rg 100 100 80 80 re f 0 g " + nested).encode())
    resources[NameObject("/XObject")] = _dict(Illustration=writer._add_object(obj))
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def test_spread_translation_preserves_artwork_columns_and_rotated_text(backend_fixture, monkeypatch):  # noqa: F811
    original = _spread(nested=_text(210, 302, "Budget initial"))
    answers = {"Rapport annuel": "Annual report", "Voici nos ventes en 2025.": "Our sales in 2025.",
               "Legende": "Key", "Suite du rapport": "Continued", "Budget initial": "Initial budget"}
    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en anglais", "Rapport.pdf", original,
        lambda batch: {k: answers[v] for k, v in batch.items()},
    )
    assert len(calls) == 1 and sorted(calls[0].values()) == sorted(answers)
    file, = result["files"]
    data = base64.b64decode(file["data"])
    first, last = PdfReader(io.BytesIO(data), strict=True).pages
    assert list(first.mediabox) == list(last.mediabox) == [0, 0, 400, 500]
    assert "Continued" in last.extract_text()
    assert "0 1 -1 " in first.get_contents().get_data().decode()
    assert "Rapport" not in first.extract_text()
    assert render(data).getpixel((280, 720))[:3] == pytest.approx((0, 153, 255), abs=4)


def test_translated_italic_pdf_can_be_translated_back(backend_fixture, monkeypatch):  # noqa: F811
    original = _pdf("BT /F0 12 Tf 1 0 0.18 1 32 220 Tm (Company report) Tj ET")
    result, calls = request_file(
        backend_fixture, monkeypatch, "traduis moi ca en francais", "Report-EN.pdf", original,
        lambda batch: dict.fromkeys(batch, "Bilan annuel"),
    )
    assert len(calls) == 1
    file, = result["files"]
    data = base64.b64decode(file["data"])
    page, = PdfReader(io.BytesIO(data)).pages
    assert "Bilan annuel" in page.extract_text()
    assert "0.18 1" in page.get_contents().get_data().decode()


@pytest.mark.parametrize("extra,nested,mode", [
    ("", "", "action"), ("", "", "signature"), ("", "", "annot"),
    ("", "BT /F0 12 Tf 3 Tr 20 30 Td (Hidden) Tj ET", None),
    ("", _text(24, 200, "Covered") + "1 g 0 175 180 65 re f", None),
    ("", "/Span << /ActualText (Other) >> BDC " + _text(24, 200, "Test") + " EMC", None),
    ("q 24 110 6 22 re W n " + _text(24, 115, "Clipped") + " Q", "", None),
    ("BT /F0 11 Tf 0.5 0.5 -0.5 0.5 32 290 Tm (Angled) Tj ET", "", None),
])
def test_illustrated_preflight_refuses_untrusted_or_unverifiable_layout(extra, nested, mode):
    with pytest.raises(ValueError):
        pdf_illustrated.prepare(_spread(extra, nested, mode=mode))


def test_illustrated_cancellation_never_writes_a_partial_file():
    def cancel():
        raise InterruptedError("cancelled")
    with pytest.raises(InterruptedError):
        pdf_illustrated.prepare(_spread(), check=cancel)


def test_repair_only_the_block_that_exceeds_its_zone(backend_fixture, monkeypatch):  # noqa: F811
    answers = {"Rapport annuel": "Annual report", "Voici nos ventes en 2025.": "Our sales in 2025.",
               "Legende": "Key", "Suite du rapport": "Continued"}
    seen = []

    def translate(batch):
        seen.append(list(batch.values()))
        return {key: ("Oversized" * 50 if len(seen) == 1 and text == "Legende" else answers[text])
                for key, text in batch.items()}

    result, calls = request_file(
        backend_fixture, monkeypatch, "Traduis en anglais", "Rapport.pdf", _spread(), translate,
    )
    assert len(calls) == 2 and seen[-1] == ["Legende"]
    file, = result["files"]
    assert len(PdfReader(io.BytesIO(base64.b64decode(file["data"]))).pages) == 2
