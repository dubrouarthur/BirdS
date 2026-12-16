"""One object model of a real office file for the model: a faithful, readable map of a .docx, .pptx or .xlsx with
an id on everything it may change, edit operations addressed by those ids, validated, applied in place so the file
keeps its own styles, layouts and formulas (docs/CANVAS.md § 21), and a change report the HARNESS builds by opening
the result again.

    outline(data, name, start=0, limit=MAX_LINES)  ->  {"kind", "text", "items", "lines", "next"}
    apply(data, name, ops)                         ->  (new bytes | None, log)
    report(before, after, name, log)               ->  {"applied", "refused", "changes", "preserved", ...}

What the map shows (live 11/12/2026: the text reader gave 468 characters for a 6-slide deck, no table, no notes,
no group, and the model rebuilt a new file from them):

- .pptx: the deck line (size, layouts, theme colours), each slide with its layout, every shape in drawing order
  (titles and placeholders, text boxes, tables IN PLACE row by row, pictures with their alt text, charts, groups
  with their members), the speaker notes;
- .docx: the body in its true order (paragraphs with their style and list marker, tables in place, page breaks,
  pictures), then the headers and footers of each section;
- .xlsx: each sheet with its range, merged cells, number formats and charts, its rows with formulas in A1 next to
  their cached value, and the workbook's defined names.

Ids, stable for a given file (they always name the file AS READ, whatever is inserted or deleted meanwhile):

- .docx: ``p<n>`` a body paragraph (n counts body paragraphs from 1), ``t<k>`` a table, ``t<k>.r<i>`` a row,
  ``t<k>.r<i>.c<j>`` a cell, ``hdr<s>.p<n>`` / ``ftr<s>.p<n>`` a header / footer paragraph of section s.
  Insert ``.first`` or ``.even`` for first or even pages, then ``.t<k>`` for a paragraph in a header/footer table
  (e.g. ``hdr1.even.t1.p2``);
- .pptx: ``s<k>`` a slide, ``s<k>.<shape id>`` a shape (PowerPoint's own id, also inside a group),
  ``s<k>.<shape id>.r<i>.c<j>`` a table cell, ``s<k>.notes``;
- .xlsx: ``<sheet>!<A1>`` a cell, ``<sheet>!<A1>:<B9>`` a range, ``<sheet>!`` the sheet.

Operations (``OP_SCHEMA``): set_text, set_value (a cell, or a range filled down from a formula), insert_after,
delete, replace_text (everywhere or under an id, run by run: the formatting stays), add_slide, move_slide, add_rows,
set_theme, add_chart, insert_chart, add_sheet, set_format, format_text (bold / italic / alignment of a paragraph or a shape). An unknown id or a wrong operation is refused by name, never guessed; the result must open
again or nothing is returned. Pure, no network: the reading side of a file the person attached, and the writing
side of the model's operations, in the harness (never code the model wrote: that is officecode.py)."""

from __future__ import annotations

import copy
import difflib
import hashlib
import io
import re
import sys
import zipfile

from birds.canvas import excel_charts, office_chart_insert, tokens

MAX_ITEMS = 6000  # items of one file kept in memory (a 5 000-row sheet is read by pages, never whole in a prompt)
MAX_LINES = 400  # lines of one page of the map
MAX_PAGE_CHARS = 16_000  # and its characters (about 5 000 tokens: one page fits a 32 k context with room to work)
MAX_TEXT = 4000
MAX_ROWS = 200  # rows one add_rows may add
MAX_FILL = 5000  # cells one range set_value may fill
ZIP_MAX_BYTES = 50_000_000
ZIP_MAX_RATIO = 100
_SHEET = r"(?P<sheet>'(?:[^']|''){1,31}'|[^!]{1,31})!"  # quote marks and doubled apostrophes do not count
CELL_RE = re.compile(r"^" + _SHEET + r"(?P<cell>[A-Z]{1,3}[1-9][0-9]{0,6})$")
RANGE_RE = re.compile(r"^" + _SHEET + r"(?P<a>[A-Z]{1,3}[1-9][0-9]{0,6}):(?P<b>[A-Z]{1,3}[1-9][0-9]{0,6})$")
HEX_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")
THEME_SLOTS = ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
               "hlink", "folHlink")  # fmt: skip
OPS = ("set_text", "set_value", "insert_after", "insert_image", "delete", "replace_text", "add_slide", "add_rows", "set_theme",
       "add_chart", "insert_chart", "add_sheet", "set_format", "move_slide", "format_text")  # fmt: skip
ALIGNS = ("left", "center", "right", "justify")
LOOKS = tokens.BASES
MAX_FORMAT = 60
# an Excel number format as the file stores it: « 0.0% », « #,##0 € », « 0.00 », « dd/mm/yyyy »
FORMAT_RE = re.compile(r"""^(?=.*[0#?@dmyhsDMYHS])[0-9#?.,% €$£¥"'+()/:;\[\]A-Za-z_*@\\ -]{1,60}$""")
_FORMAT_NAMES = {"general": "General", "standard": "General", "percent": "0.0%", "pourcentage": "0.0%", "%": "0.0%",
                 "euro": "#,##0.00 €", "euros": "#,##0.00 €", "€": "#,##0.00 €", "integer": "#,##0", "entier": "#,##0",
                 "text": "@", "texte": "@", "date": "dd/mm/yyyy"}  # fmt: skip
_CELL_VALUE = {"type": ["string", "number", "boolean", "null"]}
OP_SCHEMA = {
    "type": "array", "minItems": 1, "maxItems": 200,
    "items": {"type": "object", "additionalProperties": False, "required": ["op"],
              "properties": {
                  "op": {"enum": list(OPS)},
                  "id": {"type": "string", "maxLength": 80},
                  "text": {"type": "string", "maxLength": MAX_TEXT},
                  "image": {"type": "string", "minLength": 1, "maxLength": 80},
                  "value": _CELL_VALUE,
                  "find": {"type": "string", "minLength": 1, "maxLength": 400},
                  "replace": {"type": "string", "maxLength": MAX_TEXT},
                  "style": {"type": "string", "maxLength": 80},
                  "layout": {"type": "string", "maxLength": 80},
                  "title": {"type": "string", "maxLength": 300},
                  "bullets": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 600}},
                  "notes": {"type": "string", "maxLength": MAX_TEXT},
                  "rows": {"type": "array", "minItems": 1, "maxItems": MAX_ROWS,
                           "items": {"type": "array", "maxItems": 60, "items": _CELL_VALUE}},
                  "colors": {"type": "object", "additionalProperties": {"type": "string", "maxLength": 7}},
                  "background": {"type": "string", "maxLength": 7},
                  "chart": {"enum": list(excel_charts.KINDS)},
                  "kind": {"enum": list(office_chart_insert.KINDS)},
                  "table": {"type": "string", "maxLength": 80},
                  "columns": {"type": "array", "minItems": 2, "maxItems": 5,
                              "items": {"type": "integer", "minimum": 1, "maximum": 60}},
                  "first_row": {"type": "integer", "minimum": 2, "maximum": 9999},
                  "last_row": {"type": "integer", "minimum": 2, "maximum": 9999},
                  "categories": {"type": "string", "maxLength": 80},
                  "values": {"type": "string", "maxLength": 240},
                  "format": {"type": "string", "minLength": 1, "maxLength": MAX_FORMAT},
                  "position": {"type": "integer", "minimum": 1, "maximum": 999},
                  "bold": {"type": "boolean"}, "italic": {"type": "boolean"},
                  "font": {"type": "string", "minLength": 1, "maxLength": 80},
                  "align": {"enum": list(ALIGNS)},
                  "theme": {"enum": list(LOOKS)}}},
}  # fmt: skip
# what each operation needs besides « op » (checked by check_ops, said by name in the refusal)
_NEEDS = {"set_text": ("id", "text"), "set_value": ("id", "value"), "insert_after": ("id", "text"), "delete": ("id",),
          "insert_image": ("id", "image"), "replace_text": ("find", "replace"), "add_slide": ("title",), "add_rows": ("id", "rows"),
          "set_theme": (), "add_chart": ("id", "values"), "add_sheet": ("id",),
          "insert_chart": ("id", "kind"),
          "set_format": ("id", "format"), "move_slide": ("id", "position"), "format_text": ("id",)}  # fmt: skip


def kind_of(name: str) -> str | None:
    ext = (name or "").lower().rsplit(".", 1)[-1]
    return ext if ext in ("docx", "pptx", "xlsx") else None


def _short(text: str, n: int = 160) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def check_zip(data: bytes) -> None:
    """An office file is a zip: refused before any parser opens it when it unpacks to too much (the same limits as
    read_file's, birds/harness/tools/files.py). Raises ValueError."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        raise ValueError("not a real Office file (BadZipFile)") from None
    total = sum(i.file_size for i in infos)
    packed = max(1, sum(i.compress_size for i in infos))
    if total > ZIP_MAX_BYTES or (total > 2_000_000 and total / packed > ZIP_MAX_RATIO):
        raise ValueError("file too large once decompressed")


# ------------------------------------------------------------------ reading: .docx


def _docx_body(d):
    """The body's blocks in their true order: ("p", n, Paragraph) and ("t", k, Table)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    n = k = 0
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            n += 1
            yield "p", n, Paragraph(child, d)
        elif tag == "tbl":
            k += 1
            yield "t", k, Table(child, d)


def _docx_marker(p, style: str) -> str:
    style = style or ""
    if style.startswith("List Bullet"):
        return "• "
    if style.startswith("List Number"):
        return "1. "
    ppr = p._p.pPr
    return "- " if ppr is not None and ppr.numPr is not None else ""


_BULLET_ECHO = re.compile(r"^\s*[•◦▪‣·*–-]\s+")
_NUMBER_ECHO = re.compile(r"^\s*\d{1,3}[.)]\s+")


def _docx_without_marker(p, old: str, value: str) -> str:
    """The map shows a list paragraph with its bullet or number (« • Ouverture… »): that mark is Word's own, drawn by
    the list style. A model that echoes it in set_text would print it twice (audit 16/12/2026: every list of a
    translated report read « • • … »). Only when the paragraph is a list and its own text did not start that way."""
    try:
        style = p.style.name if p.style is not None else ""
    except Exception:  # noqa: BLE001 - a style the file does not define: no list mark to expect
        style = ""
    marker = _docx_marker(p, style)
    for echo, marks in ((_BULLET_ECHO, ("• ", "- ")), (_NUMBER_ECHO, ("1. ", "- "))):
        if marker in marks and echo.match(value) and not echo.match(old):
            return echo.sub("", value, count=1)
    return value


def _docx_pictures(p, *, charts=None) -> list[str]:
    """By default guard every drawing against plain-text overwrite. Distinguish charts for the readable map."""
    out = []
    for el in p._p.iter():
        if el.tag.endswith("}docPr") and any(x.tag.endswith("}drawing") for x in el.iterancestors()):
            if charts is not None:
                is_chart = any(x.tag.endswith("}chart") for x in el.getparent().iter())
                if is_chart != charts:
                    continue
            out.append(el.get("descr") or el.get("name") or "")
    return out


def _has_page_break(p) -> bool:
    return any(el.tag.endswith("}br") and (el.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                                                  "type") == "page") for el in p._p.iter())  # fmt: skip


_ALIGN_NAMES = {"CENTER": "center", "RIGHT": "right", "JUSTIFY": "justify", "DISTRIBUTE": "justify",
                "LEFT": "left"}  # fmt: skip


def _docx_look(p, style_alignment) -> str:
    """The paragraph's own look as the map shows it and the report compares (« centered, bold »): its alignment when
    it is not the default, bold / italic when every run that holds text is. '' for a plain paragraph."""
    out = []
    a = p.paragraph_format.alignment
    if a is None:
        a = style_alignment
    name = _ALIGN_NAMES.get(str(a).split(".")[-1].split(" ")[0]) if a is not None else None
    if name and name != "left":
        out.append("centered" if name == "center" else f"aligned {name}")
    runs = [r for r in p.runs if r.text.strip()]
    for attr in ("bold", "italic"):
        if runs and all(getattr(r, attr) for r in runs):
            out.append(attr)
    return ", ".join(out)


def _docx_heads(d):
    """Each header/footer part once. Reading an inherited header's paragraphs could create a new part."""
    seen = set()
    for i, sec in enumerate(d.sections, 1):
        for suffix, hdr, ftr in (("", sec.header, sec.footer),
                                 (".first", sec.first_page_header, sec.first_page_footer),
                                 (".even", sec.even_page_header, sec.even_page_footer)):
            for tag, part in (("hdr", hdr), ("ftr", ftr)):
                if part.is_linked_to_previous or part._element in seen:
                    continue
                seen.add(part._element)
                yield f"{tag}{i}{suffix}", part


def _docx_head_paragraphs(d):
    """Keep hdr1.p1 / ftr1.p1 stable. Table paragraphs (hdr1.even.t1.p2) count actual XML paragraphs,
    so a merged cell has a single address."""
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    for prefix, part in _docx_heads(d):
        for n, p in enumerate(part.paragraphs, 1):
            yield f"{prefix}.p{n}", p
        for k, table in enumerate(part.tables, 1):
            for n, el in enumerate(table._tbl.iter(qn("w:p")), 1):
                yield f"{prefix}.t{k}.p{n}", Paragraph(el, part)


def _docx_items(data: bytes) -> list[dict]:
    from docx import Document

    d = Document(io.BytesIO(data))
    items: list[dict] = []
    # python-docx resolves p.style through the document's style catalogue.
    # Cache only the inherited values, only for this read of this file.
    styles = {}
    for what, n, obj in _docx_body(d):
        if what == "p":
            key = obj._p.style
            if key not in styles:
                style = obj.style
                styles[key] = (style.name, style.paragraph_format.alignment) if style is not None else ("", None)
            name, alignment = styles[key]
            pics = _docx_pictures(obj, charts=False)
            items.append({"id": f"p{n}", "type": "paragraph", "style": name,
                          "text": obj.text, "marker": _docx_marker(obj, name), "pictures": pics,
                          "charts": _docx_pictures(obj, charts=True),
                          "page_break": _has_page_break(obj), "look": _docx_look(obj, alignment)})  # fmt: skip
        else:
            rows = list(obj.rows)
            style = obj.style.name if obj.style is not None else ""
            items.append({"id": f"t{n}", "type": "table", "style": style, "text": "",
                          "rows": len(rows), "cols": len(obj.columns)})  # fmt: skip
            for i, row in enumerate(rows, 1):
                cells = [c.text for c in row.cells]
                items.append({"id": f"t{n}.r{i}", "type": "row", "text": " | ".join(cells), "cells": cells})
    for oid, p in _docx_head_paragraphs(d):
        if p.text.strip():
            items.append({"id": oid, "type": "header" if oid.startswith("hdr") else "footer", "text": p.text})
    return items


# ------------------------------------------------------------------ reading: .pptx


def _walk(shapes):
    """Every shape in drawing order, the members of a group after it (depth first): (shape, depth)."""
    stack = [(sh, 0) for sh in reversed(list(shapes))]
    while stack:
        sh, depth = stack.pop()
        yield sh, depth
        if sh.shape_type is not None and "GROUP" in str(sh.shape_type):
            stack.extend((x, depth + 1) for x in reversed(list(sh.shapes)))


_TITLES = ("title", "center_title", "vertical_title")


def _ph(shape) -> str:
    """A placeholder's kind in lower case: « title », « center_title », « subtitle », « body », « object »…"""
    return str(shape.placeholder_format.type).split(".")[-1].split(" ")[0].lower()


