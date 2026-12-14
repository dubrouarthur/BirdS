"""Generate real PDF operators and images, then independently read and render the result."""

import io
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from birds.canvas.pdf_text import map_text, replace_text

REPORT = Path(__file__).parent / "fixtures/knowledge/rapport-annuel-2025.pdf"


def sample(extra=b"", *, scan=False, encrypted=False):
    writer = PdfWriter()
    page = writer.add_blank_page(380, 240)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica-Bold"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    image = DecodedStreamObject()
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(2),
            NameObject("/Height"): NumberObject(2),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    image.set_data(bytes.fromhex("ffcc77 368779 368779 ffcc77"))
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
            NameObject("/XObject"): DictionaryObject({NameObject("/Logo"): writer._add_object(image)}),
        }
    )
    stream = DecodedStreamObject()
    raw = b"0.05 0.2 0.23 rg 0 142 380 98 re f\nq 60 0 0 60 298 160 cm /Logo Do Q\n"
    if not scan:
        raw += (
            "1 1 1 rg BT /F1 23 Tf 25 183 Td (Électricité verte) Tj ET\n"
            "0.05 0.2 0.23 rg BT /F1 13 Tf 25 96 Td [(Énergie ) -5 (locale)] TJ ET\n"
            "BT /F1 10 Tf 25 24 Td (2025) Tj ET\n"
        ).encode("cp1252")
    stream.set_data(raw + extra)
    page[NameObject("/Contents")] = writer._add_object(stream.flate_encode())
    if encrypted:
        writer.encrypt("fixture")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def render(data):
    with pdfium.PdfDocument(data) as document:
        page = document[0]
        bmp = page.render(scale=2)
        return bmp.to_pil().copy()


def test_preserves_images_fonts_graphics_coordinates_and_native_text():
    data = sample()
    texts = map_text(data)
    assert texts == map_text(data)
    assert list(texts.values()) == ["Électricité verte", "Énergie locale", "2025"]
    title, subtitle, _ = texts
    new = replace_text(data, {title: "Green power", subtitle: "Café d’été"})
    assert list(map_text(new).values()) == ["Green power", "Café d’été", "2025"]
    assert map_text(data) == texts
    before, after = (PdfReader(io.BytesIO(raw)).pages[0] for raw in (data, new))
    assert before.mediabox == after.mediabox
    assert after.extract_text().splitlines() == ["Green power", "Café d’été", "2025"]
    assert "Électricité" not in after.extract_text()
    assert after["/Resources"]["/Font"]["/F1"]["/BaseFont"] == "/Helvetica-Bold"
    assert after["/Resources"]["/XObject"]["/Logo"].get_data() == before["/Resources"]["/XObject"]["/Logo"].get_data()
    a, b = render(data), render(new)
    diff = ImageChops.difference(a, b)
    assert diff.crop((40, 55, 460, 135)).getbbox()
    assert diff.crop((40, 255, 360, 310)).getbbox()
    for box in ((40, 55, 460, 135), (40, 255, 360, 310)):
        diff.paste(0, box)
    assert not diff.getbbox()
    with pytest.raises(ValueError, match="stale"):
        replace_text(new, {title: "Old version"})


def test_seven_page_document_preserves_all_other_lines_and_page_sizes():
    data = REPORT.read_bytes()
    source = map_text(data)
    assert len(source) == 66
    assert next(iter(source.values())) == "Rapport annuel 2025"
    output = replace_text(data, {next(iter(source)): "Annual report 2025"})
    assert list(map_text(output).values()) == ["Annual report 2025", *list(source.values())[1:]]
    before = PdfReader(io.BytesIO(data))
    after = PdfReader(io.BytesIO(output))
    assert len(before.pages) == len(after.pages) == 7
    for i, page in enumerate(after.pages):
        assert page.mediabox == before.pages[i].mediabox
        if i:
            assert page.extract_text() == before.pages[i].extract_text()


@pytest.mark.parametrize("value", ["", "   ", "a\nb", "X" * 800, "漢字", "\x00"])
def test_failed_change_is_atomic(value):
    data = sample()
    first, second, _ = map_text(data)
    with pytest.raises(ValueError):
        replace_text(data, {first: "Power", second: value})
    assert map_text(data)[first] == "Électricité verte"


def test_rejects_scans_even_when_they_contain_an_image():
    with pytest.raises(ValueError, match="scan"):
        map_text(sample(scan=True))
    out = io.BytesIO()
    Image.new("RGB", (90, 90), "blue").save(out, "PDF")
    with pytest.raises(ValueError):
        map_text(out.getvalue())


