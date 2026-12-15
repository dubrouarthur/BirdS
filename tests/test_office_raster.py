"""Read back the page the user requested even when the VM has no pdftoppm."""
import io
import zipfile

import pytest
from PIL import Image

from birds.harness import docrender, office_raster


@pytest.fixture
def three_pages():
    data = io.BytesIO()
    pages = [Image.new("RGB", (160, 90), c) for c in ("red", "blue", "lime")]
    pages[0].save(data, format="PDF", save_all=True, append_images=pages[1:])
    return data.getvalue()


def test_actual_third_slide(three_pages):
    pictures, texts, total = office_raster.render(three_pages, width=960, limit=1, page=3, expected=3)
    assert total == 3 and len(pictures) == len(texts) == 1
    image = Image.open(io.BytesIO(pictures[0]))
    assert image.width == 960 and image.getpixel((480, 270))[1] > 240
    for bad in ({"expected": 4}, {"page": 0}, {"page": 4}):
        with pytest.raises(ValueError):
            office_raster.render(three_pages, width=960, limit=1, **bad)
    with pytest.raises(ValueError):
        office_raster.render(b"not a PDF", width=960, limit=1)


@pytest.mark.parametrize("keep", [False, True])
def test_no_poppler_document(three_pages, keep):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("pages.json", '{"no_poppler":true}')
        z.writestr("out.pdf" if keep else "preview.pdf", three_pages)
    doc = docrender.unpack(archive.getvalue())
    assert doc.pages == len(doc.jpegs) == 3
    assert doc.pdf == (three_pages if keep else b"")
