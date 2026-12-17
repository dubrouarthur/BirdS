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
])
def test_illustrated_preflight_refuses_untrusted_or_unverifiable_layout(extra, nested, mode):
    with pytest.raises(ValueError):
        pdf_illustrated.prepare(_spread(extra, nested, mode=mode))


@pytest.mark.parametrize("extra", [
    "q 24 110 6 22 re W n " + _text(24, 115, "Clipped") + " Q",
    "BT /F0 11 Tf 0.5 0.5 -0.5 0.5 32 290 Tm (Angled) Tj ET",
])
def test_text_a_copy_cannot_set_again_stays_in_the_picture_and_is_never_read(extra):
    # Cut by its clip or slanted: neither sent to the model nor typeset, the pixels stay as they were.
    plan = pdf_illustrated.prepare(_spread(extra))
    assert plan.pictured == 1
    assert not {"Clipped", "Angled"} & set(plan.mapping.values())
    assert sorted(plan.mapping.values()) == sorted(pdf_illustrated.prepare(_spread()).mapping.values())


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


def test_shadow_does_not_survive_inside_the_background_image():
    # A text-only re-read cannot detect the original title baked into pixels.
    plan = pdf_illustrated.prepare(_spread())
    raster = render(plan.layer).convert("L")
    assert raster.crop((28, 145, 370, 220)).getextrema() == (255, 255)
    assert raster.getpixel((280, 720)) < 240
    assert list(plan.mapping.values()).count("Rapport annuel") == 1


def _heading_with_path(decoration):
    # Approximate the export of a heading with a separate vector shadow.
    # Both versions have the same box. Only one follows the letter contours.
    title = _text(30, 400, "Annual report", 1, 21)
    mask = render(_pdf(title)).convert("L").point(lambda x: 255 if x < 210 else 0)
    left, top, right, bottom = mask.getbbox()
    path = []
    for y in range(top, bottom):
        start = None
        for x in range(left, right + 1):
            if x < right and (decoration or mask.getpixel((x, y))):
                if start is None:
                    start = x
            elif start is not None:
                path.append(f"{start / 2 + 2} {498 - (y + 1) / 2} {(x - start) / 2} 0.5 re")
                start = None
    source = _pdf("q /Banner Do Q\n" + title + _text(40, 100, "Remaining text"))
    writer = PdfWriter(clone_from=io.BytesIO(source))
    obj = DecodedStreamObject()
    obj.update(_dict(Type="XObject", Subtype="Form", BBox=RectangleObject([0, 0, 400, 500]), Resources=_dict()))
    obj.set_data(("0.5 g " + " ".join(path) + " f").encode())
    writer.pages[0]["/Resources"][NameObject("/XObject")] = _dict(Banner=writer._add_object(obj))
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


@pytest.mark.parametrize("decoration", [False, True])
def test_vector_shadow_has_to_match_the_actual_letters(decoration):
    source = _heading_with_path(decoration)
    region = (50, 150, 360, 230)
    assert render(source).convert("L").crop(region).getextrema()[0] < 60
    plan = pdf_illustrated.prepare(source)
    cleared = render(plan.layer).convert("L").crop(region)
    assert (cleared.getextrema()[0] < 180) == decoration
    assert "Annual report" in plan.mapping.values()


def test_split_quantity_reflows_as_one_value_without_touching_page_number():
    extra = _text(50, 100, "Mass: ") + _text(81, 100, "8") + _text(90, 100, "618 kg") + _text(200, 20, "27")
    original = _spread(extra=extra)
    plan = pdf_illustrated.prepare(original)
    assert "Mass: 8 618 kg" in plan.mapping.values()
    assert "27" not in plan.mapping.values()
    background = render(plan.layer).convert("L")
    assert background.crop((152, 775, 176, 808)).getextrema() == (255, 255)
    assert background.crop((396, 940, 435, 970)).getextrema()[0] < 100


def test_offset_year_badge_stays_in_the_timeline():
    extra = _text(80, 105, "2026", 1, 14) + _text(119, 108, "First reports", 0, 11)
    plan = pdf_illustrated.prepare(_spread(extra=extra))
    assert "First reports" in plan.mapping.values()
    assert not any("2026" in s for s in plan.mapping.values())
    assert render(plan.layer).convert("L").crop((158, 760, 225, 798)).getextrema()[0] < 100