def test_refuse_empty_unknown_bad_encrypted_or_hidden():
    data = sample()
    for changes in (None, {}, {"bad": "x"}):
        with pytest.raises(ValueError):
            replace_text(data, changes)
    for bad in (b"not a pdf", sample(encrypted=True), sample(b"BT /F1 10 Tf 3 Tr (invisible) Tj ET")):
        with pytest.raises(ValueError):
            map_text(bad)


def test_refuse_new_overlap_even_when_only_a_few_letters_were_added():
    data = sample(b"BT /F1 10 Tf 50 24 Td (Montant) Tj ET")
    price = list(map_text(data))[2]
    with pytest.raises(ValueError, match="overlap"):
        replace_text(data, {price: "202500"})


def test_covered_text_is_not_claimed_as_a_successful_edit():
    data = sample(b"1 1 1 rg 0 0 380 64 re f")
    last = list(map_text(data))[-1]
    with pytest.raises(ValueError, match="visible"):
        replace_text(data, {last: "2026"})


def test_no_op_preserves_exact_bytes():
    data = sample()
    assert replace_text(data, map_text(data)) == data


def test_translation_can_use_real_whitespace_beyond_the_old_line():
    data = sample()
    title, subtitle, _ = map_text(data)
    changes = {title: "Green power", subtitle: "Energy from local sources"}
    edited = replace_text(data, changes)
    assert list(map_text(edited).values()) == [*changes.values(), "2025"]
    # A longer first line crosses into the logo even though the page is wide enough.
    with pytest.raises(ValueError, match="artwork"):
        replace_text(data, {title: "Electricity for local homes"})


def rotated(data, angle):
    writer = PdfWriter()
    page = writer.add_page(PdfReader(io.BytesIO(data)).pages[0])
    page.cropbox.lower_left = (4, 9)
    page.cropbox.upper_right = (375, 239)
    page[NameObject("/Rotate")] = NumberObject(angle)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("angle", [90, 180, 270, -90])
def test_page_rotation_and_offset_crop_survive_two_edits(angle):
    source = rotated(sample(), angle)
    title, _, _ = map_text(source)
    edited = replace_text(source, {title: "Green energy"})
    _, body, _ = map_text(edited)
    revised = replace_text(edited, {body: "Local power"})
    before, after = (PdfReader(io.BytesIO(data)).pages[0] for data in (source, revised))
    assert before.rotation == after.rotation == angle
    assert before.cropbox == after.cropbox and before.mediabox == after.mediabox
    assert list(map_text(revised).values()) == ["Green energy", "Local power", "2025"]
    # Rotating an independently edited upright page must produce the exact same pixels.
    title, body, _ = map_text(sample())
    reference = replace_text(sample(), {title: "Green energy", body: "Local power"})
    assert not ImageChops.difference(render(rotated(reference, angle)), render(revised)).getbbox()


def test_invalid_page_rotation_and_slanted_glyphs_remain_unsupported():
    with pytest.raises(ValueError, match="rotation"):
        map_text(rotated(sample(), 45))
    with pytest.raises(ValueError, match="rotated"):
        map_text(rotated(sample(b"BT /F1 10 Tf 1 0.1 0 1 32 51 Tm (Tilt) Tj ET"), 90))


@pytest.mark.parametrize("angle", [0, 90])
def test_rejects_partly_hidden_number_even_when_other_digits_remain_visible(angle):
    # One compound path spans the whole line but its second rectangle hides
    # just the final digit. Previously this edit returned an identical image.
    data = rotated(sample(b"1 1 1 rg 0 0 5 64 re 41 0 320 64 re f"), angle)
    last = list(map_text(data))[-1]
    with pytest.raises(ValueError, match="visible|artwork"):
        replace_text(data, {last: "2026"})
    assert map_text(data)[last] == "2025"


def test_foreground_frame_does_not_hide_text():
    import pypdfium2.raw as api

    data = sample(b"1 1 1 rg 0 0 5 64 re 52 0 310 64 re f")
    last = list(map_text(data))[-1]
    if not hasattr(api, "FPDFPageObj_SetIsActive"):
        with pytest.raises(ValueError, match="artwork"):
            replace_text(data, {last: "2026"})
        return
    edited = replace_text(data, {last: "2026"})
    assert ImageChops.difference(render(data), render(edited)).getbbox()
