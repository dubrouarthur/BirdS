"""Verify a freshly typeset, unsigned PDF. Only translated lines are text objects.

The compositor writes one text object per line, in plan order. Protected symbols
are graphics. Rectangles are in points from the top left of an unrotated page.
"""

from __future__ import annotations

import ctypes
import io
import math
import unicodedata
from contextlib import closing

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.canvas import pdf_text

_Box = tuple[float, float, float, float]
_TOLERANCE = 1.25  # Differences in glyph bounds, particularly accents and descenders.
_ACTIVE_KEYS = {"/AcroForm", "/A", "/AA", "/OpenAction", "/JS", "/JavaScript", "/XFA", "/Perms", "/DSS",
                "/ByteRange", "/SigFlags", "/DocMDP", "/AF", "/EmbeddedFiles", "/RichMediaContent", "/OCProperties"}
_ACTIONS = {"/GoTo", "/GoToR", "/GoToE", "/Launch", "/Thread", "/URI", "/Sound", "/Movie", "/Hide",
            "/Named", "/SubmitForm", "/ResetForm", "/ImportData", "/JavaScript", "/SetOCGState",
            "/Rendition", "/Trans", "/GoTo3DView", "/RichMediaExecute"}


_LINK_KEYS = {"/Type", "/Subtype", "/Rect", "/Border", "/BS", "/C", "/H", "/F", "/P", "/A", "/Dest", "/Contents",
              "/NM", "/M", "/QuadPoints", "/StructParent"}


def _destination(value):
    """A place in the same document: an explicit page view or a named destination."""
    value = value.get_object() if hasattr(value, "get_object") else value
    if isinstance(value, dict):
        value = value.get("/D")
        value = value.get_object() if hasattr(value, "get_object") else value
    if isinstance(value, (str, bytes)):
        return True
    return (isinstance(value, list) and 1 <= len(value) <= 6
            and all(isinstance(v, (int, float, str)) or v is None or type(v).__name__ in ("NullObject", "IndirectObject")
                    for v in value))


def _navigation(action):
    """Go to a page of this document or name a web address. Nothing is launched, sent or run."""
    action = action.get_object() if hasattr(action, "get_object") else action
    if not isinstance(action, dict) or action.keys() - {"/Type", "/S", "/D", "/URI", "/IsMap", "/NewWindow"}:
        return False
    if action.get("/S") == "/GoTo":
        return "/URI" not in action and "/D" in action and _destination(action["/D"])
    target = action.get("/URI")
    return (action.get("/S") == "/URI" and "/D" not in action and isinstance(target, (str, bytes))
            and len(target) <= 2048
            and (text := str(target if isinstance(target, str) else target.decode("latin-1"))).lower().startswith(
                ("http://", "https://", "mailto:"))
            and text.isprintable() and " " not in text)


def _link(obj):
    """A plain link rectangle. Its target is neither opened nor carried into a copy."""
    obj = obj.get_object() if hasattr(obj, "get_object") else obj
    if (not isinstance(obj, dict) or obj.get("/Subtype") != "/Link" or obj.keys() - _LINK_KEYS
            or not isinstance(obj.get("/F", 0), int)):
        return False  # anything beyond a rectangle and its target, such as a disguised action
    if "/A" in obj:
        return "/Dest" not in obj and _navigation(obj["/A"])
    return "/Dest" in obj and _destination(obj["/Dest"])


def harmless(obj):
    """Keys of one source dictionary that only navigate or describe (links, bookmarks, the opening
    view, an empty form, alternative text). "" marks a dictionary that is itself such an object.

    Rebuilt copies are made of pixels and newly typeset text: these objects are read to be told
    apart from active content, then left behind. Scripts, launch or submit actions, real form
    fields, embedded files, layers and signatures are never in this set.
    """
    fine = set()
    if "/OpenAction" in obj:
        first = obj["/OpenAction"]
        first = first.get_object() if hasattr(first, "get_object") else first
        if _destination(first) if isinstance(first, list) else (_navigation(first) and first.get("/S") == "/GoTo"):
            fine.add("/OpenAction")
    if "/AcroForm" in obj:
        form = obj["/AcroForm"]
        form = form.get_object() if hasattr(form, "get_object") else form
        if (isinstance(form, dict) and not form.get("/Fields")
                and not form.keys() - {"/Fields", "/DA", "/DR", "/NeedAppearances", "/Q"}):
            fine.add("/AcroForm")
    if "/A" in obj and _navigation(obj["/A"]):
        fine.add("/A")
    if "/Annots" in obj:
        annots = obj["/Annots"]
        annots = annots.get_object() if hasattr(annots, "get_object") else annots
        if isinstance(annots, list) and len(annots) <= 256 and all(_link(a) for a in annots):
            fine.add("/Annots")
    if "/Alt" in obj and isinstance(obj["/Alt"], (str, bytes)) and len(obj["/Alt"]) <= 2000:
        fine.add("/Alt")
    if _link(obj) or (obj.get("/S") in ("/GoTo", "/URI") and _navigation(obj)):
        fine.add("")
    return fine


