"""Only the chosen picture changes, including in packages that share media and relationships."""

from __future__ import annotations

import base64
import io
import zipfile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from birds.web.native_slides import process
from tests.test_native_office import PATH, client, encoded  # noqa: F401


def _photo(size=(64, 32), fmt="PNG", color="red", **kwargs):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt, **kwargs)
    return out.getvalue()


def _deck(counts=(1,)):
    doc = Presentation()
    for n in counts:
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        slide.notes_slide.notes_text_frame.text = "Notes"
        for i in range(n):
            shape = slide.shapes.add_picture(io.BytesIO(_photo()), Inches(i + 0.5), Inches(1), Inches(2), Inches(1))
            shape.crop_left = 0.1
        slide.shapes.add_textbox(Inches(1), Inches(4), Inches(4), Inches(1)).text = "Titre"
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


def _patch(photo=None):
    if photo is None:
        photo = _photo((32, 64), color="blue")
    return {"id": "s1:2", "imageData": "data:image/png;base64," + encoded(photo)}


def _parts(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _package(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in parts.items():
            z.writestr(name, value)
    return out.getvalue()


@pytest.mark.parametrize("counts", [(1,), (2,), (1, 1), (2, 1)])
def test_media_copy_on_write_respects_all_references_and_reopens_correctly(counts):
    raw = _deck(counts)
    original, blocks = process(raw, [])
    assert original == raw and blocks[0]["imageEditable"]
    saved, revised = process(raw, [_patch()])
    assert process(saved, [])[1] == revised
    assert revised[0]["thumb"] != blocks[0]["thumb"]
    assert blocks[1:] == revised[1:]
    parts = _parts(saved)
    # No orphan of the old photo. Shared photos and unrelated files stay byte-identical.
    before = _parts(raw)
    if sum(counts) == 1:
        assert "ppt/media/image1.png" not in parts
    else:
        assert parts["ppt/media/image1.png"] == before["ppt/media/image1.png"]
    for name in before.keys() & parts.keys() - {
        "ppt/slides/slide1.xml",
        "ppt/slides/_rels/slide1.xml.rels",
        "[Content_Types].xml",
    }:
        assert parts[name] == before[name]
    doc = Presentation(io.BytesIO(saved))
    first = doc.slides[0].shapes[0]
    assert first.image.size == (32, 64)
    assert first.crop_left == first.crop_right == 0
    assert first.crop_top == first.crop_bottom == 0.375
    assert doc.slides[0].notes_slide.notes_text_frame.text == "Notes"


def test_replacement_is_raster_only_and_uses_the_edited_frame(client):  # noqa: F811
    raw = _deck()
    body = {"name": "Rapport.pptx", "data": encoded(raw)}
    state = client.post(PATH, json=body).json()
    exif = Image.Exif()
    exif[270] = "private caption"
    photo = _photo((160, 80), "JPEG", exif=exif) + b"hidden metadata"
    image = {"id": "s1:2", "imageData": "data:image/jpeg;base64," + encoded(photo), "w": 0.1}
    request = dict(body, edits=[image, {"id": "s1:3", "text": "Révision"}])
    assert client.post(PATH, json=request).status_code == 409
    updated = client.post(PATH, json={**request, "sha256": state["sha256"]})
    assert updated.status_code == 200
    output = base64.b64decode(updated.json()["data"])
    doc = Presentation(io.BytesIO(output))
    pic, title = doc.slides[0].shapes
    assert title.text == "Révision"
    assert pic.width == Inches(1) and pic.crop_left == pic.crop_right == 0.25
    assert pic.image.content_type == "image/jpeg"
    assert not Image.open(io.BytesIO(pic.image.blob)).getexif()
    assert b"hidden metadata" not in pic.image.blob


def test_reject_ambiguous_relationships_and_poster_images():
    raw = _deck()
    parts = _parts(raw)
    name = "ppt/slides/_rels/slide1.xml.rels"
    parts[name] = parts[name].replace(b'Id="rId3"', b'Id="rId2"')
    with pytest.raises(ValueError):
        process(_package(parts), [_patch()])
    parts = _parts(raw)
    name = "ppt/slides/slide1.xml"
    parts[name] = parts[name].replace(b"<p:nvPr/>", b"<p:nvPr><a:videoFile/></p:nvPr>")
    data = _package(parts)
    assert "imageEditable" not in process(data, [])[1][0]
    with pytest.raises(ValueError):
        process(data, [_patch()])


def test_native_route_rejects_spoofed_oversize_or_incompatible_image_edits(client):  # noqa: F811
    body = {"name": "Rapport.pptx", "data": encoded(_deck())}
    body["sha256"] = client.post(PATH, json=body).json()["sha256"]
    for edit in (
        _patch(b"<svg/>"),
        _patch(_photo(fmt="JPEG")),
        _patch(_photo((16001, 1))),
        _patch(b"x" * 524289),
        dict(_patch(), id="s1:3"),
        dict(_patch(), imageData="https://example.org"),
    ):
        response = client.post(PATH, json=dict(body, edits=[edit]))
        assert response.status_code == 422 and "data" not in response.json()
