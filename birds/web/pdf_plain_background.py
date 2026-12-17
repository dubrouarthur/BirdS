"""Rasterize only the artwork of an ordinary PDF preflighted by pdf_layout.

No input object, annotation, text stream, tag, font or metadata crosses into
the new file. PDFium operates only on a disposable, in-memory view.
"""

from __future__ import annotations

import ctypes
import io
import math
from contextlib import closing

from PIL import ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, IndirectObject, NameObject

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text

from . import pdf_background, pdf_layout, pdf_type, pdf_verify

_MAX_BYTES = 12_000_000
_MAX_PIXELS = 130_000_000
_TAGS = {"/P", "/Span", "/Artifact", "/Link", "/Figure", "/L", "/LI", "/Lbl", "/LBody",
         "/H", "/H1", "/H2", "/H3", "/H4", "/H5", "/H6", "/Sect", "/Div", "/Document"}


def _tags(page):
    """Allow simple balanced structural tags only, never replacement text."""
    stream = page.get_contents()
    if stream is None or len(stream.get_data()) > 2_000_000 or len(stream.operations) > 100_000:
        raise ValueError("invalid or oversized PDF page stream")
    stack, seen, blanks, used = [], set(), set(), set()
    for args, op in stream.operations:
        if op in (b"BDC", b"BMC"):
            if not args or args[0] not in _TAGS or len(stack) >= 32:
                raise ValueError("unsupported PDF content tag")
            number = None
            if op == b"BDC":
                tag, props = args
                if not isinstance(props, dict):
                    raise ValueError("indirect PDF content properties")
                if tag == "/Artifact":
                    if props.keys() - {"/Attached", "/Type", "/Subtype", "/BBox"}:
                        raise ValueError("unsupported PDF artifact")
                else:
                    number = props.get("/MCID")
                    if set(props) != {"/MCID"} or not isinstance(number, int) or number < 0 or number in seen:
                        raise ValueError("ambiguous PDF content ID")
                    seen.add(number)
            stack.append(number)
        elif op == b"EMC":
            if not stack:
                raise ValueError("unbalanced PDF tags")
            stack.pop()
        elif op in (b"DP", b"MP"):
            raise ValueError("unsupported PDF marked point")
        elif stack and op in (b"Tj", b"TJ", b"'", b'"'):
            # Some tagged Word exports give a single space its own Span
            # with ActualText=' '. Require the source run to be exactly that.
            for number in stack:
                if number is not None:
                    if number not in used and ((op == b"TJ" and args == [[" "]]) or (op == b"Tj" and args == [" "])):
                        blanks.add(number)
                    else:
                        blanks.discard(number)
                    used.add(number)
    if stack:
        raise ValueError("unbalanced PDF tags")
    return blanks


def _passive(reader):
    spaces = {p.indirect_reference.idnum: _tags(p) for p in reader.pages}
    todo, seen = [reader.root_object], set()
    for _ in range(100_000):
        if not todo:
            return
        obj = todo.pop()
        if isinstance(obj, IndirectObject):
            if obj in seen:
                continue
            seen.add(obj)
            obj = obj.get_object()
        if isinstance(obj, list):
            values = obj
        elif isinstance(obj, dict):
            if "/ActualText" in obj:
                page, kids = obj.get("/Pg"), obj.get("/K")
                if not (obj["/ActualText"] == " " and obj.get("/Type") == "/StructElem" and obj.get("/S") == "/Span"
                        and isinstance(page, IndirectObject) and isinstance(kids, list) and len(kids) == 1
                        and kids[0] in spaces.get(page.idnum, ())):
                    raise ValueError("ambiguous PDF replacement text")
            fine = pdf_verify.harmless(obj)
            if ((obj.keys() & (pdf_verify._ACTIVE_KEYS - {"/A"} | {"/OC", "/Alt"})) - fine
                    or ("/A" in obj and "/A" not in fine and pdf_verify._action(obj["/A"]))
                    or obj.get("/Type") in ("/Sig", "/DocTimeStamp", "/EmbeddedFile")
                    or obj.get("/Subtype") in ("/Widget", "/Form") or obj.get("/FT") == "/Sig"
                    or (obj.get("/S") in pdf_verify._ACTIONS and "" not in fine)
                    or ("/PatternType" in obj and obj["/PatternType"] != 2)):
                raise ValueError("interactive or layered PDF")
            values = obj.values()
        else:
            continue
        todo.extend(v for v in values if isinstance(v, (IndirectObject, list, dict)))
    raise ValueError("oversized PDF structure")