def _action(value):
    """An action that is not plain navigation: a script, a launch, a remote or local file, a form submission."""
    value = value.get_object() if hasattr(value, "get_object") else value
    return (isinstance(value, dict) and (value.get("/S") in _ACTIONS or value.keys() & {"/JS", "/Next", "/F", "/Win"})
            and not _navigation(value))


def active(data):
    """Whether a source PDF carries scripts, launch, remote or submit actions, or embedded files,
    anywhere in its object graph (bookmarks and name trees included)."""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject

    try:
        reader = PdfReader(io.BytesIO(data))
        todo, seen = [reader.trailer.get("/Root")], set()
        for _ in range(200_000):
            if not todo:
                return False
            obj = todo.pop()
            if isinstance(obj, IndirectObject):
                if (obj.idnum, obj.generation) in seen:
                    continue
                seen.add((obj.idnum, obj.generation))
                obj = obj.get_object()
            if isinstance(obj, dict):
                fine = harmless(obj)
                if (obj.keys() & {"/JS", "/JavaScript", "/AA", "/XFA", "/EmbeddedFiles", "/AF", "/EF", "/RichMediaContent"}
                        or obj.get("/Type") == "/EmbeddedFile"
                        or any(key in obj and key not in fine and (key == "/OpenAction" or _action(obj[key]))
                               for key in ("/A", "/OpenAction", "/PA"))
                        or (obj.get("/S") in _ACTIONS and "" not in fine)):
                    return True
                todo.extend(v for v in obj.values() if isinstance(v, (IndirectObject, list, dict)))
            elif isinstance(obj, list):
                todo.extend(v for v in obj if isinstance(v, (IndirectObject, list, dict)))
        return True  # too large to clear
    except Exception:  # noqa: BLE001 - an unreadable structure is judged by the stricter paths
        return False


def _passive(reader):
    """Examine even orphaned objects copied into the writer's cross-reference table."""
    from pypdf.generic import IndirectObject

    if "/Prev" in reader.trailer or sum(map(len, reader.xref.values())) + len(reader.xref_objStm) > 50_000:
        raise ValueError("unexpected PDF history or complexity")
    refs = [IndirectObject(i, generation, reader) for generation, entries in reader.xref.items()
            for i, offset in entries.items() if i and offset and generation != 65535]
    refs.extend(IndirectObject(i, 0, reader) for i in reader.xref_objStm)
    for ref in [reader.trailer, *refs]:
        pending = [ref.get_object()]
        while pending:
            obj = pending.pop()
            if isinstance(obj, dict):
                if (_ACTIVE_KEYS.intersection(obj)
                        or ("/Type" in obj and obj["/Type"] in ("/Action", "/Sig", "/DocTimeStamp", "/EmbeddedFile"))
                        or ("/Subtype" in obj and obj["/Subtype"] == "/Widget")
                        or ("/FT" in obj and obj["/FT"] == "/Sig")
                        or ("/S" in obj and isinstance(obj["/S"], str) and obj["/S"] in _ACTIONS)):
                    raise ValueError("signature, form or action in translated PDF")
                pending.extend(x for x in obj.values() if isinstance(x, (list, dict)))
            elif isinstance(obj, list):
                pending.extend(x for x in obj if isinstance(x, (list, dict)))


def _page_size(original, copy, page):
    if original.rotation or copy.rotation or original.user_unit != 1 or copy.user_unit != 1:
        raise ValueError("unexpected PDF page transform")
    for name in ("mediabox", "cropbox"):
        before, after = getattr(original, name), getattr(copy, name)
        if not all(math.isclose(float(a), float(b), abs_tol=.01) for a, b in zip(before, after, strict=True)):
            raise ValueError("changed PDF page dimensions")
    width, height = page.get_size()
    if not (1 <= width <= 4000 and 1 <= height <= 4000 and page.get_bbox() == (0, 0, width, height)):
        raise ValueError("unsupported PDF page geometry")
    return width, height


def _normal(text):
    if not isinstance(text, str) or "\ufffd" in text:
        raise ValueError("unreadable PDF text")
    # PDFium represents some discretionary line-end hyphens as U+0002.
    return " ".join(unicodedata.normalize("NFC", text.replace("\x02", "-").replace("\xad", "-")).split())


