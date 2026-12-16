"""Conservative, pixel-only artwork extraction for tagged and illustrated PDFs.

Inspect even orphaned objects. The source object graph never enters the output.
The caller holds the PDFium lock and owns a disposable view of the document.
"""
from __future__ import annotations

import ctypes
import math
from contextlib import closing

from PIL import ImageChops
from pypdf.generic import ContentStream, IndirectObject

from . import pdf_plain_background, pdf_verify


def _check_stream(stream):
    if stream is None or len(stream.get_data()) > 2_000_000 or len(stream.operations) > 100_000:
        raise ValueError("invalid or oversized artwork stream")
    stack = []
    for args, op in stream.operations:
        if op in (b"BDC", b"BMC"):
            if not args or args[0] not in pdf_plain_background._TAGS | {"/PlacedPDF"} or len(stack) >= 32:
                raise ValueError("unsupported artwork content tag")
            props = args[1] if op == b"BDC" else {}
            if args[0] == "/PlacedPDF" and isinstance(props, str) and props.startswith("/MC"):
                props = {}  # Placed artwork metadata. No source properties are imported.
            if not isinstance(props, dict) or props.keys() - {"/Lang", "/MCID", "/BBox", "/O", "/ActualText"}:
                raise ValueError("ambiguous artwork properties")
            actual = props.get("/ActualText")
            if actual is not None and (args[0] != "/Span" or not isinstance(actual, str) or not actual.isspace()):
                raise ValueError("replacement text in artwork")
            stack.append(actual is not None)
        elif op == b"EMC":
            if not stack:
                raise ValueError("unbalanced artwork tags")
            stack.pop()
        elif op in (b"DP", b"MP"):
            raise ValueError("unsupported marked point")
        elif any(stack) and op in (b"Tj", b"TJ", b"'", b'"', b"Do"):
            # InDesign marks runs of literal spaces as tabs or non-breaking spaces.
            parts = args[0] if op == b"TJ" else args
            if op not in (b"Tj", b"TJ") or any(not isinstance(p, (float, int))
                                                and (not isinstance(p, str) or not p.isspace()) for p in parts):
                raise ValueError("hidden artwork text")
    if stack:
        raise ValueError("unbalanced artwork tags")


def _check_dictionary(obj):
    if (obj.keys() & (pdf_verify._ACTIVE_KEYS - {"/A"} | {"/OC", "/Alt", "/Annots"})
            or obj.get("/Type") in ("/Sig", "/DocTimeStamp", "/EmbeddedFile", "/Action", "/Annot")
            or obj.get("/Subtype") == "/Widget" or obj.get("/FT") == "/Sig"
            or obj.get("/S") in pdf_verify._ACTIONS or "/PatternType" in obj):
        raise ValueError("interactive, signed or layered artwork")
    if "/A" in obj:
        # In a tagged PDF /A may also hold layout attributes, never import an action.
        attr = obj["/A"]
        if (obj.get("/S") not in ("/Figure", "/Span") or not isinstance(attr, dict)
                or attr.get("/O") != "/Layout"
                or attr.keys() - {"/O", "/BBox", "/Placement", "/LineHeight", "/TextDecorationType", "/BaselineShift"}):
            raise ValueError("unsupported artwork action")
    if "/ActualText" in obj and not (obj.get("/S") == "/Span" and obj["/ActualText"] == "\n"
                                     and isinstance(obj.get("/K"), int) and "/Pg" in obj):
        raise ValueError("ambiguous artwork replacement text")


def validate(reader):
    """Static preflight of a strict pypdf reader, before extraction or translation."""
    if (reader.is_encrypted or "/Prev" in reader.trailer or not 1 <= len(reader.pages) <= 64
            or sum(map(len, reader.xref.values())) + len(reader.xref_objStm) > 50_000):
        raise ValueError("invalid artwork document")
    pixels = 0
    for page in reader.pages:
        x, y, w, h = map(float, page.mediabox)
        if (page.rotation or page.user_unit != 1 or x or y or page.cropbox != page.mediabox
                or not 1 <= min(w, h) <= max(w, h) <= 4000):
            raise ValueError("unsupported artwork geometry")
        pixels += math.ceil(w * 2) * math.ceil(h * 2)
        if pixels > pdf_plain_background._MAX_PIXELS:
            raise ValueError("oversized artwork raster")
        _check_stream(page.get_contents())
    pending = [IndirectObject(i, gen, reader) for gen, entries in reader.xref.items()
               for i, offset in entries.items() if i and offset and gen != 65535]
    pending.extend(IndirectObject(i, 0, reader) for i in reader.xref_objStm)
    pending.append(reader.trailer)
    for _ in range(100_000):
        if not pending:
            return
        obj = pending.pop()
        if isinstance(obj, IndirectObject):
            obj = obj.get_object()
        if isinstance(obj, dict):
            _check_dictionary(obj)
            if obj.get("/Subtype") == "/Form":
                _check_stream(ContentStream(obj, reader))
            pending.extend(v for v in obj.values() if isinstance(v, (list, dict)))
        elif isinstance(obj, list):
            pending.extend(v for v in obj if isinstance(v, (list, dict)))
    raise ValueError("oversized artwork structure")


