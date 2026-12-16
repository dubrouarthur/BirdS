"""Conservative native PDF text edits. No OCR, white rectangles or extra text layer.

One ID addresses one horizontal text-showing operation, never an arbitrary substring.
The original font and text matrix are reused. Only fonts with a reversible encoding
are editable. All coordinates and all edited text are re-read independently with PDFium.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import math
import re
import threading
from dataclasses import dataclass

from birds.attachment_limits import MAX_ATTACHMENT_BYTES

_LOCK = threading.Lock()  # PDFium calls from concurrent requests must not overlap.
_MAX_BYTES = 12_000_000
_MAX_PAGES = 64
_MAX_LINES = 2500
_MAX_CHARS = 2000
_BASE14 = re.compile(r"/(?:Helvetica|Times|Courier)(?:-BoldItalic|-BoldOblique|-Bold|-Italic|-Oblique|-Roman)?$")


@dataclass(frozen=True)
class _Object:
    text: str
    box: tuple
    origin: tuple


@dataclass
class _Line:
    index: int
    name: str
    font: tuple
    encoding: str
    original: _Object


def _objects(page):
    """Inspect actual rendered objects in stream order. The raw functions work on PDFium 4 and 5."""
    import pypdfium2.raw as api

    count = api.FPDFPage_CountObjects(page)
    if count < 0 or count > 6000:
        raise ValueError("unsupported PDF page complexity")
    texts, art = [], []
    pixels = 0
    textpage = page.get_textpage()
    try:
        for i in range(count):
            obj = api.FPDFPage_GetObject(page, i)
            kind = api.FPDFPageObj_GetType(obj)
            if kind not in (api.FPDF_PAGEOBJ_TEXT, api.FPDF_PAGEOBJ_IMAGE, api.FPDF_PAGEOBJ_PATH):
                raise ValueError("unsupported PDF form or graphical object")
            bounds = [ctypes.c_float() for _ in range(4)]
            if not api.FPDFPageObj_GetBounds(obj, *bounds):
                raise ValueError("unsupported PDF object bounds")
            box = tuple(round(v.value, 3) for v in bounds)
            if not all(map(math.isfinite, box)):
                raise ValueError("invalid PDF coordinates")
            if kind == api.FPDF_PAGEOBJ_IMAGE:
                w, h = ctypes.c_uint(), ctypes.c_uint()
                if not api.FPDFImageObj_GetImagePixelSize(obj, w, h):
                    raise ValueError("unsupported PDF image")
                pixels += w.value * h.value
                if pixels > 24_000_000:
                    raise ValueError("oversized PDF images")
            if kind != api.FPDF_PAGEOBJ_TEXT:
                # The same enclosing rectangle can be a background or a foreground mask.
                art.append((kind, box, len(texts)))
                continue
            rgba = [ctypes.c_uint() for _ in range(4)]
            if not api.FPDFPageObj_GetFillColor(obj, *rgba) or not rgba[-1].value:
                raise ValueError("unsupported transparent PDF text")
            matrix = api.FS_MATRIX()
            if (
                not api.FPDFPageObj_GetMatrix(obj, matrix)
                or matrix.a <= 0
                or matrix.d <= 0
                or abs(matrix.b) > 0.001
                or abs(matrix.c) > 0.001
                or api.FPDFTextObj_GetTextRenderMode(obj) != 0
            ):
                raise ValueError("unsupported rotated, hidden or clipped PDF text")
            size = api.FPDFTextObj_GetText(obj, textpage, None, 0)
            if not 2 <= size <= (_MAX_CHARS + 1) * 2 or size % 2:
                raise ValueError("unsupported PDF text length")
            buf = (api.FPDF_WCHAR * (size // 2))()
            if api.FPDFTextObj_GetText(obj, textpage, buf, size) != size:
                raise ValueError("unsupported PDF text encoding")
            # PDFium represents a discretionary line-end hyphen as U+0002.
            text = bytes(buf)[:-2].decode("utf-16-le").replace("\x02", "-")
            if not text or not text.isprintable() or "\ufffd" in text:
                raise ValueError("unsupported PDF characters")
            texts.append(_Object(text, box, (matrix.e, matrix.f)))
    finally:
        textpage.close()
    if not texts and art:
        raise ValueError("scan or outlined PDF page without native text")
    return texts, art


def _decode(page, objects, page_no, digest, glyphs):
    from pypdf.generic import ByteStringObject

    content = page.get_contents()
    if content is None:
        if objects:
            raise ValueError("unsupported PDF content")
        return None, []
    if len(content.get_data()) > 2_000_000:
        raise ValueError("oversized PDF page")
    fonts = page["/Resources"].get("/Font", {})
    if hasattr(fonts, "get_object"):
        fonts = fonts.get_object()
    lines = []
    current = None
    saved = []
    for index, (args, op) in enumerate(content.operations):
        if op == b"q":
            saved.append(current)
        elif op == b"Q":
            current = saved.pop()
        elif op == b"Tf":
            current = args[0]
        elif op in (b"'", b'"', b"BDC", b"W", b"W*", b"INLINE IMAGE"):
            raise ValueError("unsupported marked, clipped or inline PDF content")
        elif op in (b"Tj", b"TJ"):
            strings = args[0] if op == b"TJ" else args
            raw = bytearray()
            for j, part in enumerate(strings):
                if isinstance(part, str | bytes):
                    raw.extend(part.original_bytes)
                    strings[j] = ByteStringObject(part.original_bytes)
                elif abs(float(part)) > 250:
                    raise ValueError("unsupported positioned PDF text")
            if not raw:
                continue
            original = objects[len(lines)]
            font = fonts[current]
            base = str(font.get("/BaseFont", ""))
            enc = font.get("/Encoding")
            encoding = ""
            if _BASE14.fullmatch(base) and "/ToUnicode" not in font and enc in (None, "/WinAnsiEncoding"):
                encoding = "cp1252" if enc else "ascii"
            elif font.get("/Subtype") not in ("/TrueType", "/Type0", "/Type1") or "/ToUnicode" not in font:
                raise ValueError("unsupported PDF font")
            length = 2 if enc == "/Identity-H" else 1
            # PDFium can synthesize one space between independent adjacent columns.
            if len(raw) == (len(original.text) - 1) * length and original.text.endswith(" "):
                original = _Object(original.text[:-1], original.box, original.origin)
            if len(raw) != len(original.text) * length:
                raise ValueError("unsupported PDF ligatures or character spacing")
            ref = getattr(font, "indirect_reference", None)
            key = (ref.idnum,) if ref else (page_no, current)
            table = glyphs.setdefault(key, {})
            for k, char in enumerate(original.text):
                table.setdefault(char, bytes(raw[k * length : (k + 1) * length]))
            name = f"p{page_no}-t{len(lines) + 1}-{digest}"
            lines.append(_Line(index, name, key, encoding, original))
    if len(lines) != len(objects):
        raise ValueError("ambiguous PDF text objects")
    return content, lines


def _inside(box, outer, margin=0.2):
    return (
        box[0] >= outer[0] - margin
        and box[1] >= outer[1] - margin
        and box[2] <= outer[2] + margin
        and box[3] <= outer[3] + margin
    )


def _intersects(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _visible(page, edited, overlaid):
    """Render the output, then hide just its modified objects in memory. Each must contribute visible ink."""
    import pypdfium2.raw as api
    from PIL import ImageChops

    def pixels(**kwargs):
        # Object bounds are in unrotated PDF space. Cancel the viewer's page
        # rotation for these measurements only, never on the delivered page.
        bitmap = page.render(scale=1, rotation=(-page.get_rotation()) % 360, **kwargs)
        try:
            return bitmap.to_pil().copy()
        finally:
            bitmap.close()

    if not edited:
        return
    if max(page.get_size()) > 2400:
        raise ValueError("oversized PDF page for visual verification")
    shown = pixels()
    index = 0
    for i in range(api.FPDFPage_CountObjects(page)):
        obj = api.FPDFPage_GetObject(page, i)
        if api.FPDFPageObj_GetType(obj) == api.FPDF_PAGEOBJ_TEXT:
            if index in edited and not api.FPDFTextObj_SetTextRenderMode(obj, 3):
                raise ValueError("PDF visibility could not be verified")
            index += 1
    ink = ImageChops.difference(shown, pixels())
    x, _, _, y = page.get_bbox()
    areas = {index: (math.floor(left - x), math.floor(y - top), math.ceil(right - x), math.ceil(y - bottom))
             for index, (left, bottom, right, top) in edited.items()}
    for area in areas.values():
        if not ink.crop(area).getbbox():
            raise ValueError("replacement PDF text is not visible")
    if not overlaid:
        return
    # A compound path may enclose the entire line but cover just its final
    # digits. Compare the edited glyphs alone on a transparent ground with the
    # ink they contributed to the real page. Work on this verification view
    # only. Older PDFium versions lacking the switch cannot prove visibility.
    deactivate = getattr(api, "FPDFPageObj_SetIsActive", None)
    index = 0
    for i in range(api.FPDFPage_CountObjects(page)):
        obj = api.FPDFPage_GetObject(page, i)
        if api.FPDFPageObj_GetType(obj) == api.FPDF_PAGEOBJ_TEXT:
            mode = 0 if index in overlaid else 3
            if not api.FPDFTextObj_SetTextRenderMode(obj, mode):
                raise ValueError("PDF visibility could not be verified")
            index += 1
        elif not deactivate or not deactivate(obj, False):
            raise ValueError("PDF foreground artwork could not be checked")
    glyphs = pixels(fill_color=(0, 0, 0, 0), force_bitmap_format=api.FPDFBitmap_BGRA).getchannel("A")
    for index in overlaid:
        area = areas[index]
        # Ignore anti-aliased edges. A solid text pixel must have changed the page.
        solid = glyphs.crop(area).point(lambda v: 255 if v >= 128 else 0)
        blank = ink.crop(area).convert("L").point(lambda v: 0 if v else 255)
        if not solid.getbbox() or ImageChops.multiply(solid, blank).getbbox():
            raise ValueError("replacement PDF text is not fully visible behind foreground artwork")


def _verify(page, lines, artwork, changes):
    objects, art = _objects(page)
    if art != artwork or len(objects) != len(lines):
        raise ValueError("PDF graphics or text structure changed")
    edited, overlaid = {}, set()
    for i, (line, obj) in enumerate(zip(lines, objects, strict=True)):
        old = line.original
        expected = changes.get(line.name, old.text)
        if obj.text not in (expected, expected + " ") or obj.origin != old.origin:
            raise ValueError(f"{line.name} PDF text or position changed unexpectedly")
        if expected == old.text:
            if old.box != obj.box:
                raise ValueError("another PDF text block moved")
            continue
        box = obj.box
        # The old glyphs' right edge is not a column boundary. A translation may fill
        # available whitespace, subject to the actual page, other text and artwork.
        if not _inside(box, page.get_bbox()):
            raise ValueError(f"{line.name} translation does not fit, shorten the text")
        if any(other is not obj and _intersects(box, other.box) for other in objects):
            raise ValueError(f"{line.name} translation overlaps another text block")
        for _, bounds, preceding in art:
            if not _intersects(box, bounds):
                continue
            if not (_inside(old.box, bounds) and _inside(box, bounds)):
                raise ValueError(f"{line.name} translation may overlap artwork")
            if preceding > i:
                overlaid.add(i)
        edited[i] = box
    _visible(page, edited, overlaid)


def _work(data, changes):
    import pypdfium2 as pdfium
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ByteStringObject, DecodedStreamObject, NameObject

    if not isinstance(data, bytes) or len(data) > MAX_ATTACHMENT_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("invalid or oversized PDF")
    source = PdfReader(io.BytesIO(data), strict=True)
    if source.is_encrypted or not 1 <= len(source.pages) <= _MAX_PAGES:
        raise ValueError("encrypted or oversized PDF")
    if any(
        key in source.root_object for key in ("/AcroForm", "/Perms", "/OpenAction", "/AA", "/Names", "/OCProperties")
    ):
        raise ValueError("unsupported interactive, signed or layered PDF")
    digest = hashlib.sha256(data).hexdigest()[:16]
    pages, mapping, glyphs = [], {}, {}
    chars = 0
    with pdfium.PdfDocument(data) as document:
        if len(document) != len(source.pages):
            raise ValueError("inconsistent PDF page count")
        for i, page in enumerate(source.pages):
            if page.get("/Annots") or "/AA" in page:
                raise ValueError("unsupported annotated page")
            view = document[i]
            angle = view.get_rotation()
            if not isinstance(page.rotation, int) or page.rotation % 360 != angle or angle not in (0, 90, 180, 270):
                raise ValueError("unsupported PDF page rotation")
            objects, art = _objects(view)
            content, lines = _decode(page, objects, i + 1, digest, glyphs)
            mapping.update((line.name, line.original.text) for line in lines if line.original.text.strip())
            chars += sum(len(line.original.text) for line in lines)
            if len(mapping) > _MAX_LINES or chars > 200_000:
                raise ValueError("too many PDF text blocks")
            pages.append((content, lines, art, (view.get_bbox(), angle)))
            view.close()
    if not mapping:
        raise ValueError("scan or PDF without native text")
    if changes is None:
        return mapping
    if not changes or not changes.keys() <= mapping.keys():
        raise ValueError("unknown or stale PDF text id")
    if all(value == mapping[key] for key, value in changes.items()):
        if len(data) > _MAX_BYTES:
            raise ValueError("oversized edited PDF")
        return data
    writer = PdfWriter()
    for page, (content, lines, _, _) in zip(source.pages, pages, strict=True):
        dest = writer.add_page(page, excluded_keys=["/Contents", "/Metadata", "/PieceInfo", "/StructParents"])
        if content is None:
            continue
        edited = False
        for line in lines:
            if line.name not in changes:
                continue
            text = changes[line.name]
            if not isinstance(text, str) or not text.strip() or not text.isprintable() or len(text) > _MAX_CHARS:
                raise ValueError(f"{line.name} expected one nonempty line of text")
            if line.original.text == text:
                continue
            try:
                raw = text.encode(line.encoding) if line.encoding else b"".join(glyphs[line.font][ch] for ch in text)
            except (UnicodeEncodeError, KeyError) as exc:
                raise ValueError(f"{line.name} glyph unavailable in the original font") from exc
            content.operations[line.index] = ([ByteStringObject(raw)], b"Tj")
            edited = True
        stream = DecodedStreamObject()
        stream.set_data(content.get_data() if edited else page.get_contents().get_data())
        dest[NameObject("/Contents")] = writer._add_object(stream.flate_encode())
    out = io.BytesIO()
    writer.write(out)
    result = out.getvalue()
    if len(result) > _MAX_BYTES:
        raise ValueError("oversized edited PDF")
    with pdfium.PdfDocument(result) as checked:
        if len(checked) != len(pages):
            raise ValueError("PDF page count changed")
        for i, (_, lines, art, geometry) in enumerate(pages):
            view = checked[i]
            if (view.get_bbox(), view.get_rotation()) != geometry:
                raise ValueError("PDF page geometry changed")
            _verify(view, lines, art, changes)
            view.close()
    return result


def _safe(data, changes):
    with _LOCK:
        try:
            return _work(data, changes)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("malformed PDF or unsupported layout") from exc


def map_text(data: bytes) -> dict[str, str]:
    """Return version-bound IDs for visible native text runs in page order."""
    return _safe(data, None)


def replace_text(data: bytes, changes: dict[str, str]) -> bytes:
    """Replace only the selected text runs. Fail the complete operation on any ambiguity."""
    if not isinstance(changes, dict):
        raise ValueError("expected a PDF text change mapping")
    return _safe(data, changes)