def _check_clip(api, obj, box):
    """Only allow a rectangular clip enclosing every letter, not just some of the line."""
    clip = api.FPDFPageObj_GetClipPath(obj)
    if not clip:
        return
    count = api.FPDFClipPath_CountPaths(clip)
    if count <= 0:
        return
    if count > 8:
        raise ValueError("complex text clip")
    # A slide exporter clips to the page, then to the text frame: every rectangle must hold the letter.
    for n in range(count):
        size = api.FPDFClipPath_CountPathSegments(clip, n)
        if size not in (4, 5):
            raise ValueError("complex text clip")
        points = []
        for i in range(size):
            path = api.FPDFClipPath_GetPathSegment(clip, n, i)
            x, y = ctypes.c_float(), ctypes.c_float()
            if (not path or not api.FPDFPathSegment_GetPoint(path, x, y)
                    or api.FPDFPathSegment_GetType(path) != (api.FPDF_SEGMENT_LINETO if i else api.FPDF_SEGMENT_MOVETO)
                    or not math.isfinite(x.value) or not math.isfinite(y.value)):
                raise ValueError("unsupported text clip")
            points.append((x.value, y.value))
        if size == 4:
            points.append(points[0])  # « re » closes its fourth side without a segment
        xs, ys = zip(*points, strict=True)
        if (points[0] != points[-1] or len(set(points)) != 4 or len(set(xs)) != 2 or len(set(ys)) != 2
                or any(x != u and y != v for (x, y), (u, v) in zip(points[:-1], points[1:], strict=True))
                or min(xs) > box[0] or min(ys) > box[1] or max(xs) < box[2] or max(ys) < box[3]):
            raise ValueError("clipped PDF text")


def _objects(api, page, layer, number, links):
    width, height = page.get_size()
    count = api.FPDFPage_CountObjects(page)
    if not 1 <= count <= 6000:
        raise ValueError("unsupported PDF complexity")
    texts, boxes = [], []
    for index in range(count):
        obj = api.FPDFPage_GetObject(page, index)
        kind = api.FPDFPageObj_GetType(obj)
        bounds = [ctypes.c_float() for _ in range(4)]
        if not api.FPDFPageObj_GetBounds(obj, *bounds):
            raise ValueError("invalid PDF object")
        box = tuple(v.value for v in bounds)
        if not all(map(math.isfinite, box)):
            raise ValueError("invalid PDF bounds")
        if kind in (api.FPDF_PAGEOBJ_PATH, api.FPDF_PAGEOBJ_IMAGE):
            # A URI underline belongs to the old words, not to the artwork.
            # Remove only thin horizontal paths matching an exact link span.
            left, bottom, right, top = box
            if (kind == api.FPDF_PAGEOBJ_PATH and top - bottom <= 1.5 and right - left > 4
                    and any(abs(left - x0) < 3 and abs(right - x1) < 3 and y0 - .2 <= bottom and top <= y1
                            for x0, y0, x1, y1 in links)):
                if not api.FPDFPageObj_SetIsActive(obj, False):
                    raise ValueError("could not separate PDF link decoration")
                continue
            # Reject partial masks too. Only a thin underline at the foot of
            # a link may cross the bottom of the letters.
            for area in boxes:
                if pdf_text._intersects(box, area) and not (
                        kind == api.FPDF_PAGEOBJ_PATH and box[3] - box[1] <= 1.5
                        and box[3] <= area[1] + .15 * (area[3] - area[1])):
                    raise ValueError("covered PDF text")
            continue
        if kind != api.FPDF_PAGEOBJ_TEXT or api.FPDFTextObj_GetTextRenderMode(obj) != 0:
            raise ValueError("unsupported or hidden PDF object")
        n = api.FPDFTextObj_GetText(obj, layer, None, 0)
        if not 2 <= n <= 8194 or n % 2:
            raise ValueError("invalid PDF text")
        buf = (api.FPDF_WCHAR * (n // 2))()
        rgba = [ctypes.c_uint() for _ in range(4)]
        if (api.FPDFTextObj_GetText(obj, layer, buf, n) != n or not api.FPDFPageObj_GetFillColor(obj, *rgba)
                or rgba[-1].value != 255):
            raise ValueError("unreadable PDF text")
        raw = bytes(buf)[:-2].decode("utf-16-le")
        text = raw.strip()
        if not text:
            continue
        if (text == str(number) and all(v.value == 255 for v in rgba)
                and (box[3] < .05 * height or box[1] > .95 * height)):
            continue  # Leave a white page number on its original background.
        box = pdf_layout._ink_box(api, layer, obj, box, raw, width)
        _check_clip(api, obj, box)
        texts.append(obj)
        boxes.append(box)
    if not boxes:
        raise ValueError("no visible text to translate")
    # A single run can cross from a contrasting background to an identical
    # one. Require visible ink per glyph before passing any text to translation.
    targets = {ctypes.cast(obj, ctypes.c_void_p).value for obj in texts}
    seen = set()
    for i in range(layer.count_chars()):
        char = chr(api.FPDFText_GetUnicode(layer, i))
        if char.isspace() or char == "\x02":
            continue
        ptr = ctypes.cast(api.FPDFText_GetTextObject(layer, i), ctypes.c_void_p).value
        if ptr in targets:
            boxes.append(layer.get_charbox(i))
            seen.add(ptr)
    if seen != targets:
        raise ValueError("unverified PDF glyphs")
    return texts, boxes


def _pixels(api, page, number, links):
    width, height = page.get_size()
    scale = min(2, 2200 / max(width, height))

    def render():
        with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False)) as bitmap:
            return bitmap.to_pil().convert("RGB")

    with closing(page.get_textpage()) as layer:
        texts, boxes = _objects(api, page, layer, number, links)
    before = render()
    for obj in texts:
        if not api.FPDFTextObj_SetTextRenderMode(obj, api.FPDF_TEXTRENDERMODE_INVISIBLE):
            raise ValueError("cannot remove PDF text")
    pixels = render()
    diff = ImageChops.difference(before, pixels)
    sx, sy = pixels.width / width, pixels.height / height
    remaining = pixels.width * pixels.height * 6
    for left, bottom, right, top in boxes:
        region = (max(0, math.floor(left * sx)), max(0, math.floor((height - top) * sy)),
                  min(pixels.width, math.ceil(right * sx)), min(pixels.height, math.ceil((height - bottom) * sy)))
        remaining -= (region[2] - region[0]) * (region[3] - region[1])
        if remaining < 0 or diff.crop(region).getbbox() is None:
            raise ValueError("PDF text is not visible")
    return pixels


