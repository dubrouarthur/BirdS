"""A Word file opened in Bird and saved back into itself: the person's .docx keeps everything Bird did not change.

``read(data, name, lang)`` turns a .docx into a canvas document (kind « doc »): the paragraphs styled « Titre » /
« Title » and « Sous-titre » give its title and subtitle, the highest heading level present opens its sections,
the next ones are subheadings; text paragraphs, bulleted and numbered lists (two levels), tables (merged cells
included) and pictures (with their caption) become the document's parts; the runs' bold, italic, underline and
links become its inline marks. What the editor cannot hold (a table larger than its limits, a picture in a format a
browser cannot draw) is shown as a note and stays in the file as it is. The document carries a ``source``: the
file's name, its SHA-256, and where each section's heading sits in the file.

``patch(original, doc, media)`` writes ``doc`` into the original file. Sections are matched by their id, and within
a section the paragraphs, list items, tables and pictures are matched by their content (a diff): what is equal is
not touched (same XML), what changed is edited in place, run by run (only the words that changed are rewritten,
each new run takes the formatting of the text it follows), what is new is made from a paragraph of the same kind in
the file (same style, same numbering), what is gone is removed. Headers, footers, footnotes, comments, styles,
numbering, the table of contents, section breaks and every part of the package Bird did not change are copied byte
for byte from the original. The file is then read again and compared with the document (``Report.verified``).
"""

from __future__ import annotations

import base64
import copy
import difflib
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass, field

from . import marks as md
from . import tokens

LIMITS = {"blocks": 150, "parts": 120, "items": 120, "rows": 200, "cols": 20, "cell": 2000, "text": 4000}
_GROUP_CHARS = 3500  # consecutive paragraphs read as one text part, up to this many characters
_GROUP_PARAS = 30
MAX_BYTES = 2_000_000  # an attachment's limit (attach.js MAX_BINARY)

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_HEADING = re.compile(r"^(?:heading|titre|überschrift|titolo|título)\s*(\d)$", re.I)
_TITLE = ("title", "titre")
_SUBTITLE = ("subtitle", "sous-titre")
_CAPTION = ("caption", "légende", "legende")
_CAPTION_NUM = re.compile(r"^\s*(?:figure|fig\.|image|illustration|photo|tableau|table)\s*\d+\s*[:.–—-]\s*", re.I)
_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"\w+|\s+|[^\w\s]", re.U)

KEEP = {
    "fr": {"table": "Tableau de {c} colonnes et {r} lignes : gardé tel quel dans le fichier Word (trop grand pour "
                    "l'éditeur).",
           "picture": "Image gardée telle quelle dans le fichier Word.",
           "text": "Paragraphe de {n} caractères gardé tel quel dans le fichier Word."},
    "en": {"table": "Table of {c} columns and {r} rows: kept as it is in the Word file (too large for the editor).",
           "picture": "Picture kept as it is in the Word file.",
           "text": "Paragraph of {n} characters kept as it is in the Word file."},
}  # fmt: skip


class Refused(ValueError):
    """A file Bird cannot open as a document (not a .docx, too large, too many sections)."""


# ------------------------------------------------------------------ reading


@dataclass
class _Unit:
    key: tuple
    els: list  # the body elements behind it (a picture: its paragraph, then its caption's)
    extra: dict = field(default_factory=dict)


@dataclass
class _Block:
    bid: str
    head: object | None  # the heading paragraph (None: the text before the first heading)
    start: int  # index in the body of its first element
    end: int  # index of its last element (inclusive)
    units: list[_Unit] = field(default_factory=list)


@dataclass
class _Parsed:
    doc: dict
    media: list[dict]
    blocks: list[_Block]
    body: object
    children: list
    title_el: object | None
    subtitle_el: object | None
    level: int
    models: dict
    d: object = None


def _ref(el, name: str) -> str:
    return el.get(_W + name) if el is not None else None


def _on(el) -> bool:
    if el is None:
        return False
    v = el.get(_W + "val")
    return v is None or v.lower() not in ("0", "false", "off", "none")


class _Ctx:
    """The file's styles and numbering, read once."""

    def __init__(self, d):
        self.d = d
        self.styles = {}
        try:
            for s in d.styles.element.findall(_W + "style"):
                sid = s.get(_W + "styleId")
                name = s.find(_W + "name")
                based = s.find(_W + "basedOn")
                self.styles[sid] = {"name": (name.get(_W + "val") if name is not None else sid or "").lower(),
                                    "based": based.get(_W + "val") if based is not None else None,
                                    "el": s}  # fmt: skip
        except (AttributeError, KeyError, ValueError):
            pass
        self.default_par = next((sid for sid, s in self.styles.items()
                                 if s["el"].get(_W + "type") == "paragraph" and s["el"].get(_W + "default") in ("1", "true")),
                                None)  # fmt: skip
        self.nums: dict[tuple[str, int], str] = {}
        try:
            numbering = d.part.numbering_part.element
        except (AttributeError, KeyError, NotImplementedError):
            numbering = None
        if numbering is not None:
            abstract = {}
            for a in numbering.findall(_W + "abstractNum"):
                lv = {}
                for lvl in a.findall(_W + "lvl"):
                    fmt = lvl.find(_W + "numFmt")
                    lv[int(lvl.get(_W + "ilvl") or 0)] = fmt.get(_W + "val") if fmt is not None else "decimal"
                abstract[a.get(_W + "abstractNumId")] = lv
            for n in numbering.findall(_W + "num"):
                aid = n.find(_W + "abstractNumId")
                lv = abstract.get(aid.get(_W + "val") if aid is not None else None, {})
                for ilvl, fmt in lv.items():
                    self.nums[(n.get(_W + "numId"), ilvl)] = fmt

    def chain(self, sid):
        seen = 0
        while sid and sid in self.styles and seen < 8:
            yield self.styles[sid]
            sid = self.styles[sid]["based"]
            seen += 1

    def style_id(self, p):
        ppr = p.find(_W + "pPr")
        st = ppr.find(_W + "pStyle") if ppr is not None else None
        return st.get(_W + "val") if st is not None else self.default_par

    def names(self, p) -> list[str]:
        return [s["name"] for s in self.chain(self.style_id(p))]

    def heading(self, p) -> int:
        """1-9 for a heading paragraph, 0 otherwise."""
        for name in self.names(p):
            m = _HEADING.match(name)
            if m:
                return int(m.group(1))
        ppr = p.find(_W + "pPr")
        ol = ppr.find(_W + "outlineLvl") if ppr is not None else None
        if ol is None:
            for s in self.chain(self.style_id(p)):
                sp = s["el"].find(_W + "pPr")
                ol = sp.find(_W + "outlineLvl") if sp is not None else None
                if ol is not None:
                    break
        if ol is not None:
            try:
                v = int(ol.get(_W + "val"))
            except (TypeError, ValueError):
                return 0
            return v + 1 if 0 <= v < 9 else 0
        return 0

    def numpr(self, p):
        """(numId, ilvl) of a list paragraph (its own or its style's numbering), None otherwise."""
        ppr = p.find(_W + "pPr")
        num = ppr.find(_W + "numPr") if ppr is not None else None
        nid = ilvl = None
        if num is not None:
            nid = _ref(num.find(_W + "numId"), "val")
            ilvl = _ref(num.find(_W + "ilvl"), "val")
        if nid is None:
            for s in self.chain(self.style_id(p)):
                sp = s["el"].find(_W + "pPr")
                sn = sp.find(_W + "numPr") if sp is not None else None
                if sn is not None:
                    nid = nid or _ref(sn.find(_W + "numId"), "val")
                    ilvl = ilvl or _ref(sn.find(_W + "ilvl"), "val")
                    if nid:
                        break
        if not nid or nid == "0":
            return None
        try:
            return nid, int(ilvl or 0)
        except ValueError:
            return nid, 0

    def ordered(self, num) -> bool:
        fmt = self.nums.get((num[0], num[1])) or self.nums.get((num[0], 0)) or "bullet"
        return fmt not in ("bullet", "none")


