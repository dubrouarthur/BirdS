"""A canvas deck as a .pptx that looks like the canvas: the same layout per slide (``layouts.pick``), the same
palettes (``PALETTES``, mirrored by the ``.cvt-*`` classes of canvas.css: a test compares them), the same type scale
and grid (1 in = 7.5 % of the slide width = 7.5 cqi in the CSS), the same pictures and credits.

Each theme has its own slide master (background colour of the theme). Charts are native PowerPoint charts (the
office engine's ``native_chart``), so the figures stay editable. Text that would not fit is set smaller, never
left to spill; nothing is added that the canvas does not show (no agenda, no closing slide of its own).
"""

from __future__ import annotations

import datetime as dt
import io
import re

from birds.harness import office as o
from birds.harness import office_deck as od
from birds.harness.office_media import Media, fmt_num

from . import convert, layouts, tokens

IN = 914400
W, H = 12192000, 6858000  # 13.333 x 7.5 in
M = int(0.75 * IN)
CW = W - 2 * M

# one palette per theme: canvas.css (.cvt-<theme>) carries the same values (tests/test_canvas_decks.py)
PALETTES: dict[str, dict[str, str]] = {k: tokens.pptx_palette(tokens.resolve({"base": k})[0])
                                      for k in ("corporate", "forest", "warm", "night", "modern")}  # tokens.PRESETS
HEAD_FONT = {"warm": "Georgia"}  # the others: Calibri (Carlito in the canvas, its metric twin)
FONT = "Calibri"
MONO = "Consolas"
TITLE_MAX = 200  # dsl.MAX_TITLE: a slide title is never cut where the preview shows it whole
# what one slide holds; beyond, the rest goes to the speaker notes and the slide says so (« +4 lignes dans les notes »)
TABLE_MAX, TIMELINE_MAX, CODE_MAX = 20, 8, 30
def _row_size(n: int) -> int:
    """The font size (pt) of a table of ``n`` rows on a slide."""
    return 18 if n <= 6 else 15 if n <= 9 else 12 if n <= 12 else 10 if n <= 16 else 9


def _row_min(n: int) -> float:
    """The smallest height (in) a row of a table of ``n`` rows is drawn at, whatever height is set: one line of its
    font, its margins and the cell's inner padding (measured in LibreOffice: 0.25 in at 9 pt, 0.27 in at 10 pt)."""
    return _row_size(n) * 1.2 / 72 + (0.04 if n > 12 else 0.1) + 0.06


def table_rows(b: dict) -> int:
    """How many rows of the block's table its slide shows (header included): the room under the title (and under
    the reading note, when there is one) holds them at the smallest height a row is drawn at; when some are left
    out, the « +N lignes dans les notes » line takes the last 0.3 in. The table never runs over that line or the
    footer."""
    every = [r for r in ((layouts.main_part(b) or {}).get("rows") or []) if r]
    room = 4.7 - (0.55 if _text_parts(b) else 0)
    if len(every) <= TABLE_MAX and len(every) * _row_min(len(every)) <= room + 0.15:
        return len(every)
    n = min(TABLE_MAX, len(every))
    while n > 1 and n * _row_min(n) > room - 0.3:
        n -= 1
    return n
CODE_BOX = {"night": "1C2440"}  # the code panel stays a distinct panel on the night background (canvas.css)
# a delta pill: (fill, ink) when it goes up / down, darker on the night theme (as .cvt-night .cv-delta)
PILLS = {"light": (("E6F5EC", "1A8A5A"), ("FBE9E6", "B23B2A")), "night": (("17382A", "7FD8A6"), ("3F1E1C", "F2A193"))}


def _pill(c, down: bool) -> tuple[str, str]:
    return PILLS["night" if c.theme == "night" else "light"][1 if down else 0]


def source_of(part: dict) -> str:
    """A chart's source as one line (a string, or {'label', 'url'})."""
    src = part.get("source")
    if isinstance(src, dict):
        src = src.get("label") or src.get("url") or ""
    return str(src or "").strip()[:200]


def more(c, s, left: int, what: str) -> None:
    """A visible line when content did not fit on the slide: nothing is dropped silently, the rest is in the notes."""
    if left <= 0:
        return
    words = {"rows": ("ligne", "row"), "steps": ("étape", "step"), "lines": ("ligne", "line")}[what]
    w = words[1 if c.lang == "en" else 0] + ("s" if left > 1 else "")
    value = f"+{left} {w} in the speaker notes" if c.lang == "en" else f"+{left} {w} dans les notes de l'orateur"
    t = text(s, M, _i(6.62), CW, _i(0.28), value, 11, c.p["muted"], italic=True)
    t.name = "more"


def _plain_table(tbl) -> None:
    """No grid lines and no banding from python-pptx's default style: the cells' own fills draw the table (white
    borders on the night theme otherwise)."""
    from pptx.oxml.ns import qn

    tblPr = tbl._tbl.tblPr
    for k in ("bandRow", "firstRow"):
        tblPr.set(k, "0")
    for row in tbl.rows:
        for cell in row.cells:
            tcPr = cell._tc.get_or_add_tcPr()
            for side in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                for old in tcPr.findall(qn(side)):
                    tcPr.remove(old)
                ln = tcPr.makeelement(qn(side), {"w": "0"})
                ln.append(ln.makeelement(qn("a:noFill"), {}))
                tcPr.append(ln)


def _i(x: float) -> int:
    return int(x * IN)


class _Ctx:
    def __init__(self, prs, doc: dict, media: dict[str, Media], theme: str, lang: str):
        self.prs, self.doc, self.media, self.theme, self.lang = prs, doc, media, theme, lang
        # the deck's design tokens on its theme (tokens.of_doc): no tokens, exactly PALETTES[theme]
        self.pal = tokens.of_doc({**doc, "theme": theme})[0]
        self.p = tokens.pptx_palette(self.pal) if self.pal.custom else PALETTES.get(theme, PALETTES["corporate"])
        self.office = tokens.office_c(self.pal)
        custom_head = self.pal.head_font != tokens.PRESETS[theme]["head_font"]
        self.head_font = tokens.office_font(self.pal.head_font) if custom_head else HEAD_FONT.get(theme, FONT)
        self.body_font = tokens.office_font(self.pal.body_font)
        self.total = len(doc.get("blocks") or []) + 1
        self.sections = 0
        self.layout = prs.slide_layouts[5]  # « Title Only »: real slide titles (outline view, screen readers)


# ------------------------------------------------------------------ drawing helpers


def text(slide, x, y, w, h, value: str, size: float, color: str, *, bold=False, align=None, anchor=None,
         spacing=None, font=FONT, italic=False, track=0):  # fmt: skip
    tb = o._tb(slide, x, y, w, h, anchor)
    par(tb.text_frame, value, size, color, bold=bold, align=align, spacing=spacing, font=font, italic=italic,
        track=track)  # fmt: skip
    return tb


def par(tf, value: str, size: float, color: str, *, bold=False, first=True, align=None, spacing=None, font=FONT,
        italic=False, after=0, track=0):  # fmt: skip
    p = o._par(tf, value, size, color, bold=bold, first=first, align=align, spacing=spacing, after=after, track=track)
    for r in p.runs:
        r.font.name = font
        if italic:
            r.font.italic = True
    return p


def fit(value: str, width: int, height: int, start: float, floor: float = 12, spacing: float = 1.15,
        avg: float = 0.5) -> float:  # fmt: skip
    size = start
    while size > floor and o._height(o._lines(o.plain(value), size, width, avg), size, spacing) > height:
        size -= 1
    return size


def box(slide, x, y, w, h, color: str | None, rounded: float | None = None):
    from pptx.enum.shapes import MSO_SHAPE

    if rounded is None:
        return o._box(slide, x, y, w, h, color)
    s = o._shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, color)
    s.adjustments[0] = rounded
    return s