def _alt(sh) -> str:
    try:
        return sh._element._nvXxPr.cNvPr.get("descr") or ""
    except AttributeError:
        return ""


def _theme_of(theme_xml: bytes | None) -> dict:
    """{"name", "colors": {slot: RRGGBB}} of a theme part (pptx, docx and xlsx share the format)."""
    if not theme_xml:
        return {}
    from lxml import etree

    try:
        root = etree.fromstring(theme_xml)
    except etree.XMLSyntaxError:
        return {}
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    colors = {}
    scheme = root.find(f".//{a}clrScheme")
    for slot in THEME_SLOTS if scheme is not None else ():
        el = scheme.find(f"{a}{slot}")
        child = el[0] if el is not None and len(el) else None
        if child is not None:
            colors[slot] = (child.get("val") if child.tag.endswith("srgbClr") else child.get("lastClr") or "").upper()
    return {"name": root.get("name") or "", "colors": colors}


def _pptx_theme_part(prs):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    try:
        return prs.slide_master.part.part_related_by(RT.THEME)
    except KeyError:
        return None


def _master_bg(prs) -> str:
    """The first master's background when it is a plain colour (RRGGBB), else ''."""
    try:
        fill = prs.slide_master.background.fill
        return str(fill.fore_color.rgb) if fill.type is not None and "SOLID" in str(fill.type) else ""
    except Exception:  # noqa: BLE001 - a theme colour, a picture, a gradient: not a plain colour
        return ""


def _frame_look(tf) -> str:
    """A shape's text look as the map shows it (« centered, bold »): what every paragraph / run holding text shares,
    set on the shape itself (what the layout gives is not listed)."""
    paras = [p for p in tf.paragraphs if p.text.strip()]
    out = []
    aligns = {str(p.alignment).split(".")[-1].split(" ")[0] if p.alignment is not None else "" for p in paras}
    name = _ALIGN_NAMES.get(next(iter(aligns))) if len(aligns) == 1 else None
    if name and name != "left":
        out.append("centered" if name == "center" else f"aligned {name}")
    runs = [r for p in paras for r in p.runs if r.text.strip()]
    faces = {r.font.name for r in runs}
    if len(faces) == 1 and (face := faces.pop()):
        out.append(face)
    for attr in ("bold", "italic"):
        if runs and all(getattr(r.font, attr) for r in runs):
            out.append(attr)
    return ", ".join(out)


def _pptx_items(data: bytes, slide: int | None = None) -> list[dict]:
    from pptx import Presentation

    from birds.canvas.pptx_style import background

    prs = Presentation(io.BytesIO(data))
    items: list[dict] = []
    points = None
    if slide is not None:
        if type(slide) is not int or not 1 <= slide <= len(prs.slides):
            raise ValueError(f"slide must be a whole number from 1 to {len(prs.slides)}")
        # Do not scan unrelated slides for a palette, or renumber the requested slide to 1.
        selected = [(slide, prs.slides[slide - 1])]
    else:
        part = _pptx_theme_part(prs)
        theme = _theme_of(part.blob if part is not None else None)
        items.append({
            "id": "deck", "type": "deck", "text": "", "slides": len(prs.slides),
            "size": f"{prs.slide_width / 914400:.2f} × {prs.slide_height / 914400:.2f} in",
            "layouts": [lay.name for lay in prs.slide_layouts], "masters": len(prs.slide_masters), "theme": theme,
            "background": _master_bg(prs), "look": bird_look(prs)})
        selected = enumerate(prs.slides, 1)
    for k, s in selected:
        color = background(s, prs.slide_width, prs.slide_height)
        items.append({"id": f"s{k}", "type": "slide", "layout": s.slide_layout.name, "text": "",
                      "look": f"#{color}" if color else ""})
        for sh, depth in _walk(s.shapes):
            base = {"id": f"s{k}.{sh.shape_id}", "name": sh.name, "depth": depth}
            stype = str(sh.shape_type or "")
            if getattr(sh, "has_table", False) and sh.has_table:
                items.append({**base, "type": "table", "text": "", "rows": len(sh.table.rows),
                              "cols": len(sh.table.columns)})  # fmt: skip
                for i, row in enumerate(sh.table.rows, 1):
                    cells = [c.text for c in row.cells]
                    look = dict.fromkeys(_frame_look(c.text_frame) for c in row.cells if c.text.strip())
                    items.append({"id": f"{base['id']}.r{i}", "type": "row", "text": " | ".join(cells),
                                  "look": ", ".join(filter(None, look)), "cells": cells, "depth": depth + 1})  # fmt: skip
            elif "GROUP" in stype:
                items.append({**base, "type": "group", "text": "", "members": len(list(sh.shapes))})
            elif "PICTURE" in stype:
                items.append({**base, "type": "picture", "text": "", "alt": _alt(sh)})
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                ch = sh.chart
                title = ch.chart_title.text_frame.text if ch.has_title and ch.chart_title.has_text_frame else ""
                if points is None:
                    from birds.canvas import pptx_charts

                    points = pptx_charts.values(data, slide)
                items.append({**base, "type": "chart", "text": title, "points": points.get(base["id"], {})})
            elif sh.has_text_frame:
                ph = _ph(sh) if sh.is_placeholder else ""
                kind = "title" if ph in _TITLES else "text"
                items.append({**base, "type": kind, "text": sh.text_frame.text, "placeholder": ph,
                              "look": _frame_look(sh.text_frame)})  # fmt: skip
            else:
                items.append({**base, "type": "shape", "text": ""})
        # always listed, even empty: « écris dans les notes » needs an id to write to (live 10/12/2026)
        notes = s.notes_slide.notes_text_frame.text if s.has_notes_slide and s.notes_slide.notes_text_frame else ""
        items.append({"id": f"s{k}.notes", "type": "notes", "text": notes})
    return items


# ------------------------------------------------------------------ reading: .xlsx


def _engine(wb):
    """Bird's own formula engine over an openpyxl workbook (birds/harness/workbook/formula.py: bounded, no eval), or
    False when the workbook cannot be read by it. A formula openpyxl wrote has no cached value: without this the map,
    the report and the model saw « =SUM(Ventes!B3:B14) » and never the number it gives."""
    try:
        from birds.harness.workbook import formula as F
        from birds.harness.workbook.model import MAX_SHEETS, book_from_openpyxl

        if wb.epoch.year == 1904 or len(wb.worksheets) > MAX_SHEETS:
            return False  # an unsupported date system or missing sheets can change the answers
        return F.Engine(book_from_openpyxl(wb, "book.xlsx"), max_seconds=1.5)
    except Exception:  # noqa: BLE001 - the values are a comfort: the formulas alone still read
        return False


def _value_text(v) -> str | None:
    """A computed value as the map and the report write it: « 172450 », « 0.29 », « #DIV/0! », « Nord »."""
    from birds.harness.workbook import values as V

    if v is None:
        return None
    if isinstance(v, V.XLError):
        return str(v.code) if hasattr(v, "code") else str(v)
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else f"{v:.4g}" if abs(v) < 1 else f"{v:.2f}"
    return _short(str(v), 40)


def _formulas_of(wb) -> dict:
    return {(ws.title, c.row, c.column): c.value for ws in wb.worksheets for c in ws._cells.values()
            if c.data_type == "f" and isinstance(c.value, str)}  # fmt: skip


def _ratio_issue(ws, row: int, col: int, formula: str, sheets: dict) -> tuple[str, bool] | None:
    """Direct percentage arithmetic only. A conditional, a range or a template can intentionally use blanks."""
    from openpyxl.utils import get_column_letter

    from birds.harness.workbook import formula as F
    from birds.harness.workbook.refs import quote_sheet

    if "%" not in (ws.cell(row, col).number_format or ""):
        return None
    try:
        node = F.parse(formula)
    except (ValueError, RecursionError, ArithmeticError):
        return None
    if node[:2] == ("bin", "-") and node[3] == ("n", 1.0):
        node = node[2]
    if node[:2] != ("bin", "/"):
        return None
    left, right = node[2:]
    refs = [*left[2:], right] if left[:2] == ("bin", "-") else [left, right]
    blanks = []
    simple = True  # only warn on blanks in simple arithmetic, but check every direct reference
    for ref in refs:
        if ref[0] != "ref" or ref[2:4] != ref[4:6]:
            simple = False
            continue
        source = sheets.get(ref[1].lower()) if ref[1] is not None else ws
        if source is None:
            return f"percentage references missing worksheet {quote_sheet(ref[1])}", True
        r, c = ref[2:4]
        if source is ws and (row, col) == (r, c):
            return "circular reference to its own cell", True
        cell = source._cells.get((r, c))
        if cell is None or cell.value is None:
            address = f"{get_column_letter(c)}{r}"
            if address in source.merged_cells:
                simple = False
                continue
            blanks.append(address if source is ws else f"{quote_sheet(source.title)}!{address}")
    if simple and blanks and len(blanks) < len(refs):
        return f"percentage references empty {blanks[0]}", False
    return None


def _ratio_checks(wb, written: dict) -> list[tuple[str, str, bool]]:
    """Review the final batch independently of cache support and of the small values preview.

    Only blanks may be intentional on retry. Do not let a full list of those hide a broken reference.
    """
    from openpyxl.utils import get_column_letter

    sheets = {ws.title.lower(): ws for ws in wb.worksheets}
    broken, blanks = [], []
    for (sheet, row, col), formula in written.items():
        if "/" not in formula:
            continue
        issue = _ratio_issue(sheets[sheet.lower()], row, col, formula, sheets)
        if issue:
            group = broken if issue[1] else blanks
            if len(group) < 6:
                group.append((f"{sheet}!{get_column_letter(col)}{row}", *issue))
            if len(broken) == 6:
                break
    return (broken + blanks)[:6]


def _formula_notes(wb, written: dict, max_runs: int = 8, *, engine=None) -> list[str]:
    """What the formulas written by this edit give, computed by Bird's engine, for the operations' log: one
    « values » line per run of cells (the model reads the numbers its formulas produce), and a « warning » for a
    formula that gives an error or reads past the last value of a column (the signature of a range that shifted
    when it was filled down: live 11/12/2026, second lot, « =SUM(Ventes!B2:B13) » filled down a summary became
    B3:B14, B4:B15…, and the totals were wrong without a word). The harness says what it computed; the model
    decides what to do with it."""
    from openpyxl.utils import get_column_letter

    from birds.harness.workbook import formula as F
    from birds.harness.workbook import values as V

    if not written:
        return []
    eng = engine or _engine(wb)
    if not eng:
        return []
    runs: list[list] = []  # [sheet, col, first row, last row, [values]]
    warnings: list[str] = []
    last_row: dict[tuple[str, int], int] = {}

    def last_filled(sheet: str, col: int) -> int:
        if (sheet, col) not in last_row:
            s = eng.book.sheet(sheet)
            last_row[(sheet, col)] = max((r for (r, c), v in s.cells.items() if c == col and v not in (None, "")),
                                         default=0)  # fmt: skip
        return last_row[(sheet, col)]

    # A column's cells together, top to bottom.
    for sheet, r, c in sorted(written, key=lambda x: (x[0], x[2], x[1]))[:400]:
        f = written[sheet, r, c]
        ref = f"{sheet}!{get_column_letter(c)}{r}"
        try:
            v = eng.value(sheet, r, c)
        except Exception:  # noqa: BLE001 - a value Bird cannot compute is not reported
            continue
        if (sheet, r, c) in eng.unverified:
            if len(warnings) < 6:
                warnings.append(f"warning {ref}: formula saved, recalculate in Excel to check its value")
            continue
        text = _value_text(v)
        if runs and runs[-1][0] == sheet and runs[-1][1] == c and runs[-1][3] == r - 1:
            runs[-1][3] = r
            runs[-1][4].append(text)
        else:
            runs.append([sheet, c, r, r, [text]])
        if isinstance(v, V.XLError) and len(warnings) < 6:
            warnings.append(f"warning {ref}: {_short(f, 60)} gives {text}")
            continue
        for sh, r0, c0, r1, c1 in F.references(f, sheet):
            if r1 - r0 < 1 or r1 > 1_000_000 or not eng.book.has_sheet(sh) or len(warnings) >= 6:
                continue
            sh = eng.book.sheet_name(sh)
            past = [col for col in range(c0, c1 + 1) if r0 <= last_filled(sh, col) < r1]
            if past:
                col = past[0]
                warnings.append(f"warning {ref}: {_short(f, 60)} reads {sh}!{get_column_letter(col)}"
                                f"{last_filled(sh, col) + 1}:{get_column_letter(col)}{r1}, past the last value of "
                                f"that column (row {last_filled(sh, col)}). If the range shifted when filled, fix it "
                                f"with $ (e.g. ${get_column_letter(col)}$2) or write each cell's own formula")  # fmt: skip
                break
    lines = []
    for sheet, c, r0, r1, vals in runs[:max_runs]:
        where = f"{sheet}!{get_column_letter(c)}{r0}" + (f":{get_column_letter(c)}{r1}" if r1 > r0 else "")
        shown = ", ".join(str(x) for x in vals[:8]) + (f", … ({len(vals)} cells)" if len(vals) > 8 else "")
        lines.append(f"values {where} computed by Bird: {shown}")
    return lines + warnings


def _annual_axis(ws) -> str:
    """Optional geometry hint for an unambiguous ascending yearly grid. Never issue an edit."""
    from openpyxl.utils import get_column_letter

    if not (2 <= ws.max_column <= 9 and 3 <= ws.max_row <= 500) or ws.merged_cells.ranges:
        return ""

    def value(r, c):
        return getattr(ws._cells.get((r, c)), "value", None)

    if str(value(1, 1)).strip().casefold() not in ("year", "years", "année", "annee", "années"):
        return ""
    years = [value(r, 1) for r in range(2, ws.max_row + 1)]
    if not all(type(y) is int and 1000 <= y <= 9999 for y in years) or any(
            b != a + 1 for a, b in zip(years, years[1:], strict=False)):
        return ""
    pairs = []
    last = ws.max_column
    for c in range(2, last + 1):
        if not isinstance(value(1, c), str) or not all(type(value(r, c)) in (int, float)
                                                       for r in range(2, ws.max_row + 1)):
            return ""
        if any(value(r, c) == 0 for r in range(2, ws.max_row)):
            return ""
        src, dest = get_column_letter(c), get_column_letter(last + c - 1)
        target = f"{dest}3" + (f":{dest}{ws.max_row}" if ws.max_row > 3 else "")
        pairs.append(f"{src} → header {dest}1, {target} ={src}3/{src}2-1")
    return ("; years run DOWN column A. For year-on-year % change only, append one column per requested "
            "series (first year blank, format 0.0%): " + "; ".join(pairs))