def _pointer(obj):
    return ctypes.cast(obj, ctypes.c_void_p).value


def _objects(api, page, layer):
    """Require the text layer and all visible objects (including nested forms) to agree."""
    pending = [(api.FPDFPage_GetObject(page, i), 0) for i in range(api.FPDFPage_CountObjects(page))]
    objects = {}
    seen = 0
    while pending:
        obj, depth = pending.pop()
        seen += 1
        if not obj or seen + len(pending) > 6000 or depth > 12:
            raise ValueError("invalid or oversized artwork page")
        kind = api.FPDFPageObj_GetType(obj)
        if kind == api.FPDF_PAGEOBJ_FORM:
            pending.extend((api.FPDFFormObj_GetObject(obj, i), depth + 1)
                           for i in range(api.FPDFFormObj_CountObjects(obj)))
            continue
        if kind in (api.FPDF_PAGEOBJ_PATH, api.FPDF_PAGEOBJ_IMAGE, api.FPDF_PAGEOBJ_SHADING):
            continue
        if kind != api.FPDF_PAGEOBJ_TEXT:
            raise ValueError("unsupported artwork object")
        mode = api.FPDFTextObj_GetTextRenderMode(obj)
        color = api.FPDFPageObj_GetStrokeColor if mode == 1 else api.FPDFPageObj_GetFillColor
        rgba = [ctypes.c_uint() for _ in range(4)]
        n = api.FPDFTextObj_GetText(obj, layer, None, 0)
        if (mode not in (0, 1) or not color(obj, *rgba) or rgba[-1].value != 255
                or not 2 <= n <= 8194 or n % 2):
            raise ValueError("unreadable or hidden artwork text")
        buf = (api.FPDF_WCHAR * (n // 2))()
        if api.FPDFTextObj_GetText(obj, layer, buf, n) != n:
            raise ValueError("unreadable artwork text")
        text = bytes(buf)[:-2].decode("utf-16-le").strip()
        if text:
            objects[_pointer(obj)] = (obj, text.isdecimal() or text in ("↘", "→", "•"))
    return objects


def prepare_page(api, page, layer, number):
    """Return a fresh RGB background and the character indices already painted on it."""
    width, height = page.get_size()
    if (page.get_rotation() or not 1 <= min(width, height) <= max(width, height) <= 4000
            or page.get_bbox() != (0, 0, width, height) or api.FPDFPage_GetAnnotCount(page)
            or not 1 <= layer.count_chars() <= 30_000):
        raise ValueError("unsupported artwork page")
    objects = _objects(api, page, layer)
    seen, protected, boxes = set(), set(), []
    for i in range(layer.count_chars()):
        char = chr(api.FPDFText_GetUnicode(layer, i))
        if char.isspace() or char == "\x02":
            continue
        ptr = _pointer(api.FPDFText_GetTextObject(layer, i))
        if ptr not in objects or char in ("\x00", "\ufffd"):
            raise ValueError("unmapped artwork character")
        seen.add(ptr)
        obj, keep = objects[ptr]
        if keep:
            protected.add(i)
            continue
        box = layer.get_charbox(i)
        left, bottom, right, top = box
        if not (0 <= left < right <= width and 0 <= bottom < top <= height):
            raise ValueError("invalid artwork text bounds")
        pdf_plain_background._check_clip(api, obj, box)
        boxes.append(box)
    if seen != set(objects) or not boxes:
        raise ValueError("unverified artwork text")
    scale = min(2, 2200 / max(width, height))

    def render():
        with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False)) as bitmap:
            return bitmap.to_pil().convert("RGB")

    before = render()
    for obj, keep in objects.values():
        if not keep and not api.FPDFTextObj_SetTextRenderMode(obj, api.FPDF_TEXTRENDERMODE_INVISIBLE):
            raise ValueError("cannot separate artwork from text")
    pixels = render()
    diff = ImageChops.difference(before, pixels)
    sx, sy = pixels.width / width, pixels.height / height
    remaining = pixels.width * pixels.height * 6
    for left, bottom, right, top in boxes:
        rect = (math.floor(left * sx), math.floor((height - top) * sy),
                math.ceil(right * sx), math.ceil((height - bottom) * sy))
        remaining -= (rect[2] - rect[0]) * (rect[3] - rect[1])
        if remaining < 0 or not diff.crop(rect).getbbox():
            raise ValueError(f"invisible text in artwork on page {number}")
    return pixels, protected
