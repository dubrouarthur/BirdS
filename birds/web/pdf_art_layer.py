"""Re-encode only rendered RGB samples. No input metadata or PDF objects."""
from __future__ import annotations

import io

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, EncodedStreamObject, NameObject, NumberObject

from . import pdf_type


def _encode(image, quality):
    buf = io.BytesIO()
    image.save(buf, format="JPEG", optimize=True, quality=quality)
    return buf.getvalue()


def build(images):
    # Leave room for the two embedded faces and text in a 3 MB chat file.
    pictures = [image for _, _, image in images]
    # A long deck of photographs: a coarser picture before any refusal. The text is typeset anew at
    # full sharpness on top of it, whatever the resolution of the background.
    for shrink, quality in ((1, 90), (1, 80), (1, 72), (1, 62), (1, 52), (1, 42), (.7, 55), (.5, 55), (.4, 45)):
        if shrink != 1:
            pictures = [image.resize((max(1, round(image.width * shrink)), max(1, round(image.height * shrink))),
                                     Image.Resampling.LANCZOS) for _, _, image in images]
        streams = [_encode(image, quality) for image in pictures]
        if sum(map(len, streams)) <= 2_250_000:
            break
    else:
        raise ValueError("oversized PDF artwork")
    writer = PdfWriter()
    writer.metadata = None
    for (width, height, _), image, data in zip(images, pictures, streams, strict=True):
        page = writer.add_blank_page(width, height)
        obj = EncodedStreamObject()
        obj._data = data
        for key, value in (("/Type", "/XObject"), ("/Subtype", "/Image"), ("/ColorSpace", "/DeviceRGB"),
                           ("/Filter", "/DCTDecode"), ("/Width", image.width), ("/Height", image.height),
                           ("/BitsPerComponent", 8)):
            obj[NameObject(key)] = NameObject(value) if isinstance(value, str) else NumberObject(value)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/XObject"): DictionaryObject({NameObject("/Art"): writer._add_object(obj)})})
        draw = f"q {width:.6f} 0 0 {height:.6f} 0 0 cm /Art Do Q\n".encode()
        page[NameObject("/Contents")] = pdf_type.stream(writer, draw)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