def _href(link, part) -> str | None:
    rid = link.get(_R + "id")
    if not rid:
        return None
    try:
        rel = part.rels[rid]
    except KeyError:
        return None
    url = str(getattr(rel, "target_ref", "") or "")
    return url if re.match(r"^(?:https?://|mailto:)[^\s<>\"']{3,600}$", url) else None


@dataclass
class _Seg:
    kind: str  # t | tab | br
    el: object
    run: object
    text: str
    marks: tuple
    href: str | None
    link: object | None


def _run_marks(r) -> tuple:
    rpr = r.find(_W + "rPr")
    if rpr is None:
        return ()
    out = []
    if _on(rpr.find(_W + "b")):
        out.append("b")
    if _on(rpr.find(_W + "u")):
        out.append("u")
    if _on(rpr.find(_W + "i")):
        out.append("i")
    return tuple(out)


def _segments(p, part) -> list[_Seg]:
    out: list[_Seg] = []

    def walk(el, href, link):
        for c in el:
            tag = c.tag
            if tag == _W + "r":
                marks = _run_marks(c)
                for x in c:
                    if x.tag == _W + "t":
                        if x.text:
                            out.append(_Seg("t", x, c, x.text, marks, href, link))
                    elif x.tag == _W + "tab":
                        out.append(_Seg("tab", x, c, "\t", marks, href, link))
                    elif x.tag in (_W + "br", _W + "cr") and x.get(_W + "type") in (None, "textWrapping"):
                        out.append(_Seg("br", x, c, "\n", marks, href, link))
            elif tag == _W + "hyperlink":
                walk(c, _href(c, part), c)
            elif tag in (_W + "ins", _W + "smartTag", _W + "customXml", _W + "fldSimple", _W + "dir", _W + "bdo"):
                walk(c, href, link)
            elif tag == _W + "sdt":
                content = c.find(_W + "sdtContent")
                if content is not None:
                    walk(content, href, link)

    walk(p, None, None)
    return out


def _md_of(segs: list[_Seg]) -> str:
    runs = [{"text": s.text, "marks": list(s.marks), **({"href": s.href} if s.href else {})} for s in segs]
    return md.to_markdown(runs)


def _clean(text: str) -> str:
    return re.sub(r"\n{2,}", "\n", text).strip()


def _has_picture(p) -> bool:
    return p.find(".//" + _A + "blip") is not None or p.find(".//" + _W + "pict") is not None


def _norm(s: str) -> str:
    return _WS.sub(" ", str(s or "")).strip()


def _canon(text: str) -> str:
    """A text as its Markdown would be written back (the same marks, the footnote calls left out)."""
    return md.to_markdown([r for r in md.mark_runs(text) if "fn" not in r])


def _picture_media(p, part, mid: str):
    from birds.harness import office_media as om

    blip = p.find(".//" + _A + "blip")
    if blip is None:
        return None
    rid = blip.get(_R + "embed")
    try:
        blob = part.related_parts[rid].blob
    except (KeyError, AttributeError):
        return None
    doc_pr = p.find(".//" + _WP + "docPr")
    alt = (doc_pr.get("descr") or doc_pr.get("title") or "") if doc_pr is not None else ""
    try:
        return om.prepare(blob, mid, "user", alt=alt[:250])
    except Exception:  # noqa: BLE001 - an EMF, a broken or a huge picture: kept in the file as it is
        return None


def _cell_grid(tbl, d):
    """(rows of Markdown, merges, origin cells by (r, c)) of a table, or None for a table the editor cannot hold."""
    from docx.table import Table

    t = Table(tbl, d._body)
    try:
        ncols = len(t.columns)
        cells = t._cells
    except (IndexError, ValueError, AttributeError):
        return None
    if not ncols or len(cells) % ncols:
        return None
    nrows = len(cells) // ncols
    grid = [cells[r * ncols:(r + 1) * ncols] for r in range(nrows)]
    rows, merges, origin, seen = [], [], {}, set()
    for r in range(nrows):
        row = []
        for c in range(ncols):
            cell = grid[r][c]
            if id(cell) in seen:
                row.append("")
                continue
            seen.add(id(cell))
            rs = 1
            while r + rs < nrows and grid[r + rs][c] is cell:
                rs += 1
            cs = 1
            while c + cs < ncols and grid[r][c + cs] is cell:
                cs += 1
            if rs > 1 or cs > 1:
                merges.append([r, c, rs, cs])
            origin[(r, c)] = cell._tc
            paras = [x for x in cell._tc if x.tag == _W + "p"]
            text = " ".join(t2 for t2 in (_clean(_md_of(_segments(x, d.part))) for x in paras) if t2)
            row.append(text)
        rows.append(row)
    return rows, merges, origin


def _units_of(part: dict, keep_texts: set[str]) -> list[tuple]:
    """The keys of a part's units: what is compared between the file and the document."""
    t = part.get("t")
    if t == "text":
        return [("p", _norm(_canon(x))) for x in re.split(r"\n{2,}", part.get("text") or "") if x.strip()]
    if t == "heading":
        return [("h", 2 if int(part.get("level") or 2) <= 2 else 3, _norm(_canon(part.get("text") or "")))]
    if t == "list":
        ordered = bool(part.get("ordered"))
        return [("li", ordered, 1 if str(x).startswith("  ") else 0, _norm(_canon(str(x).strip())))
                for x in part.get("items") or [] if str(x).strip()]  # fmt: skip
    if t == "table":
        rows = [[_norm(_canon(c)) for c in r] for r in part.get("rows") or []]
        return [("tbl", tuple(tuple(r) for r in rows), tuple(tuple(m) for m in part.get("merge") or []))]
    if t == "image":
        return [("img", part.get("media") or "", _norm(part.get("caption") or ""), part.get("query") or "")]
    if t == "callout" and _norm(part.get("text")) in keep_texts:
        return [("keep", _norm(part.get("text")))]
    # the editor's own kinds, written in Word as the nearest native element (never equal to a unit of the file)
    if t == "steps":
        return [("li", True, 0, _norm(_canon(f"**{i.get('title')}** : {i.get('text')}" if i.get("text")
                                             else f"**{i.get('title')}**"))) for i in part.get("items") or []]  # fmt: skip
    if t == "cards":
        return [("li", False, 0, _norm(_canon(f"**{i.get('title')}** : {i.get('text')}" if i.get("text")
                                              else f"**{i.get('title')}**"))) for i in part.get("items") or []]  # fmt: skip
    if t == "timeline":
        return [("li", False, 0, _norm(_canon(f"**{i.get('when')}** : {i.get('what')}" if i.get("when")
                                              else i.get("what", "")))) for i in part.get("items") or []]  # fmt: skip
    if t == "kpi":
        rows = [(_norm(k.get("label")), _norm(" ".join(v for v in (k.get("value"), k.get("delta")) if v)))
                for k in part.get("items") or []]  # fmt: skip
        return [("tbl", (("", ""), *rows), ())] if rows else []
    if t == "compare":
        cols = part.get("columns") or []
        if not cols:
            return []
        depth = max(len(c.get("items") or []) for c in cols)
        rows = [tuple(_norm(c.get("title")) for c in cols)] + [
            tuple(_norm((c.get("items") or [])[r]) if r < len(c.get("items") or []) else "" for c in cols)
            for r in range(depth)]  # fmt: skip
        return [("tbl", tuple(rows), ())]
    if t == "code":
        return [("code", part.get("text") or "")]
    return [("x", t, repr(sorted((k, repr(v)) for k, v in part.items())))]