def _xlsx_items(data: bytes) -> list[dict]:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wb = load_workbook(io.BytesIO(data))  # formulas as written (A1), never only their cached values
    try:
        cached = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001 - the cached values are a comfort: the formulas alone still read
        cached = None
    names = []
    for key in list(getattr(wb, "defined_names", {}) or {}):
        dn = wb.defined_names[key]
        names.append(f"{key} = {getattr(dn, 'attr_text', '') or getattr(dn, 'value', '')}")
    items: list[dict] = [{"id": "workbook", "type": "workbook", "text": "", "sheets": wb.sheetnames, "names": names,
                          "theme": _theme_of(getattr(wb, "loaded_theme", None))}]  # fmt: skip
    computed = None  # Bird's formula engine, built on the first formula without a cached value
    for ws in wb.worksheets:
        formats: dict[str, list[str]] = {}
        every: list[str] = []  # every formatted cell, for the report: a number format changed is a change
        rows: list[dict] = []
        values = {}
        if cached is not None and ws.title in cached.sheetnames:
            for r, row in enumerate(cached[ws.title].iter_rows(values_only=True), 1):
                for c, v in enumerate(row, 1):
                    if v is not None:
                        values[(r, c)] = v
        formulas = 0
        if computed is None and any(c.data_type == "f" and isinstance(c.value, str) and (c.row, c.column) not in
                                    values for row in ws.iter_rows() for c in row):  # fmt: skip
            computed = _engine(wb)
        for row in ws.iter_rows():
            cells, first, last = [], None, None
            for c in row:
                if c.value is None:
                    cells.append("")
                    continue
                first = first or c.coordinate
                last = c.coordinate
                text = str(c.value)
                if c.data_type == "f" and text.startswith("="):
                    formulas += 1
                    v = values.get((c.row, c.column))
                    # XLSX stores 15 significant decimal digits. A cache written by
                    # another calculator can differ only in the last binary bit.
                    # Normalise the display of formula results, never source cells.
                    if isinstance(v, float) and not v.is_integer():
                        v = format(v, ".15g")
                    if v is None and computed:  # written by openpyxl (no cached value): Bird's engine computes it
                        key = (ws.title, c.row, c.column)
                        v = _value_text(computed.value(*key))
                        if key in computed.unverified:
                            v = None
                    text = f"{text} (= {v})" if v is not None else text
                if c.number_format and c.number_format != "General":
                    formats.setdefault(c.number_format, []).append(c.column_letter)
                    every.append(f"{c.coordinate}={c.number_format}")
                cells.append(text)
            if first is None:
                continue
            a = row[0].row
            lo = next(i for i, x in enumerate(cells) if x)
            hi = max(i for i, x in enumerate(cells) if x)
            rows.append({"id": f"{ws.title}!{get_column_letter(lo + 1)}{a}:{get_column_letter(hi + 1)}{a}",
                         "type": "row", "text": " | ".join(cells[lo : hi + 1]), "first": first, "last": last})  # fmt: skip
            if len(items) + len(rows) > MAX_ITEMS:
                break
        charts = []
        for ch in getattr(ws, "_charts", []) or []:
            charts.append(type(ch).__name__)
        fmt = "; ".join(f"{', '.join(sorted(set(cols), key=lambda x: (len(x), x))[:8])}: {f}"
                        for f, cols in list(formats.items())[:6])  # fmt: skip
        items.append({"id": f"{ws.title}!", "type": "sheet", "text": "", "range": ws.dimensions,
                      "merged": [str(m) for m in ws.merged_cells.ranges][:20], "formats": fmt, "charts": charts,
                      "formats_all": hashlib.sha1("|".join(every).encode()).hexdigest()[:12] if every else "",
                      "formulas": formulas, "rows": ws.max_row, "cols": ws.max_column,
                      "frozen": ws.freeze_panes or "", "axis": _annual_axis(ws)})  # fmt: skip
        items.extend(rows)
    if cached is not None:
        cached.close()
    return items


# ------------------------------------------------------------------ the map as text


def _line(it: dict) -> str | None:
    """One item as the model reads it: its id first. None: nothing to read (an empty paragraph is spacing)."""
    t, i = it["type"], it["id"]
    pad = "  " * int(it.get("depth") or 0)
    if t == "deck":
        th = it.get("theme") or {}
        cols = ", ".join(f"{k}={v}" for k, v in (th.get("colors") or {}).items() if k.startswith(("accent", "dk2",
                                                                                                  "lt2")))  # fmt: skip
        return (f"[deck] {it['slides']} slides, {it['size']}, {it['masters']} master(s); layouts: "
                f"{', '.join(it['layouts'])}" + (f"; theme « {th.get('name')} »: {cols}" if th else "")
                + (f"; master background={it['background']}" if it.get("background") else "")
                + (f"; a deck made by Bird, look « {it['look']} » (set_theme theme: {' | '.join(LOOKS)} recolours "
                   "its slides and charts)" if it.get("look") else ""))
    if t == "workbook":
        return (f"[workbook] sheets: {', '.join(it['sheets'])}"
                + (f"; names: {'; '.join(it['names'][:12])}" if it.get("names") else ""))
    if t == "slide":
        return f"[{i}] slide {it['layout']}".rstrip() + (f"; background={it['look']}" if it.get("look") else "")
    if t == "sheet":
        extra = "".join([f"; merged: {', '.join(it['merged'])}" if it.get("merged") else "",
                         f"; formats: {it['formats']}" if it.get("formats") else "",
                         f"; charts: {', '.join(it['charts'])}" if it.get("charts") else "",
                         f"; frozen at {it['frozen']}" if it.get("frozen") else ""])
        return f"[{i}] sheet {it['range']}, {it.get('formulas', 0)} formula(s){extra}" + it.get("axis", "")
    if t == "paragraph":
        pics = "".join(f" [picture: {_short(a, 60) or 'no alt text'}]" for a in it.get("pictures") or [])
        pics += "".join(f" [chart: {_short(a, 60) or 'untitled'}]" for a in it.get("charts") or [])
        if not it["text"].strip() and not pics:
            return f"[{i}] page break" if it.get("page_break") else None
        style = ", ".join(x for x in (it.get("style"), it.get("look")) if x)
        style = f" ({style})" if style else ""
        return f"[{i}] paragraph{style}: {it.get('marker') or ''}{_short(it['text'], 600)}{pics}"
    if t == "table":
        style = f" « {it['style']} »" if it.get("style") else f" « {it['name']} »" if it.get("name") else ""
        return f"{pad}[{i}] table{style}, {it['rows']} rows × {it['cols']} columns (cell ids: {i}.r<row>.c<column>)"
    if t == "row":
        return f"{pad}[{i}] {' | '.join(_short(c, 80) or '(empty)' for c in it['cells'])}" if "cells" in it else \
            f"[{i}] {_short(it['text'], 600)}"  # fmt: skip
    if t == "chart" and it.get("points"):
        cells = " | ".join(f"[{i}!{cell}] {value}" for cell, value in it["points"].items())
        return (f"{pad}[{i}] chart {_short(it['text'], 100)} (set_value on these point ids changes the "
                f"chart and embedded sheet together, text edits do not): {_short(cells, 1500)}")
    if t == "notes":
        return f"[{i}] notes: {_short(it['text'], 400) if it['text'].strip() else '(vides)'}"
    if t == "group":
        return f"{pad}[{i}] group « {it.get('name')} », {it['members']} shapes:"
    if t == "picture":
        return f"{pad}[{i}] picture « {it.get('name')} » (alt: {_short(it.get('alt'), 80) or 'none'})"
    if t in ("header", "footer"):
        return f"[{i}] {t}: {_short(it['text'], 300)}"
    if t == "shape":
        return f"{pad}[{i}] shape « {it.get('name')} » (no text)"
    extra = it.get("placeholder") if t == "text" and it.get("placeholder") else it.get("name") if t != "title" else ""
    extra = ", ".join(x for x in (extra, it.get("look")) if x)
    text = " ⏎ ".join(x for x in str(it["text"]).split("\n")) if t in ("text", "title") else it["text"]
    return f"{pad}[{i}] {t}{f' ({extra})' if extra else ''}: {_short(text, 600) or '(empty)'}"