def _lines(api, page, layer, height):
    count = api.FPDFPage_CountObjects(page)
    if not 0 <= count <= 6000 or not 0 <= layer.count_chars() <= 30_000:
        raise ValueError("invalid or oversized output page")
    for i in range(count):
        obj = api.FPDFPage_GetObject(page, i)
        kind = api.FPDFPageObj_GetType(obj)
        if kind in (api.FPDF_PAGEOBJ_PATH, api.FPDF_PAGEOBJ_IMAGE):
            continue
        if kind != api.FPDF_PAGEOBJ_TEXT or api.FPDFTextObj_GetTextRenderMode(obj) != 0:
            raise ValueError("unsupported or hidden PDF object")
        n = api.FPDFTextObj_GetText(obj, layer, None, 0)
        if not 2 < n <= 16_386 or n % 2:
            raise ValueError("invalid PDF text line")
        buf = (api.FPDF_WCHAR * (n // 2))()
        coords = [ctypes.c_float() for _ in range(4)]
        if api.FPDFTextObj_GetText(obj, layer, buf, n) != n or not api.FPDFPageObj_GetBounds(obj, *coords):
            raise ValueError("cannot read PDF text line")
        text = _normal(bytes(buf)[:-2].decode("utf-16-le"))
        left, bottom, right, top = (v.value for v in coords)
        if not text or not (left < right and bottom < top):
            raise ValueError("empty PDF text line")
        yield obj, text, (left, height - top, right, height - bottom)


def _check_lines(lines, plan, width, height):
    # Read in stream order, independently of column positions. A line break
    # may replace a space. Never strip spaces inside a line or reorder words.
    used = []
    for value, box, *turned in plan:
        target = _normal(value)
        x0, y0, x1, y1 = box
        if not target or not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError("invalid PDF target")
        offset = 0
        # Lines of a quarter-turned caption follow one another from left to right.
        vertical = bool(turned and turned[0])
        last = x0 if vertical else y0
        while offset < len(target):
            line = next(lines, None)
            if line is None or not target.startswith(line[1], offset):
                raise ValueError("missing, changed or reordered PDF text")
            obj, text, bounds = line
            left, top, right, bottom = bounds
            if not (left >= x0 - _TOLERANCE and top >= y0 - _TOLERANCE
                    and right <= x1 + _TOLERANCE and bottom <= y1 + _TOLERANCE
                    and (left if vertical else top) >= last - _TOLERANCE):
                raise ValueError("overlapping PDF lines or text outside its target")
            last = right if vertical else bottom
            used.append((obj, bounds))
            offset += len(text)
            if target.startswith(" ", offset):
                offset += 1
    if next(lines, None) is not None:
        raise ValueError("unexpected residual PDF text")
    return used


def _blank(data, index):
    """Whether a page of the source shows nothing at all: only then may its copy be blank."""
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(data) as document, closing(document[index]) as page:
        width, height = page.get_size()
        scale = min(1.5, 2048 / max(width, height))
        with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False)) as bitmap:
            return all(lo == 255 for lo, _ in bitmap.to_pil().convert("RGB").getextrema())


def _visible(api, page, lines, width, height, blank=lambda: False):
    from PIL import ImageChops

    scale = min(1.5, 2048 / max(width, height))

    def pixels():
        with closing(page.render(scale=scale, may_draw_forms=False, draw_annots=False)) as bitmap:
            return bitmap.to_pil().copy()

    # The second render hides only text in the disposable in-memory document.
    # This rejects a blank or occluded line even on a textured background.
    shown = pixels()
    if not lines:
        if all(lo == 255 for lo, _ in shown.getextrema()) and not blank():
            raise ValueError("empty PDF page")
        return
    for obj, _ in lines:
        if not api.FPDFTextObj_SetTextRenderMode(obj, api.FPDF_TEXTRENDERMODE_INVISIBLE):
            raise ValueError("cannot isolate PDF text")
    difference = ImageChops.difference(shown, pixels())
    sx, sy = shown.width / width, shown.height / height
    for _, (left, top, right, bottom) in lines:
        region = (math.floor(left * sx), math.floor(top * sy), math.ceil(right * sx), math.ceil(bottom * sy))
        if difference.crop(region).getbbox() is None:
            raise ValueError("PDF text not visible in rendering")


def verify(data: bytes, result: bytes, plans: list[list[tuple]]) -> None:
    """Reject the entire derivative if any page fails. Never write to the source or emit its text."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as api
    from pypdf import PdfReader

    try:
        limits = ((data, MAX_ATTACHMENT_BYTES), (result, 12_000_000))
        if not 1 <= len(plans) <= 64 or any(
            not isinstance(b, bytes) or len(b) > limit or not b.startswith(b"%PDF-") for b, limit in limits
        ):
            raise ValueError("invalid or oversized PDF")
        source = PdfReader(io.BytesIO(data), strict=True)
        output = PdfReader(io.BytesIO(result), strict=True)
        if source.is_encrypted or output.is_encrypted or not len(source.pages) == len(output.pages) == len(plans):
            raise ValueError("encrypted PDF or changed page count")
        _passive(output)
        with pdf_text._LOCK, pdfium.PdfDocument(result) as document:
            if len(document) != len(plans) or api.FPDF_GetSignatureCount(document):
                raise ValueError("invalid or signed PDF copy")
            for i, plan in enumerate(plans):
                with closing(document[i]) as page:
                    if api.FPDFPage_GetAnnotCount(page):
                        raise ValueError("unexpected PDF annotation")
                    width, height = _page_size(source.pages[i], output.pages[i], page)
                    with closing(page.get_textpage()) as layer:
                        lines = _check_lines(_lines(api, page, layer, height), plan, width, height)
                    _visible(api, page, lines, width, height, lambda i=i: _blank(data, i))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("malformed PDF or unsupported rendering") from exc
