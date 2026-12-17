"""Conservative, pixel-only artwork extraction for tagged and illustrated PDFs.

Inspect even orphaned objects. The source object graph never enters the output.
The caller holds the PDFium lock and owns a disposable view of the document.
"""
from __future__ import annotations

import ctypes
import math
from contextlib import closing

from PIL import Image, ImageChops
from pypdf.generic import ContentStream, IndirectObject

from . import pdf_plain_background, pdf_verify


def _check_stream(stream):
    if stream is None or len(stream.get_data()) > 2_000_000 or len(stream.operations) > 100_000:
        raise ValueError("invalid or oversized artwork stream")
    stack = []
    for args, op in stream.operations:
        if op in (b"BDC", b"BMC"):
            # A tag name describes the structure (a paragraph, a table cell, a slide number):
            # it changes nothing a reader sees. Only optional content can hide what it marks.
            if not args or not isinstance(args[0], str) or args[0] == "/OC" or len(stack) >= 64:
                raise ValueError("unsupported artwork content tag")
            props = args[1] if op == b"BDC" else {}
            if args[0] == "/PlacedPDF" and isinstance(props, str) and props.startswith("/MC"):
                props = {}  # Placed artwork metadata. No source properties are imported.
            if isinstance(props, str) and props.startswith("/"):
                props = {}  # A named property list is checked with every other object of the file.
            if not isinstance(props, dict) or props.keys() - {"/Lang", "/MCID", "/BBox", "/O", "/ActualText", "/Alt", "/E",
                                                               "/Type", "/Subtype", "/Attached"}:
                raise ValueError("ambiguous artwork properties")
            actual = props.get("/ActualText")
            if actual is not None and (args[0] != "/Span" or not isinstance(actual, str) or not actual.isspace()):
                raise ValueError("replacement text in artwork")
            stack.append(actual is not None)
        elif op == b"EMC":
            # Impress closes its page artifact twice. A reader ignores the extra mark, and a
            # span left open runs to the end of the stream: neither hides or replaces text.
            if stack:
                stack.pop()
        elif op in (b"DP", b"MP"):
            raise ValueError("unsupported marked point")
        elif any(stack) and op in (b"Tj", b"TJ", b"'", b'"', b"Do"):
            # InDesign marks runs of literal spaces as tabs or non-breaking spaces.
            parts = args[0] if op == b"TJ" else args
            if op not in (b"Tj", b"TJ") or any(not isinstance(p, (float, int))
                                                and (not isinstance(p, str) or not p.isspace()) for p in parts):
                raise ValueError("hidden artwork text")


def _attributes(value):
    """Attributes of a structure element (a table cell's span, a figure's box): one object or a
    list of them, each named by its owner. An action always names its type with /S instead."""
    value = value.get_object() if hasattr(value, "get_object") else value
    items = value if isinstance(value, list) else [value]
    if not 1 <= len(items) <= 64:
        return False
    for item in items:
        item = item.get_object() if hasattr(item, "get_object") else item
        if isinstance(item, int):
            continue  # a revision number between two attribute objects
        if (not isinstance(item, dict) or not isinstance(item.get("/O"), str)
                or item.keys() & {"/S", "/JS", "/Next", "/URI", "/F", "/Win", "/D", "/Type"}
                or pdf_verify._action(item)):
            return False
    return True


def _check_dictionary(obj):
    fine = pdf_verify.harmless(obj)
    if ((obj.keys() & (pdf_verify._ACTIVE_KEYS - {"/A"} | {"/OC", "/Alt", "/Annots"})) - fine
            or obj.get("/Type") in ("/Sig", "/DocTimeStamp", "/EmbeddedFile")
            or (obj.get("/Type") in ("/Action", "/Annot") and "" not in fine)
            or obj.get("/Subtype") == "/Widget" or obj.get("/FT") == "/Sig"
            or (obj.get("/S") in pdf_verify._ACTIONS and "" not in fine)
            or ("/PatternType" in obj and obj["/PatternType"] != 2)):
        raise ValueError("interactive, signed or layered artwork")
    if "/A" in obj and "/A" not in fine:
        # In a tagged PDF /A may also hold layout attributes, never import an action.
        if not _attributes(obj["/A"]):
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