def items_of(data: bytes, name: str, *, slide: int | None = None) -> tuple[str, list[dict]]:
    """(kind, every item of the file). Raises ValueError on a file that is not one of the three or does not open."""
    kind = kind_of(name)
    if kind is None:
        raise ValueError("not a .docx, .pptx or .xlsx file")
    if slide is not None and kind != "pptx":
        raise ValueError("slide requires a .pptx file")
    try:
        check_zip(data)
        items = _pptx_items(data, slide) if kind == "pptx" else {"docx": _docx_items, "xlsx": _xlsx_items}[kind](data)
    except ValueError as exc:
        raise ValueError(f"unreadable {kind} file: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - a broken file is said so, never half read
        raise ValueError(f"unreadable {kind} file: {type(exc).__name__}") from exc
    return kind, items[:MAX_ITEMS]


def outline(data: bytes, name: str, start: int = 0, limit: int = MAX_LINES, *,
            max_chars: int = MAX_PAGE_CHARS, slide: int | None = None) -> dict:
    """The file as the model reads it: one line per item, its id first; ``start`` (a line offset) and ``limit`` page
    a big file, and the last line then says how to read on. Raises ValueError on an unreadable file."""
    kind, items = items_of(data, name, slide=slide)
    lines = [ln for ln in (_line(it) for it in items) if ln is not None]
    start = max(0, min(int(start or 0), len(lines)))
    page, size = [], 0
    room = max(1, min(max_chars, MAX_PAGE_CHARS))
    for ln in lines[start : start + max(1, int(limit or MAX_LINES))]:
        if page and size + len(ln) > room:
            break
        # A wide table row can exceed a whole response. Preserve its id and make
        # the ellipsis explicit, without displacing the next offset or looping.
        if len(ln) > room:
            ln = ln[:room - 1] + "…"
        page.append(ln)
        size += len(ln) + 1
    nxt = start + len(page)
    if nxt < len(lines) or start:
        end = "; end of the slide" if slide is not None else "; end of the file"
        more = f"; next page: start={nxt}" if nxt < len(lines) else end
        page.append(f"… (lines {start + 1}-{nxt} of {len(lines)}{more})")
    return {"kind": kind, "text": "\n".join(page), "items": items, "lines": len(lines),
            "next": nxt if nxt < len(lines) else None}  # fmt: skip


# ------------------------------------------------------------------ writing: shared helpers


def _set_runs(paragraphs, text: str, *, segments=None) -> None:
    """Keep the original runs for unchanged PowerPoint words, including their links and font settings."""
    from birds.canvas.pptx_style import write_piece

    first, *others = paragraphs
    if segments is None:
        segments = [(first._p.xpath("./a:r|./a:br"), text, None)] if first.text != text else []
    for nodes, text, field in segments:
        # python-pptx's runs omit manual breaks. They must occupy their real position in the diff.
        parts = [(r, r.text) for r in nodes if r.text]
        if parts:
            old = "".join(t for _, t in parts)
            if old == text:
                continue
            if "\v" in old and old.count("\v") == text.count("\v"):
                # When each line was rewritten, its first word still belongs to that line's style.
                changes = []
                pos = 0
                for before, after in zip(old.split("\v"), text.split("\v"), strict=True):
                    changes.extend((pos + a, pos + b, value) for a, b, value in _text_edits(before, after))
                    pos += len(before) + 1
            else:
                changes = _text_edits(old, text)
            for node, value in _splice_text(parts, changes):
                write_piece(node, value)
        elif text:
            run = nodes[0] if nodes else first.add_run()._r
            if not nodes and field is not None:
                field.addprevious(run)
            write_piece(run, text)
    for p in others:
        for r in p.runs:
            r.text = ""
        for br in p._p.xpath("./a:br"):
            p._p.remove(br)


def _set_frame(tf, text: str) -> bool:
    """A slide's text frame rewritten: one paragraph per line of ``text``, each with the formatting (level, bullet,
    first run) of the paragraph it replaces, the extra lines with the last one's; paragraphs left over are removed."""
    from birds.canvas.pptx_style import clear_copied_refs, field_segments

    lines = str(text).split("\n") or [""]
    paras = list(tf.paragraphs)
    # Validate the complete frame first: a field conflict on line 3 must leave lines 1 and 2 intact.
    plans = {}
    for i, para in enumerate(paras):
        if not para._p.xpath("./a:fld"):
            continue
        if i >= len(lines):
            return False
        if para.text != lines[i]:
            plans[i] = field_segments(para, lines[i])
            if plans[i] is None:
                return False
    for i, line in enumerate(lines):
        if i < len(paras):
            p = paras[i]
        else:
            new = copy.deepcopy(paras[-1]._p)
            clear_copied_refs(new)
            paras[-1]._p.addnext(new)
            p = type(paras[-1])(new, paras[-1]._parent)
            paras.append(p)
        _set_runs([p], line, segments=plans.get(i))
    for p in paras[len(lines):]:
        p._p.getparent().remove(p._p)
    return True


def _replacement_edits(parts, find: str, repl: str, linked) -> tuple[list[tuple[int, int, str]], int]:
    """Keep the original runs of unchanged words, even when the agent quotes a whole sentence."""
    text = "".join(value for _, value in parts)
    # Bird's French layout keeps amounts with their units. An ordinary space quoted
    # by the model should still find "228 k€". Preserve the original spacing and
    # run offsets. Explicit hard spaces and non-monetary prose stay literal.
    search = text
    unit = r"(?:%|€|[kKM]€|Mds?€)(?!\w)"
    amount = re.search(r"\d[ \xa0\u202f]" + unit, find)
    if amount and "\xa0" not in find and "\u202f" not in find:
        search = re.sub(r"(?<=\d)[\xa0\u202f](?=" + unit + ")", " ", text)
    if find not in search:
        return [], 0
    edits = _text_edits(find, repl) if len(parts) > 1 or search != text else [(0, len(find), repl)]
    link_starts = set()
    if any(0 < a == b < len(find) for a, b, _ in edits):
        pos = 0
        for node, value in parts:
            if value and linked(node):
                link_starts.add(pos)
            pos += len(value)
    changes = []
    count = 0
    for match in re.finditer(re.escape(find), search):
        offset = match.start()
        if (amount and find[0].isdigit()
                and re.search(r"\d[., \xa0\u202f]?$", text[max(0, offset - 2):offset])):
            continue  # the suffix of 13 k€ or 1,3 k€ is not another instance of 3 k€
        for a, b, value in edits:
            # Keep suffixes in the match and words inserted before a link outside its label.
            if 0 < a == b and (a == len(find) or offset + a in link_starts):
                a -= 1
                value = text[offset + a] + value
            changes.append((offset + a, offset + b, value))
        count += 1
    return changes, count


def _replace_runs(runs, find: str, repl: str) -> int:
    """PowerPoint runs omit fields and soft breaks. Never match text across those boundaries."""
    from birds.canvas.pptx_style import write_piece

    groups = []
    previous = None
    for run in runs:
        if previous is None or previous.getnext() is not run._r:
            groups.append([])
        groups[-1].append((run, run.text))
        previous = run._r
    count = 0
    for parts in groups:
        changes, matches = _replacement_edits(
            parts, find, repl, lambda r: r._r.xpath(".//a:hlinkClick|.//a:hlinkMouseOver")
        )
        for run, value in _splice_text(parts, changes):
            write_piece(run._r, value)
        count += matches
    return count


def _hex(value) -> str | None:
    m = HEX_RE.match(str(value or "").strip())
    return m.group(1).upper() if m else None


def _set_theme_xml(theme_xml: bytes, colors: dict, log: list[str]) -> bytes:
    from lxml import etree

    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    root = etree.fromstring(theme_xml)
    scheme = root.find(f".//{{{a}}}clrScheme")
    for slot, value in colors.items():
        hexa = _hex(value)
        el = scheme.find(f"{{{a}}}{slot}") if scheme is not None and slot in THEME_SLOTS else None
        if el is None or hexa is None:
            log.append(f"refused set_theme {slot}={value}: a slot among {', '.join(THEME_SLOTS)} and a colour "
                       "as RRGGBB")  # fmt: skip
            continue
        old = _theme_of(theme_xml)["colors"].get(slot, "")
        for child in list(el):
            el.remove(child)
        etree.SubElement(el, f"{{{a}}}srgbClr").set("val", hexa)
        log.append(f"set_theme {slot}: {old} -> {hexa}")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def check_ops(ops) -> list[str]:
    """Why these operations are malformed ([] = they are well formed); ids are checked against the file by apply."""
    if not isinstance(ops, list) or len(ops) > OP_SCHEMA["maxItems"]:
        return ["operations must be a list of at most 200"]
    bad = []
    props = OP_SCHEMA["items"]["properties"]
    for i, op in enumerate(ops):
        op = office_chart_insert.normalize(op)
        if not isinstance(op, dict) or op.get("op") not in OPS:
            bad.append(f"operation {i + 1}: unknown op")
            continue
        missing = [k for k in _NEEDS[op["op"]] if k not in op]
        if set(op) - set(props) or ("id" in op and not isinstance(op["id"], str)):
            bad.append(f"operation {i + 1}: only op / id / text / value and the fields of {op['op']}")
        elif missing:
            bad.append(f"operation {i + 1}: {op['op']} needs {' and '.join(missing)}")
        elif op["op"] == "add_chart" and op.get("chart", "bar") not in excel_charts.KINDS:
            bad.append(f"operation {i + 1}: add_chart chart is one of {' | '.join(excel_charts.KINDS)}")
        elif op["op"] == "insert_chart":
            if reason := office_chart_insert.issue(op):
                bad.append(f"operation {i + 1}: insert_chart {reason}")
        elif op["op"] in ("set_text", "insert_after") and not isinstance(op.get("text"), str):
            bad.append(f"operation {i + 1}: {op['op']} needs a text")
        elif op["op"] == "insert_image" and (
            not isinstance(op["image"], str) or not 1 <= len(op["image"]) <= 80 or not isinstance(op.get("text", ""), str)
        ):
            bad.append(f"operation {i + 1}: insert_image needs a chat picture ID and optional caption text")
        elif op["op"] == "replace_text" and (
            not isinstance(op["find"], str) or not op["find"] or not isinstance(op["replace"], str)
        ):
            bad.append(f"operation {i + 1}: replace_text needs a non-empty find string and a replacement string")
        elif any(isinstance(op.get(k), str) and len(op[k]) > MAX_TEXT for k in ("text", "replace", "notes")):
            bad.append(f"operation {i + 1}: text longer than {MAX_TEXT}")
        elif op["op"] == "set_theme" and not (op.get("background") or op.get("theme")
                                              or isinstance(op.get("colors"), dict) and op["colors"]):  # fmt: skip
            bad.append(f"operation {i + 1}: set_theme needs theme, colors and / or background")
        elif op["op"] == "set_theme" and op.get("theme") is not None and op["theme"] not in LOOKS:
            bad.append(f"operation {i + 1}: set_theme theme is one of {' | '.join(LOOKS)}")
        elif "font" in op and (op["op"] != "format_text" or not re.fullmatch(r"s\d+(?:\.\d+)?", op["id"])
                               or not isinstance(op["font"], str) or not re.fullmatch(r"[\w][\w .'-]{0,79}", op["font"])):
            bad.append(f"operation {i + 1}: font needs format_text on a PowerPoint slide or text shape and a font name")
        elif op["op"] == "add_slide" and ("background" in op or "image" in op):
            bad.append(f"operation {i + 1}: use set_theme or insert_image on an existing slide instead of add_slide")
        elif op["op"] == "format_text" and not any(k in op for k in ("bold", "italic", "align", "font")):
            bad.append(f"operation {i + 1}: format_text needs bold, italic and / or align")
        elif op["op"] == "format_text" and (op.get("align") is not None and op["align"] not in ALIGNS
                                            or any(k in op and not isinstance(op[k], bool) for k in ("bold", "italic"))):
            bad.append(f"operation {i + 1}: format_text takes bold / italic as true or false and align as "
                       f"{' | '.join(ALIGNS)}")
        elif op["op"] == "move_slide" and (not isinstance(op.get("position"), int) or isinstance(op["position"], bool)
                                           or op["position"] < 1):  # fmt: skip
            bad.append(f"operation {i + 1}: move_slide needs position, the slide's new number (1 = first)")
        elif op["op"] == "add_rows" and not (isinstance(op.get("rows"), list) and op["rows"]
                                             and all(isinstance(r, list) for r in op["rows"])):  # fmt: skip
            bad.append(f"operation {i + 1}: add_rows needs rows, a list of lists of cells")
    return bad


def _wrong(op: dict, kind: str, log: list[str]) -> None:
    log.append(f"refused {op['op']} on {op.get('id') or 'the file'}: no such item in this file"
               if op["op"] in _FOR[kind] else f"refused {op['op']}: not an operation for a .{kind} file")  # fmt: skip


_FOR = {"docx": {"set_text", "insert_after", "insert_image", "insert_chart", "delete", "replace_text", "add_rows", "set_theme", "format_text"},
        "pptx": {"set_text", "delete", "replace_text", "add_slide", "insert_chart", "add_rows", "set_theme", "move_slide", "insert_image",
                 "format_text"},
        "xlsx": {"set_value", "set_text", "replace_text", "add_rows", "set_theme", "add_chart", "add_sheet",
                 "set_format"}}  # fmt: skip


# ------------------------------------------------------------------ writing: .docx


class _TableEdits:
    """Keep row ids tied to the XML nodes read at the beginning of a batch, in both Word and PowerPoint."""

    def __init__(self):
        self.rows = {}
        self.tails = {}

    def target(self, table, ri, ci):
        key = table._tbl
        if key not in self.rows:
            self.rows[key] = list(table.rows)
        if ri is None:
            return table
        rows = self.rows[key]
        if not 1 <= int(ri) <= len(rows):
            return None
        row = rows[int(ri) - 1]
        if row._tr.getparent() is None:
            return None
        if ci is None:
            return row
        cells = row.cells
        return cells[int(ci) - 1] if 1 <= int(ci) <= len(cells) else None

    def insert(self, model):
        new = copy.deepcopy(model)
        self.tails.get(model, model).addnext(new)
        self.tails[model] = new
        return new


def _docx_all_runs(p):
    from docx.oxml.ns import qn
    from docx.text.run import Run

    # A text box has its own paragraphs inside the drawing. It must not be edited again via the outer one.
    return [Run(r, p) for r in p._p.iter(qn("w:r")) if next(r.iterancestors(qn("w:p"))) is p._p]


def _docx_text_groups(runs):
    """The visible text children of runs. A match can span style changes, but never a picture, page break
    or field boundary. Assigning Run.text directly would erase those siblings, even for a one-word change."""
    from docx.oxml.ns import qn

    tags = {qn(t) for t in ("w:t", "w:tab", "w:ptab", "w:cr", "w:br", "w:noBreakHyphen")}
    skip = {qn("w:rPr"), qn("w:lastRenderedPageBreak")}
    group = []
    for run in runs:
        for el in run._r:
            if el.tag in skip:
                continue
            if el.tag in tags and str(el):
                group.append((el, str(el)))
            elif el.tag != qn("w:t") and group:
                yield group
                group = []
    if group:
        yield group


def _splice_text(parts, changes):
    """Apply sorted (start, end, replacement) spans in one pass over the original text. A replacement
    takes the first matched character's style. Each untouched suffix stays in its own run."""
    pos = i = 0
    for el, text in parts:
        if i == len(changes):
            break
        end = pos + len(text)
        chunks, cursor = [], 0
        while i < len(changes):
            a, b, value = changes[i]
            if a >= end and not (a == b == end and el is parts[-1][0]):
                break
            if a >= pos:
                chunks.extend((text[cursor:a - pos], value))
            cursor = min(b, end) - pos
            if b > end:
                break
            i += 1
        if cursor or chunks:
            yield el, "".join(chunks) + text[cursor:]
        pos = end


def _docx_splice(parts, changes):
    from docx.oxml import OxmlElement

    for el, value in _splice_text(parts, changes):
        # Use python-docx's text encoding for tabs, line breaks and xml:space, in a temporary run.
        tmp = OxmlElement("w:r")
        tmp.text = value
        for child in list(tmp):
            el.addprevious(child)
        el.getparent().remove(el)


def _docx_replace(p, find: str, repl: str) -> int:
    from docx.oxml.ns import qn

    count = 0
    for parts in _docx_text_groups(_docx_all_runs(p)):
        changes, matches = _replacement_edits(parts, find, repl, lambda el: list(el.iterancestors(qn("w:hyperlink"))))
        if changes:
            _docx_splice(parts, changes)
        count += matches
    return count


def _docx_new_paragraph(model, text):
    """Copy the formatting only. An inserted paragraph must not repeat links, bookmarks or section breaks."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    p = Paragraph(OxmlElement("w:p"), model._parent)
    if model._p.pPr is not None:
        props = copy.deepcopy(model._p.pPr)
        for tag in ("w:sectPr", "w:pageBreakBefore", "w:pPrChange"):
            for child in props.findall(qn(tag)):
                props.remove(child)
        p._p.append(props)
    run = p.add_run(text)
    source = next((r for r in model.runs if r.text.strip()), None)
    if source is not None and source._r.rPr is not None and _uniform_runs(model):
        run._r.insert(0, copy.deepcopy(source._r.rPr))
    return p


def _text_edits(old: str, new: str) -> list[tuple[int, int, str]]:
    """Keep equal words in their own runs. Treat a price as one token: when « 100 » grows to « 100,50 »,
    its decimals belong to the amount, not to the following unit with a different style."""
    from itertools import accumulate

    if len(old) > MAX_TEXT:
        return [(0, len(old), new)]
    token = re.compile(r"\d+(?:[., \u00a0\u202f]\d+)*|\w+|\s+|[^\w\s]")
    before, after = token.findall(old), token.findall(new)
    offsets = list(accumulate(map(len, before), initial=0))
    return [(offsets[a], offsets[b], "".join(after[x:y]))
            for tag, a, b, x, y in difflib.SequenceMatcher(None, before, after).get_opcodes() if tag != "equal"]


def _docx_text_sections(p, old, value):
    """Partition an edit around intact links. A new word next to a link must not become clickable."""
    from docx.oxml.ns import qn
    from docx.text.run import Run

    from birds.canvas.native_runs import matches

    links = p.hyperlinks
    if not links:
        yield p.runs, value, None
        return

    def inside_word(text, index):
        return 0 < index < len(text) and text[index - 1].isalnum() and text[index].isalnum()

    spans = iter(matches(old, value))
    start, at, length = next(spans)
    pos = cursor = 0
    runs = []
    for item in list(p.iter_inner_content()):
        end = pos + len(item.text)
        if isinstance(item, Run):
            runs.append(item)
            pos = end
            continue
        # Match by original offset, not by searching for the label in the new text:
        # two identical labels may have different targets.
        while length and start + length <= pos:
            start, at, length = next(spans)
        left, right = at + pos - start, at + end - start
        kept = start <= pos < end <= start + length
        # A whole linked word must not survive as a fragment of a different word.
        if kept and any(inside_word(value, j) and not inside_word(old, i) for i, j in ((pos, left), (end, right))):
            kept = False
        link = item._element
        if kept:
            yield runs, value[cursor:left], link
            cursor, runs = right, []
        elif value and len(links) == 1 and pos == 0 and end == len(old):
            # Preserve the existing operation for renaming a standalone link.
            yield item.runs, value, None
            return
        else:
            rid = link.get(qn("r:id"))
            if rid and rid in p.part.rels:
                p.part.drop_rel(rid)  # keeps a relationship still in use elsewhere
            p._p.remove(link)
        pos = end
    yield runs, value[cursor:], None


def _docx_set_text(paragraphs, text):
    """A cell with unchanged paragraph boundaries can be corrected one paragraph at a time."""
    original = [p.text for p in paragraphs]
    if not original or "\n".join(original) == text:
        return
    values = [text] + [""] * (len(paragraphs) - 1)
    if len(original) > 1:
        # Cell.text uses the same separator for soft breaks and paragraph boundaries.
        # Keep each paragraph's own line count when the total has not changed.
        lines, pos = text.split("\n"), 0
        sizes = [line.count("\n") + 1 for line in original]
        if sum(sizes) == len(lines):
            for i, size in enumerate(sizes):
                values[i] = "\n".join(lines[pos:pos + size])
                pos += size
    for p, old, value in zip(paragraphs, original, values, strict=True):
        value = _docx_without_marker(p, old, value)
        if old == value:
            continue
        for runs, new, before in _docx_text_sections(p, old, value):
            parts = [part for group in _docx_text_groups(runs) for part in group]
            if parts:
                _docx_splice(parts, _text_edits("".join(s for _, s in parts), new))
            elif new:
                run = p.add_run(new)
                if before is not None:
                    before.addprevious(run._r)


def _docx_paragraphs(d):
    """Every paragraph of the document a replacement may reach: body, table cells (nested too), headers, footers."""
    from docx.text.paragraph import Paragraph

    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
    for p in d.element.body.iter(w):
        yield Paragraph(p, d)
    for _, part in _docx_heads(d):
        for p in part._element.iter(w):
            yield Paragraph(p, part)


def _docx_insert_image(d, anchor, media, caption: str):
    """The picture and its optional caption / attribution stay together after this body paragraph or table."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    from birds.canvas.birddoc import place_picture

    # Use the narrowest printable area when the document contains both portrait and landscape sections.
    width = min((s.page_width or Cm(21)) - (s.left_margin or Cm(2)) - (s.right_margin or Cm(2)) for s in d.sections)
    height = min((s.page_height or Cm(29.7)) - (s.top_margin or Cm(2)) - (s.bottom_margin or Cm(2)) for s in d.sections)
    p = d.add_paragraph()
    anchor.addnext(p._p)
    place_picture(p, io.BytesIO(media.data), min(Cm(16), width), min(Cm(15), height * 0.75), caption or media.alt)
    for label, size in ((caption, 10), (media.credit, 9)):
        if not label:
            continue
        p.paragraph_format.keep_with_next = True
        q = d.add_paragraph()
        p._p.addnext(q._p)
        q.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = q.add_run(label)
        r.italic, r.font.size = True, Pt(size)
        p = q
    return p._p


def _apply_docx(data: bytes, ops: list[dict], log: list[str], images=None) -> bytes:
    from docx import Document
    from docx.table import _Row
    from docx.text.paragraph import Paragraph

    d = Document(io.BytesIO(data))
    inserted = []
    paras, tables = {}, {}
    heads = dict(_docx_head_paragraphs(d))
    for what, n, obj in _docx_body(d):  # ids refer to the file as read, whatever is inserted or deleted meanwhile
        (paras if what == "p" else tables)[n] = obj
    tails: dict[str, object] = {}  # where the next insert_after of an id goes: several land in the order given
    edits = _TableEdits()
    for op in ops:
        name, oid = op["op"], str(op.get("id") or "")
        m = re.fullmatch(r"p(\d+)", oid)
        c = re.fullmatch(r"t(\d+)(?:\.r(\d+)(?:\.c(\d+))?)?", oid)
        hf_para = heads.get(oid)
        table = tables.get(int(c.group(1))) if c else None
        if table is not None:
            ri, ci = c.group(2, 3)
            target = edits.target(table, ri, ci)
            if target is None:
                _wrong(op, "docx", log)
                continue
        if name == "insert_chart":
            anchor = paras.get(int(m.group(1))) if m else table if c and c.group(2) is None else None
            if anchor is None or anchor._element.getparent() is None:
                _wrong(op, "docx", log)
                continue
            src = re.fullmatch(r"t(\d+)", op.get("table") or "")
            original = tables.get(int(src[1])) if src else None
            if original is None and "table" not in op and len(tables) == 1:
                (number, original), = tables.items()  # the document's only table: nothing to choose
                op = {**op, "table": f"t{number}"}
            if original is None or original._element.getparent() is None:
                log.append(f"refused insert_chart on {oid}: read_file gives source table ids such as t1. "
                           f"Example: {office_chart_insert.EXAMPLE}")
                continue
            try:
                plot = office_chart_insert.read(original, op)
            except ValueError as exc:
                log.append(f"refused insert_chart on {oid}: {exc}. Example: {office_chart_insert.EXAMPLE}")
                continue
            tails[oid] = office_chart_insert.word(d, tails.get(oid, anchor._element), plot)
            inserted.append(plot)
            log.append(f"insert_chart {plot.kind} after {oid} from {op['table']}: {len(plot.categories)} categories")
        elif name == "insert_image":
            anchor = paras.get(int(m.group(1))) if m else table if c and c.group(2) is None else None
            if anchor is None or anchor._element.getparent() is None:
                _wrong(op, "docx", log)
                continue
            media = (images or {}).get(op["image"])
            if media is None or not media.data:
                log.append(f"refused insert_image on {oid}: unknown chat picture (use the exact generated name or img1)")
                continue
            tails[oid] = _docx_insert_image(d, tails.get(oid, anchor._element), media, op.get("text", "").strip())
            log.append(f"insert_image {oid}")
        elif name == "set_theme":
            _docx_theme(d, op, log)
        elif name == "format_text" and m and int(m.group(1)) in paras:
            p = paras[int(m.group(1))]
            if p._p.getparent() is None:
                log.append(f"refused format_text on {oid}: this paragraph was deleted by an earlier operation")
                continue
            _format_docx(p, op)
            log.append(f"format_text {oid}: {_look_said(op)}")
        elif name == "replace_text":
            if not oid:
                scope = _docx_paragraphs(d)
            elif hf_para is not None:
                scope = [hf_para]
            elif m and int(m.group(1)) in paras and paras[int(m.group(1))]._p.getparent() is not None:
                scope = [paras[int(m.group(1))]]
            elif table is not None:
                w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
                scope = [Paragraph(x, d) for x in target._element.iter(w)]
            else:
                _wrong(op, "docx", log)
                continue
            n = sum(_docx_replace(p, op["find"], op["replace"]) for p in scope)
            log.append(f"replace_text « {_short(op['find'], 40)} » -> « {_short(op['replace'], 40)} »: {n} "
                       f"replacement(s){f' in {oid}' if oid else ''}" if n else
                       f"refused replace_text « {_short(op['find'], 40)} »: this text is not in "
                       f"{oid or 'the file'}")  # fmt: skip
        elif m and int(m.group(1)) in paras and name in ("set_text", "insert_after", "delete"):
            p = paras[int(m.group(1))]
            if p._p.getparent() is None:
                log.append(f"refused {name} on {oid}: this paragraph was deleted by an earlier operation")
                continue
            if name == "set_text":
                if _docx_pictures(p):
                    log.append(f"refused set_text on {oid}: this paragraph holds a picture (use replace_text)")
                    continue
                _docx_set_text([p], op["text"])
            elif name == "insert_after":
                q = _docx_new_paragraph(p, op["text"])
                tails.get(oid, p._p).addnext(q._p)
                tails[oid] = q._p
                if op.get("style"):
                    try:
                        q.style = d.styles[op["style"]]
                    except KeyError:
                        log.append(f"insert_after {oid}: style « {op['style']} » is not in this file, the "
                                   f"paragraph keeps « {p.style.name} »")  # fmt: skip
            else:
                p._p.getparent().remove(p._p)
            log.append(f"{name} {oid}")
        elif table is not None:
            t = table
            if name == "add_rows" and ci is None and len(t.rows):
                at = ri or len(t.rows)
                model = (target if ri else t.rows[-1])._tr
                if model.xpath("./w:tc/w:tcPr/w:vMerge|./w:tc/w:tcPr/w:gridSpan"):
                    log.append(f"refused add_rows on {oid}: choose a row without merged cells as the model")
                    continue
                if any(len(row) > len(model.tc_lst) for row in op["rows"]):
                    log.append(f"refused add_rows on {oid}: more values than columns in this table")
                    continue
                for values in op["rows"]:
                    new = edits.insert(model)
                    cells = _Row(new, t).cells
                    for j, cell in enumerate(cells):
                        value = "" if j >= len(values) or values[j] is None else str(values[j])
                        p = _docx_new_paragraph(cell.paragraphs[0], value)
                        cell._tc.clear_content()
                        cell._tc.append(p._p)
                log.append(f"add_rows {oid}: {len(op['rows'])} row(s) added after row {at}")
            elif name == "delete" and ri and ci is None:
                target._tr.getparent().remove(target._tr)
                log.append(f"delete {oid}")
            elif name == "insert_after" and ri is None:
                new = d.add_paragraph(op["text"])._p  # made at the end, then moved under the table
                tails.get(oid, t._tbl).addnext(new)
                tails[oid] = new
                if op.get("style") and op["style"] in [s.name for s in d.styles]:
                    Paragraph(new, d).style = d.styles[op["style"]]
                log.append(f"insert_after {oid}")
            elif name == "set_text" and ri and ci:
                if any(_docx_pictures(p) for p in target.paragraphs):
                    log.append(f"refused set_text on {oid}: this paragraph holds a picture (use replace_text)")
                    continue
                _docx_set_text(target.paragraphs, op["text"])
                log.append(f"set_text {oid}")
            else:
                _wrong(op, "docx", log)
        elif hf_para is not None and name == "set_text":
            if _docx_pictures(hf_para):
                log.append(f"refused set_text on {oid}: this paragraph holds a picture (use replace_text)")
                continue
            _docx_set_text([hf_para], op["text"])
            log.append(f"set_text {oid}")
        else:
            _wrong(op, "docx", log)
    out = io.BytesIO()
    d.save(out)
    if inserted:
        office_chart_insert.verify(data, out.getvalue(), inserted)
    return out.getvalue()


def _look_said(op: dict) -> str:
    parts = [("bold" if op["bold"] else "not bold") if "bold" in op else "",
             ("italic" if op["italic"] else "not italic") if "italic" in op else "",
             f"aligned {op['align']}" if op.get("align") else ""]  # fmt: skip
    if op.get("font"):
        parts.append(op["font"])
    return ", ".join(x for x in parts if x)


def _format_docx(p, op: dict) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    if op.get("align"):
        p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                       "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}[op["align"]]  # fmt: skip
    for r in _docx_all_runs(p):
        for attr in ("bold", "italic"):
            if attr in op:
                setattr(r, attr, bool(op[attr]))


def _format_frame(tf, op: dict) -> None:
    from pptx.enum.text import PP_ALIGN

    for para in tf.paragraphs:
        if op.get("font"):
            para.font.name = op["font"].strip()
        if op.get("align"):
            para.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT,
                              "justify": PP_ALIGN.JUSTIFY}[op["align"]]  # fmt: skip
        for r in para.runs:
            if op.get("font"):
                r.font.name = op["font"].strip()
            for attr in ("bold", "italic"):
                if attr in op:
                    setattr(r.font, attr, bool(op[attr]))


