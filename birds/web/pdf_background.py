"""Fresh, unsigned backgrounds for copies of native PDFs accepted by pdf_layout.

Rebuild a small graphics-only vocabulary. Never import a source page, object
graph, font, annotation, original stream, image metadata or tagged text.
"""
from __future__ import annotations

import ctypes
import hashlib
import io
import math

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    ContentStream,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
)

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text
from birds.web import pdf_layout

_TEXT = frozenset(b'BT ET Tc Tw Tz TL Tf Ts Td TD Tm T* Tj TJ \' " BMC BDC EMC MP DP'.split())
_PATH = frozenset(b'q Q cm w J j M i m l c v y h re S s f F f* B B* b b* n W W* G g RG rg K k SC sc SCN scn'.split())
_NUMERIC = (FloatObject, NumberObject)
_SCALE = 8  # 576 dpi for isolated symbolic glyphs, never rasterise the page.


def _graphics_state(value):
    """Only passive, scalar state. No font resources or soft-mask forms."""
    out = DictionaryObject()
    for key in value:
        item = value[key]
        if key in ("/AIS", "/OP", "/op", "/SA", "/TK"):
            valid = isinstance(item, BooleanObject)
        elif key in ("/CA", "/ca", "/OPM", "/LW", "/LC", "/LJ", "/ML", "/FL", "/SM"):
            valid = isinstance(item, _NUMERIC)
        else:
            valid = isinstance(item, NameObject) and (key, item) in {
                ("/Type", "/ExtGState"), ("/SMask", "/None"), ("/BM", "/Normal"), ("/BM", "/Multiply"),
            }
        if not valid:
            raise ValueError("unsupported PDF graphics state")
        out[NameObject(key)] = item
    return out


def _image(writer, pixels, cache):
    """Only decoded colour samples and, when needed, a new transparent mask."""
    def plane(image, space):
        stream = DecodedStreamObject()
        stream.set_data(image.tobytes())
        for key, value in (("/Type", "/XObject"), ("/Subtype", "/Image"), ("/ColorSpace", space),
                           ("/Width", image.width), ("/Height", image.height), ("/BitsPerComponent", 8)):
            stream[NameObject(key)] = NameObject(value) if isinstance(value, str) else NumberObject(value)
        return stream.flate_encode()

    if pixels is None or not 1 <= pixels.width * pixels.height <= 24_000_000:
        raise ValueError("unsupported PDF image")
    rgba = pixels.convert("RGBA")
    key = rgba.size, hashlib.sha256(rgba.tobytes()).digest()
    if key in cache:
        return cache[key]
    stream = plane(rgba.convert("RGB"), "/DeviceRGB")
    alpha = rgba.getchannel("A")
    if alpha.getextrema() != (255, 255):
        stream[NameObject("/SMask")] = writer._add_object(plane(alpha, "/DeviceGray"))
    cache[key] = writer._add_object(stream)
    return cache[key]