def oval(slide, x, y, d, color: str):
    from pptx.enum.shapes import MSO_SHAPE

    return o._shape(slide, MSO_SHAPE.OVAL, x, y, d, d, color)


def arrow(slide, x1, x2, y, color: str):
    """A straight connector from (x1, y) to (x2, y) ending in a triangle head: an arrow PowerPoint edits as one."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.oxml.ns import qn
    from pptx.util import Pt

    if x2 <= x1:
        return None
    cn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, int(x1), int(y), int(x2), int(y))
    cn.line.color.rgb = RGBColor.from_string(color)
    cn.line.width = Pt(2.25)
    ln = cn.line._get_or_add_ln()
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    cn.name = "step-arrow"
    return cn


def title_box(c: _Ctx, slide, value: str, x, y, w, h, size, color, anchor="b", align=None, caps=False):
    """The slide's title in its title placeholder (moved to the frame, drawn above the decoration)."""
    t = slide.shapes.title
    t.left, t.top, t.width, t.height = int(x), int(y), int(w), int(h)
    sp = t._element
    tree = sp.getparent()
    tree.remove(sp)
    tree.append(sp)
    o._plain_frame(t.text_frame, od._anchor(anchor))
    p = par(t.text_frame, value, size, color, bold=True, spacing=0.95, font=c.head_font if not caps else FONT,
            align=align)
    if caps:  # an eyebrow: small capitals drawn by PowerPoint, the title text kept as written
        for r in p.runs:
            r._r.get_or_add_rPr().set("cap", "all")
            r._r.get_or_add_rPr().set("spc", "120")
    return t


def head(c: _Ctx, slide, title: str, x=M, w=CW, color=None):
    """Title (bottom-aligned at 1.55 in) and the short accent bar under it: the frame of an ordinary slide."""
    value = o._cut(title or "", TITLE_MAX)  # the preview shows the whole title: fit() shrinks, never a cut
    size = fit(value, w, _i(0.95), 30, 14, 0.95, 0.52)
    title_box(c, slide, value, x, _i(0.55), w, _i(0.98), size, color or c.p["head"])
    box(slide, x, _i(1.66), _i(0.7), _i(0.06), c.p["accent"])


def slide_source(c: _Ctx) -> dict | None:
    """The one source a slide cites (``block.cite``, set by citations.attach): its entry in ``doc.sources``."""
    cite = (getattr(c, "block", None) or {}).get("cite") or []
    if len(cite) != 1:
        return None
    return next((x for x in c.doc.get("sources") or [] if x.get("n") == cite[0]), None)


def source_label(src: dict, lang: str) -> str:
    """« Source : Wikipédia · CC BY-SA 4.0 » (EN « Source: … »)."""
    bits = " · ".join(x for x in (src.get("site") or src.get("domain"), src.get("licence")) if x)
    return ("Source: " if lang == "en" else "Source : ") + bits


def footer(c: _Ctx, slide, n: int, dark=False, x0=M, x1=W - M):
    color = c.p["on-dark"] if dark else c.p["muted"]
    src = slide_source(c)
    if src:  # the slide's single source, linked, in place of the deck title (the preview's footer line)
        tb = text(slide, x0, _i(6.93), (x1 - x0) - _i(1.3), _i(0.26), o._cut(source_label(src, c.lang), 90), 10, color)
        link_runs(tb, src.get("url"))
        tb.name = "source"
    else:
        text(slide, x0, _i(6.93), (x1 - x0) - _i(1.3), _i(0.26), o._cut(c.doc.get("title") or "", 80), 10, color)
    from pptx.enum.text import PP_ALIGN

    text(slide, x1 - _i(1.2), _i(6.93), _i(1.2), _i(0.26), f"{n} / {c.total}", 10, color, align=PP_ALIGN.RIGHT)


def bg(slide, color: str):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = o._rgb(color)


def credit_line(m: Media, lang: str, limit: int = 120) -> str:
    """« Photo : Pymouss, F. Lamiot · CC BY-SA 3.0 · Wikimedia Commons »: the author is shortened first, the
    licence and the host are never cut (seen: « … CC BY-SA 3.0 — » in the .pptx)."""
    bits = [x.strip() for x in str(m.credit or "").split(" — ") if x.strip()]
    line = od._credit_line(m, lang)
    if len(line) <= limit or len(bits) < 3:
        return line.replace(" — ", " · ")
    author, tail = bits[0], " · ".join(bits[1:])
    room = max(12, limit - (len(line) - len(m.credit)) - len(tail) - 3)
    author = author if len(author) <= room else author[:room].rsplit(" ", 1)[0].rstrip(" ,;") + "…"
    return od._credit_line(Media(**{**m.__dict__, "credit": f"{author} — {tail}"}), lang).replace(" — ", " · ")


def link_runs(tb, url: str) -> None:
    """Every run of a text box opens ``url`` (an https address only)."""
    if not str(url or "").startswith("https://"):
        return
    for p in tb.text_frame.paragraphs:
        for r in p.runs:
            r.hyperlink.address = url


def credit(c: _Ctx, slide, m: Media, x, y, w, h=None, *, band=True, color="FFFFFF", align=None):
    """A picture's credit as one small linked line; on a dark band at the picture's foot when ``band``."""
    value = credit_line(m, c.lang)
    if not value:
        return None
    if band:
        hh = _i(0.26)
        b = o._box(slide, x, y - hh, w, hh, "000000")
        od._alpha(b, 0.45)
        tb = o._tb(slide, x + _i(0.12), y - hh, w - _i(0.24), hh, od._anchor("m"))
        o._par(tb.text_frame, value, 8, color)
    else:
        tb = text(slide, x, y, w, h or _i(0.25), value, 8, color, align=align)
    link_runs(tb, m.source)
    tb.name = "credit"
    return tb


def picture(c: _Ctx, slide, mid: str | None, x, y, w, h, credit_on=True, **kw):
    m = c.media.get(mid or "")
    if m is None:
        return None
    od._picture(slide, m, x, y, w, h, focus=0.4)
    if kw.get("credit", credit_on) and m.credit:
        credit(c, slide, m, x, y + h, w)
    return m