def _uniform_runs(p) -> bool:
    """Every run of the paragraph that holds text has the same character formatting."""
    from lxml import etree

    looks = {etree.tostring(r._r.rPr) if r._r.rPr is not None else b"" for r in p.runs if r.text.strip()}
    return len(looks) <= 1


def _docx_theme(d, op: dict, log: list[str]) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    if op.get("theme"):
        log.append(f"refused set_theme theme={op['theme']}: this look is for Bird presentations only. How: use colors")
    if op.get("background"):
        log.append("refused set_theme background: a Word document has no theme background")
    if not isinstance(op.get("colors"), dict):
        return
    try:
        part = d.part.part_related_by(RT.THEME)
    except KeyError:
        log.append("refused set_theme: this document has no theme part")
        return
    part._blob = _set_theme_xml(part.blob, op["colors"], log)


# ------------------------------------------------------------------ writing: .pptx


def _find_shape(slide, shape_id: int):
    return next((sh for sh, _ in _walk(slide.shapes) if sh.shape_id == shape_id), None)


def _pptx_frames(slide, *, notes=False):
    """Visible text on one slide. Include speaker notes only in a whole-file replacement."""
    for sh, _ in _walk(slide.shapes):
        if getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                for cell in row.cells:
                    yield cell.text_frame
        elif sh.has_text_frame:
            yield sh.text_frame
    if notes and slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
        yield slide.notes_slide.notes_text_frame


def _add_slide(prs, slides, by_id, tails, op: dict, log: list[str], theme: str) -> None:
    from birds.harness import office_deck

    oid = str(op.get("id") or "")
    m = re.fullmatch(r"s(\d+)", oid)
    lst = prs.slides._sldIdLst
    if oid and not (m and 1 <= int(m.group(1)) <= len(slides)
                    and by_id[id(slides[int(m.group(1)) - 1])].getparent() is not None):
        log.append(f"refused add_slide after {oid}: no such slide in this file")
        return
    after = slides[int(m.group(1)) - 1] if m else prs.slides[-1] if len(lst) else None
    layouts = list(prs.slide_layouts)
    want = str(op.get("layout") or "").strip().lower()
    bird_layout = next((x for x in layouts if x.name == "Title Only"), None) if theme else None
    layout = next((x for x in layouts if x.name.lower() == want), None) if want else bird_layout
    note = ""
    if layout is None:
        # a title with a body: the file's own « Title and Content » kind of layout (a title and a body placeholder),
        # never a layout invented; a layout name that is not in the file is said
        def fits(lay) -> bool:
            kinds = [_ph(p) for p in lay.placeholders]
            return "title" in kinds and sum(k in ("body", "object") for k in kinds) == 1

        layout = next((x for x in layouts if fits(x)), None) \
            or (after.slide_layout if after is not None else layouts[0])  # fmt: skip
        if want:
            note = f" (layout « {op['layout']} » is not in this file: « {layout.name} » used)"
    bullets = [str(b) for b in op.get("bullets") or [] if str(b).strip()] or \
        ([str(op["text"])] if op.get("text") else [])  # fmt: skip
    use_bird = theme and layout.name in ("Title Only", "Blank")
    if use_bird and not office_deck.fits_insert(str(op["title"]), bullets):
        log.append("refused add_slide: too much text to fit, shorten the title or split the points across slides")
        return
    new = prs.slides.add_slide(layout)
    el = lst[-1]
    if m:
        key = by_id[id(after)]
        anchor = tails.get(key, key)
        lst.remove(el)
        anchor.addnext(el)
        tails[key] = el
    if use_bird:
        office_deck.draw_inserted(new, str(op["title"]), bullets, theme, prs.core_properties.title)
    else:
        _fill_slide(prs, new, str(op["title"]), bullets)
    if op.get("notes"):
        new.notes_slide.notes_text_frame.text = str(op["notes"])
    where = f"after slide {list(lst).index(el)}" if after is not None else "first"
    log.append(f"add_slide « {_short(op['title'], 60)} » {where}, layout « {layout.name} », "
               f"{len(bullets)} line(s){note}")  # fmt: skip


def _fill_slide(prs, new, heading, bullets):
    from pptx.util import Pt

    title = new.shapes.title
    w, h = prs.slide_width, prs.slide_height
    if title is None:
        title = new.shapes.add_textbox(int(w * 0.08), int(h * 0.05), int(w * 0.84), int(h * 0.2))
        title.text_frame.word_wrap = True
    title.text_frame.text = heading
    if not title.is_placeholder:
        title.text_frame.paragraphs[0].font.size = Pt(28)
        title.text_frame.paragraphs[0].font.bold = True
    body = next((p for p in new.placeholders if p.has_text_frame and p != new.shapes.title
                 and _ph(p) in ("body", "object", "subtitle")), None)  # fmt: skip
    if bullets and body is None:
        body = new.shapes.add_textbox(int(w * 0.08), int(h * 0.3), int(w * 0.84), int(h * 0.55))
        body.text_frame.word_wrap = True
    if bullets:
        tf = body.text_frame
        tf.text = bullets[0]
        for b in bullets[1:]:
            tf.add_paragraph().text = b
        if not body.is_placeholder:
            for p in tf.paragraphs:
                p.font.size = Pt(20)
                p.space_after = Pt(10)