def _canvas_theme(d) -> str | None:
    """Recover a Bird preset from the actual styles, including exports predating the theme menu."""
    styles = d.styles
    if "Bird Table" not in styles or "Bird Source" not in styles:
        return None
    try:
        actual = tuple(str(styles[name].font.color.rgb) for name in ("Normal", "Heading 1", "Heading 2", "Subtitle"))
    except (AttributeError, KeyError, ValueError):
        return None
    for base in tokens.BASES:
        c = tokens.word_c(tokens.resolve({"base": base})[0])
        if actual == (c["INK"], c["NAVY"], c["BLUE"], c["MUTED"]):
            return base
    return None


def _change_canvas_theme(d, old, new) -> None:
    """Only retint an identified Bird export on an explicit change. Keep pictures,
    text, custom colours, hyperlinks and unrelated package parts in their original form."""
    if old not in tokens.BASES or new not in tokens.BASES or old == new:
        return
    before, after = (tokens.word_c(tokens.resolve({"base": name})[0]) for name in (old, new))
    swap = {}
    for key in ("NAVY", "BLUE", "INK", "MUTED", "SOFT", "TINT", "HAIR", "POS", "POS_T", "ON_DARK", "ACCENT2"):
        swap.setdefault(before[key], after[key])
    for part in d.part.package.parts:
        if not re.fullmatch(r"/word/(?:document|styles|numbering|(?:header|footer)\d+)\.xml", str(part.partname)):
            continue
        root = getattr(part, "element", None)
        if root is None:
            continue
        for node in root.iter():
            if not isinstance(node.tag, str) or not node.tag.startswith(_W):
                continue
            attrs = ("val",) if node.tag == _W + "color" else ("color", "fill")
            for attr in attrs:
                colour = node.get(_W + attr)
                if colour in swap:
                    node.set(_W + attr, swap[colour])
    original, target = (tokens.office_font(tokens.PRESETS[name]["head_font"]) for name in (old, new))
    if original != target:
        for style in d.styles:
            if style.name and style.name.startswith(("Heading", "Title")) and style.font.name == original:
                style.font.name = target


def _parse(data: bytes, lang: str = "fr", name: str = "") -> _Parsed:
    from docx import Document

    if len(data) > MAX_BYTES * 2:
        raise Refused("the file is too large")
    try:
        d = Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001 - not a Word file (zip, XML or content types broken)
        raise Refused("not a Word document") from e
    lang = "en" if lang == "en" else "fr"
    cx = _Ctx(d)
    body = d.element.body
    children = list(body)
    part = d.part
    heads = [cx.heading(el) for el in children]
    present = [h for h in heads if h]
    level = min(present) if present else 0
    doc: dict = {"kind": "doc", "lang": lang, "title": "", "subtitle": "", "blocks": [], "media": {}}
    if theme := _canvas_theme(d):
        doc["theme"] = theme
    media: list[dict] = []
    blocks: list[_Block] = []
    title_el = subtitle_el = None
    models: dict = {}
    keep_texts: set[str] = set()
    pending_parts: list[tuple[dict, list[list]]] = []  # (part, element list per unit)
    cur: _Block | None = None
    cur_parts: list[dict] = []

    def close_block():
        if cur is None:
            return
        doc["blocks"].append({"id": cur.bid, "title": cur_title, "parts": list(cur_parts), "notes": ""})
        for p, els in pending_parts:
            for key, e in zip(_units_of(p, keep_texts), els, strict=False):
                cur.units.append(_Unit(key, e))
        pending_parts.clear()
        cur_parts.clear()
        blocks.append(cur)

    def add(p: dict, els: list[list]):
        cur_parts.append(p)
        pending_parts.append((p, els))

    cur_title = ""
    nfig = 0
    i = 0
    while i < len(children):
        el = children[i]
        tag = el.tag
        if tag == _W + "sectPr":
            i += 1
            continue
        if tag == _W + "p" and heads[i] and level and heads[i] <= level:
            close_block()
            cur_title = _clean(_md_of(_segments(el, part)))
            cur = _Block(f"b{len(blocks) + 1}", el, i, i)
            models.setdefault(("h", 1), el)
            i += 1
            continue
        if cur is None:  # the text before the first heading: its own block, with no title
            cur_title = ""
            cur = _Block(f"b{len(blocks) + 1}", None, i, i)
        cur.end = i
        if tag == _W + "tbl":
            got = _cell_grid(el, d)
            if got is None or len(got[0]) > LIMITS["rows"] or (got[0] and len(got[0][0]) > LIMITS["cols"]) or \
                    any(len(c) > LIMITS["cell"] for r in got[0] for c in r):  # fmt: skip
                rows = el.findall(_W + "tr")
                ncol = max((len(r.findall(_W + "tc")) for r in rows), default=0)
                text = KEEP[lang]["table"].format(c=ncol, r=len(rows))
                keep_texts.add(_norm(text))
                add({"t": "callout", "tone": "info", "text": text}, [[el]])
            else:
                rows, merges, _ = got
                p = {"t": "table", "rows": rows}
                if merges:
                    p["merge"] = merges
                add(p, [[el]])
                models.setdefault("tbl", el)
            i += 1
            continue
        if tag != _W + "p":
            i += 1  # a content control, a bookmark, a section's table of contents: left in the file as they are
            continue
        segs = _segments(el, part)
        text = _clean(_md_of(segs))
        names = cx.names(el)
        first = names[0] if names else ""
        if first in _TITLE and title_el is None and cur.head is None and not blocks and not cur_parts and text:
            doc["title"], title_el = md.to_markdown([{**r, "marks": []} for r in md.mark_runs(text)])[:200], el
            if cur.head is None and not cur_parts:
                cur = None
            i += 1
            continue
        if first in _SUBTITLE and subtitle_el is None and cur.head is None and not blocks and not cur_parts and text:
            doc["subtitle"], subtitle_el = _canon(text).replace("*", "")[:200], el
            if cur.head is None and not cur_parts:
                cur = None
            i += 1
            continue
        if not text and _has_picture(el):
            nfig += 1
            mid = f"d{nfig}"
            m = _picture_media(el, part, mid)
            els = [el]
            caption = ""
            nxt = children[i + 1] if i + 1 < len(children) else None
            if nxt is not None and nxt.tag == _W + "p" and (cx.names(nxt)[:1] or [""])[0] in _CAPTION:
                full = _clean(_md_of(_segments(nxt, part)))
                caption = _CAPTION_NUM.sub("", full)
                els.append(nxt)
                models.setdefault("caption", nxt)
            if m is None:
                kt = KEEP[lang]["picture"]
                keep_texts.add(_norm(kt))
                add({"t": "callout", "tone": "info", "text": kt}, [els])
            else:
                from birds.canvas.images import to_entry

                media.append(to_entry(m))
                doc["media"][mid] = {"kind": "user", "alt": m.alt[:160], "w": m.w, "h": m.h}
                add({"t": "image", "media": mid, "alt": m.alt[:160], "caption": caption[:200], "query": ""}, [els])
            i += len(els)
            cur.end = i - 1
            continue
        if not text:
            i += 1
            continue
        if len(text) > LIMITS["text"]:
            kt = KEEP[lang]["text"].format(n=len(text))
            keep_texts.add(_norm(kt))
            add({"t": "callout", "tone": "info", "text": kt}, [[el]])
            i += 1
            continue
        if heads[i]:  # a subheading
            lv = 2 if heads[i] <= level + 1 else 3
            add({"t": "heading", "text": text, "level": lv}, [[el]])
            models.setdefault(("h", lv), el)
            i += 1
            continue
        num = cx.numpr(el)
        if num is not None:
            ordered = cx.ordered(num)
            items, els = [], []
            j = i
            while j < len(children) and children[j].tag == _W + "p" and len(items) < LIMITS["items"]:
                n2 = cx.numpr(children[j])
                if n2 is None or cx.ordered(n2) != ordered or heads[j]:
                    break
                t2 = _clean(_md_of(_segments(children[j], part)))
                if t2:
                    items.append(("  " if n2[1] >= 1 else "") + t2.replace("\n", " "))
                    els.append([children[j]])
                    models.setdefault(("li", ordered, 1 if n2[1] >= 1 else 0), children[j])
                    models.setdefault(("li", ordered), children[j])
                j += 1
            if items:
                add({"t": "list", "items": items, "ordered": ordered}, els)
            cur.end = j - 1
            i = j
            continue
        # text paragraphs, read together while they follow one another
        texts, els = [text], [[el]]
        models.setdefault("p", el)
        j = i + 1
        while j < len(children) and children[j].tag == _W + "p" and len(texts) < _GROUP_PARAS:
            nxt = children[j]
            if heads[j] or cx.numpr(nxt) is not None or (cx.names(nxt)[:1] or [""])[0] in _CAPTION + _TITLE:
                break
            t2 = _clean(_md_of(_segments(nxt, part)))
            if not t2:
                if _has_picture(nxt):
                    break
                j += 1
                continue
            if len(t2) > LIMITS["text"] or sum(map(len, texts)) + len(t2) > _GROUP_CHARS:
                break
            texts.append(t2)
            els.append([nxt])
            j += 1
        add({"t": "text", "text": "\n\n".join(texts)}, els)
        cur.end = j - 1
        i = j
    close_block()
    # a block made only of the title's paragraphs has no part: dropped
    kept = [(b, x) for b, x in zip(blocks, doc["blocks"], strict=True) if x["parts"] or x["title"] or b.head is not None]
    blocks, doc["blocks"] = [b for b, _ in kept], [x for _, x in kept]
    if len(doc["blocks"]) > LIMITS["blocks"]:
        raise Refused("too many sections")
    if any(len(b["parts"]) > LIMITS["parts"] for b in doc["blocks"]):
        raise Refused("a section is too long")
    if not doc["title"]:
        core = (d.core_properties.title or "").strip()
        stem = re.sub(r"\.docx$", "", str(name or ""), flags=re.I).replace("_", " ").strip()
        doc["title"] = (core or stem or ("Document" if lang == "fr" else "Document"))[:200]
    doc["_next"] = len(doc["blocks"]) + 1
    sha = hashlib.sha256(data).hexdigest()
    doc["source"] = {"kind": "docx", "name": str(name or "document.docx")[:120], "sha": sha,
                     "map": {b.bid: b.start for b in blocks if b.head is not None},
                     "pre": next((b.bid for b in blocks if b.head is None), "")}  # fmt: skip
    doc["source"]["keep"] = sorted(keep_texts)
    return _Parsed(doc, media, blocks, body, children, title_el, subtitle_el, level, models, d)


