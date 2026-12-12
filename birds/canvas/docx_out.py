"""A canvas document (kind « doc ») as a .docx that follows the preview of the canvas, element for element.

Same rules as the page drawn by canvas-doc.js: the template's look (cover page with the template's name, title,
subtitle, date and author; a table of contents; numbered headings « 1. », « 1.1 »; or a letter), heading levels 1-3,
callouts by tone (« À retenir », « Attention », « Info »), tables with their header row, figures numbered with their
caption and credit (« Figure 2 – … · Source : … »), the sources cited as real Word footnotes (each one's title, site, licence and link) and listed with their links at
the end, page numbers.
``outline(doc)`` is that shared plan (pure, no Word): the tests compare the .docx with it, and the preview draws the
same numbers.
"""

from __future__ import annotations

import io
import re

from birds.harness import office as o
from birds.harness import office_doc as od
from birds.harness.office import C
from birds.harness.office_media import Media, chart_png, chart_spec_ok

from . import dsl, templates, tokens
from . import marks as md_marks

_TEXT_CM = 16.2
LABELS = {
    "fr": {"key": "À retenir", "ok": "À retenir", "warn": "Attention", "info": "Info", "notes": "Notes",
           "toc": "Sommaire", "figure": "Figure", "source": "Source", "object": "Objet", "biblio": "Sources",
           "indicator": "Indicateur", "value": "Valeur", "exercise": "Exercice", "answer": "Corrigé"},
    "en": {"key": "Key point", "ok": "Key point", "warn": "Warning", "info": "Note", "notes": "Notes",
           "toc": "Contents", "figure": "Figure", "source": "Source", "object": "Subject", "biblio": "Sources",
           "indicator": "Indicator", "value": "Value", "exercise": "Exercise", "answer": "Answer"},
}  # fmt: skip
_SUP = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _heading_key(text: object) -> str:
    """A heading as compared with another: its numbering (« 6. ») and case left out."""
    return re.sub(r"^\s*\d+(?:\.\d+)*[.)]?\s+", "", str(text or "")).strip().casefold()


# a table of contents only where it helps (owner's report 11/12/2026: a « Sommaire » of 4 entries all on page 2, over
# 93 words): 5 sections and 900 words at least, the same rule in the canvas (canvas-doc.js TOC_SECTIONS, docWords)
TOC_SECTIONS, TOC_WORDS = 5, 900
_TOKEN = re.compile(r"\S+")


def words(doc: dict) -> int:
    """The words of a document's body (every part's text, every list item): canvas-doc.js docWords counts the same."""
    n = 0
    for b in doc.get("blocks") or []:
        for p in (b.get("parts") or []) if isinstance(b, dict) else []:
            if not isinstance(p, dict):
                continue
            if isinstance(p.get("text"), str):
                n += len(_TOKEN.findall(p["text"]))
            if p.get("t") == "list":
                n += sum(len(_TOKEN.findall(x)) for x in p.get("items") or [] if isinstance(x, str))
    return n


def long_enough(doc: dict) -> bool:
    """A table of contents earns its page: 5 sections and 900 words at least."""
    return len(doc.get("blocks") or []) >= TOC_SECTIONS and words(doc) >= TOC_WORDS


def look(doc: dict) -> dict:
    """The page look of a document: its template's flags (cover, table of contents, numbering, letter)."""
    tpl = templates.TEMPLATES.get(doc.get("template") or "") or templates.TEMPLATES[templates.DEFAULT]
    n = len(doc.get("blocks") or [])
    if (doc.get("source") or {}).get("kind") == "docx":  # a Word file opened in Bird: its own plain page
        return {"template": tpl.id, "name": "Word document" if doc.get("lang") == "en" else "Document Word",
                "cover": False, "toc": False, "numbered": False, "letter": False}  # fmt: skip
    out = {"template": tpl.id, "name": tpl.en if doc.get("lang") == "en" else tpl.fr, "cover": tpl.cover,
           "toc": tpl.toc and long_enough(doc) and not tpl.letter, "numbered": tpl.numbered,
           "letter": tpl.letter}  # fmt: skip
    pages = doc.get("pages") if isinstance(doc.get("pages"), dict) else {}
    if pages and not tpl.letter:  # the free canvas: the pages the model chose (free.apply_pages), never on a letter
        for k in ("cover", "numbered"):
            if isinstance(pages.get(k), bool):
                out[k] = pages[k]
        if isinstance(pages.get("toc"), bool):
            out["toc"] = pages["toc"] and n >= 3  # the model's own choice of pages (free canvas) stands
    return out