def _apply_pptx(data: bytes, ops: list[dict], log: list[str], images=None) -> bytes:
    from pptx import Presentation

    from birds.canvas import pptx_charts, pptx_style
    from birds.harness import office_deck

    # Resolve chart cells against the input map before a move can renumber a slide.
    if updates := [op for op in ops if op["op"] == "set_value"]:
        data = pptx_charts.edit(data, updates, log)
        ops = [op for op in ops if op["op"] != "set_value"]
        if not ops:
            return data

    def set_text(frame, op):
        if _set_frame(frame, op["text"]):
            log.append(f"set_text {op['id']}")
        else:
            log.append(f"refused set_text on {op['id']}: keep automatic fields in their paragraph with their "
                       "displayed values, or replace_text only the surrounding words")

    prs = Presentation(io.BytesIO(data))
    slides = list(prs.slides)
    inserted = []
    structural = any(op["op"] in ("add_slide", "move_slide")
                     or (op["op"] == "delete" and re.fullmatch(r"s\d+", op["id"])) for op in ops)
    themed = structural and (prs.slide_width, prs.slide_height) == (office_deck._W, office_deck._H)
    theme = bird_look(prs) if themed else ""
    by_id = {id(s): el for s, el in zip(slides, list(prs.slides._sldIdLst), strict=True)}
    gone: set[int] = set()
    tails = {}
    edits = _TableEdits()
    for op in ops:
        name, oid = op["op"], str(op.get("id") or "")
        m = re.fullmatch(r"s(\d+)(?:\.(\d+|notes)(?:\.r(\d+)(?:\.c(\d+))?)?)?", oid)
        k = int(m.group(1)) if m else 0
        if name == "set_theme" and oid in ("", "deck"):
            _pptx_theme(prs, op, log)
            if themed:
                theme = bird_look(prs)
            continue
        if name == "add_slide":
            _add_slide(prs, slides, by_id, tails, op, log, theme)
            continue
        if name == "replace_text" and not oid:
            n = sum(_replace_runs(p.runs, op["find"], op["replace"]) for s in prs.slides
                    for tf in _pptx_frames(s, notes=True) for p in tf.paragraphs)  # fmt: skip
            log.append(f"replace_text « {_short(op['find'], 40)} » -> « {_short(op['replace'], 40)} »: {n} "
                       "replacement(s)" if n else
                       f"refused replace_text « {_short(op['find'], 40)} »: this text is not in the file")  # fmt: skip
            continue
        if not m or not 1 <= k <= len(slides) or id(slides[k - 1]) in gone:
            _wrong(op, "pptx", log)
            continue
        s = slides[k - 1]
        part, ri, ci = m.group(2), m.group(3), m.group(4)
        if name == "set_theme" and part is None:
            color = _hex(op.get("background"))
            if not color or op.get("colors") or op.get("theme"):
                log.append(f"refused set_theme on {oid}: use background RRGGBB only for a single slide")
                continue
            reason = pptx_style.set_background(s, prs.slide_width, prs.slide_height, color)
            log.append(f"refused set_theme on {oid}: {reason}" if reason else f"set_theme {oid} background -> {color}")
            continue
        if name == "format_text" and part is None:
            count = 0
            for frame in _pptx_frames(s):
                if frame.text.strip():
                    _format_frame(frame, op)
                    count += 1
            log.append(f"format_text {oid}: {_look_said(op)}" if count else
                       f"refused format_text on {oid}: no editable slide text")
            continue
        if name == "insert_image" and part is None:
            media = (images or {}).get(op["image"])
            reason = pptx_style.insert_picture(s, prs.slide_width, prs.slide_height, media, op.get("text", ""))
            log.append(f"refused insert_image on {oid}: {reason}" if reason else f"insert_image {oid}")
            continue
        if name == "insert_chart" and part is None:
            src = re.fullmatch(r"s(\d+)\.(\d+)", op.get("table") or "")
            source = slides[int(src[1]) - 1] if src and 1 <= int(src[1]) <= len(slides) else None
            shape = _find_shape(source, int(src[2])) if source is not None and id(source) not in gone else None
            example = office_chart_insert.EXAMPLE.replace('"t1"', '"s2.3"').replace('"id": "s2.3"', '"id": "s2"')
            if shape is None or not shape.has_table:
                log.append(f"refused insert_chart on {oid}: read_file gives source table ids such as s2.3. "
                           f"Example: {example}")
                continue
            try:
                plot = office_chart_insert.read(shape.table, op)
            except ValueError as exc:
                log.append(f"refused insert_chart on {oid}: {exc}. Example: {example}")
                continue
            office_chart_insert.powerpoint(prs, s, plot)
            ordered = prs.slides._sldIdLst
            element, key = ordered[-1], by_id[id(s)]
            ordered.remove(element)
            tails.get(key, key).addnext(element)
            tails[key] = element
            inserted.append(plot)
            log.append(f"insert_chart {plot.kind} on new slide after {oid} from {op['table']}: "
                       f"{len(plot.categories)} categories")
            continue
        if name == "move_slide" and part is None:
            lst = prs.slides._sldIdLst
            el = by_id[id(s)]
            n = len(lst)
            to = int(op["position"])
            if to > n:
                log.append(f"refused move_slide {oid} to position {to}: the deck has {n} slides")
                continue
            was = list(lst).index(el) + 1
            lst.remove(el)
            lst.insert(to - 1, el)
            log.append(f"move_slide {oid}: slide {was} is now slide {to}")
            continue
        if name == "delete" and part is None:
            el = by_id[id(s)]
            prs.part.drop_rel(el.rId)
            prs.slides._sldIdLst.remove(el)
            # python-pptx names the next slide by count. After a deletion this can overwrite a surviving slide.
            prs.part.rename_slide_parts(x.rId for x in prs.slides._sldIdLst)
            gone.add(id(s))
            log.append(f"delete {oid} (slide {k})")
            continue
        if name == "replace_text" and part in (None, "notes") and ri is None:
            if part == "notes":
                notes = s.notes_slide.notes_text_frame if s.has_notes_slide else None
                frames = [notes] if notes is not None else []
            else:
                frames = _pptx_frames(s)
            n = sum(_replace_runs(p.runs, op["find"], op["replace"]) for tf in frames for p in tf.paragraphs)
            log.append(f"replace_text « {_short(op['find'], 40)} » in {oid}: {n} replacement(s)" if n else
                       f"refused replace_text « {_short(op['find'], 40)} »: this text is not in {oid}")  # fmt: skip
            continue
        if part == "notes":
            if name != "set_text" or ri is not None:
                _wrong(op, "pptx", log)
                continue
            set_text(s.notes_slide.notes_text_frame, op)
            continue
        sh = _find_shape(s, int(part)) if part else None
        if sh is None:
            _wrong(op, "pptx", log)
            continue
        table = sh.table if getattr(sh, "has_table", False) and sh.has_table else None
        if table is not None:
            target = edits.target(table, ri, ci)
            if target is None:
                _wrong(op, "pptx", log)
                continue
        if name == "delete" and ri is None:
            sh._element.getparent().remove(sh._element)
            log.append(f"delete {oid} (« {sh.name} »)")
        elif table is not None and name == "add_rows" and ci is None and len(table.rows):
            at = ri or len(table.rows)
            model = target._tr if ri else table._tbl.tr_lst[-1]
            # A copied merge hides values. Validate every row before inserting the first one, as in Word.
            if any(cell.is_merge_origin or cell.is_spanned for cell in model.tc_lst):
                log.append(f"refused add_rows on {oid}: choose a row without merged cells as the model")
                continue
            if any(len(row) > len(model.tc_lst) for row in op["rows"]):
                log.append(f"refused add_rows on {oid}: more values than columns in this table")
                continue
            added = 0
            for values in op["rows"]:
                new = edits.insert(model)
                pptx_style.clear_copied_refs(new)
                for ext in new.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}extLst"):
                    new.remove(ext)  # the row's own id (a16:rowId) must stay unique in the table
                added += 1
                row = next(r for r in table.rows if r._tr is new)
                for j, cell in enumerate(row.cells):
                    _set_runs(cell.text_frame.paragraphs,
                              "" if j >= len(values) or values[j] is None else str(values[j]))  # fmt: skip
                sh.height = int(sh.height + model.h)
            log.append(f"add_rows {oid}: {added} row(s) added after row {at}")
        elif table is not None and name == "delete" and ri and ci is None:
            tr = target._tr
            sh.height = int(max(0, sh.height - tr.h))
            tr.getparent().remove(tr)
            log.append(f"delete {oid}")
        elif table is not None and name == "set_text" and ri and ci:
            set_text(target.text_frame, op)
        elif name == "set_text" and ri is None and sh.has_text_frame:
            set_text(sh.text_frame, op)
        elif name == "format_text" and ri is None and sh.has_text_frame:
            _format_frame(sh.text_frame, op)
            log.append(f"format_text {oid}: {_look_said(op)}")
        elif name == "replace_text" and (table is not None or ri is None):
            if table is None:
                frames = [sh.text_frame] if sh.has_text_frame else []
            elif ci:
                frames = [target.text_frame]
            elif ri:
                frames = [c.text_frame for c in target.cells]
            else:
                frames = [c.text_frame for r in table.rows for c in r.cells]
            n = sum(_replace_runs(p.runs, op["find"], op["replace"]) for tf in frames for p in tf.paragraphs)
            log.append(f"replace_text « {_short(op['find'], 40)} » in {oid}: {n} replacement(s)" if n else
                       f"refused replace_text « {_short(op['find'], 40)} »: this text is not in {oid}")  # fmt: skip
        else:
            _wrong(op, "pptx", log)
    if theme and list(prs.slides) != slides:
        office_deck.renumber(prs)
    out = io.BytesIO()
    prs.save(out)
    if inserted:
        office_chart_insert.verify(data, out.getvalue(), inserted)
    return out.getvalue()


def _palettes() -> dict[str, dict[str, str]]:
    return {k: tokens.office_c(tokens.resolve({"base": k})[0]) for k in LOOKS}


def _slide_colours(prs) -> dict[str, int]:
    counts: dict[str, int] = {}
    for s in prs.slides:
        for v in re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', s._element.xml):
            counts[v.upper()] = counts.get(v.upper(), 0) + 1
    return counts


def bird_look(prs) -> str:
    """The look of a deck Bird made (make_slides paints its slides with one palette of ``LOOKS``), read from the
    colours its slides use: '' for any other deck (the person's own template is never taken for one of Bird's)."""
    if prs.core_properties.author == "Bird":
        from collections import Counter

        from birds.canvas import deck_theme

        counts = Counter()
        for slide in prs.slides:
            counts.update(deck_theme.colours(slide._element))
        return deck_theme.identify(counts)
    used = _slide_colours(prs)
    if not used:
        return ""
    plain = {"FFFFFF", "000000"}
    scores = []
    for name, pal in _palettes().items():
        # A canvas deck uses the slide palette, a make_slides deck the Office palette.
        mine = ({v.upper() for k, v in pal.items() if k != "CHART"}
                | set(tokens.PRESETS[name]["deck"].values())) - plain
        scores.append((sum(n for c, n in used.items() if c in mine), name))
    scores.sort(reverse=True)
    total = sum(n for c, n in used.items() if c not in plain)
    best, name = scores[0]
    return name if best >= 6 and best >= 0.8 * total and best > scores[1][0] else ""


def _recolour(prs, new: str, log: list[str]) -> None:
    """A deck Bird made, painted again with another of its looks: every colour of its palette, role by role (navy,
    blue, ink, muted…), on the slides and in the charts. Never on the person's own template."""
    old = bird_look(prs)
    if not old:
        log.append(f"refused set_theme theme={new}: this deck was not made by Bird (its colours are its template's); "
                   "use colors / background, or a script")  # fmt: skip
        return
    if "night" in (old, new) and old != new:
        log.append(f"refused set_theme theme={new}: a deck goes from a light look to the dark one (night) or back "
                   "only by being made again (make_slides with its theme)")  # fmt: skip
        return
    if old == new:
        log.append(f"refused set_theme theme={new}: the deck already has this look")
        return
    if prs.core_properties.author == "Bird":
        from birds.canvas import deck_theme

        n = sum(deck_theme.repaint(part._element, old, new) for part in prs.part.package.iter_parts()
                if str(part.partname).startswith(("/ppt/slides/slide", "/ppt/charts/chart"))
                and hasattr(part, "_element"))
        if not n or bird_look(prs) != new:
            raise ValueError("unverified theme")
        log.append(f"set_theme theme {old} -> {new}: {n} colour(s) of the slides and charts painted again")
        return
    pals = _palettes()
    a, b = pals[old], pals[new]
    swap: dict[str, str] = {}
    for role, value in a.items():
        if role == "CHART":
            for x, y in zip(value.split(","), b[role].split(","), strict=False):
                swap.setdefault(x.upper(), y.upper())
        elif role in b:
            swap.setdefault(value.upper(), b[role].upper())
    n = 0
    tag = "{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr"
    for part in prs.part.package.iter_parts():
        name = str(part.partname)
        if not name.startswith(("/ppt/slides/slide", "/ppt/charts/")) or not hasattr(part, "_element"):
            continue
        for el in part._element.iter(tag):
            v = str(el.get("val") or "").upper()
            if v in swap and swap[v] != v:
                el.set("val", swap[v])
                n += 1
        if tokens.PRESETS[old]["head_font"] == "Georgia" and tokens.PRESETS[new]["head_font"] != "Georgia":
            for latin in part._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}latin"):
                if latin.get("typeface") == "Georgia":
                    latin.set("typeface", "Calibri")
    log.append(f"set_theme theme {old} -> {new}: {n} colour(s) of the slides and charts painted again")


def _pptx_theme(prs, op: dict, log: list[str]) -> None:
    if op.get("theme"):
        _recolour(prs, str(op["theme"]), log)
    if isinstance(op.get("colors"), dict):
        part = _pptx_theme_part(prs)
        if part is None:
            log.append("refused set_theme: this deck has no theme part")
        else:
            part._blob = _set_theme_xml(part.blob, op["colors"], log)
    if op.get("background"):
        hexa = _hex(op["background"])
        if hexa is None:
            log.append(f"refused set_theme background={op['background']}: a colour as RRGGBB")
            return
        from pptx.dml.color import RGBColor

        for m in prs.slide_masters:
            fill = m.background.fill
            fill.solid()
            fill.fore_color.rgb = RGBColor.from_string(hexa)
        log.append(f"set_theme background of {len(prs.slide_masters)} master(s) -> {hexa}")


# ------------------------------------------------------------------ writing: .xlsx


def _copy_style(src, dst) -> None:
    if src is not None and src.has_style and not dst.has_style:
        dst._style = copy.copy(src._style)


def number_format(spec) -> str | None:
    """The number format an operation asks for, as the file stores it (« 0.0% », « #,##0 € »); a few plain names
    are understood (« percent », « euro »). None: not a number format."""
    text = str(spec or "").strip()
    named = _FORMAT_NAMES.get(text.lower())
    if named:
        return named
    return text if FORMAT_RE.match(text) and text.count('"') % 2 == 0 and text.count("[") == text.count("]") else None


_OUTSIDE_FUNC = re.compile(r"(?i)^(?:_xlfn\.|_xlws\.)?(?:WEBSERVICE|FILTERXML|HYPERLINK|IMPORT\w*|IMAGE|CALL|"
                           r"REGISTER(?:\.ID)?|EXEC|RTD|DDE\w*|SERVICEWEB|LIEN_HYPERTEXTE|FILTRE\.XML)$")
_OUTSIDE_REF = re.compile(r"\[[^\]]*\][^!\[\]]*!|://|\\\\|\||^'?[A-Za-z]:[\\/]")


def formula_problem(value: str) -> tuple[str, str]:
    """(the formula as the file must store it, why it cannot be written — « » when it can). A formula is checked
    BEFORE it is written: live 11/12/2026, « =AVERAGE(Ventes!B{r-2}:Ventes!B{r}) » (a template, not a formula) made
    the whole edit fail when the file was saved, and the valid chart of the same call was lost with it. French
    function names (« MOYENNE ») are stored under their English name, as Excel does."""
    from openpyxl.formula.tokenizer import Token, Tokenizer

    hint = ("write the formula of the FIRST cell with real A1 references, e.g. =AVERAGE(Ventes!B2:B4): over a range "
            "it is filled down and its references shift by themselves")
    if re.search(r"[{}]", re.sub(r'"[^"]*"', "", value)) and re.search(r"\{[^{}]*[A-Za-z_][^{}]*\}", value):
        return value, f"« {_short(value, 80)} » is a template with {{…}} placeholders, not a formula. How: {hint}"
    try:
        tok = Tokenizer(value)
    except Exception as exc:  # noqa: BLE001 - openpyxl's TokenizerError and whatever a broken formula raises
        return value, f"« {_short(value, 80)} » is not a formula Excel can read ({_short(str(exc), 80)}). How: {hint}"
    depth = 0
    for t in tok.items:
        if t.type in (Token.FUNC, Token.PAREN):
            depth += 1 if t.subtype == Token.OPEN else -1
        if depth < 0:
            break
    if depth != 0:
        return value, f"« {_short(value, 80)} » has unbalanced parentheses. How: {hint}"
    if len(tok.items) == 0:
        return value, "an empty formula"
    # a formula that reaches outside the file is never written, as for a new workbook (birds/harness/office.py
    # ``safe_formula``): text read in the file or on a page could otherwise have a cell send the person's figures
    # out when they open it (=WEBSERVICE("https://…"&B2)), or read another file ([autre.xlsx]Feuil1!A1)
    for t in tok.items:
        if t.type == Token.FUNC and t.subtype == Token.OPEN and _OUTSIDE_FUNC.match(t.value[:-1].strip()):
            return value, (f"« {_short(value, 80)} » calls {t.value[:-1].strip().upper()}, which reaches outside "
                           "the file: Bird writes no such formula")
        if t.type == Token.OPERAND and t.subtype != Token.TEXT and _OUTSIDE_REF.search(t.value):
            return value, (f"« {_short(value, 80)} » refers to another file or program: a formula only reads "
                           "this workbook's own cells")
    from birds.harness.workbook.formula import localized_edits

    edits = localized_edits(tok.items)
    for i, replacement in edits.items():
        tok.items[i].value = replacement
    return (tok.render() if edits else value), ""