def read(data: bytes, name: str = "", lang: str = "fr") -> tuple[dict, list[dict]]:
    """(document, pictures): a .docx as a canvas document, its pictures as the browser keeps them (base64)."""
    p = _parse(data, lang, name)
    return p.doc, p.media


def sha_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ writing runs


def _new_run(base_rpr, marks, text: str, paragraph):
    from docx.oxml import OxmlElement
    from docx.text.run import Run

    r = OxmlElement("w:r")
    if base_rpr is not None:
        r.append(copy.deepcopy(base_rpr))
    run = Run(r, paragraph)
    run.text = text
    run.bold = True if "b" in marks else None
    run.italic = True if "i" in marks else None
    run.underline = True if "u" in marks else None
    return r


def _link(d, href: str):
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement

    rid = d.part.relate_to(href, RT.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(_R + "id", rid)
    return h


def _style_exists(d, sid: str) -> bool:
    return any(s.get(_W + "styleId") == sid for s in d.styles.element.findall(_W + "style"))


def _build_runs(d, p_el, chars: list[tuple], base_rpr) -> list:
    """The runs (and links) for ``chars`` [(ch, marks, href)], grouped by marks and link."""
    from docx.text.paragraph import Paragraph

    par = Paragraph(p_el, d._body)
    out = []
    i = 0
    while i < len(chars):
        j = i
        while j < len(chars) and chars[j][1:] == chars[i][1:]:
            j += 1
        text = "".join(c[0] for c in chars[i:j])
        marks, href = chars[i][1], chars[i][2]
        r = _new_run(base_rpr, marks, text, par)
        if href:
            h = _link(d, href)
            if _style_exists(d, "Hyperlink"):
                from docx.oxml import OxmlElement

                rpr = r.find(_W + "rPr")
                if rpr is None:
                    rpr = OxmlElement("w:rPr")
                    r.insert(0, rpr)
                if rpr.find(_W + "rStyle") is None:
                    rs = OxmlElement("w:rStyle")
                    rs.set(_W + "val", "Hyperlink")
                    rpr.insert(0, rs)
            h.append(r)
            out.append(h)
        else:
            out.append(r)
        i = j
    return out


def _chars(text: str) -> list[tuple]:
    out = []
    for r in md.mark_runs(text):
        if "fn" in r:
            continue
        marks = tuple(k for k in r["marks"] if k != "code")
        for ch in r["text"]:
            out.append((ch, marks, r.get("href")))
    return out


def _seg_chars(segs: list[_Seg]) -> list[tuple]:
    return [(ch, s.marks, s.href) for s in segs for ch in s.text]


def _tokens(chars: list[tuple]) -> list[tuple[int, int]]:
    text = "".join(c[0] for c in chars)
    return [(m.start(), m.end()) for m in _TOKEN.finditer(text)]


def _delete(segs: list[_Seg], a: int, b: int, touched: set) -> None:
    pos = 0
    for s in segs:
        n = len(s.text)
        lo, hi = max(a, pos), min(b, pos + n)
        if lo < hi:
            if s.kind == "t":
                s.el.text = s.text[: lo - pos] + s.text[hi - pos:]
                s.el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            else:
                s.el.getparent().remove(s.el)
            touched.add(s.run)
        pos += n


def _split_after(seg: _Seg, k: int):
    """Split the run of ``seg`` after its ``k``-th character: the element new runs go after."""
    r = seg.run
    content = [c for c in r if c.tag != _W + "rPr"]
    idx = content.index(seg.el)
    if seg.kind == "t":
        rest = seg.el.text[k:]
        if rest:
            seg.el.text = seg.el.text[:k]
            seg.el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    else:
        rest = ""
    after = content[idx + 1:]
    if not rest and not after:
        return r
    r2 = copy.deepcopy(r)
    for c in [c for c in r2 if c.tag != _W + "rPr"]:
        r2.remove(c)
    if rest:
        t2 = copy.deepcopy(seg.el)
        t2.text = rest
        r2.append(t2)
    for c in after:
        r.remove(c)
        r2.append(c)
    r.addnext(r2)
    return r


def _insert(d, p_el, segs: list[_Seg], a: int, chars: list[tuple], fmt=None) -> None:
    """``chars`` put at character ``a``; their format is ``fmt`` (the words they replace) or the text before."""
    if not chars:
        return
    if segs and a > 0:
        pos = 0
        for s in segs:
            if pos + len(s.text) >= a:
                break
            pos += len(s.text)
        anchor = _split_after(s, a - pos)
        base = fmt if fmt is not None else s.run.find(_W + "rPr")
        if s.link is not None and chars[0][2] != s.href and anchor.getparent() is s.link and anchor is s.link[-1]:
            anchor = s.link  # the new words follow the link, outside it
        new = _build_runs(d, p_el, chars, base)
        for el in new:
            anchor.addnext(el)
            anchor = el
        return
    if segs:  # at the start: before the first run (or its link)
        s = segs[0]
        base = fmt if fmt is not None else s.run.find(_W + "rPr")
        first = s.link if s.link is not None else s.run
        while first.getparent() is not p_el and first.getparent() is not None:
            first = first.getparent()
        new = _build_runs(d, p_el, chars, base)
        for el in new:
            first.addprevious(el)
        return
    # an empty paragraph: after its properties
    base = None
    r0 = p_el.find(".//" + _W + "r")
    if r0 is not None:
        base = r0.find(_W + "rPr")
    new = _build_runs(d, p_el, chars, base)
    for el in new:
        p_el.append(el)


def _format_at(segs: list[_Seg], a: int):
    """A copy of the run properties of character ``a`` (the words a replacement takes the place of)."""
    pos = 0
    for s in segs:
        if pos <= a < pos + len(s.text):
            rpr = s.run.find(_W + "rPr")
            if rpr is not None:
                return copy.deepcopy(rpr)
            from docx.oxml import OxmlElement

            return OxmlElement("w:rPr")  # plain words: the new ones plain too
        pos += len(s.text)
    return None


def _tidy_runs(p_el, touched: set) -> None:
    for r in touched:
        if r.getparent() is None:
            continue
        content = [c for c in r if c.tag != _W + "rPr"]
        if all(c.tag == _W + "t" and not c.text for c in content):
            parent = r.getparent()
            parent.remove(r)
            if parent.tag == _W + "hyperlink" and not len(parent):
                parent.getparent().remove(parent)


def _clear(p_el) -> object:
    """A paragraph emptied of its text (its properties, bookmarks and pictures kept); its first run's format."""
    base = None
    for r in list(p_el.iter(_W + "r")):
        rpr = r.find(_W + "rPr")
        if base is None and rpr is not None:
            base = copy.deepcopy(rpr)
    for c in list(p_el):
        if c.tag in (_W + "r", _W + "hyperlink", _W + "ins", _W + "smartTag", _W + "fldSimple", _W + "del"):
            if c.find(".//" + _W + "drawing") is not None or c.find(".//" + _W + "footnoteReference") is not None:
                continue
            p_el.remove(c)
    return base


def edit_paragraph(d, p_el, new_text: str) -> bool:
    """``p_el`` made to read ``new_text`` (Markdown marks): only the words that differ are rewritten. True if changed."""
    segs = _segments(p_el, d.part)
    old = _seg_chars(segs)
    new = _chars(_clean(new_text))
    if old == new:
        return False
    ta, tb = _tokens(old), _tokens(new)
    ka = [tuple(old[x:y]) for x, y in ta]
    kb = [tuple(new[x:y]) for x, y in tb]
    ops = difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes()
    touched: set = set()

    def span(toks, i1, i2, total):
        if i1 == i2:
            return (toks[i1][0] if i1 < len(toks) else total), (toks[i1][0] if i1 < len(toks) else total)
        return toks[i1][0], toks[i2 - 1][1]

    for tag, i1, i2, j1, j2 in reversed(ops):
        if tag == "equal":
            continue
        a1, a2 = span(ta, i1, i2, len(old))
        b1, b2 = span(tb, j1, j2, len(new))
        fmt = None
        if a2 > a1:
            segs1 = _segments(p_el, d.part)
            fmt = _format_at(segs1, a1)
            _delete(segs1, a1, a2, touched)
        if b2 > b1:
            _insert(d, p_el, _segments(p_el, d.part), a1, new[b1:b2], fmt)
    _tidy_runs(p_el, touched)
    if _norm(_md_of(_segments(p_el, d.part))) != _norm(md.to_markdown(_runs_of(new))):
        base = _clear(p_el)  # the run edit did not land (fields, odd runs): the paragraph's text rewritten whole
        for el in _build_runs(d, p_el, new, base):
            p_el.append(el)
    return True


def _runs_of(chars: list[tuple]) -> list[dict]:
    out = []
    for ch, marks, href in chars:
        if out and out[-1]["marks"] == list(marks) and out[-1].get("href") == href:
            out[-1]["text"] += ch
        else:
            out.append({"text": ch, "marks": list(marks), **({"href": href} if href else {})})
    return out


def _fresh_paragraph(d, model, text: str):
    """A new paragraph made from ``model`` (its style, indentation, numbering), reading ``text``."""
    from docx.oxml import OxmlElement

    if model is not None:
        p = copy.deepcopy(model)
        for c in list(p):
            if c.tag != _W + "pPr":
                p.remove(c)
        base = None
        r0 = model.find(".//" + _W + "r")
        if r0 is not None and r0.find(_W + "rPr") is not None:
            base = copy.deepcopy(r0.find(_W + "rPr"))
            for tag in ("b", "bCs", "i", "iCs", "u"):
                x = base.find(_W + tag)
                if x is not None:
                    base.remove(x)
    else:
        p, base = OxmlElement("w:p"), None
    for el in _build_runs(d, p, _chars(text), base):
        p.append(el)
    return p


def _styled_paragraph(d, style_id: str | None, text: str, fallback_bold: bool = False):
    from docx.oxml import OxmlElement

    p = OxmlElement("w:p")
    if style_id and _style_exists(d, style_id):
        ppr = OxmlElement("w:pPr")
        st = OxmlElement("w:pStyle")
        st.set(_W + "val", style_id)
        ppr.append(st)
        p.append(ppr)
        fallback_bold = False
    chars = [(ch, (*m, "b") if fallback_bold and "b" not in m else m, h) for ch, m, h in _chars(text)]
    for el in _build_runs(d, p, chars, None):
        p.append(el)
    return p


def _set_level(p, sub: int) -> None:
    ppr = p.find(_W + "pPr")
    num = ppr.find(_W + "numPr") if ppr is not None else None
    if num is None:
        return
    ilvl = num.find(_W + "ilvl")
    if ilvl is None:
        from docx.oxml import OxmlElement

        ilvl = OxmlElement("w:ilvl")
        num.insert(0, ilvl)
    ilvl.set(_W + "val", str(sub))


# ------------------------------------------------------------------ tables


def _cell_write(d, tc, text: str) -> None:
    paras = [x for x in tc if x.tag == _W + "p"]
    if not paras:
        from docx.oxml import OxmlElement

        p = OxmlElement("w:p")
        tc.append(p)
        paras = [p]
    edit_paragraph(d, paras[0], text)
    for x in paras[1:]:
        tc.remove(x)


def _cell_clear(tc) -> None:
    paras = [x for x in tc if x.tag == _W + "p"]
    for x in paras[1:]:
        tc.remove(x)
    if paras:
        _clear(paras[0])


def _tr_texts(d, tr, texts: list[str]) -> None:
    tcs = tr.findall(_W + "tc")
    for tc, text in zip(tcs, texts, strict=False):
        _cell_clear(tc)
        _cell_write(d, tc, text)


def _table_patch(d, tbl, new: dict) -> None:
    got = _cell_grid(tbl, d)
    rows = [list(r) for r in new.get("rows") or []]
    merge = [list(m) for m in new.get("merge") or []]
    if got is not None:
        old_rows, old_merge, origin = got
        same_cols = bool(old_rows) and rows and len(old_rows[0]) == len(rows[0])
        if same_cols and not old_merge and not merge:
            trs = tbl.findall(_W + "tr")
            ka = [tuple(_norm(_canon(c)) for c in r) for r in old_rows]
            kb = [tuple(_norm(_canon(c)) for c in r) for r in rows]
            ops = difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes()
            gone = []
            for tag, i1, i2, j1, j2 in ops:
                if tag == "equal":
                    continue
                pairs = min(i2 - i1, j2 - j1) if tag == "replace" else 0
                for k in range(pairs):
                    for c, text in enumerate(rows[j1 + k]):
                        if _norm(_canon(old_rows[i1 + k][c])) != _norm(_canon(text)):
                            tc = origin.get((i1 + k, c))
                            if tc is not None:
                                _cell_write(d, tc, text)
                gone += trs[i1 + pairs:i2]
                extra = rows[j1 + pairs:j2]
                if extra:
                    anchor = trs[i1 + pairs - 1] if i1 + pairs > 0 else None
                    model = trs[min(max(i1 + pairs - 1, 1), len(trs) - 1)] if len(trs) > 1 else trs[0]
                    for r in extra:
                        tr = copy.deepcopy(model)
                        _tr_texts(d, tr, r)
                        if anchor is None:
                            trs[0].addprevious(tr)
                        else:
                            anchor.addnext(tr)
                        anchor = tr
            for tr in gone:
                tbl.remove(tr)
            return
        if same_cols and old_merge == merge and len(old_rows) == len(rows):
            for r, row in enumerate(rows):
                for c, text in enumerate(row):
                    tc = origin.get((r, c))
                    if tc is not None and _norm(_canon(old_rows[r][c])) != _norm(_canon(text)):
                        _cell_write(d, tc, text)
            return
    _table_rebuild(d, tbl, rows, merge)


def _table_rebuild(d, tbl, rows: list[list[str]], merge: list[list[int]]) -> None:
    """The table's rows made again from its own first rows (its style, borders and shading kept): for a change of
    columns or merged cells."""
    from docx.oxml import OxmlElement
    from docx.table import Table

    if not rows:
        return
    ncol = max(len(r) for r in rows)
    trs = tbl.findall(_W + "tr")
    head_model = trs[0] if trs else None
    body_model = trs[1] if len(trs) > 1 else head_model
    grid = tbl.find(_W + "tblGrid")
    total = 0
    if grid is not None:
        cols = grid.findall(_W + "gridCol")
        total = sum(int(c.get(_W + "w") or 0) for c in cols)
        for c in cols:
            grid.remove(c)
    else:
        grid = OxmlElement("w:tblGrid")
        tbl.insert(1, grid)
    w = (total or 9000) // ncol
    for _ in range(ncol):
        gc = OxmlElement("w:gridCol")
        gc.set(_W + "w", str(w))
        grid.append(gc)
    for tr in trs:
        tbl.remove(tr)
    for r, row in enumerate(rows):
        model = head_model if r == 0 else body_model
        if model is not None:
            tr = copy.deepcopy(model)
            tcs = tr.findall(_W + "tc")
            tmpl = tcs[0] if tcs else None
            for tc in tcs:
                tr.remove(tc)
        else:
            tr, tmpl = OxmlElement("w:tr"), None
        for c in range(ncol):
            tc = copy.deepcopy(tmpl) if tmpl is not None else OxmlElement("w:tc")
            tcpr = tc.find(_W + "tcPr")
            if tcpr is not None:
                for tag in ("gridSpan", "vMerge", "hMerge"):
                    x = tcpr.find(_W + tag)
                    if x is not None:
                        tcpr.remove(x)
                tcw = tcpr.find(_W + "tcW")
                if tcw is not None:
                    tcw.set(_W + "w", str(w))
                    tcw.set(_W + "type", "dxa")
            for x in [x for x in tc if x.tag != _W + "tcPr"]:
                tc.remove(x)
            tc.append(OxmlElement("w:p"))
            _cell_write(d, tc, row[c] if c < len(row) else "")
            tr.append(tc)
        tbl.append(tr)
    t = Table(tbl, d._body)
    for r, c, rs, cs in merge:
        try:
            t.cell(r, c).merge(t.cell(r + rs - 1, c + cs - 1))
        except (IndexError, ValueError):
            continue


def _table_new(d, model, rows: list[list[str]], merge: list[list[int]]):
    from docx.oxml import OxmlElement

    if model is not None:
        tbl = copy.deepcopy(model)
    else:
        tbl = OxmlElement("w:tbl")
        tpr = OxmlElement("w:tblPr")
        if _style_exists(d, "TableGrid"):
            st = OxmlElement("w:tblStyle")
            st.set(_W + "val", "TableGrid")
            tpr.append(st)
        tw = OxmlElement("w:tblW")
        tw.set(_W + "w", "5000")
        tw.set(_W + "type", "pct")
        tpr.append(tw)
        tbl.append(tpr)
        tbl.append(OxmlElement("w:tblGrid"))
    _table_rebuild(d, tbl, rows, merge)
    return tbl


# ------------------------------------------------------------------ the patch


@dataclass
class Report:
    kept: int = 0
    changed: int = 0
    added: int = 0
    removed: int = 0
    verified: bool = False
    issues: list[str] = field(default_factory=list)


def _new_units(part: dict, keep_texts: set[str]) -> list[tuple[tuple, dict]]:
    """A document part as units (key, what to write)."""
    keys = _units_of(part, keep_texts)
    t = part.get("t")
    if t == "text":
        texts = [x for x in re.split(r"\n{2,}", part.get("text") or "") if x.strip()]
        return [(k, {"text": x}) for k, x in zip(keys, texts, strict=False)]
    if t == "list":
        items = [str(x) for x in part.get("items") or [] if str(x).strip()]
        return [(k, {"text": x.strip()}) for k, x in zip(keys, items, strict=False)]
    if t in ("steps", "cards", "timeline"):
        return [(k, {"text": k[3]}) for k in keys]
    if t in ("kpi", "compare"):
        return [(k, {"rows": [list(r) for r in k[1]], "merge": []}) for k in keys]
    if t == "table":
        return [(keys[0], {"rows": part.get("rows") or [], "merge": part.get("merge") or []})]
    return [(k, {"part": part}) for k in keys]


def _media_of(media: dict | None, mid: str):
    from birds.harness import office_media as om

    raw = (media or {}).get(mid)
    if isinstance(raw, om.Media):
        return raw
    if isinstance(raw, str):
        try:
            return om.prepare(base64.b64decode(raw, validate=True), mid, "user")
        except Exception:  # noqa: BLE001 - a picture the browser sent that is not one: left out
            return None
    return None


def _picture_paragraph(d, m, width_cm: float):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Cm
    from docx.text.paragraph import Paragraph

    p = OxmlElement("w:p")
    par = Paragraph(p, d._body)
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.add_run().add_picture(io.BytesIO(m.data), width=Cm(width_cm))
    return p


def _caption_paragraph(d, model, text: str):
    if model is not None:
        return _fresh_paragraph(d, model, text)
    sid = "Caption" if _style_exists(d, "Caption") else None
    return _styled_paragraph(d, sid, text)


def _text_width_cm(d) -> float:
    try:
        s = d.sections[-1]
        return max(4.0, (s.page_width - s.left_margin - s.right_margin) / 360000)
    except (AttributeError, TypeError, IndexError):
        return 16.0


def _first(*els):
    """The first element given (an lxml element with no child is false: never ``or`` them)."""
    return next((e for e in els if e is not None), None)


def _make(d, ps: _Parsed, key: tuple, what: dict, near: dict, lang: str) -> list:
    """The elements of a unit that is not in the file yet."""
    kind = key[0]
    if kind == "p" or kind == "code":
        return [_fresh_paragraph(d, _first(near.get("p"), ps.models.get("p")), what.get("text") or (key[1] if kind == "code" else ""))]
    if kind == "h":
        lv = key[1]
        model = ps.models.get(("h", lv))
        if model is not None:
            return [_fresh_paragraph(d, model, what["part"].get("text") or "")]
        return [_styled_paragraph(d, f"Heading{max(1, ps.level) + lv - 1}", what["part"].get("text") or "", True)]
    if kind == "li":
        ordered, sub = key[1], key[2]
        model = _first(near.get(("li", ordered)), ps.models.get(("li", ordered, sub)), ps.models.get(("li", ordered)))
        if model is not None:
            p = _fresh_paragraph(d, model, what["text"])
            _set_level(p, sub)
            return [p]
        sid = ("ListNumber" if ordered else "ListBullet") + ("2" if sub else "")
        if _style_exists(d, sid):
            return [_styled_paragraph(d, sid, what["text"])]
        return [_fresh_paragraph(d, ps.models.get("p"), ("    " if sub else "") + ("– " if sub else "• ") + what["text"])]
    if kind == "tbl":
        rows = [list(r) for r in what.get("rows") or []]
        return [_table_new(d, ps.models.get("tbl"), rows, what.get("merge") or [])] if rows else []
    if kind == "keep":
        return []  # a note on what stays in the file: never written into it
    part = what.get("part") or {}
    t = part.get("t")
    if kind == "img" or t == "chart":
        from birds.harness.office_media import Media, chart_png, chart_spec_ok

        width = _text_width_cm(d)
        if t == "chart":
            spec = {k: part[k] for k in ("type", "columns", "rows", "unit", "title") if part.get(k)}
            if not chart_spec_ok(spec):
                return []
            from birds.harness import office as o
            from birds.harness.office import C

            spec["look"] = part.get("look") or {}
            data = chart_png(spec, o.chart_colors(), C.INK, C.MUTED, C.HAIR, lang)
            m = Media(id="c1", kind="chart", data=data, fmt="png", w=1600, h=820, alt=str(part.get("title") or ""))
            caption = part.get("title") or ""
        else:
            m = _media_of(near.get("media"), part.get("media") or "")
            if m is None:
                return []
            caption = part.get("caption") or ""
            width = width if m.ratio >= 1.25 else min(width, 9.5 * m.ratio)
            if part.get("width"):
                width = width * int(part["width"]) / 100
        out = [_picture_paragraph(d, m, width)]
        if caption:
            out.append(_caption_paragraph(d, ps.models.get("caption"), caption))
        return out
    if t == "quote":
        text = (part.get("text") or "") + (f" — *{part['by']}*" if part.get("by") else "")
        if _style_exists(d, "Quote"):
            return [_styled_paragraph(d, "Quote", text)]
        return [_fresh_paragraph(d, ps.models.get("p"), f"*{text}*" if text else "")]
    if t == "callout":
        from . import docx_out

        return _appended(d, lambda: docx_out._callout(d, part.get("text") or "", part.get("tone") or "info", lang, {}))
    if t == "heading":
        return _make(d, ps, ("h", 2), {"part": part}, near, lang)
    return []


def _appended(d, fn) -> list:
    body = d.element.body
    before = list(body)
    ids = set(map(id, before))
    try:
        fn()
    except (KeyError, ValueError, AttributeError):
        pass
    return [el for el in body if id(el) not in ids and el.tag != _W + "sectPr"]


def _place(els: list, cursor, body) -> object:
    for el in els:
        if el.getparent() is not None:
            el.getparent().remove(el)
        if cursor is None:
            body.insert(0, el)
        else:
            cursor.addnext(el)
        cursor = el
    return cursor


def _patch_unit(d, ps: _Parsed, old: _Unit, key: tuple, what: dict) -> bool:
    """A unit of the file made to read like ``key``, in place; False when it must be made again instead."""
    kind = key[0]
    if kind != old.key[0]:
        return False
    if kind == "p":
        edit_paragraph(d, old.els[0], what["text"])
        return True
    if kind == "h":
        if key[1] != old.key[1]:
            return False
        edit_paragraph(d, old.els[0], what["part"].get("text") or "")
        return True
    if kind == "li":
        if key[1] != old.key[1]:
            return False
        edit_paragraph(d, old.els[0], what["text"])
        if key[2] != old.key[2]:
            _set_level(old.els[0], key[2])
        return True
    if kind == "tbl":
        _table_patch(d, old.els[0], {"rows": what.get("rows") or [], "merge": what.get("merge") or []})
        return True
    if kind == "img":
        if key[1] != old.key[1] or not key[1]:
            return False
        cap = what["part"].get("caption") or ""
        if len(old.els) > 1:
            full = _clean(_md_of(_segments(old.els[1], d.part)))
            m = _CAPTION_NUM.match(full)
            if cap:
                edit_paragraph(d, old.els[1], (m.group(0) if m else "") + cap)
            else:
                old.els[1].getparent().remove(old.els[1])
        elif cap:
            old.els[0].addnext(_caption_paragraph(d, ps.models.get("caption"), cap))
        return True
    return False


def _units_with(ps: _Parsed, block: dict, keep_texts: set[str]) -> list[tuple[tuple, dict]]:
    out = []
    for p in block.get("parts") or []:
        out += _new_units(p, keep_texts)
    return out


def patch(original: bytes, doc: dict, media: dict | None = None) -> tuple[bytes, Report]:
    """The original .docx with ``doc`` written into it (see the module's notes). ``media``: the pictures Bird added
    ({id: base64 or Media}); the file's own pictures are already in it."""
    ps = _parse(original, doc.get("lang") or "fr", (doc.get("source") or {}).get("name") or "")
    d = ps.d
    _change_canvas_theme(d, ps.doc.get("theme"), doc.get("theme"))
    lang = "en" if doc.get("lang") == "en" else "fr"
    rep = Report()
    keep_texts = set((doc.get("source") or {}).get("keep") or []) | set(ps.doc["source"]["keep"])
    by_id = {b.bid: b for b in ps.blocks}
    src_map = (doc.get("source") or {}).get("map") or {}
    pre = (doc.get("source") or {}).get("pre") or ""
    # the sections of the document matched to the file's by id (the reading's ids: b1, b2, … in order)
    matched: dict[str, _Block] = {}
    for b in doc.get("blocks") or []:
        ob = by_id.get(b.get("id"))
        if ob is None:
            continue
        if ob.head is None and b["id"] == pre:
            matched[b["id"]] = ob
        elif ob.head is not None and src_map.get(b["id"]) == ob.start:
            matched[b["id"]] = ob
    body = ps.body
    removed: list = []
    # the title and the subtitle
    if ps.title_el is not None and _norm(doc.get("title")) != _norm(ps.doc.get("title")):
        edit_paragraph(d, ps.title_el, doc.get("title") or "")
        rep.changed += 1
    elif ps.title_el is None and _norm(doc.get("title")) != _norm(ps.doc.get("title")):
        d.core_properties.title = (doc.get("title") or "")[:200]
    if ps.subtitle_el is not None and _norm(doc.get("subtitle")) != _norm(ps.doc.get("subtitle")):
        if (doc.get("subtitle") or "").strip():
            edit_paragraph(d, ps.subtitle_el, doc.get("subtitle") or "")
        else:
            removed.append(ps.subtitle_el)
        rep.changed += 1
    cursor = ps.subtitle_el if ps.subtitle_el is not None else ps.title_el
    if cursor is None:
        first = ps.blocks[0] if ps.blocks else None
        if first is not None and first.start > 0:
            cursor = ps.children[first.start - 1]
    last_start = -1
    used = {id(x) for x in matched.values()}
    for ob in ps.blocks:
        if id(ob) not in used:  # a section taken away: its heading and everything up to the next one
            els = ps.children[ob.start:ob.end + 1] if ob.head is not None else [e for u in ob.units for e in u.els]
            removed += [e for e in els if e.tag != _W + "sectPr"]
            rep.removed += 1
    for b in doc.get("blocks") or []:
        ob = matched.get(b.get("id"))
        near: dict = {"media": media}
        if ob is None:  # a new section: its heading after the previous section
            title = (b.get("title") or "").strip()
            if title:
                model = ps.models.get(("h", 1))
                head = _fresh_paragraph(d, model, title) if model is not None else \
                    _styled_paragraph(d, f"Heading{max(ps.level, 1)}", title, True)  # fmt: skip
                cursor = _place([head], cursor, body)
            olds: list[_Unit] = []
            rep.added += 1
        else:
            span = [e for e in ps.children[ob.start:ob.end + 1] if e.tag != _W + "sectPr"]
            if ob.start < last_start:  # moved before a section it followed: its elements go along
                cursor = _place(span, cursor, body)
                cursor = span[0] if ob.head is not None else cursor
            last_start = max(last_start, ob.start)
            if ob.head is not None:
                if _norm(_canon(b.get("title") or "")) != _norm(_canon(_clean(_md_of(_segments(ob.head, d.part))))):
                    edit_paragraph(d, ob.head, b.get("title") or "")
                    rep.changed += 1
                cursor = ob.head
            olds = ob.units
        news = _units_with(ps, b, keep_texts)
        ops = difflib.SequenceMatcher(None, [u.key for u in olds], [k for k, _ in news], autojunk=False).get_opcodes()
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                for u in olds[i1:i2]:
                    cursor = u.els[-1]
                    rep.kept += 1
                    _remember(near, u)
                continue
            left = list(olds[i1:i2])
            for key, what in news[j1:j2]:
                # the first unit of the same kind still waiting is edited in place; the units before it are gone
                k = next((n for n, u in enumerate(left) if u.key[0] == key[0]), None)
                if k is not None and _patch_unit(d, ps, left[k], key, what):
                    for u in left[:k]:
                        removed += u.els
                        rep.removed += 1
                    u = left[k]
                    left = left[k + 1:]
                    cursor = u.els[-1] if u.els[-1].getparent() is not None else u.els[0]
                    rep.changed += 1
                    _remember(near, u)
                    continue
                els = _make(d, ps, key, what, near, lang)
                if els:
                    cursor = _place(els, cursor, body)
                    rep.added += 1
                    near.update({("li", key[1]): els[0]} if key[0] == "li" else {"p": els[0]} if key[0] == "p" else {})
            for u in left:
                removed += u.els
                rep.removed += 1
        if ob is not None:
            tail = [e for e in ps.children[ob.start:ob.end + 1] if e.tag != _W + "sectPr" and e.getparent() is body]
            if tail and ob.head is not None and _after(tail[-1], cursor, body):
                cursor = tail[-1]
    for el in removed:
        if el.getparent() is not None:
            el.getparent().remove(el)
    out = io.BytesIO()
    d.save(out)
    data = _keep_untouched(original, out.getvalue(), ps)
    rep.verified, rep.issues = _verify(data, doc, keep_texts)
    return data, rep


def _remember(near: dict, u: _Unit) -> None:
    if u.key[0] == "li":
        near[("li", u.key[1])] = u.els[0]
    elif u.key[0] == "p":
        near["p"] = u.els[0]


def _after(a, b, body) -> bool:
    """True when ``a`` comes after ``b`` in the body."""
    if b is None:
        return True
    kids = list(body)
    try:
        return kids.index(a) > kids.index(b)
    except ValueError:
        return False


def _keep_untouched(original: bytes, saved: bytes, ps: _Parsed) -> bytes:
    """The saved package, with every part Bird did not change copied byte for byte from the original (python-docx
    writes every XML part again: same content, other bytes)."""
    from docx import Document

    base = io.BytesIO()
    Document(io.BytesIO(original)).save(base)
    zo, zb, zs = (zipfile.ZipFile(io.BytesIO(x)) for x in (original, base.getvalue(), saved))
    names_o = set(zo.namelist())
    names_b = set(zb.namelist())
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        order = [n for n in zo.namelist()] + [n for n in zs.namelist() if n not in names_o]
        for name in order:
            if name not in zs.namelist():
                continue  # a part the save left out (python-docx drops nothing it read; a dangling one)
            new = zs.read(name)
            if name in names_o and name in names_b and zb.read(name) == new:
                z.writestr(zo.getinfo(name), zo.read(name))
            else:
                z.writestr(name, new)
    return out.getvalue()


def _verify(data: bytes, doc: dict, keep_texts: set[str]) -> tuple[bool, list[str]]:
    """The patched file read again: does each section say what the document says (Bird's own kinds aside)?"""
    try:
        again = _parse(data, doc.get("lang") or "fr")
    except Refused as e:
        return False, [str(e)]
    issues = []
    native = ("p", "h", "li", "tbl", "img", "keep")

    def keys(blocks):
        out = []
        for b in blocks:
            ks = []
            for p in b.get("parts") or []:
                ks += [k for k in _units_of(p, keep_texts) if k[0] in native]
            out.append((_norm(_canon(b.get("title") or "")), ks))
        return out

    want = [x for x in keys(doc.get("blocks") or []) if x[0] or x[1]]
    got = [x for x in keys(again.doc["blocks"]) if x[0] or x[1]]
    if any(p.get("t") not in ("text", "heading", "list", "table", "image", "callout")
           for b in doc.get("blocks") or [] for p in b.get("parts") or []):  # fmt: skip
        return True, []  # Bird's own kinds are written as Word elements that read back differently
    for i, (w, g) in enumerate(zip(want, got, strict=False)):
        if w[0] != g[0]:
            issues.append(f"section {i + 1}: title")
        if [k for k in w[1] if k[0] != "img"] != [k for k in g[1] if k[0] != "img"]:
            issues.append(f"section {i + 1}: content")
    if len(want) != len(got):
        issues.append(f"{len(want)} sections asked, {len(got)} in the file")
    return not issues, issues