def outline(doc: dict) -> list[dict]:
    """The document as the page shows it, in order: headings with their numbers, callouts, tables, figures with
    their numbers, the notes. [{'k': 'h1'|'h2'|'h3'|'text'|'list'|'callout'|'table'|'figure'|'quote'|'kpi'|
    'timeline'|'code'|'notes', …}]."""
    lk = look(doc)
    out: list[dict] = []
    fig = ex = 0
    media = doc.get("media") or {}
    for i, b in enumerate(doc.get("blocks") or [], 1):
        if not lk["letter"]:
            out.append(
                {"k": "h1", "text": (f"{i}. " if lk["numbered"] else "") + (b.get("title") or ""), "id": b["id"]}
            )
        sub = 0
        for p in b.get("parts") or []:
            t = p.get("t")
            if t == "heading":
                level = 2 if int(p.get("level") or 2) <= 2 else 3
                if level == 2:
                    sub += 1
                num = f"{i}.{sub} " if lk["numbered"] and level == 2 and not lk["letter"] else ""
                out.append({"k": f"h{level}", "text": num + (p.get("text") or "")})
            elif t == "image":
                if not p.get("media"):
                    continue  # a picture still being searched is not in the file (nor printed)
                fig += 1
                m = media.get(p["media"]) or {}
                out.append({"k": "figure", "n": fig, "media": p["media"], "caption": p.get("caption") or (
                    m.get("alt") if m.get("kind") == "web" else "") or "", "credit": m.get("credit") or "",
                    "licence": m.get("licence") or "", "source": m.get("source") or "",
                    "width": p.get("width") or 0})  # fmt: skip
            elif t == "chart":
                fig += 1
                cap = p.get("title") or b.get("title") or ""
                if p.get("headline"):  # the takeaway computed from the figures (chartsense), as in the canvas
                    cap = f"{cap} — {p['headline']}" if cap else p["headline"]
                out.append({"k": "figure", "n": fig, "chart": p, "caption": cap, "credit": p.get("source") or "",
                            "licence": "", "source": (p.get("src") or {}).get("url") or ""})  # fmt: skip
            elif t == "exercise":
                ex += 1  # « Exercice 3 », numbered through the document as on the page (canvas.js docPart)
                out.append({"k": "exercise", "n": ex, "part": p})
            else:
                out.append({"k": t, "part": p})
    notes = dsl.footnote_order(doc)
    if notes:
        out.append({"k": "notes", "items": notes})
    return out