def _apply_xlsx(data: bytes, ops: list[dict], log: list[str], checks=None) -> bytes:
    from openpyxl import load_workbook

    from birds.harness.workbook import chartcache, export, model

    wb = load_workbook(io.BytesIO(data))
    formulas = _formulas_of(wb)
    for op in ops:
        # one operation that fails is refused by name with its reason; the others are applied (live 11/12/2026: one
        # invalid formula raised when the file was saved and the whole edit was lost, a valid chart included)
        try:
            _xlsx_op(wb, op, log)
        except Exception as exc:  # noqa: BLE001
            log.append(f"refused {op['op']} on {op.get('id') or 'the file'}: {type(exc).__name__}: "
                       f"{_short(str(exc), 120)}")  # fmt: skip
    written = {k: f for k, f in _formulas_of(wb).items() if formulas.get(k) != f}
    if checks is not None and written:
        checks.extend(_ratio_checks(wb, written))
    book = None
    try:
        if (wb.epoch.year != 1904 and len(wb.worksheets) <= model.MAX_SHEETS
                and (formulas or written or wb.chartsheets or any(ws._charts for ws in wb.worksheets))):
            # Start from the edited cells, with no stale values from an earlier version of this attachment.
            book = model.book_from_openpyxl(wb, "edited.xlsx")
            chartcache.refresh(book)
            log.extend(_formula_notes(wb, written, engine=book.engine))
    except Exception:  # noqa: BLE001 - the computed values are a comfort, never a reason to lose the edit
        log.append("warning: incomplete calculation, check the workbook in Excel")
    out = io.BytesIO()
    wb.save(out)
    if book and book.formula_count():
        try:
            return export.cache_bytes(out.getvalue(), book)
        except Exception:  # noqa: BLE001 - Excel can still recalculate the preserved formulas
            log.append("warning: cached values unavailable, recalculate in Excel")
    return out.getvalue()


def _xlsx_value_problem(value) -> str:
    """openpyxl truncates long strings, serializes non-finite numbers as blanks and rejects some text at save."""
    if isinstance(value, str):
        if len(value) > 32767:
            return "cell text exceeds 32767 characters"
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
            return "a cell contains characters Excel cannot store"
    elif value is not None and not (isinstance(value, (int, float)) and -sys.float_info.max <= value <= sys.float_info.max):
        return "a cell needs text, a finite number, true, false or null"
    return ""


def _xlsx_op(wb, op: dict, log: list[str]) -> None:
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import range_boundaries

    from birds.harness.workbook import refs

    name, oid = op["op"], str(op.get("id") or "").strip()
    m, rg = CELL_RE.match(oid), RANGE_RE.match(oid)
    sheet = refs.split_sheet(oid)[0] if m or rg or oid.endswith("!") else ""
    if sheet and sheet not in wb.sheetnames:
        sheet = sheet.strip()  # a stray space in « Synthèse !A1 »
    bounds = None
    if m or rg:
        bounds = range_boundaries(m.group("cell") if m else f"{rg.group('a')}:{rg.group('b')}")
        c1, r1, c2, r2 = bounds
        if not (1 <= c1 <= c2 <= refs.MAX_COL and 1 <= r1 <= r2 <= refs.MAX_ROW):
            _wrong(op, "xlsx", log)
            return
    if name == "set_theme":
        if op.get("theme"):
            log.append(f"refused set_theme theme={op['theme']}: this look is for Bird presentations only. How: use colors")
        if op.get("background"):
            log.append("refused set_theme background: a workbook has no theme background")
        if isinstance(op.get("colors"), dict) and getattr(wb, "loaded_theme", None):
            wb.loaded_theme = _set_theme_xml(wb.loaded_theme, op["colors"], log)
        elif isinstance(op.get("colors"), dict):
            log.append("refused set_theme: this workbook has no theme part")
        return
    if name == "add_sheet":
        # « Synthèse! » as the id says, « Synthèse » or « Synthèse! » with a stray space (live 11/12/2026: the
        # sheet was created as « Synthèse!  » and every cell written to « Synthèse!A1 » was then refused)
        title = (sheet or oid).strip().rstrip("!").strip().strip("'")
        if not title or len(title) > 31 or title in wb.sheetnames or re.search(r"[\[\]:*?/\\]", title):
            log.append(f"refused add_sheet « {title} »: a new name of 1 to 31 characters, without []:*?/\\")
        else:
            wb.create_sheet(title)
            log.append(f"add_sheet « {title} »")
        return
    if name == "replace_text":
        if (sheet and sheet not in wb.sheetnames) or (not sheet and oid not in ("", "workbook")):
            _wrong(op, "xlsx", log)
            return
        n = 0
        targets = []
        find, replacement = op["find"], op["replace"]
        for ws in ([wb[sheet]] if sheet else wb.worksheets):
            for (r, col), cell in ws._cells.items():
                if bounds and not (r1 <= r <= r2 and c1 <= col <= c2):
                    continue
                if cell.data_type == "s" and isinstance(cell.value, str) and find in cell.value:
                    hits = cell.value.count(find)
                    if len(cell.value) + hits * (len(replacement) - len(find)) > 32767:
                        # openpyxl would silently truncate it, potentially after rewriting other cells
                        log.append(f"refused replace_text on {ws.title}!{cell.coordinate}: text exceeds 32767 characters")
                        return
                    n += hits
                    targets.append(cell)
        for cell in targets:
            cell.value = cell.value.replace(find, replacement)
            cell.data_type = "s"  # replacement text beginning with '=' or '#N/A' is still text
        log.append(f"replace_text « {_short(op['find'], 40)} »: {n} replacement(s)" if n else
                   f"refused replace_text « {_short(op['find'], 40)} »: this text is in no text cell")  # fmt: skip
        return
    if sheet not in wb.sheetnames:
        log.append(f"refused {name} on {oid}: no sheet « {sheet} » in this file (sheets: "
                   f"{', '.join(wb.sheetnames)})" if sheet else f"refused {name} on {oid}: no such cell in "
                   "this file")  # fmt: skip
        return
    ws = wb[sheet]
    fmt = None
    if op.get("format") is not None and name in ("set_value", "set_text", "set_format"):
        fmt = number_format(op.get("format"))
        if fmt is None:
            log.append(f"refused format « {_short(str(op.get('format')), 40)} » on {oid}: not a number format. "
                       "How: 0.0%, #,##0 €, 0.00, dd/mm/yyyy")  # fmt: skip
            if name == "set_format":
                return
    if name in ("set_value", "set_text") and (m or rg):
        value = op.get("value") if name == "set_value" else op.get("text")
        if why := _xlsx_value_problem(value):
            log.append(f"refused {name} on {oid}: {why}")
            return
        if isinstance(value, str) and len(value) > MAX_TEXT:
            log.append(f"refused {oid}: value too long")
            return
        formula = isinstance(value, str) and value.startswith("=") and len(value) > 1
        if formula:
            value, why = formula_problem(value)
            if why:
                log.append(f"refused {name} on {oid}: {why}")
                return
    if name in ("set_value", "set_text") and m:
        cell = ws[m.group("cell")]
        cell.value = value  # its number format, font and fill stay
        if cell.column > 1:
            _copy_style(ws.cell(row=cell.row, column=cell.column - 1), cell)
        if fmt:
            cell.number_format = fmt
        log.append(f"{name} {oid}" + (f" (format {fmt})" if fmt else ""))
    elif name == "set_value" and rg:
        if (c2 - c1 + 1) * (r2 - r1 + 1) > MAX_FILL:
            log.append(f"refused set_value on {oid}: more than {MAX_FILL} cells")
            return
        # A merged cell can reject a write halfway through the range. Refuse the entire operation first.
        if any(mg.min_row <= r2 and mg.max_row >= r1 and mg.min_col <= c2 and mg.max_col >= c1
               for mg in ws.merged_cells.ranges):
            log.append(f"refused set_value on {oid}: merged cells in range, address the top-left cell instead")
            return
        origin = ws.cell(row=r1, column=c1).coordinate
        if formula and r2 > r1:
            # the first cell's formula reading another row of the range (« =B4+C4 » down D2:D13): refused with the
            # formula of the first row (the same check as the Classeur's, workbook/ops.py _first_row_check)
            from birds.harness.workbook.ops import PatchError, _first_row_check
            from birds.harness.workbook.refs import Area

            try:
                _first_row_check(value, Area(sheet, r1, c1, r2, c2))
            except PatchError as exc:
                log.append(f"refused set_value on {oid}: {exc}")
                return
        # every cell's value first (a formula is written for the first cell and filled down / across like a
        # spreadsheet does): a formula that cannot be shifted refuses the range before anything is written
        filled = {(r, c): Translator(value, origin=origin).translate_formula(ws.cell(row=r, column=c).coordinate)
                  if formula else value for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)}  # fmt: skip
        for (r, c), v in filled.items():
            cell = ws.cell(row=r, column=c)
            cell.value = v
            if c > 1:
                _copy_style(ws.cell(row=r, column=c - 1), cell)
            if fmt:
                cell.number_format = fmt
        log.append(f"set_value {oid}: {len(filled)} cell(s)" + (" (formula filled from the first cell)" if formula
                                                                 else "") + (f" (format {fmt})" if fmt else ""))  # fmt: skip
    elif name == "set_format" and (m or rg):
        if (c2 - c1 + 1) * (r2 - r1 + 1) > MAX_FILL:
            log.append(f"refused set_format on {oid}: more than {MAX_FILL} cells")
            return
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                ws.cell(row=r, column=c).number_format = fmt
        log.append(f"set_format {oid}: {fmt}")
    elif name == "add_rows" and oid.endswith("!"):
        # (an empty sheet says max_row 1: its first row is row 1. Live 11/12/2026, second lot: the rows of a new
        # « Synthèse » started in row 2, so every formula written for row 1's layout, =B2/$B$6, read the wrong row)
        last = ws.max_row if ws.max_row > 1 or any(c.value is not None for c in ws[1]) else 0
        width = max(map(len, op["rows"]))
        if last + len(op["rows"]) > refs.MAX_ROW or width > refs.MAX_COL:
            log.append(f"refused add_rows on {oid}: the rows exceed Excel's sheet dimensions")
            return
        # A blank first row can contain a horizontal merge. Its top-left cell is still writable.
        if not last and any(mg.min_col < len(op["rows"][0]) and mg.max_col > mg.min_col
                            for mg in ws.merged_cells.ranges):
            log.append(f"refused add_rows on {oid}: the first row would write inside a merged cell")
            return
        rows = []
        for values in op["rows"]:  # a formula among the cells is checked like set_value's, before any is written
            row = []
            for v in values:
                if isinstance(v, str) and v.startswith("=") and len(v) > 1:
                    v, why = formula_problem(v)
                    if why:
                        log.append(f"refused add_rows on {oid}: {why}")
                        return
                if why := _xlsx_value_problem(v):
                    log.append(f"refused add_rows on {oid}: {why}")
                    return
                row.append(v)
            rows.append(row)
        for i, values in enumerate(rows, 1):
            for j, v in enumerate(values, 1):
                cell = ws.cell(row=last + i, column=j)
                cell.value = v
                if last:
                    _copy_style(ws.cell(row=last, column=j), cell)
        log.append(f"add_rows {oid}: {len(op['rows'])} row(s) added from row {last + 1}")
    elif name == "add_chart" and m:
        _xlsx_chart(wb, ws, m.group("cell"), op, log)
    else:
        _wrong(op, "xlsx", log)


def _is_label(v) -> bool:
    """A cell that names things (a header, a month, a region): text that is not a formula, or a date."""
    import datetime

    return (isinstance(v, str) and bool(v.strip()) and not v.startswith("=")) or isinstance(v, datetime.date)


def _is_number(v) -> bool:
    return (isinstance(v, int | float) and not isinstance(v, bool)) or (isinstance(v, str) and v.startswith("="))


def _xlsx_chart(wb, ws, anchor: str, op: dict, log: list[str]) -> None:
    """A native chart. The model gives the values' range(s) as it reads them in the map; the harness reads the
    cells to tell the header from the data, so that the series hold the numbers only, each named by its column's
    header, with the labels beside them as categories. Live 11/12/2026: « Ventes!B2:F13 » made January's amounts the
    series' names and the series started in February, with categories numbered 1 to 11."""
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference, Series
    from openpyxl.chart.data_source import StrRef
    from openpyxl.chart.series import SeriesLabel
    from openpyxl.utils import get_column_letter, quote_sheetname, range_boundaries

    from birds.harness.workbook import refs

    def bounds(spec: str):
        r = RANGE_RE.match(str(spec or "").strip())
        c = None if r else CELL_RE.match(str(spec or "").strip())
        got = r or c
        sheet, _ = refs.split_sheet(str(spec or ""))
        if sheet and sheet not in wb.sheetnames:
            sheet = sheet.strip()
        if not got or sheet not in wb.sheetnames:
            return None
        c1, r1, c2, r2 = range_boundaries(f"{r.group('a')}:{r.group('b')}" if r else c.group("cell"))
        if not (1 <= c1 <= c2 <= refs.MAX_COL and 1 <= r1 <= r2 <= refs.MAX_ROW):
            return None
        return wb[sheet], c1, r1, c2, r2

    def a1(sh, c1, r1, c2, r2) -> str:
        return f"{sh.title}!{get_column_letter(c1)}{r1}:{get_column_letter(c2)}{r2}"

    kind = op.get("chart") or "bar"
    parts = [x.strip() for x in re.split(r"[,;]", str(op.get("values") or "")) if x.strip()]
    spans = [bounds(x) for x in parts]
    cats = bounds(op["categories"]) if op.get("categories") else None
    # a stray piece among valid ranges (« …,Ventes!A2: ») is left out and said; the chart is refused only when no
    # range is left (live 11/12/2026: the same list was refused twice before the model gave one range)
    ignored = [x for x, b in zip(parts, spans, strict=True) if b is None]
    if any(b is not None for b in spans):
        parts, spans = [x for x in parts if x not in ignored], [b for b in spans if b is not None]
    if not parts or any(x is None for x in spans) or (op.get("categories") and cats is None):
        wrong = next((x for x, b in zip(parts, spans, strict=True) if b is None), "") or (
            str(op.get("categories")) if op.get("categories") and cats is None else str(op.get("values") or ""))
        log.append(f"refused add_chart at {op['id']}: « {_short(wrong, 60)} » is not a range of this file. How: `values` "
                   "is one range (« Ventes!B1:E13 », one series per column) or several separated by commas, "
                   f"`categories` one range (« Ventes!A2:A13 »); sheets: {', '.join(wb.sheetnames)}")  # fmt: skip
        return
    if kind not in ("bar", "line", "pie"):
        from birds.canvas.birdsheet import BookError

        try:
            if ignored:
                raise BookError("include only valid ranges")
            chart = excel_charts.from_ranges(kind, spans, cats, str(op.get("title") or ""))
        except BookError as exc:
            log.append(f"refused add_chart at {op['id']}: {exc}")
            return
        fmt = number_format(op["format"]) if op.get("format") is not None else None
        if fmt and kind not in ("donut", "doughnut") and not kind.startswith("percent_"):
            chart.y_axis.numFmt = fmt
        ws.add_chart(chart, anchor)
        log.append(f"add_chart {kind} at {op['id']}: {', '.join(parts)}"
                   + (f"; categories {a1(*cats)}" if cats else ""))
        return
    series, auto = [], None  # [(sheet, column, first data row, last data row, header cell or None)]
    for sh, c1, r1, c2, r2 in spans:
        r2 = min(r2, max(sh.max_row, r1))
        if cats is None and auto is None and c2 > c1 and all(
                _is_label(sh.cell(row=r, column=c1).value) for r in range(min(r1 + 1, r2), r2 + 1)):  # fmt: skip
            auto = (sh, c1, r1, c1, r2)  # the range's own first column holds the labels: categories, not a series
            c1 += 1
        for c in range(c1, c2 + 1):
            top, head = r1, None
            if _is_label(sh.cell(row=r1, column=c).value) and r2 > r1:
                head, top = (r1, c), r1 + 1  # the range starts on its header
            else:
                r = r1 - 1  # the header is above the data: the first label over an unbroken run of numbers
                while r >= 1 and r1 - r <= 2000 and _is_number(sh.cell(row=r, column=c).value):
                    r -= 1
                if r >= 1 and r1 - r <= 2000 and _is_label(sh.cell(row=r, column=c).value):
                    head = (r, c)
            if not any(_is_number(sh.cell(row=r, column=c).value) for r in range(top, r2 + 1)):
                continue  # a column of text is not a series
            series.append((sh, c, top, r2, head))
    if not series:
        log.append(f"refused add_chart at {op['id']}: no number in {op['values']}. How: `values` are the cells "
                   "that hold the numbers or formulas to plot")  # fmt: skip
        return
    if kind == "pie":
        series = series[:1]
    sh0, _c0, top0, bot0, _h0 = series[0]
    found = ""
    if cats is not None:
        sh, c1, r1, c2, r2 = cats
        if c1 == c2 and r2 - r1 == bot0 - top0 + 1:
            r1 += 1  # the categories were given with their header: the labels start with the data
        elif r1 == r2 and c2 - c1 == bot0 - top0 + 1:
            c1 += 1
        cats = (sh, c1, r1, c2, r2)
    else:
        if auto is not None:
            cats = (auto[0], auto[1], top0, auto[3], bot0)
        else:  # the nearest column on the left whose cells beside the data are labels (months, regions)
            for c in range(series[0][1] - 1, 0, -1):
                cells = [sh0.cell(row=r, column=c).value for r in range(top0, bot0 + 1)]
                if all(_is_label(v) for v in cells):
                    cats = (sh0, c, top0, c, bot0)
                    break
                if any(v is not None and not _is_number(v) for v in cells):
                    break
        found = " (the labels found beside the values)" if cats is not None else ""
    chart = {"bar": BarChart, "line": LineChart, "pie": PieChart}[kind]()
    chart.title = str(op.get("title") or "") or None
    said = []
    for sh, c, top, bot, head in series:
        se = Series(Reference(sh, min_col=c, min_row=top, max_col=c, max_row=bot), title=None)
        label = ""
        if head is not None:
            col = get_column_letter(head[1])
            se.tx = SeriesLabel(strRef=StrRef(f"{quote_sheetname(sh.title)}!${col}${head[0]}"))
            label = f"« {_short(str(sh.cell(row=head[0], column=head[1]).value), 30)} » "
        chart.series.append(se)
        said.append(f"{label}{a1(sh, c, top, c, bot)}")
    if cats is not None:
        chart.set_categories(Reference(cats[0], min_col=cats[1], min_row=cats[2], max_col=cats[3], max_row=cats[4]))
    fmt = number_format(op["format"]) if op.get("format") is not None else None
    if fmt and kind != "pie":
        chart.y_axis.number_format = fmt  # the value axis shows the amounts as the cells do
    chart.width, chart.height = 18, 9
    ws.add_chart(chart, anchor)
    log.append(f"add_chart {kind} at {op['id']}: {len(series)} series {', '.join(said[:8])}"
               + (f"; categories {a1(*cats)}{found}" if cats is not None else "; no categories")
               + (f"; left out, not a range: {', '.join(_short(x, 30) for x in ignored[:4])}" if ignored else ""))  # fmt: skip