_OPAQUE = 128  # below half opacity a text is a watermark: it stays in the picture


def _pointer(obj):
    return ctypes.cast(obj, ctypes.c_void_p).value


def placed(api, layer, i):
    """(quarter-turned, size in points) of one character of the text layer, or None when a copy
    cannot typeset it there: another angle, a mirrored or oversized face."""
    matrix = api.FS_MATRIX()
    if not api.FPDFText_GetMatrix(layer, i, matrix):
        return None
    if math.hypot(matrix.a, matrix.b) * api.FPDFText_GetFontSize(layer, i) < 3:
        raise ValueError("unreadable or hidden artwork text")  # too small to be read: not ours to reveal
    vertical = abs(matrix.a) < .001 and matrix.b > 0 and matrix.c < 0 and abs(matrix.d) < .001
    if not vertical and not (matrix.a > 0 and matrix.d > 0 and abs(matrix.b) < .001 and 0 <= matrix.c <= .21 * matrix.d):
        return None
    size = api.FPDFText_GetFontSize(layer, i) * abs(matrix.c if vertical else matrix.d)
    return (vertical, size) if 3 <= size <= 180 else None


def _objects(api, page, layer, unindexed, fixed):
    """Require the text layer and all visible objects (including nested forms) to agree.

    ``fixed`` receives the text a copy leaves where it is, as part of the picture: faint
    (a watermark) or painted through its own outline. It is neither read nor typeset again."""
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
        if (mode in (3, 7) or not 0 <= mode <= 7 or not color(obj, *rgba) or not rgba[-1].value
                or not 2 <= n <= 8194 or n % 2):
            raise ValueError("unreadable or hidden artwork text")
        buf = (api.FPDF_WCHAR * (n // 2))()
        if api.FPDFTextObj_GetText(obj, layer, buf, n) != n:
            raise ValueError("unreadable artwork text")
        text = bytes(buf)[:-2].decode("utf-16-le").strip()
        if text:
            objects[_pointer(obj)] = (obj, text.isdecimal() or text in ("↘", "→", "•"))
            if mode > 2 or rgba[-1].value < _OPAQUE:
                fixed.add(_pointer(obj))
        else:
            unindexed.append(obj)
    _join_quantities(api, layer, objects)
    return objects


def _join_quantities(api, layer, objects):
    # A typesetter can put the first digits of a quantity in a separate
    # run. Reflow these with the sentence, leaving isolated page numbers
    # and map labels in the artwork.
    previous = None
    for i in range(layer.count_chars()):
        c = chr(api.FPDFText_GetUnicode(layer, i))
        if c in "\r\n":
            previous = None
        if c.isspace():
            continue
        ptr = _pointer(api.FPDFText_GetTextObject(layer, i))
        if previous is not None:
            j, prior, char = previous
            if ptr != prior and (c.isdecimal() or char.isdecimal()):
                x, y, _, v = layer.get_charbox(i)
                _, b, right, t = layer.get_charbox(j)
                h = max(v - y, t - b)
                # Keep timeline badges and superscripts fixed, even if the
                # text extractor reads them as part of the neighbouring line.
                dummy, first, second = ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
                if (-h * .2 <= x - right <= h and api.FPDFText_GetCharOrigin(layer, j, dummy, first)
                        and api.FPDFText_GetCharOrigin(layer, i, dummy, second)
                        and abs(first.value - second.value) <= .1 * h):
                    for key, glyph in ((ptr, c), (prior, char)):
                        if glyph.isdecimal() and key in objects:
                            objects[key] = (objects[key][0], False)
        previous = i, ptr, c


def _bounds(api, obj):
    coords = [ctypes.c_float() for _ in range(4)]
    if not api.FPDFPageObj_GetBounds(obj, *coords) or not all(math.isfinite(c.value) for c in coords):
        raise ValueError("invalid artwork bounds")
    return tuple(c.value for c in coords)


def _duplicates(api, objects, unindexed):
    # PDFium suppresses the Unicode of a second painting of the same word.
    # An outline and a fill can also have slightly different bounds. Group
    # only a unique same-font neighbour. Validate other empty runs by pixels.
    if not unindexed:
        return [], []
    targets = {}
    for obj, keep in objects.values():
        font = _pointer(api.FPDFTextObj_GetFont(obj))
        if font and not keep:
            targets.setdefault(font, []).append(_bounds(api, obj))
    copies, unknown = [], []
    budget = 1_000_000
    for obj in unindexed:
        box = _bounds(api, obj)
        nearby = targets.get(_pointer(api.FPDFTextObj_GetFont(obj)), ())
        budget -= len(nearby)
        if budget < 0:
            raise ValueError("oversized PDF text overlay")
        matches = sum(all(abs(a - b) <= 1.5 for a, b in zip(box, other, strict=True)) for other in nearby)
        (copies if matches == 1 else unknown).append(obj)
    return copies, unknown


def _shadow_groups(api, page, removed):
    """Some exporters paint a masked rectangle just before an outlined heading."""
    entries = [api.FPDFPage_GetObject(page, i) for i in range(api.FPDFPage_CountObjects(page))]
    for i, form in enumerate(entries):
        if (api.FPDFPageObj_GetType(form) != api.FPDF_PAGEOBJ_FORM or api.FPDFFormObj_CountObjects(form) != 1
                or api.FPDFPageObj_GetType(api.FPDFFormObj_GetObject(form, 0)) != api.FPDF_PAGEOBJ_PATH):
            continue
        shadow = left, b, r, t = _bounds(api, form)
        runs = []
        for obj in entries[i + 1:i + 33]:
            if _pointer(obj) not in removed:
                break
            x, y, u, v = _bounds(api, obj)
            if x < left - 5 or y < b - 5 or u > r + 5 or v > t + 5:
                break
            runs.append((x, y, u, v))
        if not runs:
            continue
        title = x, y, u, v = tuple(f(row[j] for row in runs) for j, f in enumerate((min, min, max, max)))
        if (r - left >= 20 and t - b >= 5 and abs((u - x) - (r - left)) <= 2 and abs((v - y) - (t - b)) <= 2
                and all(abs(a - b) <= 5 for a, b in zip(title, shadow, strict=True))):
            yield form, title, shadow


def _matches_ink(text, shadow):
    """Require the actual glyph silhouette, not merely a title-sized rectangle."""
    def mask(delta):
        red, green, blue = delta.split()
        return ImageChops.lighter(red, ImageChops.lighter(green, blue)).point(lambda c: 255 if c > 40 else 0)

    a = mask(text).resize(shadow.size, Image.Resampling.NEAREST)
    b = mask(shadow)
    both = ImageChops.darker(a, b).histogram()[255]
    either = ImageChops.lighter(a, b).histogram()[255]
    return 40 <= either < .7 * a.width * a.height and both >= .75 * either


def _without_shadows(api, page, removed, pixels, diff, render):
    if not hasattr(api, "FPDFPageObj_SetIsActive"):
        return pixels
    groups = list(_shadow_groups(api, page, removed))
    if not groups or len(groups) > 32:
        return pixels
    w, h = page.get_size()
    sx, sy = pixels.width / w, pixels.height / h

    def rect(box):
        left, b, r, t = box
        return int(left * sx) - 1, int((h - t) * sy) - 1, int(r * sx) + 2, int((h - b) * sy) + 2

    for form, _, _ in groups:
        if not api.FPDFPageObj_SetIsActive(form, False):
            return pixels
    # One extra render at most. Keep the original art if any difference is unexplained.
    clean = render()
    delta = ImageChops.difference(pixels, clean)
    for _, title, shadow in groups:
        if any(not (0 <= x < u <= w and 0 <= y < v <= h) for x, y, u, v in (title, shadow)):
            return pixels
        box = rect(shadow)
        if not _matches_ink(diff.crop(rect(title)), delta.crop(box)):
            return pixels
        delta.paste((0, 0, 0), box)
    return pixels if delta.getbbox() else clean


def prepare_page(api, page, layer, number, zoom=1.0):
    """Return a fresh RGB background, the character indices already painted on it and the number
    of texts left in the picture because a copy could not set them again faithfully.

    A page without any text to translate is a picture: its background alone, every index kept.
    """
    width, height = page.get_size()
    if (page.get_rotation() or not 1 <= min(width, height) <= max(width, height) <= 4000
            or page.get_bbox() != (0, 0, width, height)
            or not 0 <= layer.count_chars() <= 30_000):
        raise ValueError("unsupported artwork page")
    unindexed, fixed = [], set()
    objects = _objects(api, page, layer, unindexed, fixed)
    letters = []
    for i in range(layer.count_chars()):
        char = chr(api.FPDFText_GetUnicode(layer, i))
        if char.isspace() or char == "\x02":
            continue
        ptr = _pointer(api.FPDFText_GetTextObject(layer, i))
        if ptr not in objects:
            raise ValueError("unmapped artwork character")
        letters.append((i, ptr))
        if objects[ptr][1] or ptr in fixed:
            continue
        left, bottom, right, top = box = layer.get_charbox(i)
        if right <= 0 or left >= width or top <= 0 or bottom >= height:
            continue  # beyond the visible page, see below
        # A text a copy cannot set again as it is shown stays in the picture, untouched:
        # no glyph name, another angle, cut by the page edge or by a shaped clip.
        if (placed(api, layer, i) is None or char in ("\x00", "\ufffd", "\ufffe") or not char.isprintable()
                or not (0 <= left < right <= width and 0 <= bottom < top <= height)):
            fixed.add(ptr)
            continue
        try:
            pdf_plain_background._check_clip(api, objects[ptr][0], box)
        except ValueError:
            fixed.add(ptr)
    for ptr in fixed:
        objects[ptr] = (objects[ptr][0], True)
    copies, unknown = _duplicates(api, objects, unindexed)
    seen, protected, boxes = set(), set(), []
    for i, ptr in letters:
        seen.add(ptr)
        obj, keep = objects[ptr]
        if keep:
            protected.add(i)
            continue
        box = layer.get_charbox(i)
        left, bottom, right, top = box
        if right <= 0 or left >= width or top <= 0 or bottom >= height:
            # Printer's marks beyond the visible page: not shown, so neither kept nor translated.
            protected.add(i)
            continue
        boxes.append(box)
    if seen != set(objects):
        raise ValueError("unverified artwork text")
    scale = min(2, 2200 / max(width, height)) * zoom

    def render():
        with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False)) as bitmap:
            return bitmap.to_pil().convert("RGB")

    before = render()
    removed = [obj for obj, keep in objects.values() if not keep] + copies
    for obj in removed:
        if not api.FPDFTextObj_SetTextRenderMode(obj, api.FPDF_TEXTRENDERMODE_INVISIBLE):
            raise ValueError("cannot separate artwork from text")
    pixels = render()
    if unknown:
        # A run without readable characters. Over a text that was taken out it is its second
        # painting (a shadow): it goes too. Elsewhere it is part of the picture and stays.
        taken = [_bounds(api, obj) for obj in removed]
        shadows = [obj for obj in unknown if any(
            a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for a in (_bounds(api, obj),) for b in taken)]
        if len(taken) * len(unknown) > 1_000_000:
            raise ValueError("oversized PDF text overlay")
        for obj in shadows:
            if not api.FPDFTextObj_SetTextRenderMode(obj, api.FPDF_TEXTRENDERMODE_INVISIBLE):
                raise ValueError("cannot isolate empty PDF text")
        if shadows:
            removed = removed + shadows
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
    return _without_shadows(api, page, {_pointer(o) for o in removed}, pixels, diff, render), protected, len(fixed)