def background(data: bytes, pages: list[pdf_layout.Page]) -> bytes:
    """Return one lossless RGB image per page of a freshly constructed PDF."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as api

    try:
        if not isinstance(data, bytes) or len(data) > MAX_ATTACHMENT_BYTES or not 1 <= len(pages) <= pdf_layout._MAX_PAGES:
            raise ValueError("invalid PDF background input")
        source = PdfReader(io.BytesIO(data), strict=True)
        if source.is_encrypted or len(source.pages) != len(pages):
            raise ValueError("encrypted PDF or changed page count")
        _passive(source)
        writer = PdfWriter()
        writer.metadata = None
        cache = {}
        total = size = 0
        with pdf_text._LOCK, pdfium.PdfDocument(data) as document:
            if len(document) != len(pages) or api.FPDF_GetSignatureCount(document):
                raise ValueError("inconsistent or signed PDF")
            for i, layout in enumerate(pages):
                w, h = layout.width, layout.height
                with closing(document[i]) as page:
                    if (layout.signatures or page.get_rotation() or not 1 <= max(w, h) <= 4000
                            or min(w, h) < 1 or page.get_bbox() != (0, 0, w, h)):
                        raise ValueError("invalid PDF geometry")
                    total += math.ceil(2 * w) * math.ceil(2 * h)
                    if total > _MAX_PIXELS:
                        raise ValueError("oversized PDF raster")
                    links = [tuple(map(float, a.get_object()["/Rect"])) for a in source.pages[i].get("/Annots", [])]
                    pixels = _pixels(api, page, i + 1, links)
                image = pdf_background._image(writer, pixels, cache)
                size += len(image.get_object()._data)
                if size > _MAX_BYTES:
                    raise ValueError("oversized PDF artwork")
                dest = writer.add_blank_page(w, h)
                dest[NameObject("/Resources")] = DictionaryObject({
                    NameObject("/XObject"): DictionaryObject({NameObject("/Art"): image})
                })
                draw = f"q {w:.6f} 0 0 {h:.6f} 0 0 cm /Art Do Q\n".encode()
                dest[NameObject("/Contents")] = pdf_type.stream(writer, draw)
        result = io.BytesIO()
        writer.write(result)
        if result.tell() > _MAX_BYTES:
            raise ValueError("oversized PDF background")
        return result.getvalue()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("cannot verify PDF artwork") from exc