class _Marks(dict):
    """The footnote numbers by key, and the ones already called in the text (a real Word footnote is called once;
    a later call of the same note is its number in superscript)."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.called: list[int] = []


def _marks(doc: dict) -> _Marks:
    return _Marks({x["key"]: x["n"] for x in dsl.footnote_order(doc)})


def _footnote_call(par, n: int) -> None:
    """A real Word footnote call (w:footnoteReference), the note under the page. Its mark is OUR number
    (customMarkFollows): Word would renumber notes by order of appearance, while a table cell, a key figure or a
    later call shows the same source as a plain superscript n, and the closing « Sources » list is numbered n too —
    one number per source everywhere (review 04/12/2026)."""
    r, rpr, st, ref = o._w("w:r"), o._w("w:rPr"), o._w("w:vertAlign"), o._w("w:footnoteReference")
    o._set(st, val="superscript")
    o._set(ref, id=n, customMarkFollows="1")
    rpr.append(st)
    r.append(rpr)
    r.append(ref)
    mark = o._w("w:t")
    mark.text = str(n)
    r.append(mark)
    par._p.append(r)


def _call(par, key: str, marks: dict[str, int]) -> None:
    n = marks.get(key)
    if n is not None and isinstance(marks, _Marks) and n not in marks.called:
        marks.called.append(n)
        _footnote_call(par, n)
    elif n is not None:
        r = par.add_run(str(n))
        r.font.superscript = True


def _rich_runs(par, text: str, marks: dict[str, int]) -> None:
    """A text the editor formatted (italic, underline, links): each run with its marks (canvas/marks.py), a link a
    real Word hyperlink, a footnote call a real footnote."""
    from docx.shared import Pt

    for r in md_marks.mark_runs(text):
        if r.get("fn"):
            _call(par, r["fn"], marks)
            continue
        if r.get("href"):
            od.link(par, r["href"], r["text"])
            continue
        run = par.add_run(r["text"])
        ks = r["marks"]
        run.bold = True if "b" in ks else None
        run.italic = True if "i" in ks else None
        run.underline = True if "u" in ks else None
        if "code" in ks:
            run.font.name, run.font.size = "Consolas", Pt(9.5)
            run._r.get_or_add_rPr().append(o._shd(C.TINT))


def _runs(par, text: str, marks: dict[str, int]) -> None:
    """Inline Markdown (bold, code) with the footnote calls: a real footnote the first time, a superscript number
    after. A text with italic, underline or a link (the editor's marks) is drawn run by run (_rich_runs)."""
    if md_marks.has_rich_marks(text or ""):
        _rich_runs(par, text, marks)
        return
    pos = 0
    for m in dsl.FOOTNOTE_REF.finditer(text or ""):
        if m.start() > pos:
            o._add_runs(par, text[pos : m.start()])
        n = marks.get(m.group(1))
        if n is not None and isinstance(marks, _Marks) and n not in marks.called:
            marks.called.append(n)
            _footnote_call(par, n)
        elif n is not None:
            r = par.add_run(str(n))
            r.font.superscript = True
        pos = m.end()
    if pos < len(text or ""):
        o._add_runs(par, text[pos:])


_FOOTNOTES_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"


def _esc(text: str) -> str:
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _footnotes_part(d, notes: list[dict], called: list[int]) -> int:
    """The footnotes.xml part with the notes called in the text: « Title — Site (licence) » and its link (a real
    hyperlink). Returns how many notes were written."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part

    by_n = {x["n"]: x for x in notes}
    want = [n for n in called if n in by_n]
    if not want:
        return 0
    part = Part(PackURI("/word/footnotes.xml"), _FOOTNOTES_CT, b"", d.part.package)
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')  # fmt: skip
    body = [f"<w:footnotes {ns}>",
            '<w:footnote w:type="separator" w:id="-1"><w:p><w:pPr><w:spacing w:after="0" w:line="240" '
            'w:lineRule="auto"/></w:pPr><w:r><w:separator/></w:r></w:p></w:footnote>',
            '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:pPr><w:spacing w:after="0" w:line="240" '
            'w:lineRule="auto"/></w:pPr><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>']  # fmt: skip
    small = '<w:rPr><w:sz w:val="18"/></w:rPr>'
    for n in want:
        x = by_n[n]
        link = ""
        url = str(x.get("url") or "")
        if url.startswith(("https://", "http://")):
            rid = part.relate_to(url, RT.HYPERLINK, is_external=True)
            label = _esc(re.sub(r"^https?://(www\.)?", "", url)[:70])
            link = (f'<w:r>{small}<w:t xml:space="preserve"> — </w:t></w:r><w:hyperlink r:id="{rid}"><w:r><w:rPr>'
                    f'<w:color w:val="{C.BLUE}"/><w:sz w:val="18"/><w:u w:val="single"/></w:rPr><w:t>{label}</w:t>'
                    "</w:r></w:hyperlink>")  # fmt: skip
        body.append(f'<w:footnote w:id="{n}"><w:p><w:pPr><w:spacing w:after="0"/></w:pPr><w:r><w:rPr>'
                    f'<w:vertAlign w:val="superscript"/><w:sz w:val="18"/></w:rPr><w:t>{n}</w:t></w:r>'
                    f'<w:r>{small}<w:t xml:space="preserve"> {_esc(x["text"])}</w:t></w:r>{link}</w:p></w:footnote>')
    body.append("</w:footnotes>")
    part._blob = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + "".join(body)).encode("utf-8")
    d.part.relate_to(part, RT.FOOTNOTES)
    return len(want)


def _plain_marks(text: str, marks: dict[str, int]) -> str:
    """In a list item or a table cell: « [^1] » as « ¹ »."""
    return dsl.FOOTNOTE_REF.sub(lambda m: str(marks.get(m.group(1), "")).translate(_SUP), text or "")


def _callout(d, text: str, tone: str, lang: str, marks: dict[str, int]):
    from docx.shared import Cm, Pt, RGBColor

    par = d.add_paragraph()
    pf = par.paragraph_format
    pf.left_indent, pf.space_before, pf.space_after = Cm(0.5), Pt(4), Pt(10)
    ppr = par._p.get_or_add_pPr()
    fill, bar = {"warn": (o._WARN_T, o._WARN_BAR), "key": (C.POS_T, C.POS), "ok": (C.POS_T, C.POS)}.get(
        tone, (C.TINT, C.BLUE)
    )
    o._p_border(ppr, left=(24, bar, 8), **o._pad(fill))
    o._p_shade(ppr, fill)
    label = LABELS[lang].get(tone, LABELS[lang]["info"])
    body = text or ""
    if not re.match(rf"^\W{{0,3}}{re.escape(label)}\b", body, re.I):
        r = par.add_run(label + (" : " if lang != "en" else ": "))
        r.bold, r.font.color.rgb = True, RGBColor.from_string(C.NAVY)
    _runs(par, body, marks)
    return par


def _box(d, fill: str, bar: str):
    """A one-cell table, shaded, with an accent edge on the left: the page's sidebar and exercise frames."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm

    t = d.add_table(rows=1, cols=1)
    cell = t.cell(0, 0)
    tc = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc.append(shd)
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single" if side == "left" else "nil")
        if side == "left":
            el.set(qn("w:sz"), "24")
            el.set(qn("w:color"), bar)
        borders.append(el)
    tc.append(borders)
    mar = OxmlElement("w:tcMar")
    for side, w in (("top", 120), ("left", 200), ("bottom", 120), ("right", 200)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(w))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tc.append(mar)
    cell.width = Cm(_TEXT_CM)
    return cell


def _free_part(d, x: dict, lang: str, marks: dict[str, int]) -> None:
    """A sidebar (« Le saviez-vous ? »: its title, text and points in a tinted frame) or an exercise (« Exercice n —
    title », the statement, its questions numbered, then « Corrigé : … »), as canvas.js draws them."""
    from docx.shared import Pt, RGBColor

    p = x["part"]
    exercise = x["k"] == "exercise"
    cell = _box(d, C.TINT if not exercise else C.SOFT, C.BLUE)
    first = cell.paragraphs[0]
    head = (f"{LABELS[lang]['exercise']} {x.get('n')}" + (f" — {p['title']}" if p.get("title") else "")) if exercise \
        else (p.get("title") or "")  # fmt: skip
    if head:
        r = first.add_run(head)
        r.bold, r.font.color.rgb = True, RGBColor.from_string(C.NAVY)
        first.paragraph_format.space_after = Pt(4)
    if p.get("text"):
        par = cell.add_paragraph() if head else first
        _runs(par, p["text"], marks)
    for k, it in enumerate(p.get("items") or [], 1):
        par = cell.add_paragraph()
        par.paragraph_format.left_indent = Pt(12)
        _runs(par, (f"{k}. " if exercise else "• ") + str(it).strip(), marks)
    if exercise and p.get("answer"):
        par = cell.add_paragraph()
        par.paragraph_format.space_before = Pt(6)
        r = par.add_run(LABELS[lang]["answer"] + (" : " if lang != "en" else ": "))
        r.bold = True
        _runs(par, p["answer"], marks)
    d.add_paragraph().paragraph_format.space_after = Pt(2)


def _list(d, p: dict, marks: dict[str, int]) -> None:
    from docx.shared import Pt

    base = "List Number" if p.get("ordered") else "List Bullet"
    num_id = o._new_list(d, base) if p.get("ordered") else None
    last = None
    for it in p.get("items") or []:
        sub = str(it).startswith("  ")
        style = base + (" 2" if sub else "")
        par = d.add_paragraph(style=style)
        if num_id and not sub:
            num_pr = o._w("w:numPr")
            ilvl, nid = o._w("w:ilvl"), o._w("w:numId")
            o._set(ilvl, val=0)
            o._set(nid, val=num_id)
            num_pr.append(ilvl)
            num_pr.append(nid)
            o._put(par._p.get_or_add_pPr(), num_pr, o._PPR)
        _runs(par, str(it).strip(), marks)
        last = par
    if last is not None:
        last.paragraph_format.space_after = Pt(8)


def _merge_cells(table, merge: list) -> None:
    """The cells merged in the editor (dsl: [[row, col, rowspan, colspan]]), merged in Word: one cell, its text kept."""
    for r, c, rs, cs in merge:
        try:
            table.cell(r, c).merge(table.cell(r + rs - 1, c + cs - 1))
        except (IndexError, ValueError):
            continue  # a table cut to the page's rows: that area is left as cells


def _figure(d, item: dict, media: dict[str, Media], lang: str) -> bool:
    if "chart" in item:
        p = item["chart"]
        spec = {k: p[k] for k in ("type", "columns", "rows", "unit", "title") if p.get(k)}
        spec.setdefault("title", item["caption"])
        if not chart_spec_ok(spec):
            return False
        spec["look"] = p.get("look") or {}  # the canvas's layout: same orientation and range as the preview
        data = chart_png(spec, o.chart_colors(), C.INK, C.MUTED, C.HAIR, lang)
        m = Media(id=f"c{item['n']}", kind="chart", data=data, fmt="png", w=1600, h=820,
                  alt=str(p.get("alt") or item["caption"])[:250])  # fmt: skip
        od._picture(d, m, 15.0)
    else:
        m = media.get(item["media"])
        if m is None:
            return False
        width = _TEXT_CM if m.ratio >= 1.25 else min(_TEXT_CM, 9.5 * m.ratio)
        if item.get("width"):  # the size chosen in the editor: a share of the text column, never wider
            width = min(width, _TEXT_CM * item["width"] / 100)
        od._picture(d, m, width)
    credit = " · ".join(x for x in (item.get("credit"), item.get("licence")) if x)
    od._caption(d, item["n"], item.get("caption") or "", credit, item.get("source") or "", lang)
    return True


def _header_picture(d, doc: dict, media: dict[str, Media], lang: str) -> bool:
    """The document's header picture (``doc.cover``), text wide, with its credit line (author, licence, source):
    the same picture the canvas shows above the title."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    cover = doc.get("cover") or {}
    m = media.get(cover.get("media") or "") if not cover.get("off") else None
    if m is None or not m.data:
        return False
    try:
        data = m.data
        if m.ratio > 0 and m.ratio < 2.2:  # a banner: the middle band of the photo, never a page-high picture
            from PIL import Image

            im = Image.open(io.BytesIO(m.data)).convert("RGB")
            w, h = im.size
            band = max(1, round(w / 2.4))
            top = max(0, (h - band) // 2)
            buf = io.BytesIO()
            im.crop((0, top, w, min(h, top + band))).save(buf, "JPEG", quality=88)
            data = buf.getvalue()
        od._picture(d, m, _TEXT_CM, data)
    except Exception:  # noqa: BLE001 - a picture that cannot be placed never breaks the document
        return False
    meta = (doc.get("media") or {}).get(cover["media"]) or {}
    credit = " · ".join(x for x in (m.credit or meta.get("credit"), m.licence or meta.get("licence")) if x)
    url = m.source or meta.get("source") or ""
    if credit or url:
        par = d.add_paragraph(style="Caption")
        par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        par.paragraph_format.space_after = Pt(14)
        par.add_run(credit)
        if url.startswith("https://"):
            par.add_run(" — " if credit else "")
            od.link(par, url, re.sub(r"^https?://(www\.)?", "", url)[:70], RGBColor.from_string(C.MUTED))
    return True


def _cover(d, doc: dict, lk: dict, lang: str, media: dict[str, Media] | None = None) -> bool:
    from docx.shared import Pt

    pictured = _header_picture(d, doc, media or {}, lang)
    d.add_paragraph().paragraph_format.space_after = Pt(40 if pictured else 150)
    kicker = d.add_paragraph(lk["name"].upper(), style="Bird Cover Date")
    kicker.paragraph_format.space_after = Pt(10)
    for r in kicker.runs:
        r.bold = True
    title = doc.get("title") or ""
    par = d.add_paragraph(title, style="Title")
    for run in par.runs:
        run.font.size = Pt(32 if len(title) <= 50 else 26)
    if doc.get("subtitle"):
        d.add_paragraph(doc["subtitle"], style="Subtitle").paragraph_format.space_after = Pt(6)
    line = " · ".join(x for x in (doc.get("date") or o._long_date(lang), doc.get("author") or "") if x)
    d.add_paragraph(line, style="Bird Cover Date")
    od._page_break(d)
    return pictured


def _head(d, doc: dict, lk: dict, lang: str, media: dict[str, Media] | None = None) -> bool:
    """The compact head of a document without a cover page (minutes, procedure)."""
    from docx.shared import Pt

    pictured = _header_picture(d, doc, media or {}, lang)
    kicker = d.add_paragraph(lk["name"].upper(), style="Bird Cover Date")
    for r in kicker.runs:
        r.bold = True
    o._cover(d, doc.get("title") or "", doc.get("subtitle") or None)
    line = " · ".join(x for x in (doc.get("date") or o._long_date(lang), doc.get("author") or "") if x)
    d.add_paragraph(line, style="Bird Cover Date").paragraph_format.space_after = Pt(18)
    return pictured


def _letter_head(d, doc: dict, lang: str) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt

    if doc.get("author"):
        par = d.add_paragraph()
        par.add_run(doc["author"]).bold = True
    date = d.add_paragraph(("Le " if lang != "en" else "") + (doc.get("date") or o._long_date(lang)))
    date.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    date.paragraph_format.space_after = Pt(18)
    if doc.get("recipient"):
        for line in re.split(r"\s*(?:\n|,|;)\s*", doc["recipient"])[:5]:
            par = d.add_paragraph(line)
            par.paragraph_format.left_indent = Cm(9.5)
            par.paragraph_format.space_after = Pt(0)
        d.add_paragraph().paragraph_format.space_after = Pt(12)
    obj = d.add_paragraph()
    r = obj.add_run(LABELS[lang]["object"] + (" : " if lang != "en" else ": "))
    r.bold = True
    obj.add_run(doc.get("title") or "").bold = True
    obj.paragraph_format.space_after = Pt(16)


def build(path, doc: dict, media: list[Media]) -> dict:
    """Write ``doc`` (validated, kind « doc ») to ``path``. Returns what was placed (for the tests)."""
    name = o.pick_theme("", doc.get("theme"))
    pal = tokens.of_doc({**doc, "theme": name})[0]  # the document's design tokens on its theme (none: the preset)
    token = o._THEME.set(tokens.office_c(pal) if pal.custom else o.THEMES[name])
    try:
        return _build(path, doc, {m.id: m for m in media}, pal)
    finally:
        o._THEME.reset(token)


def _fonts(d, pal) -> None:
    """The brand's fonts (tokens) on the styles: headings in the heading font, the rest in the body font."""
    from docx.oxml.ns import qn

    head, body = tokens.office_font(pal.head_font), tokens.office_font(pal.body_font)
    if head == o.FONT and body == o.FONT:
        return
    for st in d.styles:
        font = getattr(st, "font", None)
        if font is None:
            continue
        want = head if st.name.startswith(("Heading", "Title")) else body
        if font.name in (o.FONT, None) and want != o.FONT:
            font.name = want
            rpr = st.element.get_or_add_rPr()
            fonts = rpr.find(qn("w:rFonts"))
            if fonts is not None:
                for k in ("w:ascii", "w:hAnsi", "w:cs"):
                    fonts.set(qn(k), want)
    defaults = d.styles.element.find(qn("w:docDefaults"))
    if defaults is not None and body != o.FONT:
        for f in defaults.iter(qn("w:rFonts")):
            for k in ("w:ascii", "w:hAnsi", "w:cs"):
                f.set(qn(k), body)


def _cols(section, n: int) -> None:
    """``n`` text columns on a section (w:cols w:num, 0.5 in apart), as the preview's ``.cv-cols``."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    sect = section._sectPr
    cols = sect.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        grid = sect.find(qn("w:docGrid"))
        if grid is not None:
            grid.addprevious(cols)
        else:
            sect.append(cols)
    cols.set(qn("w:num"), str(n))
    cols.set(qn("w:space"), "720")


def _columns_break(d, n: int) -> None:
    """A continuous section break: what follows is laid out in ``n`` columns (the section it closes keeps its own)."""
    from docx.enum.section import WD_SECTION

    _cols(d.add_section(WD_SECTION.CONTINUOUS), n)


def _build(path, doc: dict, media: dict[str, Media], pal=None) -> dict:
    from docx import Document
    from docx.shared import Cm, Pt

    lang = "en" if doc.get("lang") == "en" else "fr"
    lk = look(doc)
    plan = outline(doc)
    marks = _marks(doc)
    d = Document()
    o._docx_styles(d)
    od._styles(d)
    d.core_properties.title = (doc.get("title") or "")[:200]
    if doc.get("author"):
        d.core_properties.author = doc["author"][:120]
    pictured = False
    if lk["letter"]:
        _letter_head(d, doc, lang)
    else:
        o._furniture(d, doc.get("title") or "")
        if lk["cover"]:
            pictured = _cover(d, doc, lk, lang, media)
        else:
            pictured = _head(d, doc, lk, lang, media)
        if lk["toc"]:
            # a heading's footnote call is not in the contents (the page's contents leave it out too)
            heads = [(1 if x["k"] == "h1" else 2, dsl.FOOTNOTE_REF.sub("", x["text"]), f"_bird_h{j}")
                     for j, x in enumerate(plan) if x["k"] in ("h1", "h2")]  # fmt: skip
            od._toc(d, heads, lang)
            if lk["cover"]:
                od._page_break(d)
            else:
                d.add_paragraph().paragraph_format.space_after = Pt(6)
    if pal is not None:
        _fonts(d, pal)
    stats = {"headings": [], "tables": 0, "figures": 0, "callouts": 0, "notes": 0, "look": lk,
             "header_picture": pictured, "columns": []}  # fmt: skip
    in_columns = False
    two = {b["id"] for b in doc.get("blocks") or [] if b.get("layout") == "columns"} if not lk["letter"] else set()
    for j, x in enumerate(plan):
        k = x["k"]
        if in_columns and (k == "notes" or (k == "h1" and x.get("id"))):
            _columns_break(d, 1)  # the two-column section ends with its section (canvas-doc.js .cv-cols)
            in_columns = False
        if k in ("h1", "h2", "h3"):
            level = int(k[1])
            # a subheading's footnote call as a superscript number, as in any paragraph (never « [^1] »)
            h = d.add_heading("", level=level)
            _runs(h, x["text"], marks)
            if level <= 2:
                od._bookmark(h, f"_bird_h{j}", 200 + j)
            if k == "h1" and x.get("id") in two:
                _columns_break(d, 2)  # the heading spans the page, the section's content runs in two columns
                in_columns = True
                stats["columns"].append(x["id"])
            stats["headings"].append((level, x["text"]))
        elif k == "figure":
            stats["figures"] += _figure(d, x, media, lang)
        elif k in ("aside", "exercise"):
            _free_part(d, x if k == "exercise" else {**x, "k": "aside"}, lang, marks)
            stats[k + "s"] = stats.get(k + "s", 0) + 1
        elif k == "notes":
            linked = all(it.get("url") for it in x["items"])
            label = LABELS[lang]["biblio" if linked else "notes"]
            last = stats["headings"][-1][1] if stats["headings"] else ""
            if _heading_key(last) != _heading_key(label):  # under a section already named « Sources »: said once
                d.add_paragraph(label, style="Heading 3" if lk["letter"] else "Heading 2")
            for it in x["items"]:
                par = d.add_paragraph(style="Bird Source")
                r = par.add_run(str(it["n"]))
                r.font.superscript = True
                par.add_run(" " + it["text"])
                if str(it.get("url") or "").startswith(("https://", "http://")):
                    par.add_run(" — ")
                    od.link(par, it["url"], re.sub(r"^https?://(www\.)?", "", it["url"])[:80])
                stats["notes"] += 1
        else:
            p = x["part"]
            if k == "text":
                par = d.add_paragraph()
                _runs(par, p.get("text") or "", marks)
                if lk["letter"]:
                    par.paragraph_format.space_after = Pt(10)
            elif k == "list":
                _list(d, p, marks)
            elif k == "callout":
                _callout(d, p.get("text") or "", p.get("tone") or "info", lang, marks)
                stats["callouts"] += 1
            elif k == "table":
                rows = [[_plain_marks(c, marks) for c in r] for r in p.get("rows") or [] if r]
                if rows:
                    o._table(d, rows)
                    _merge_cells(d.tables[-1], p.get("merge") or [])
                    stats["tables"] += 1
            elif k == "quote":
                par = d.add_paragraph(style="Quote")
                _runs(par, p.get("text") or "", marks)
                if p.get("by"):
                    par.add_run(" — " + p["by"]).italic = True
            elif k == "kpi":
                rows = [[LABELS[lang]["indicator"], LABELS[lang]["value"]]]
                rows += [[_plain_marks(x2.get("label") or "", marks), " ".join(
                    _plain_marks(v, marks) for v in (x2.get("value"), x2.get("delta")) if v)]
                         for x2 in p.get("items") or []]  # fmt: skip
                o._table(d, rows)
                stats["tables"] += 1
            elif k == "steps":
                _list(d, {"ordered": True, "items": [f"**{i.get('title')}** : {i.get('text')}" if i.get("text") else
                                                     f"**{i.get('title')}**" for i in p.get("items") or []]},
                      marks)  # fmt: skip
            elif k == "cards":
                _list(d, {"items": [f"**{i.get('title')}** : {i.get('text')}" if i.get("text") else
                                    f"**{i.get('title')}**" for i in p.get("items") or []]}, marks)  # fmt: skip
            elif k == "compare":
                cols = p.get("columns") or []
                if cols:
                    depth = max(len(c.get("items") or []) for c in cols)
                    rows = [[c.get("title") or "" for c in cols]] + [
                        [_plain_marks((c.get("items") or [])[r] if r < len(c.get("items") or []) else "", marks)
                         for c in cols] for r in range(depth)]  # fmt: skip
                    o._table(d, rows)
                    stats["tables"] += 1
            elif k == "timeline":
                _list(d, {"items": [f"**{i.get('when')}** : {i.get('what')}" if i.get("when") else i.get("what", "")
                                    for i in p.get("items") or []]}, marks)  # fmt: skip
            elif k == "code":
                par = d.add_paragraph()
                par.paragraph_format.left_indent = Cm(0.5)
                r = par.add_run(p.get("text") or "")
                r.font.name, r.font.size = "Consolas", Pt(9)
    notes = dsl.footnote_order(doc)
    if notes and isinstance(marks, _Marks):
        stats["footnotes"] = _footnotes_part(d, [{**x, "url": _note_url(doc, x["key"])} for x in notes], marks.called)
    o._finish(d)
    d.save(str(path))
    return stats


def _note_url(doc: dict, key: str) -> str:
    return next((str(x.get("url") or "") for x in doc.get("footnotes") or [] if str(x.get("n")) == key), "")