def _artwork(doc, view, page):
    """Get isolated ink, never a page crop containing nearby text or a signature."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as api

    wanted = set(page.protected).difference(page.signatures)
    if not wanted:
        return
    blocks = {b.box: b for b in page.blocks if b.box in wanted}
    if set(blocks) != wanted:
        raise ValueError("ambiguous protected PDF content")
    pixels = 0
    for i in range(api.FPDFPage_CountObjects(view)):
        obj = api.FPDFPage_GetObject(view, i)
        if api.FPDFPageObj_GetType(obj) != api.FPDF_PAGEOBJ_TEXT or api.FPDFTextObj_GetTextRenderMode(obj) != 0:
            continue
        coords = [ctypes.c_float() for _ in range(4)]
        if not api.FPDFPageObj_GetBounds(obj, *coords):
            raise ValueError("invalid PDF geometry")
        x0, y0, x1, y1 = (v.value for v in coords)
        box = (x0, page.height - y1, x1, page.height - y0)
        if box not in wanted:
            continue
        block = blocks[box]
        family, _, _, symbolic = pdf_layout._font(api, obj)
        if family != block.font or not ((symbolic and len(block.text.strip()) == 1 and block.size >= 20)
                                        or y1 - y0 > 2 * block.size):
            raise ValueError("unrecognised symbolic graphic")
        pixels += (2 + (x1 - x0) * _SCALE) * (2 + (y1 - y0) * _SCALE)
        if pixels > 4_000_000:
            raise ValueError("oversized PDF symbol")
        bitmap = api.FPDFTextObj_GetRenderedBitmap(doc, view, obj, _SCALE)
        if not bitmap:
            raise ValueError("cannot render PDF symbol")
        # from_raw owns the PDFium buffer. Copy pixels while the wrapper is
        # alive and let its finalizer release the native allocation exactly once.
        rendered = pdfium.PdfBitmap.from_raw(bitmap)
        image = rendered.to_pil().copy()
        if (image.mode != "RGBA" or image.getbbox() is None
                or abs(image.width - (x1 - x0) * _SCALE) > 2 or abs(image.height - (y1 - y0) * _SCALE) > 2):
            raise ValueError("invalid PDF symbol")
        wanted.remove(box)
        # PDFium rounds the outer edges of the bitmap to device pixels.
        yield image, (image.width / _SCALE, 0, 0, image.height / _SCALE,
                      math.floor(x0 * _SCALE) / _SCALE, math.floor(y0 * _SCALE) / _SCALE)
    if wanted:
        raise ValueError("missing protected PDF artwork")


def _page(writer, original, layout, symbols, cache):
    page = writer.add_blank_page(layout.width, layout.height)
    states, images = DictionaryObject(), DictionaryObject()
    names = {}
    operations = [([], b"q")]
    inline = depth = 0
    content = original.get_contents()
    if content is None or len(content.operations) > 100_000:
        raise ValueError("missing or oversized PDF page stream")
    for args, op in content.operations:
        if op in _TEXT:
            continue
        if op == b"Tr":
            if len(args) != 1 or args[0] not in (0, 1, 2, 3):
                raise ValueError("unsupported PDF text clipping")
            continue
        if op == b"gs":
            key, = args
            if key not in names:
                name = names[key] = NameObject(f"/G{len(states)}")
                states[name] = _graphics_state(original["/Resources"]["/ExtGState"][key])
            args = [names[key]]
        elif op in (b"Do", b"INLINE IMAGE"):
            if op == b"INLINE IMAGE":
                key = f"~{inline}~"
                inline += 1
            else:
                key, = args
                if original["/Resources"]["/XObject"][key].get("/Subtype") != "/Image":
                    raise ValueError("unsupported PDF form")
            if (op, key) not in names:
                name = names[op, key] = NameObject(f"/I{len(images)}")
                images[name] = _image(writer, original.images[key].image, cache)
            args, op = [names[op, key]], b"Do"
        elif op in (b"cs", b"CS"):
            if len(args) != 1 or not isinstance(args[0], NameObject) or args[0] not in (
                "/DeviceGray", "/DeviceRGB", "/DeviceCMYK"
            ):
                raise ValueError("unsupported PDF colour space")
        elif op == b"d":
            pattern, phase = args
            if not isinstance(pattern, ArrayObject) or not all(isinstance(v, _NUMERIC) for v in [*pattern, phase]):
                raise ValueError("invalid PDF dash")
        elif op not in _PATH or not all(isinstance(v, _NUMERIC) for v in args):
            raise ValueError("unsupported PDF drawing operation")
        depth += (op == b"q") - (op == b"Q")
        if depth < 0:
            raise ValueError("unbalanced PDF graphics state")
        operations.append((args, op))
    if depth:
        raise ValueError("unbalanced PDF graphics state")
    operations.append(([], b"Q"))
    for image, matrix in symbols:
        name = NameObject(f"/I{len(images)}")
        images[name] = _image(writer, image, cache)
        operations.extend([([], b"q"), (list(map(FloatObject, matrix)), b"cm"), ([name], b"Do"), ([], b"Q")])
    if states:
        page["/Resources"][NameObject("/ExtGState")] = states
    if images:
        page["/Resources"][NameObject("/XObject")] = images
    stream = ContentStream(None, writer)
    stream.operations = operations
    # ContentStream serialises operations lazily, flate_encode reads its raw
    # buffer directly. Materialise the cleaned operators before compression.
    rendered = DecodedStreamObject()
    rendered.set_data(stream.get_data())
    page[NameObject("/Contents")] = writer._add_object(rendered.flate_encode())


def background(data: bytes, pages: list[pdf_layout.Page]) -> bytes:
    """Return a separate PDF with no source text layer, annotations or electronic signature."""
    import pypdfium2 as pdfium

    if not isinstance(data, bytes) or len(data) > MAX_ATTACHMENT_BYTES or not 1 <= len(pages) <= pdf_layout._MAX_PAGES:
        raise ValueError("invalid PDF background input")
    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) != len(pages):
            raise ValueError("invalid PDF background source")
        writer = PdfWriter()
        writer.metadata = None
        cache = {}  # One document only. Never share protected artwork across requests.
        with pdf_text._LOCK, pdfium.PdfDocument(data) as doc:
            for i, layout in enumerate(pages):
                original = reader.pages[i]
                view = doc[i]
                try:
                    if (original.rotation or original.get("/UserUnit", 1) != 1
                            or view.get_bbox() != (0, 0, layout.width, layout.height)):
                        raise ValueError("inconsistent PDF background geometry")
                    _page(writer, original, layout, _artwork(doc, view, layout), cache)
                finally:
                    view.close()
        output = io.BytesIO()
        writer.write(output)
        if output.tell() > 12_000_000:
            raise ValueError("oversized PDF background")
        return output.getvalue()
    except Exception as exc:
        raise ValueError("cannot safely reconstruct PDF background") from exc