def apply(data: bytes, name: str, ops, *, images=None, formula_checks=None) -> tuple[bytes | None, list[str]]:
    """The file with ``ops`` applied (None and the reasons when the operations are malformed or the result does not
    open again). Every refused operation is named in the log (« refused … »); the others are applied."""
    kind = kind_of(name)
    if kind is None:
        return None, ["not a .docx, .pptx or .xlsx file"]
    if not isinstance(ops, list) or len(ops) > OP_SCHEMA["maxItems"]:
        return None, check_ops(ops)
    # insert_chart as models really write it (kind under another key, a header row counted…) is repaired first
    ops = [office_chart_insert.normalize(op) for op in ops]
    if any(isinstance(op, dict) and op.get("op") == "insert_chart" for op in ops):
        # A chart is a snapshot. A combined edit could silently change its source
        # table in the same version, or remove the anchor while it is being used.
        if len(ops) > 8 or any(not isinstance(op, dict) or op.get("op") != "insert_chart" for op in ops):
            return None, ["insert_chart: use a separate call with up to 8 charts, after editing the table"]
    # a malformed operation is refused by its number and its reason, the well-formed ones are applied (nothing is
    # given back only when none is well formed)
    bad = {i: check_ops([op])[0].replace("operation 1:", f"operation {i + 1}:", 1) for i, op in enumerate(ops)
           if check_ops([op])}  # fmt: skip
    if bad and len(bad) == len(ops):
        return None, list(bad.values())
    ops = [op for i, op in enumerate(ops) if i not in bad]
    log: list[str] = [f"refused {why}" for why in bad.values()]
    try:
        check_zip(data)
        if kind == "docx":
            out = _apply_docx(data, ops, log, images)
        elif kind == "pptx":
            out = _apply_pptx(data, ops, log, images)
        else:
            out = _apply_xlsx(data, ops, log, formula_checks)
        items_of(out, name)  # the result must open again: else nothing is given back
    except Exception as exc:  # noqa: BLE001
        return None, log + [f"the edited file does not open: {type(exc).__name__}: {_short(str(exc), 120)}"]
    return out, log


# ------------------------------------------------------------------ the harness's change report


def _theme_colors(data: bytes, counted: dict) -> dict:
    """{slot: RRGGBB} of the file's first theme part, plus « background » (a deck's master background)."""
    out: dict = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            part = next((n for n in ("ppt/theme/theme1.xml", "word/theme/theme1.xml", "xl/theme/theme1.xml")
                         if n in z.namelist()), None)  # fmt: skip
            if part and z.getinfo(part).file_size <= 2_000_000:
                out.update(_theme_of(z.read(part)).get("colors") or {})
    except (zipfile.BadZipFile, KeyError, ValueError):
        pass
    if counted.get("background"):
        out["background"] = counted["background"]
    return out


def facts(data: bytes, name: str) -> dict:
    """What a file holds, counted by opening it (never from what a tool or the model said): the numbers the report
    compares before / after to say what was preserved."""
    kind, items = items_of(data, name)
    types = [it["type"] for it in items]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
    media = sum(n.startswith(("ppt/media/", "word/media/", "xl/media/")) for n in names)
    if kind == "pptx":
        deck = items[0]
        return {"slides": deck["slides"], "masters": deck["masters"], "layouts": len(deck["layouts"]),
                "background": deck.get("background", ""),
                "pictures": types.count("picture"), "tables": types.count("table"), "groups": types.count("group"),
                "charts": types.count("chart"), "media": media,
                "notes": sum(1 for it in items if it["type"] == "notes" and it["text"].strip()),
                "theme": (deck.get("theme") or {}).get("name", "")}  # fmt: skip
    if kind == "docx":
        from docx import Document

        d = Document(io.BytesIO(data))
        charts = len(d.element.body.xpath(".//c:chart"))
        return {"charts": charts, "paragraphs": sum(1 for it in items if it["type"] == "paragraph" and it["text"].strip()),
                "tables": types.count("table"), "pictures": sum(len(it.get("pictures") or []) for it in items),
                "headers": types.count("header"), "footers": types.count("footer"), "media": media,
                "sections": len(d.sections), "styles": len(d.styles),
                "headings": sum(1 for it in items if it["type"] == "paragraph" and
                                str(it.get("style") or "").startswith(("Heading", "Titre", "Title")))}  # fmt: skip
    sheets = [it for it in items if it["type"] == "sheet"]
    return {"sheets": len(sheets), "formulas": sum(s["formulas"] for s in sheets),
            "charts": sum(len(s["charts"]) for s in sheets), "merged": sum(len(s["merged"]) for s in sheets),
            "names": len(items[0].get("names") or []), "media": media,
            "rows": sum(1 for it in items if it["type"] == "row")}  # fmt: skip


_ADDED_OK = {"slides", "paragraphs", "rows", "formulas", "charts", "sheets", "tables", "headings", "notes", "media",
             "pictures", "styles", "names"}  # fmt: skip


def _sig(it: dict) -> str:
    extra = it.get("layout") or it.get("style") or (it.get("formats_all") if it["type"] == "sheet" else "") or ""
    return f"{it['type']}|{extra}|{it.get('look') or ''}|{it.get('text') or ''}|{it.get('alt') or ''}"


def _where(kind: str, items: list[dict], index: int) -> str:
    """Where an item sits, in the person's words: « slide 3 », « sheet Ventes », « table 1 »."""
    it = items[index]
    if kind == "pptx":
        m = re.match(r"s(\d+)", it["id"])
        return f"slide {m.group(1)}" if m else "deck"
    if kind == "xlsx":
        return f"sheet {it['id'].split('!')[0]}" if "!" in it["id"] else "workbook"
    m = re.match(r"t(\d+)", it["id"])
    return f"table {m.group(1)}" if m else {"header": "header", "footer": "footer"}.get(it["type"], "body")


def report(before: bytes, after: bytes, name: str, log: list[str] | None = None, max_changes: int = 40) -> dict:
    """What really changed between two versions of a file, found by opening both: {"kind", "applied", "refused"
    (from the operations' log), "changes" ([{"what": changed | added | removed, "id", "where", "before", "after"}],
    the first ``max_changes``), "counts" ({changed, added, removed}), "preserved" ([{"what", "before", "after",
    "kept"}]), "same" (nothing changed)}. The answer to the person is built from this, never from what was claimed."""
    kind, a = items_of(before, name)
    _, b = items_of(after, name)
    if kind == "docx":
        # An inline illustration is a paragraph in Word's map but a picture in the user's change report.
        # Distinguish it before pairing edits, so a nearby text change cannot swallow an inserted picture.
        for item in a + b:
            if item.get("pictures") and not item.get("text"):
                item.update(type="picture", text=", ".join(item["pictures"]))
            elif item.get("charts") and not item.get("text"):
                item.update(type="chart", text=", ".join(item["charts"]))
    if kind == "pptx":
        # A chart title alone misses every data-only edit. Keep a single readable
        # diff per chart, starting with the actual series and categories changed.
        originals = {x["id"]: x for x in a if x.get("points")}
        for new in b:
            old = originals.get(new["id"])
            if old and new.get("points"):
                keys = [k for k in old["points"] if k in new["points"] and old["points"][k] != new["points"][k]]
                if keys:
                    for item in (old, new):
                        delta = " | ".join(item["points"][k] for k in keys)
                        item["text"] = delta + (" | " + item["text"] if item["text"] else "")
    sa, sb = [_sig(x) for x in a], [_sig(x) for x in b]
    changes: list[dict] = []
    counts = {"changed": 0, "added": 0, "removed": 0}

    def note(what: str, items, idx, old="", new=""):
        if what != "changed" and items[idx]["type"] == "notes" and not str(items[idx].get("text") or "").strip():
            return  # the empty notes page of a slide that came or went: nothing the person wrote
        counts[what] += 1
        if len(changes) < max_changes:
            it = items[idx]
            changes.append({"what": what, "id": it["id"], "type": it["type"], "where": _where(kind, items, idx),
                            "before": _short(old, 200), "after": _short(new, 200)})  # fmt: skip

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sa, sb, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        pairs = min(i2 - i1, j2 - j1) if tag == "replace" else 0
        for k in range(pairs):
            x, y = a[i1 + k], b[j1 + k]
            if x["type"] == y["type"]:
                old = x.get("text") or x.get("layout") or ""
                new = y.get("text") or y.get("layout") or ""
                if x["type"] == "sheet":  # only its number formats make a sheet's own line differ (``_sig``)
                    old, new = (f"format {v.get('formats') or 'General'}" for v in (x, y))
                elif x["type"] == "deck" and x.get("look") != y.get("look"):  # set_theme theme: the look changed
                    old, new = (f"{v.get('look') or 'template'}" for v in (x, y))
                elif x["type"] == "slide" and x.get("look") != y.get("look"):
                    old, new = (v.get("look") or v["layout"] for v in (x, y))
                elif x["type"] in ("deck", "workbook", "table", "group"):
                    old, new = _line(x) or "", _line(y) or ""
                elif old == new and x.get("look") != y.get("look"):  # format_text: the look is the change
                    old, new = (f"{v.get('look') or 'plain'}: {v.get('text') or ''}" for v in (x, y))
                note("changed", b, j1 + k, old, new)
            else:
                note("removed", a, i1 + k, x.get("text") or x["type"])
                note("added", b, j1 + k, "", y.get("text") or y["type"])
        for k in range(i1 + pairs, i2):
            note("removed", a, k, a[k].get("text") or a[k].get("layout") or a[k]["type"])
        for k in range(j1 + pairs, j2):
            note("added", b, k, "", b[k].get("text") or b[k].get("layout") or b[k]["type"])
    # the same item found removed here and added there (a header after a body that grew): one change, not two
    gone = {(c["id"], c["type"]): c for c in changes if c["what"] == "removed"}
    for c in [c for c in changes if c["what"] == "added" and (c["id"], c["type"]) in gone]:
        old = gone.pop((c["id"], c["type"]))
        changes.remove(old)
        c.update(what="changed", before=old["before"])
        counts["added"] -= 1
        counts["removed"] -= 1
        counts["changed"] += 1
    fa, fb = facts(before, name), facts(after, name)
    # the theme's colours and the masters' background are not items of the map's diff: compared on their own. Live
    # 11/12/2026: « set_theme accent1 » was applied and the report showed nothing, so the model, reading no theme
    # change, rebuilt the whole deck with make_slides to « make it blue ».
    ta, tb = _theme_colors(before, fa), _theme_colors(after, fb)
    if ta != tb:
        slots = [k for k in tb if ta.get(k) != tb[k]] + [k for k in ta if k not in tb]
        counts["changed"] += 1
        changes.insert(0, {"what": "changed", "id": "theme", "type": "theme", "where": "",
                           "before": ", ".join(f"{k}={ta.get(k, '')}" for k in slots),
                           "after": ", ".join(f"{k}={tb.get(k, '')}" for k in slots)})  # fmt: skip
        fa = {k: v for k, v in fa.items() if k != "background"}  # a change that was made, not something lost
    # a workbook's charts are not items of its map either: a chart added (or gone) is a change of its own. Live
    # 11/12/2026: two add_chart operations were applied (1 chart → 3) and the report said « nothing changed », so no
    # version was delivered and the model called the same operations again
    ca, cb = fa.get("charts"), fb.get("charts")
    if kind == "xlsx" and isinstance(ca, int) and isinstance(cb, int) and ca != cb:
        what, n = ("added", cb - ca) if cb > ca else ("removed", ca - cb)
        said = [x.split(":", 1)[0].removeprefix("add_chart ").strip() for x in (log or []) if x.startswith("add_chart ")]
        for i in range(n):
            counts[what] += 1
            text = said[i] if what == "added" and i < len(said) else "chart"
            changes.append({"what": what, "id": f"chart{i + 1}", "type": "chart", "where": "",
                            "before": "" if what == "added" else text, "after": text if what == "added" else ""})
    preserved = [{"what": k, "before": fa[k], "after": fb.get(k),
                  "kept": fa[k] == fb.get(k) or (k in _ADDED_OK and isinstance(fa[k], int)
                                                 and isinstance(fb.get(k), int) and fb[k] >= fa[k])}
                 for k in fa]  # fmt: skip
    log = list(log or [])
    notes = ("values ", "warning ")  # what the harness computed on the result (``_formula_notes``): not operations
    return {"kind": kind, "applied": [x for x in log if not x.startswith(("refused", *notes))],
            "refused": [x for x in log if x.startswith("refused")], "changes": changes, "counts": counts,
            "values": [x for x in log if x.startswith("values ")],
            "warnings": [x for x in log if x.startswith("warning ")],
            "preserved": preserved, "facts": fb, "same": before == after or not any(counts.values())}  # fmt: skip