def items_list(c: _Ctx, slide, parts: list[dict], x, y, w, h, size: float = 20, color=None, center=False):
    """Lists, paragraphs, sub-headings and callouts of a slide, top to bottom, set smaller until they fit."""
    color = color or c.p["ink"]
    rows: list[tuple[str, str]] = []  # (kind, text)
    for p in parts:
        t = p.get("t")
        if t == "list":
            for k, it in enumerate(p.get("items") or []):
                if it.strip():
                    rows.append(("sub" if it.startswith("  ") else ("num" if p.get("ordered") else "dot"),
                                 it.strip() if not p.get("ordered") else f"{k + 1}|{it.strip()}"))  # fmt: skip
        elif t == "heading":
            rows.append(("head", p.get("text") or ""))
        elif t == "callout":
            rows.append(("callout", p.get("text") or ""))
        elif t == "text":
            rows.append(("text", p.get("text") or ""))
    if not rows:
        return
    pad = _i(0.42)

    def height(sz: float) -> int:
        total = 0
        for kind, val in rows:
            s = sz * (0.85 if kind == "sub" else 1)
            ww = w - (pad if kind in ("dot", "num", "sub") else 0) - (_i(0.5) if kind == "callout" else 0)
            total += o._height(o._lines(o.plain(val.split("|", 1)[-1]), s, ww), s, 1.2) + _i(0.16)
            total += _i(0.3) if kind == "callout" else 0
        return total

    while size > 13 and height(size) > h:
        size -= 1
    cy = y + max(0, (h - height(size)) // 2) if center and height(size) < h * 0.6 else y
    for kind, val in rows:
        s = size * (0.85 if kind == "sub" else 1)
        if kind in ("dot", "sub", "num"):
            indent = _i(0.35) if kind == "sub" else 0
            if kind == "num":
                n, val = val.split("|", 1)
                d = _i(0.3)
                oval(slide, x + indent, cy + _i(0.02), d, c.p["accent"])
                from pptx.enum.text import PP_ALIGN

                text(slide, x + indent, cy + _i(0.02), d, d, n, 11, "FFFFFF", bold=True, align=PP_ALIGN.CENTER,
                     anchor=od._anchor("m"))  # fmt: skip
            else:
                d = _i(0.1)
                dot = oval(slide, x + indent + _i(0.04), cy + int(s * 0.62 / 72 * IN) - d // 2, d,
                           c.p["accent"] if kind == "dot" else None)  # fmt: skip
                if kind == "sub":
                    dot.line.color.rgb = o._rgb(c.p["accent"])
            hh = o._height(o._lines(o.plain(val), s, w - pad - indent), s, 1.2)
            text(slide, x + pad + indent, cy, w - pad - indent, hh + _i(0.05), val, s,
                 c.p["muted"] if kind == "sub" else color, spacing=1.08)  # fmt: skip
            cy += hh + _i(0.16)
        elif kind == "callout":
            hh = o._height(o._lines(o.plain(val), s, w - _i(0.5)), s, 1.2)
            box(slide, x, cy, w, hh + _i(0.3), c.p["tint"])
            box(slide, x, cy, _i(0.07), hh + _i(0.3), c.p["accent"])
            text(slide, x + _i(0.3), cy + _i(0.15), w - _i(0.5), hh + _i(0.05), val, s, color, spacing=1.08)
            cy += hh + _i(0.46)
        else:
            bold = kind == "head"
            hh = o._height(o._lines(o.plain(val), s, w), s, 1.2)
            text(slide, x, cy, w, hh + _i(0.05), val, s, c.p["head"] if bold else color, bold=bold, spacing=1.08,
                 font=c.head_font if bold else FONT)  # fmt: skip
            cy += hh + _i(0.16)


def _text_parts(b: dict) -> list[dict]:
    return [p for p in b.get("parts") or [] if p.get("t") in layouts.TEXT]


def _images(b: dict) -> list[dict]:
    return [p for p in b.get("parts") or [] if p.get("t") == "image"]


# ------------------------------------------------------------------ the layouts


def draw_bullets(c, s, b, n):
    head(c, s, b.get("title"))
    n_items = sum(len(p.get("items") or [1]) for p in _text_parts(b))
    items_list(c, s, _text_parts(b), M, _i(2.05), _i(10.4), _i(4.55), 24 if n_items <= 4 else 21, center=True)


def draw_columns(c, s, b, n):
    head(c, s, b.get("title"))
    items = [x for p in _text_parts(b) if p.get("t") == "list" for x in p.get("items") or [] if x.strip()]
    half = (len(items) + 1) // 2
    gw = (CW - _i(0.6)) // 2
    for k, chunk in enumerate((items[:half], items[half:])):
        items_list(c, s, [{"t": "list", "items": chunk}], M + k * (gw + _i(0.6)), _i(2.05), gw, _i(4.55), 18)


def draw_statement(c, s, b, n):
    from pptx.enum.text import PP_ALIGN

    p = _text_parts(b)[0]
    value = p.get("text") if p.get("t") != "list" else (p.get("items") or [""])[0].strip()
    box(s, M, _i(1.45), _i(0.7), _i(0.06), c.p["accent"])
    t = o._cut(b.get("title") or "", TITLE_MAX)
    title_box(c, s, t, M, _i(0.9), CW, _i(0.45), fit(t.upper(), CW, _i(0.45), 13, 8, 1.0, 0.62), c.p["accent"],
              caps=True)  # fmt: skip
    size = fit(value, _i(10.6), _i(4.2), 40, 22, 1.15, 0.5)
    text(s, M, _i(1.85), _i(10.6), _i(4.4), value, size, c.p["head"], bold=True, anchor=od._anchor("m"),
         spacing=1.12, font=c.head_font, align=PP_ALIGN.LEFT)  # fmt: skip


def draw_section(c, s, b, n):
    c.sections += 1
    bg(s, c.p["dark"])
    img = next(iter(_images(b)), None)
    if not (img and picture(c, s, img.get("media"), _i(7.6), 0, W - _i(7.6), H, credit=True)):
        img = None
        od._alpha(oval(s, W - _i(4.6), -_i(1.9), _i(6.2), c.p["accent"]), 0.18)  # a soft disc of the accent colour
    t = o._cut(b.get("title") or "", TITLE_MAX)
    sub = " ".join(p.get("text") or " ".join(p.get("items") or []) for p in _text_parts(b))
    # like the preview: the title sits low on the slide (its last line just above the subtitle), the number and
    # the accent bar right above it
    bottom = _i(5.75) if sub else _i(6.3)
    size = fit(t, _i(6.6), _i(2.6), 44, 22, 0.95)
    th = min(_i(2.6), o._height(o._lines(o.plain(t), size, _i(6.6), 0.5), size, 0.95) + _i(0.1))
    top = bottom - th
    text(s, M, top - _i(1.55), _i(3), _i(1.1), f"{c.sections:02d}", 66, c.p["accent2"], bold=True, font=c.head_font)
    box(s, M, top - _i(0.3), _i(0.7), _i(0.06), c.p["accent"])
    title_box(c, s, t, M, top, _i(6.6), th, size, "FFFFFF", anchor="b")
    if sub:
        text(s, M, _i(5.9), _i(6.6), _i(0.8), o._cut(sub, 160), 16, c.p["on-dark"])
    footer(c, s, n, dark=True, x1=_i(7.2) if img else W - M)


def draw_closing(c, s, b, n):
    bg(s, c.p["dark"])
    img = next(iter(_images(b)), None)
    m = c.media.get((img or {}).get("media") or "")
    if m is not None:
        od._picture(s, m, 0, 0, W, H, focus=0.4)
        veil = box(s, 0, 0, W, H, c.p["dark"])
        od._gradient(veil, [(0, c.p["dark"], 0.35), (1, c.p["dark"], 0.92)], 0)
        if m.credit:
            from pptx.enum.text import PP_ALIGN

            credit(c, s, m, _i(6.5), _i(0.3), W - _i(6.5) - M, _i(0.25), band=False, color=c.p["on-dark"],
               align=PP_ALIGN.RIGHT)
    else:
        od._alpha(oval(s, -_i(2.2), _i(3.4), _i(6.4), c.p["accent"]), 0.22)
    box(s, M, _i(2.25), _i(0.9), _i(0.08), c.p["accent2"])
    t = o._cut(b.get("title") or "", TITLE_MAX)
    title_box(c, s, t, M, _i(2.5), _i(10.5), _i(1.7), fit(t, _i(10.5), _i(1.7), 54, 24, 0.95), "FFFFFF", anchor="t")
    parts = _text_parts(b)
    if parts:
        items_list(c, s, parts, M, _i(4.35), _i(9.5), _i(2.2), 20, c.p["on-dark"])
    footer(c, s, n, dark=True)


def draw_agenda(c, s, b, n):
    head(c, s, b.get("title"))
    items = [x.strip() for p in _text_parts(b) if p.get("t") == "list" for x in p.get("items") or []
             if x.strip() and not x.startswith("  ")][:8]  # fmt: skip
    cols = 2 if len(items) > 4 else 1
    per = (len(items) + cols - 1) // cols
    gw = (CW - _i(0.8)) // cols
    rh = min(_i(1.05), _i(4.5) // max(1, per))
    for k, it in enumerate(items):
        col, row = divmod(k, per)
        x, y = M + col * (gw + _i(0.8)), _i(2.1) + row * rh
        text(s, x, y, _i(0.9), rh, f"{k + 1:02d}", 30, c.p["accent"], bold=True, font=c.head_font,
             anchor=od._anchor("m"))  # fmt: skip
        text(s, x + _i(1.0), y, gw - _i(1.0), rh, o._cut(it, 90), fit(it, gw - _i(1.0), rh, 22, 14), c.p["ink"],
             anchor=od._anchor("m"))  # fmt: skip
        box(s, x + _i(1.0), y + rh - _i(0.04), gw - _i(1.0), 9525, c.p["hair"])


def draw_figure(c, s, b, n):
    from pptx.enum.text import PP_ALIGN

    head(c, s, b.get("title"))
    main = layouts.main_part(b) or {}
    k = (main.get("items") or [{}])[0]
    img = next(iter(_images(b)), None)
    m = c.media.get((img or {}).get("media") or "")
    rest = [p for p in _text_parts(b)]
    # the figure keeps its half when text or a picture sits on the right (audit: the value ran under the list)
    w = _i(6.4) if m is not None or rest else CW
    if m is not None:
        picture(c, s, img.get("media"), _i(7.6), 0, W - _i(7.6), H)
    value = k.get("value") or ""
    size = fit(value, w, _i(2.2), 120, 60, 0.9, 0.55)
    text(s, M, _i(2.0), w, _i(2.4), value, size, c.p["accent"], bold=True, font=c.head_font,
         anchor=od._anchor("b"), spacing=0.9)  # fmt: skip
    text(s, M, _i(4.55), w, _i(1.1), k.get("label") or "", 24, c.p["ink"], spacing=1.1)
    if k.get("delta"):
        down = bool(re.match(r"^[-−]", k["delta"]))
        pill = box(s, M, _i(5.75), _i(1.6), _i(0.45), _pill(c, down)[0], 0.5)
        pill.name = "delta"
        text(s, M, _i(5.75), _i(1.6), _i(0.45), k["delta"], 14, _pill(c, down)[1], bold=True,
             align=PP_ALIGN.CENTER, anchor=od._anchor("m"))  # fmt: skip
    if rest and m is None:
        items_list(c, s, rest, _i(7.4), _i(2.3), W - _i(7.4) - M, _i(3.6), 18)
    footer(c, s, n, x1=_i(7.2) if m else W - M)


def draw_kpis(c, s, b, n):
    from .birddeck import text_width

    head(c, s, b.get("title"))
    items = ((layouts.main_part(b) or {}).get("items") or [])[:6]
    compact = len(items) > 4  # the DSL accepts six. Five and six use a second row, just as on screen.
    k = 3 if compact else max(1, len(items))
    gap = _i(0.35)
    tw = (CW - gap * (k - 1)) // k
    rest = _text_parts(b)
    if compact:
        top, stride = (_i(2.0), _i(1.7)) if rest else (_i(2.2), _i(2.2))
        value_h, label_h, delta_h = (_i(0.56), _i(0.54), _i(0.33)) if rest else (_i(0.75), _i(0.7), _i(0.4))
        value_pt, label_pt, delta_pt = (32, 14, 12) if rest else (40, 16, 13)
    else:
        top, stride = _i(2.25 if rest else 2.7), 0
        value_h, label_h, delta_h = _i(1.1), _i(1.0), _i(0.5)
        value_pt, label_pt, delta_pt = 60, 20, 14
    # Keep one shared baseline and scale so a longer figure doesn't look less important than its peers.
    widest = max((text_width(it.get("value") or "", value_pt, True) for it in items), default=0)
    size = max(14, value_pt * min(1.0, tw / IN / max(widest, 0.01)))
    for j, it in enumerate(items):
        x, y = M + (j % k) * (tw + gap), top + (j // k) * stride
        text(s, x, y, tw, value_h, it.get("value") or "", size, c.p["accent"], bold=True, font=c.head_font,
             anchor=od._anchor("b"))
        label = it.get("label") or ""
        h = label_h if it.get("delta") else label_h + delta_h
        text(s, x, y + value_h, tw, h, label, fit(label, tw, h, label_pt, 11, 1.1), c.p["ink"], spacing=1.1)
        if it.get("delta"):
            down = bool(re.match(r"^[-−]", it["delta"]))
            text(s, x, y + value_h + label_h, tw, delta_h, it["delta"], fit(it["delta"], tw, delta_h, delta_pt, 11),
                 c.pal.neg if down else c.pal.pos, bold=True)
    if rest:
        items_list(c, s, rest, M, _i(5.2), CW, _i(1.4), 16)


def draw_versus(c, s, b, n):
    from pptx.enum.text import PP_ALIGN

    head(c, s, b.get("title"))
    cols = layouts.columns_of(b)[:2]
    gap = _i(0.9)
    cw = (CW - gap) // 2
    y, ch = _i(2.1), _i(4.45)
    for j, col in enumerate(cols):
        x = M + j * (cw + gap)
        box(s, x, y, cw, ch, c.p["tint"] if j == 0 else c.p["soft"], 0.05)
        text(s, x + _i(0.4), y + _i(0.35), cw - _i(0.8), _i(0.6), col.get("title") or "", 24,
             c.p["accent"] if j else c.p["head"], bold=True, font=c.head_font)  # fmt: skip
        items_list(c, s, [{"t": "list", "items": col.get("items") or []}], x + _i(0.4), y + _i(1.15), cw - _i(0.8),
                   ch - _i(1.4), 20)  # fmt: skip
    d = _i(0.85)
    cx = M + cw + gap // 2 - d // 2
    oval(s, cx, y + ch // 2 - d // 2, d, c.p["accent"])
    text(s, cx, y + ch // 2 - d // 2, d, d, "VS", 18, "FFFFFF", bold=True, align=PP_ALIGN.CENTER,
         anchor=od._anchor("m"))  # fmt: skip


def draw_compare(c, s, b, n):
    head(c, s, b.get("title"))
    cols = layouts.columns_of(b)[:3]
    k = max(1, len(cols))
    gap = _i(0.3)
    cw = (CW - gap * (k - 1)) // k
    y = _i(2.1)
    for j, col in enumerate(cols):
        x = M + j * (cw + gap)
        box(s, x, y, cw, _i(0.7), c.p["head"] if c.theme != "night" else c.p["soft"], 0.12)
        text(s, x + _i(0.25), y, cw - _i(0.5), _i(0.7), col.get("title") or "", 18, "FFFFFF", bold=True,
             anchor=od._anchor("m"), font=c.head_font)  # fmt: skip
        items_list(c, s, [{"t": "list", "items": col.get("items") or []}], x + _i(0.15), y + _i(0.95), cw - _i(0.3),
                   _i(3.6), 17)  # fmt: skip


def draw_timeline(c, s, b, n):
    head(c, s, b.get("title"))
    every = (layouts.main_part(b) or {}).get("items") or []
    items = every[:TIMELINE_MAX]
    more(c, s, len(every) - len(items), "steps")
    k = max(1, len(items))
    gw = CW // k
    ly = _i(2.75)
    box(s, M, ly, CW, _i(0.05), c.p["soft"])
    for j, it in enumerate(items):
        x = M + j * gw
        d = _i(0.26)
        oval(s, x, ly - d // 2 + _i(0.025), d, c.p["accent"])
        when = it.get("when") or ""
        date_w = gw - _i(0.25)
        date_size = fit(when, date_w, _i(0.62), 20, 12, 1, 0.56)
        text(s, x, ly + _i(0.31), date_w, _i(0.62), when, date_size, c.p["accent"], bold=True, font=c.head_font)
        what = it.get("what") or ""
        text(s, x, ly + _i(1.0), gw - _i(0.25), _i(2.8), what, fit(what, gw - _i(0.25), _i(2.8), 17, 9, 1.15, 0.56), c.p["ink"],
             spacing=1.1)  # fmt: skip


def draw_steps(c, s, b, n):
    from pptx.enum.text import PP_ALIGN

    head(c, s, b.get("title"))
    items = layouts.items_of(b)[:6]
    k = max(1, len(items))
    gw = CW // k
    d = _i(0.7)
    y = _i(2.25)
    for j, it in enumerate(items):
        x = M + j * gw
        if j:  # a process reads left to right: a real arrow from one step to the next (a connector PowerPoint keeps)
            arrow(s, x - gw + d + _i(0.12), x - _i(0.12), y + d // 2, c.p["muted"])
        oval(s, x, y, d, c.p["accent"])
        text(s, x, y, d, d, str(j + 1), 22, "FFFFFF", bold=True, align=PP_ALIGN.CENTER, anchor=od._anchor("m"),
             font=c.head_font)  # fmt: skip
        t = it.get("title") or ""
        text(s, x, y + d + _i(0.3), gw - _i(0.3), _i(0.8), t, fit(t, gw - _i(0.3), _i(0.8), 20, 13), c.p["head"],
             bold=True, font=c.head_font)  # fmt: skip
        if it.get("text"):
            text(s, x, y + d + _i(1.15), gw - _i(0.3), _i(2.2), it["text"], fit(it["text"], gw - _i(0.3), _i(2.2), 16, 11),
                 c.p["muted"], spacing=1.1)  # fmt: skip


def draw_cards(c, s, b, n):
    head(c, s, b.get("title"))
    items = layouts.items_of(b)[:6]
    k = len(items)
    per = 3 if k in (3, 5, 6) else 2 if k in (2, 4) else 3
    rows = (k + per - 1) // per
    gap = _i(0.3)
    cw = (CW - gap * (per - 1)) // per
    ch = (_i(4.5) - gap * (rows - 1)) // max(1, rows)
    for j, it in enumerate(items):
        r, col = divmod(j, per)
        x, y = M + col * (cw + gap), _i(2.1) + r * (ch + gap)
        box(s, x, y, cw, ch, c.p["tint"], 0.06)
        bar = box(s, x, y, cw, _i(0.07), c.p["accent"])  # an accent edge, no initial badge (audit 04/12/2026)
        bar.name = "card-edge"
        t = it.get("title") or ""
        text(s, x + _i(0.3), y + _i(0.35), cw - _i(0.6), _i(0.6), t, fit(t, cw - _i(0.6), _i(0.6), 19, 13), c.p["head"],
             bold=True, font=c.head_font)  # fmt: skip
        if it.get("text"):
            hh = max(_i(0.3), ch - _i(1.2))
            text(s, x + _i(0.3), y + _i(1.0), cw - _i(0.6), hh, it["text"], fit(it["text"], cw - _i(0.6), hh, 15, 10),
                 c.p["muted"], spacing=1.1)  # fmt: skip


def draw_quote(c, s, b, n):
    main = layouts.main_part(b) or {}
    img = next(iter(_images(b)), None)
    m = c.media.get((img or {}).get("media") or "")
    w = _i(6.6) if m else _i(10.8)
    if m is not None:
        picture(c, s, img.get("media"), _i(7.9), 0, W - _i(7.9), H)
    t = o._cut(b.get("title") or "", TITLE_MAX)
    title_box(c, s, t, M, _i(0.7), w, _i(0.4), fit(t.upper(), w, _i(0.4), 13, 8, 1.0, 0.62), c.p["accent"], caps=True)
    text(s, M - _i(0.1), _i(1.1), _i(1.4), _i(1.4), "“", 120, c.p["accent"], bold=True, font="Georgia")
    q = main.get("text") or ""
    text(s, M + _i(0.2), _i(2.35), w - _i(0.2), _i(3.0), q, fit(q, w - _i(0.2), _i(3.0), 32, 18, 1.2), c.p["head"],
         italic=True, font="Georgia", spacing=1.18)  # fmt: skip
    if main.get("by"):
        box(s, M + _i(0.2), _i(5.65), _i(0.5), _i(0.04), c.p["accent"])
        text(s, M + _i(0.85), _i(5.45), w - _i(0.9), _i(0.45), main["by"], 18, c.p["muted"], anchor=od._anchor("m"))
    footer(c, s, n, x1=_i(7.6) if m else W - M)


def draw_image_side(c, s, b, n, left: bool):
    img = _images(b)[0]
    iw = _i(5.9)
    ix = 0 if left else W - iw
    picture(c, s, img.get("media"), ix, 0, iw, H)
    if not c.media.get(img.get("media") or ""):
        box(s, ix, 0, iw, H, c.p["soft"])
    tx = iw + _i(0.65) if left else M
    tw = (W - M - tx) if left else (W - iw - _i(0.65) - M)
    head(c, s, b.get("title"), tx, tw)
    items_list(c, s, _text_parts(b), tx, _i(2.05), tw, _i(4.55), 19)
    footer(c, s, n, x0=tx, x1=tx + tw)


def draw_image_full(c, s, b, n):
    img = _images(b)[0]
    m = c.media.get(img.get("media") or "")
    bg(s, c.p["dark"])
    if m is not None:
        od._picture(s, m, 0, 0, W, H, focus=0.4)
    veil = box(s, 0, 0, W, H, "000000")
    od._gradient(veil, [(0, "000000", 0.0), (0.5, "000000", 0.15), (1, "000000", 0.78)], 90)
    if m is not None and m.credit:
        from pptx.enum.text import PP_ALIGN

        credit(c, s, m, _i(5.5), _i(0.3), W - _i(5.5) - M, _i(0.25), band=False, color="FFFFFF",
               align=PP_ALIGN.RIGHT)
    t = o._cut(b.get("title") or "", TITLE_MAX)
    box(s, M, _i(4.35), _i(0.7), _i(0.06), c.p["accent2"])
    title_box(c, s, t, M, _i(4.55), _i(10.5), _i(1.2), fit(t, _i(10.5), _i(1.2), 40, 18, 0.95), "FFFFFF", anchor="t")
    parts = _text_parts(b)
    if parts:
        p = parts[0]
        v = p.get("text") if p.get("t") != "list" else " ".join(p.get("items") or [])
        text(s, M, _i(5.8), _i(10.5), _i(0.8), o._cut(v, 200), 18, "FFFFFF", spacing=1.1)
    footer(c, s, n, dark=True)


def draw_image_grid(c, s, b, n):
    head(c, s, b.get("title"))
    imgs = _images(b)[:4]
    k = len(imgs)
    gap = _i(0.25)
    gw = (CW - gap * (k - 1)) // k
    gh = _i(4.1)
    for j, img in enumerate(imgs):
        x = M + j * (gw + gap)
        m = picture(c, s, img.get("media"), x, _i(2.05), gw, gh)
        if m is None:
            box(s, x, _i(2.05), gw, gh, c.p["soft"], 0.04)
        cap = img.get("caption") or img.get("alt") or ""
        if cap:
            text(s, x, _i(2.05) + gh + _i(0.1), gw, _i(0.4), o._cut(cap, 80), 12, c.p["muted"])


def draw_chart(c, s, b, n):
    head(c, s, b.get("title"))
    main = layouts.main_part(b) or {}
    rest = _text_parts(b)
    spec = {key: main[key] for key in ("type", "columns", "rows", "unit", "title", "source", "look", "alt", "src")
            if main.get(key)}  # fmt: skip
    cw = _i(7.7) if rest else CW
    src = source_of(main)
    token = o._THEME.set(c.office)
    try:
        od.native_chart(s, spec, M, _i(2.0), cw, _i(4.6) - (_i(0.35) if src else 0), {}, b.get("id") or "c", c.lang)
    finally:
        o._THEME.reset(token)
    if src:  # the source is always shown (CLAUDE.md), under the chart as in the preview
        text(s, M, _i(6.3), cw, _i(0.3), ("Source: " if c.lang == "en" else "Source : ") + src, 11, c.p["muted"])
    if rest:
        x = M + cw + _i(0.4)
        w = W - M - x
        box(s, x, _i(2.1), w, _i(4.4), c.p["tint"], 0.05)
        box(s, x, _i(2.1), _i(0.07), _i(4.4), c.p["accent"])
        items_list(c, s, rest, x + _i(0.35), _i(2.4), w - _i(0.6), _i(3.8), 18)


def draw_table(c, s, b, n):
    from pptx.util import Pt

    head(c, s, b.get("title"))
    every = [r for r in ((layouts.main_part(b) or {}).get("rows") or []) if r]
    rows = every[: table_rows(b)]
    if not rows:
        return
    rest = _text_parts(b)  # « Lecture : … [1] »: shown with the table (above it), as in the preview
    room = _i(4.7) - (_i(0.55) if rest else 0)
    top = _i(2.0) + (_i(0.55) if rest else 0)  # the reading note first, then the table (its height is the cells')
    more(c, s, len(every) - len(rows), "rows")
    ncol = max(len(r) for r in rows)
    h = min(room, _i(0.62) * len(rows))
    if len(rows) < len(every):  # the « +N lignes » line under it
        h = min(h, room - _i(0.3))
    shape = s.shapes.add_table(len(rows), ncol, M, top, CW, h)
    tbl = shape.table
    _plain_table(tbl)
    size = _row_size(len(rows))
    if 2 <= ncol <= 5 and len(rows) <= 7:
        # A short value column should leave room for a sentence in the next, like the browser's auto table.
        widths = o._col_widths(rows, ncol, [False] * ncol, text_tw=CW // 635, pt=size, pad=350)
        for column, width in zip(tbl.columns, widths, strict=True):
            column.width = (width * 635 + CW // ncol) // 2
    if rest:
        items_list(c, s, rest, M, _i(1.95), CW, _i(0.5), 14)
    for r, row in enumerate(rows):
        for k in range(ncol):
            cell = tbl.cell(r, k)
            val = row[k] if k < len(row) else ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = o._rgb(c.p["head"] if r == 0 and c.theme != "night" else
                                              c.p["soft"] if r == 0 else
                                              (c.p["tint"] if r % 2 == 0 else c.p["bg"]))  # fmt: skip
            tf = cell.text_frame
            tf.margin_left = tf.margin_right = _i(0.12)
            tf.margin_top = tf.margin_bottom = _i(0.02) if len(rows) > 12 else _i(0.05)
            num = r > 0 and bool(re.fullmatch(r"[+\-−]?[\d\s  .,]+\s?(?:%|€|k€|M€|\$|pts?)?", val.strip() or "x"))
            from pptx.enum.text import PP_ALIGN

            par(tf, val, size, "FFFFFF" if r == 0 else c.p["ink"], bold=r == 0,
                align=PP_ALIGN.RIGHT if num else PP_ALIGN.LEFT)  # fmt: skip
            for p in tf.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(size)


def draw_code(c, s, b, n):
    head(c, s, b.get("title"))
    main = layouts.main_part(b) or {}
    box(s, M, _i(2.0), CW, _i(4.6), CODE_BOX.get(c.theme, "0F1424"), 0.03)
    every = (main.get("text") or "").split("\n")
    lines = every[:CODE_MAX]
    more(c, s, len(every) - len(lines), "lines")
    size = max(8.0, min(13.0, 4.2 * 72 / (max(1, len(lines)) * 1.2)))
    tb = o._tb(s, M + _i(0.3), _i(2.2), CW - _i(0.6), _i(4.2))
    for k, ln in enumerate(lines):
        par(tb.text_frame, ln or " ", size, "E8ECF5", first=k == 0, font=MONO)


def _table_at(c: _Ctx, s, rows: list[list[str]], x, y, w, h, size: float) -> None:
    """A table in a rectangle: the header row on the heading colour, banded rows (draw_table's look)."""
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    ncol = max(len(r) for r in rows)
    shape = s.shapes.add_table(len(rows), ncol, x, y, w, min(h, int(size * 2.1 / 72 * IN) * len(rows)))
    tbl = shape.table
    _plain_table(tbl)
    for r, row in enumerate(rows):
        for k in range(ncol):
            cell = tbl.cell(r, k)
            val = row[k] if k < len(row) else ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = o._rgb(c.p["head"] if r == 0 and c.theme != "night" else
                                              c.p["soft"] if r == 0 else
                                              (c.p["tint"] if r % 2 == 0 else c.p["bg"]))  # fmt: skip
            tf = cell.text_frame
            tf.margin_left = tf.margin_right = _i(0.1)
            tf.margin_top = tf.margin_bottom = _i(0.03)
            num = r > 0 and bool(re.fullmatch(r"[+\-−]?[\d\s  .,]+\s?(?:%|€|k€|M€|\$|pts?)?", val.strip() or "x"))
            par(tf, val, size, "FFFFFF" if r == 0 and c.theme != "night" else c.p["ink"], bold=r == 0,
                align=PP_ALIGN.RIGHT if num else PP_ALIGN.LEFT)  # fmt: skip
            for p in tf.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(size)


def draw_grid(c, s, b, n):
    """A slide the model composed on the 12 x 6 grid (birds/canvas/grid.py): each cell at its rectangle, its fill,
    its text colour and its text size from ``grid.plan``, the same numbers the preview uses (canvas-grid.js)."""
    from pptx.enum.text import PP_ALIGN

    from . import grid

    head(c, s, b.get("title"))
    cells = grid.cells(b)
    for cell, spec in zip(cells, grid.plan(b, c.p), strict=True):
        x, y, w, h = (_i(v) for v in spec["rect"])
        fill = spec["fill"]
        ink = spec["ink"] or tokens.on(c.p[{"soft": "soft", "accent": "accent", "dark": "dark"}.get(fill, "bg")])
        if fill:
            box(s, x, y, w, h, c.p[fill], 0.04)
        pad = _i(grid.PAD) if fill else 0
        ix, iy, iw, ih = x + pad, y + pad, w - 2 * pad, h - 2 * pad
        part = cell["parts"][0]
        kind = part.get("t")
        if kind == "image":
            picture(c, s, part.get("media"), x, y, w, h)
        elif kind == "chart":
            spec_c = {k: part[k] for k in ("type", "columns", "rows", "unit", "title", "source", "look", "alt", "src")
                      if part.get(k)}  # fmt: skip
            src = source_of(part)
            token = o._THEME.set(c.office)
            try:
                od.native_chart(s, spec_c, ix, iy, iw, ih - (_i(0.32) if src else 0), {}, f"{b.get('id')}g", c.lang)
            finally:
                o._THEME.reset(token)
            if src:
                text(s, ix, iy + ih - _i(0.28), iw, _i(0.28), ("Source: " if c.lang == "en" else "Source : ") + src,
                     10, c.p["muted"] if not fill else ink)  # fmt: skip
        elif kind == "table":
            rows = [r for r in part.get("rows") or [] if r]
            if rows:
                _table_at(c, s, rows, ix, iy, iw, ih, spec["size"])
        elif kind == "kpi":
            items = [k for k in part.get("items") or [] if isinstance(k, dict)][:4]
            vs, ls = spec["sizes"]
            each = iw // max(1, len(items))
            vh = int(vs * 1.15 / 72 * IN)
            top = iy + max(0, (ih - vh - int(ls * 2.6 / 72 * IN)) // 2)
            for j, it in enumerate(items):
                xx = ix + j * each
                text(s, xx, top, each - _i(0.1), vh, str(it.get("value") or ""), vs,
                     c.p["accent"] if not fill else ink, bold=True, font=c.head_font)  # fmt: skip
                label = " ".join(v for v in (str(it.get("label") or ""), str(it.get("delta") or "")) if v)
                text(s, xx, top + vh, each - _i(0.1), int(ls * 2.6 / 72 * IN), label, ls,
                     c.p["muted"] if not fill else ink)  # fmt: skip
        else:
            size = spec["size"]
            cy = iy
            for kind_r, val in grid.rows_of(cell["parts"]):
                sz = size * (0.85 if kind_r in ("sub", "by") else 1.2 if kind_r == "head" else 1)
                indent = 0.35 if kind_r in ("item", "sub") else 0.0
                ww = iw - _i(indent) - (_i(0.3) if kind_r == "callout" else 0)
                hh = int(grid.lines(val, sz, ww / IN) * sz * 1.2 / 72 * IN)
                if kind_r == "callout":
                    box(s, ix, cy, iw, hh + _i(0.2), c.p["tint"])
                    box(s, ix, cy, _i(0.06), hh + _i(0.2), c.p["accent"])
                    text(s, ix + _i(0.2), cy + _i(0.1), ww, hh + _i(0.05), val, sz, c.p["ink"], spacing=1.0)
                    cy += hh + _i(0.32)
                    continue
                if kind_r in ("item", "sub"):
                    d = _i(0.09)
                    dot = oval(s, ix + _i(0.06 if kind_r == "item" else 0.2), cy + int(sz * 0.62 / 72 * IN) - d // 2, d,
                               (c.p["accent"] if not fill else ink) if kind_r == "item" else None)  # fmt: skip
                    if kind_r == "sub":
                        dot.line.color.rgb = o._rgb(c.p["accent"] if not fill else ink)
                text(s, ix + _i(indent), cy, ww, hh + _i(0.05), val, sz,
                     (c.p["head"] if kind_r == "head" and not fill else c.p["muted"] if kind_r in ("sub", "by")
                      and not fill else ink),
                     bold=kind_r == "head", italic=kind_r == "quote", spacing=1.0,
                     font=c.head_font if kind_r in ("head", "quote") else FONT,
                     align=PP_ALIGN.RIGHT if kind_r == "by" else None)  # fmt: skip
                cy += hh + _i(0.12)


DRAW = {
    "bullets": draw_bullets, "columns": draw_columns, "statement": draw_statement, "section": draw_section,
    "closing": draw_closing, "agenda": draw_agenda, "figure": draw_figure, "kpis": draw_kpis, "versus": draw_versus,
    "compare": draw_compare, "timeline": draw_timeline, "steps": draw_steps, "cards": draw_cards,
    "quote": draw_quote, "image-left": lambda c, s, b, n: draw_image_side(c, s, b, n, True),
    "image-right": lambda c, s, b, n: draw_image_side(c, s, b, n, False), "image-full": draw_image_full,
    "image-grid": draw_image_grid, "chart": draw_chart, "table": draw_table, "code": draw_code,
}  # fmt: skip
assert set(DRAW) == set(layouts.CATALOGUE)
OWN_FOOTER = {"section", "closing", "figure", "quote", "image-left", "image-right", "image-full"}


def draw_cover(c: _Ctx, s) -> None:
    doc = c.doc
    cover = doc.get("cover") or {}
    m = None if cover.get("off") else c.media.get(cover.get("media") or "")
    bg(s, c.p["dark"])
    t = o._cut(doc.get("title") or "", TITLE_MAX)
    subtitle = convert.cover_subtitle(doc.get("subtitle") or "")
    if m is None:
        # A typographic cover, centred around the actual words. No stock decoration or generation date.
        # As in .cv-cover:not(.has-img), short headings can use the full display scale.
        title_size = fit(t, CW, _i(4.2), 80, 22, 1.04, 0.55)
        title_h = o._height(o._lines(t, title_size, CW, 0.55), title_size, 1.04)
        sub_size = fit(subtitle, CW, _i(1.55), 26, 14, 1.15, 0.53)
        sub_h = o._height(o._lines(subtitle, sub_size, CW, 0.53), sub_size, 1.15) if subtitle else 0
        gap = _i(0.32) if subtitle else 0
        top = (H - title_h - gap - sub_h) // 2
        title_box(c, s, t, M, top, CW, title_h, title_size, "FFFFFF", anchor="m")
        if subtitle:
            text(s, M, top + title_h + gap, CW, sub_h, subtitle, sub_size, c.p["on-dark"], spacing=1.15,
                 font=c.body_font)
        return
    od._picture(s, m, 0, 0, W, H, focus=0.4)
    veil = box(s, 0, 0, W, H, c.p["dark"])
    od._gradient(veil, [(0, c.p["dark"], 0.1), (0.45, c.p["dark"], 0.45), (1, c.p["dark"], 0.94)], 90)
    if m.credit:
        from pptx.enum.text import PP_ALIGN

        credit(c, s, m, _i(5.5), _i(0.3), W - _i(5.5) - M, _i(0.25), band=False, color=c.p["on-dark"],
               align=PP_ALIGN.RIGHT)
    size = fit(t, _i(10.8), _i(2.6), 54, 26, 0.95)
    bottom = _i(5.25) if subtitle else _i(6.2)  # the last line right above the subtitle (or the date)
    th = min(_i(2.6), o._height(o._lines(o.plain(t), size, _i(10.8), 0.5), size, 0.95) + _i(0.1))
    box(s, M, bottom - th - _i(0.3), _i(1.0), _i(0.08), c.p["accent"])
    title_box(c, s, t, M, bottom - th, _i(10.8), th, size, "FFFFFF", anchor="b")
    if subtitle:
        text(s, M, _i(5.35), _i(10.5), _i(0.8), o._cut(subtitle, 160), 22, c.p["on-dark"], spacing=1.1)
    text(s, M, _i(6.6), _i(6), _i(0.35), _date(c.lang), 13, c.p["on-dark"])


def _date(lang: str) -> str:
    d = dt.date.today()
    months = o._MONTHS_EN if lang == "en" else o._MONTHS_FR
    return f"{d.day} {months[d.month - 1]} {d.year}"


def notes_for(c: _Ctx, b: dict) -> str:
    """The speaker notes: the block's own notes, then each picture's credit and source (and a chart's figures)."""
    out = [b.get("notes") or ""]
    main = layouts.main_part(b)
    if main and main.get("t") == "chart":
        unit = main.get("unit") or ""
        out.append(("Data: " if c.lang == "en" else "Données : ") + "; ".join(
            f"{r[0]} : {fmt_num(r[1], c.lang) if isinstance(r[1], int | float) else r[1]}{(' ' + unit) if unit else ''}"
            for r in main.get("rows") or [] if len(r) > 1))  # fmt: skip
        if source_of(main):
            out.append(("Source: " if c.lang == "en" else "Source : ") + source_of(main))
    if main and main.get("t") == "table" and len([r for r in main.get("rows") or [] if r]) > table_rows(b):
        rows = [r for r in main.get("rows") or [] if r]
        out.append(("Rows not on the slide:\n" if c.lang == "en" else "Lignes hors de la diapositive :\n")
                   + "\n".join(" | ".join(str(x) for x in r) for r in rows[table_rows(b):]))  # fmt: skip
    if main and main.get("t") == "timeline" and len(main.get("items") or []) > TIMELINE_MAX:
        out.append(("Steps not on the slide:\n" if c.lang == "en" else "Étapes hors de la diapositive :\n") + "\n".join(
            f"{x.get('when')} : {x.get('what')}" if x.get("when") else str(x.get("what"))
            for x in main["items"][TIMELINE_MAX:]))  # fmt: skip
    if main and main.get("t") == "code" and len((main.get("text") or "").split("\n")) > CODE_MAX:
        out.append(("Code not on the slide:\n" if c.lang == "en" else "Code hors de la diapositive :\n")
                   + "\n".join((main.get("text") or "").split("\n")[CODE_MAX:]))  # fmt: skip
    for p in _images(b):
        m = c.media.get(p.get("media") or "")
        if m is not None and m.credit:
            out.append(od._credit_line(m, c.lang) + (f" ({m.source})" if m.source else ""))
    return "\n".join(x for x in out if x).strip()


def used_media(c: _Ctx) -> list[Media]:
    """The pictures the deck shows (cover first), once each: the ones the Sources slide credits."""
    ids = [(c.doc.get("cover") or {}).get("media")] if not (c.doc.get("cover") or {}).get("off") else []
    for b in c.doc.get("blocks") or []:
        ids += [p.get("media") for p in _images(b)]
    seen, out = set(), []
    for i in ids:
        m = c.media.get(i or "")
        if m is not None and m.credit and m.id not in seen:
            seen.add(m.id)
            out.append(m)
    return out


def draw_sources(c, s, b, n):
    """The Sources slide: one numbered row per source (title, then site · licence, the whole row linked) and the
    picture credits under « Crédits photos », each linked to its page. No raw address on the slide."""
    head(c, s, b.get("title"))
    every = c.doc.get("sources") or []
    if not every:  # an older deck: its list as written
        items_list(c, s, _text_parts(b), M, _i(2.05), CW, _i(4.6), 18)
        return
    # a « Sources (suite) » slide draws its own rows (citations.sources_blocks: never a row cut off)
    lo, hi = b.get("range") or (1, 99)
    srcs = [x for x in every if lo <= int(x.get("n") or 0) <= hi]
    last = hi >= max(int(x.get("n") or 0) for x in every)
    pics = used_media(c) if last else []
    shown = pics[:8]
    lines = (len(shown) + 1) // 2 if len(shown) > 4 else len(shown)  # past four credits: two columns
    room = _i(4.65) - (_i(0.45) + _i(0.3) * lines if shown else 0)
    row = max(_i(0.34), min(_i(0.5), room // max(1, len(srcs))))
    size = 15 if row >= _i(0.45) else 13 if row >= _i(0.38) else 11
    y = _i(2.05)
    for x in srcs:
        num = text(s, M, y, _i(0.5), row, str(x.get("n")), size, c.p["accent"], bold=True, font=c.head_font)
        num.name = "source-n"
        tb = o._tb(s, M + _i(0.5), y, CW - _i(0.5), row, None)
        p = par(tb.text_frame, o._cut(x.get("title") or "", 90), size, c.p["ink"], bold=True)
        site = " · ".join(v for v in (x.get("site") or x.get("domain"), x.get("licence")) if v)
        if site:
            r = p.add_run()
            r.text = "  " + site
            r.font.size, r.font.bold, r.font.name = _pt(size * 0.85), False, FONT
            r.font.color.rgb = o._rgb(c.p["muted"])
        link_runs(tb, x.get("url"))
        tb.name = "source"
        y += row
    if pics:
        y += _i(0.15)
        text(s, M, y, CW, _i(0.3), "Picture credits" if c.lang == "en" else "Crédits photos", 12, c.p["muted"],
             bold=True)  # fmt: skip
        y += _i(0.32)
        two = len(shown) > 4
        w = (CW - _i(0.3)) // 2 if two else CW
        for k, m in enumerate(shown):
            col, line = (k % 2, k // 2) if two else (0, k)
            credit(c, s, m, M + col * (w + _i(0.3)), y + line * _i(0.3), w, _i(0.28), band=False, color=c.p["muted"])
        if len(pics) > len(shown):  # never silently: the rest are named in the speaker notes
            text(s, M, y + lines * _i(0.3), CW, _i(0.28), (f"+ {len(pics) - len(shown)} " + (
                "more in the notes" if c.lang == "en" else "autres dans les notes")), 10, c.p["muted"])  # fmt: skip


def _pt(size: float):
    from pptx.util import Pt

    return Pt(size)


def build(path, doc: dict, media: list[Media]) -> dict:
    """Write the deck; returns {'layouts': [...], 'theme'} (what was drawn, for tests and the measure)."""
    from pptx import Presentation
    from pptx.util import Pt

    theme = doc.get("theme") if doc.get("theme") in PALETTES else "corporate"
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    prs.core_properties.title = (doc.get("title") or "")[:200]
    prs.core_properties.author = prs.core_properties.last_modified_by = ""
    master = prs.slide_master  # the theme's master: its background colour, for every slide
    master.background.fill.solid()
    c = _Ctx(prs, doc, {m.id: m for m in media}, theme, doc.get("lang") or "fr")
    master.background.fill.fore_color.rgb = o._rgb(c.p["bg"])
    drawn = ["cover"]
    s = prs.slides.add_slide(c.layout)
    draw_cover(c, s)
    cover = doc.get("cover") or {}
    m = c.media.get(cover.get("media") or "")
    if m is not None and m.credit and not cover.get("off"):
        s.notes_slide.notes_text_frame.text = od._credit_line(m, c.lang) + (f" ({m.source})" if m.source else "")
    blocks = doc.get("blocks") or []
    for k, b in enumerate(blocks):
        if any(p.get("missing") and p.get("media") not in c.media for p in _images(b)):
            # a picture searched and not found (« Image à ajouter » in the preview, where it can be searched or
            # imported): the file draws the slide without it, never an empty panel (audit 04/12/2026)
            b = {**b, "parts": [p for p in b.get("parts") or [] if not (p.get("t") == "image" and p.get("missing")
                                                                       and p.get("media") not in c.media)]}  # fmt: skip
            if str(b.get("layout") or "").startswith("image"):
                b.pop("layout")
        name = layouts.pick(b, k, len(blocks))
        s = prs.slides.add_slide(c.layout)
        n = k + 2
        c.block = b  # the footer's « Source : … » line reads the slide's citation
        if b.get("role") == "sources":
            draw_sources(c, s, b, n)
        elif name == "grid":
            draw_grid(c, s, b, n)
        else:
            DRAW[name](c, s, b, n)
        if name not in OWN_FOOTER and name != "image-grid":
            footer(c, s, n)
        elif name == "image-grid":
            footer(c, s, n)
        notes = notes_for(c, b)
        if notes:
            tf = s.notes_slide.notes_text_frame
            tf.text = notes[:4000]
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.name, r.font.size = FONT, Pt(12)
        drawn.append(name)
    for slide in prs.slides:  # an empty title placeholder would show « Click to add title »
        t = slide.shapes.title
        if t is not None and not t.text_frame.text.strip():
            t._element.getparent().remove(t._element)
    if c.body_font != FONT:  # the brand's body font (tokens): every run written in the default face takes it
        for slide in prs.slides:
            for sh in slide.shapes:
                if not sh.has_text_frame:
                    continue
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name == FONT:
                            r.font.name = c.body_font
    prs.save(path if hasattr(path, "write") else str(path))
    return {"layouts": drawn, "theme": theme, "palette": dict(c.p), "fonts": (c.head_font, c.body_font)}


def to_bytes(doc: dict, media: list[Media]) -> bytes:
    buf = io.BytesIO()
    build(buf, doc, media)
    return buf.getvalue()
