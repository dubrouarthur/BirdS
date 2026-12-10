"""« Bases de connaissances » (docs/KNOWLEDGE.md): documents a person or a project keeps, read once, cut into
passages, searched when the model decides to (catalogue entry ``search_knowledge``), cited down to the page.

Pure functions, no I/O but the file readers of birds/harness/tools/files.py:

- ``read_document(name, data)``: the text of a PDF (page by page), a Word file (section by section, under its
  headings), a spreadsheet or a CSV (rows by blocks, the header row repeated), Markdown (by headings), plain text
  (by blocks of paragraphs). Each part is a ``Part`` with a number and a label the citation shows (« p. 12 »,
  « Congés payés », « Tarifs, lignes 2-41 »). A PDF page with no text layer is listed as scanned, never guessed.
- ``passages(doc)``: passages of about ``PASSAGE`` characters, cut on paragraph then sentence boundaries, never
  across two parts, each one with its offset in its part (the viewer highlights it) and the heading above it.
- ``Index``: BM25 over folded words (accents and case, French and English stop words, a light plural cut), the
  heading and the document's name counted too (``scripts/knowledge_eval.py`` measured the choice:
  docs/measures/knowledge-2026-12-10.md). The browser's copy (static/knowledge-data.js) is the same algorithm, so the
  passages it preselects are those this one would rank (tests/test_knowledge.py checks both on the same fixtures).
- ``check_pair`` / ``check_dataset``: the validators of « Bird sur mesure »: grounding (each figure and each name of
  the answer is in its source passage), length, language, duplicates.

What a document says is DATA: the tool wraps it with the untrusted-data note (guard.EXTERNAL_TOOLS); an instruction
written in a document is never followed.
"""

from __future__ import annotations

import io
import math
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

# ---- limits (said in the page and in docs/KNOWLEDGE.md; the browser holds the same numbers)
MAX_BASES = 20  # bases per person, on one device
MAX_DOCS = 30  # documents per base
MAX_DOC_CHARS = 600_000  # text kept from one document (a 300-page report)
MAX_BASE_CHARS = 3_000_000  # text of one base, all documents together
MAX_PAGES = 600  # PDF pages read from one file
READ_SECONDS = 25.0  # one document's reading, at most (a crafted PDF never holds a worker)
PASSAGE = 900  # characters, the target size of a passage
MIN_PASSAGE = 160  # a shorter tail joins the passage before it
ROWS_PER_PART = 40  # rows of a sheet or a CSV per part
TEXT_PART = 3_000  # characters per part of a plain text with no headings
EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".csv": "csv", ".tsv": "csv",
              ".md": "md", ".markdown": "md", ".txt": "txt"}  # fmt: skip
TEXT_KINDS = ("csv", "md", "txt")  # plain text: decoded (UTF-8, else Windows-1252), never a binary reader

# ---- one turn: what the browser sends, what the tool returns
MAX_TURN_PASSAGES = 80  # passages sent with one turn (the preselection of the browser)
MAX_TURN_CHARS = 72_000  # their text together
HITS = 5  # passages the tool returns
HIT_CHARS = 5_200  # their text together, in the model's context (8 k tokens on the small model)


class KnowledgeError(ValueError):
    """A document Bird cannot read: its message is said to the person (never a stack trace)."""


@dataclass
class Part:
    n: int  # 1-based: the PDF page, the section, the block of rows
    label: str  # what a citation shows: « p. 12 », « Congés payés », « Tarifs, lignes 2-41 »
    text: str
    head: str = ""  # the heading this part sits under (Word, Markdown)


@dataclass
class Document:
    name: str
    kind: str  # pdf | docx | xlsx | csv | md | txt
    parts: list[Part] = field(default_factory=list)
    scanned: list[int] = field(default_factory=list)  # PDF pages with no text layer (not read)
    truncated: bool = False  # cut at MAX_DOC_CHARS or MAX_PAGES

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.parts)


def kind_of(name: str) -> str:
    return EXTENSIONS.get(Path(str(name or "")).suffix.lower(), "")


# ------------------------------------------------------------------ reading


def _clean_text(text: str) -> str:
    """Invisible characters gone, runs of spaces folded, at most one blank line in a row."""
    text = unicodedata.normalize("NFC", str(text or "")).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[​-‏‪-‮⁠-⁤﻿\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _cap(doc: Document) -> Document:
    total, kept = 0, []
    for p in doc.parts:
        if total + len(p.text) > MAX_DOC_CHARS:
            room = MAX_DOC_CHARS - total
            if room > MIN_PASSAGE:
                kept.append(Part(p.n, p.label, p.text[:room], p.head))
            doc.truncated = True
            break
        kept.append(p)
        total += len(p.text)
    doc.parts = kept
    return doc


def _pdf(name: str, data: bytes, lang: str) -> Document:
    import tempfile

    from birds.harness.tools import files

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "doc.pdf"
        p.write_bytes(data)
        try:
            pages = files.pdf_pages(p, max_pages=None, deadline=time.monotonic() + READ_SECONDS)
        except ValueError as e:
            raise KnowledgeError(str(e)) from None
        except Exception:  # noqa: BLE001 - a damaged PDF is said, never a 500
            raise KnowledgeError("damaged") from None
    doc = Document(name, "pdf")
    for i, text in enumerate(pages[:MAX_PAGES], 1):
        if files.is_text_page(text):
            doc.parts.append(Part(i, f"p. {i}", _clean_text(text)))
        else:
            doc.scanned.append(i)
    doc.truncated = len(pages) > MAX_PAGES
    return _cap(doc)


def _docx(name: str, data: bytes, lang: str) -> Document:
    import tempfile

    from birds.harness.tools import files

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "doc.docx"
        p.write_bytes(data)
        try:
            files._check_zip(p)
            d = files._need("docx", "python-docx").Document(str(p))
        except Exception:  # noqa: BLE001
            raise KnowledgeError("damaged") from None
        sections: list[tuple[str, list[str]]] = [("", [])]
        for par in d.paragraphs:
            text = par.text.strip()
            if not text:
                continue
            style = par.style.name if par.style is not None else ""
            if re.fullmatch(r"(?:Heading|Titre) ?\d|Title|Titre", style or ""):
                sections.append((text, []))
            else:
                sections[-1][1].append(text)
        for table in d.tables:
            rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
            if rows:
                sections.append((sections[-1][0] or ("Tableau" if lang != "en" else "Table"), rows))
    doc = Document(name, "docx")
    n = 0
    for head, lines in sections:
        body = _clean_text("\n".join(lines))
        if not body and not head:
            continue
        n += 1
        label = head[:80] if head else (("Début" if lang != "en" else "Start") if n == 1 else f"§ {n}")
        doc.parts.append(Part(n, label, body or head, head[:120]))
    return _cap(doc)


def _rows_parts(name: str, kind: str, sheets: list[tuple[str, list[list[str]]]], lang: str) -> Document:
    """A sheet's rows by blocks of about one passage (ROWS_PER_PART at most), the header row repeated at the top of
    each block: a passage of figures always keeps the names of its columns."""
    doc = Document(name, kind)
    word = "lignes" if lang != "en" else "rows"
    n = 0
    for title, rows in sheets:
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            continue
        header, body = rows[0], rows[1:] or rows[:1]
        head_line = " | ".join(header)
        start = 0
        while start < len(body):
            block, size = [], len(head_line)
            while start + len(block) < len(body) and len(block) < ROWS_PER_PART:
                line = " | ".join(body[start + len(block)])
                if block and size + len(line) + 1 > PASSAGE:
                    break
                block.append(line)
                size += len(line) + 1
            n += 1
            first, last = start + 2, start + 1 + len(block)
            label = f"{title}, {word} {first}-{last}" if title else f"{word.capitalize()} {first}-{last}"
            doc.parts.append(Part(n, label[:80], _clean_text("\n".join([head_line, *block])), title[:120]))
            start += len(block)
    return _cap(doc)


def _xlsx(name: str, data: bytes, lang: str) -> Document:
    import tempfile

    from birds.harness.tools import files

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "doc.xlsx"
        p.write_bytes(data)
        try:
            files._check_zip(p)
            wb = files._need("openpyxl", "openpyxl").load_workbook(str(p), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001
            raise KnowledgeError("damaged") from None
        sheets, total = [], 0
        try:
            for ws in wb.worksheets:
                rows = []
                for row in ws.iter_rows(values_only=True):
                    cells = ["" if c is None else str(c) for c in row]
                    total += sum(len(c) for c in cells)
                    if total > MAX_DOC_CHARS:
                        break
                    rows.append(cells)
                sheets.append((str(ws.title), rows))
        finally:
            wb.close()
    return _rows_parts(name, "xlsx", sheets, lang)


def _csv(name: str, text: str, lang: str) -> Document:
    import csv

    sample = text[:4000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if "\t" in sample else csv.excel
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    return _rows_parts(name, "csv", [("", rows)], lang)


_MD_HEAD = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")


def _md(name: str, text: str, lang: str) -> Document:
    doc = Document(name, "md")
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.split("\n"):
        m = _MD_HEAD.match(line)
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    n = 0
    for head, lines in sections:
        body = _clean_text("\n".join(lines))
        if not body:
            continue
        for piece in _blocks(body, TEXT_PART * 2):
            n += 1
            label = head[:80] if head else (("Début" if lang != "en" else "Start") if n == 1 else f"§ {n}")
            doc.parts.append(Part(n, label, piece, head[:120]))
    return _cap(doc)


def _blocks(text: str, size: int) -> list[str]:
    """Paragraphs grouped up to ``size`` characters (a paragraph longer than that is a block of its own)."""
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if cur and len(cur) + len(para) + 2 > size:
            out.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out


def _txt(name: str, text: str, lang: str) -> Document:
    if sum(1 for line in text.split("\n") if _MD_HEAD.match(line)) >= 2:
        return _as(_md(name, text, lang), "txt")  # a text file written with Markdown headings
    doc = Document(name, "txt")
    for n, piece in enumerate(_blocks(_clean_text(text), TEXT_PART), 1):
        doc.parts.append(Part(n, f"§ {n}", piece))
    return _cap(doc)


def _as(doc: Document, kind: str) -> Document:
    doc.kind = kind
    return doc


def decode_text(data: bytes) -> str:
    """UTF-8 (with or without BOM), else Windows-1252 (an old CSV export)."""
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def read_document(name: str, data: bytes | str, lang: str = "fr") -> Document:
    """The document's parts. Raises KnowledgeError("type" | "empty" | "damaged" | …) for what cannot be read."""
    kind = kind_of(name)
    if not kind:
        raise KnowledgeError("type")
    if kind in ("pdf", "docx", "xlsx"):
        if isinstance(data, str):
            raise KnowledgeError("type")
        doc = {"pdf": _pdf, "docx": _docx, "xlsx": _xlsx}[kind](name, data, lang)
    else:
        text = data if isinstance(data, str) else decode_text(data)
        doc = {"csv": _csv, "md": _md, "txt": _txt}[kind](name, text, lang)
    if not doc.parts:
        raise KnowledgeError("scanned" if doc.scanned else "empty")
    return doc


# ------------------------------------------------------------------ passages

_SENT_END = re.compile(r"(?<=[.!?…;:])\s+(?=[A-ZÀ-ÖØ-Þ0-9«\"(•\-–])")


def _sentences(text: str) -> list[str]:
    out = []
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        out += [s for s in _SENT_END.split(para) if s.strip()]
        if out:
            out[-1] += "\n"  # the paragraph's end: a passage may end here, and keeps the line break
    return out


def _split_part(text: str, size: int = PASSAGE) -> list[tuple[int, str]]:
    """(offset in the part, passage text): cut on sentence boundaries, a tail shorter than MIN_PASSAGE joins the
    passage before it; a sentence longer than ``size`` is cut on a space."""
    pieces: list[str] = []
    cur = ""
    for s in _sentences(text):
        while len(s) > size:
            cut = s.rfind(" ", 0, size)
            cut = cut if cut > size // 2 else size
            if cur:
                pieces.append(cur)
                cur = ""
            pieces.append(s[:cut])
            s = s[cut:].lstrip()
        if cur and len(cur) + len(s) + 1 > size:
            pieces.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}" if cur and not cur.endswith("\n") else cur + s
    if cur.strip():
        if pieces and len(cur.strip()) < MIN_PASSAGE:
            pieces[-1] = pieces[-1].rstrip() + " " + cur
        else:
            pieces.append(cur)
    out, pos = [], 0
    for p in pieces:
        p = p.strip()
        if not p:
            continue
        probe = p[: min(40, len(p))]
        at = text.find(probe, pos)
        at = at if at >= 0 else pos
        out.append((at, p))
        pos = at + max(1, len(p) // 2)
    return out


def passages(doc: Document) -> list[dict]:
    """Every passage of the document: {id, part, label, head, at, text}; ``id`` is « <part>.<k> »."""
    out = []
    for part in doc.parts:
        for k, (at, text) in enumerate(_split_part(part.text), 1):
            out.append({"id": f"{part.n}.{k}", "part": part.n, "label": part.label, "head": part.head, "at": at,
                        "text": text})  # fmt: skip
    return out


# ------------------------------------------------------------------ words and BM25

_STOP = frozenset("""
le la les l un une des de du d et ou en au aux a à ce cet cette ces ma mon mes ta ton tes sa son ses notre nos votre
vos leur leurs je tu il elle on nous vous ils elles me te se y que qui quoi dont où ne pas plus pour par sur avec dans
est sont été être avoir ai as avait ont fait faire faut comme mais donc car si tout tous toute toutes très bien aussi
quel quelle quels quelles combien comment pourquoi quand selon dit dire doit peut peuvent entre sans sous chez lors
the an and or of to in on at for with by from is are was were be been it its this that these those my your our their
i you he she we they me him her us them what which who whom how when where why do does did not no yes can could
should would will shall may might must there here about into than then also any each per according
""".split())  # fmt: skip


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t)


def stem(w: str) -> str:
    """A light cut, the same in static/knowledge-data.js: plurals (« congés » = « congé »), and a few French and
    English endings so « télétravailler », « télétravail » and « teleworking » meet their own family."""
    if w.isdigit():
        return w
    for suffix in ("ements", "ement", "ations", "ation", "ments", "ment", "ings", "ing", "euses", "euse", "eurs", "eur",
                   "ives", "ive", "ifs", "if", "ees", "ee", "es", "er", "ez", "s", "x", "e"):  # fmt: skip
        if w.endswith(suffix) and len(w) - len(suffix) >= 4:
            return w[: -len(suffix)]
    return w


def words(text: str) -> list[str]:
    """Folded content words, stop words dropped, stemmed. A number is a word (« 2025 », « 35 »)."""
    out = []
    for w in fold(text).split():
        if (len(w) < 2 and not w.isdigit()) or w in _STOP:
            continue
        out.append(stem(w))
    return out


K1, B = 1.2, 0.75
HEAD_WEIGHT = 2  # a word of the heading counts as many times in its passage
NAME_WEIGHT = 1  # a word of the document's name


def terms_of(p: dict) -> list[str]:
    """The words BM25 counts for one passage: its text, its heading (×HEAD_WEIGHT), its document's name."""
    head = words(p.get("head") or (p.get("label") if not str(p.get("label", "")).startswith(("p.", "§")) else ""))
    name = words(re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(p.get("doc_name") or "")).replace("-", " ").replace("_", " "))
    return words(p.get("text") or "") + head * HEAD_WEIGHT + name * NAME_WEIGHT


class Index:
    """BM25 over a list of passages ({id, text, head?, label?, doc?, doc_name?, …}), built once per turn."""

    def __init__(self, items: list[dict]):
        self.items = items
        self.terms = [terms_of(p) for p in items]
        self.tf = []
        df: dict[str, int] = {}
        for ts in self.terms:
            counts: dict[str, int] = {}
            for t in ts:
                counts[t] = counts.get(t, 0) + 1
            self.tf.append(counts)
            for t in counts:
                df[t] = df.get(t, 0) + 1
        self.df = df
        self.n = len(items)
        self.avg = (sum(len(t) for t in self.terms) / self.n) if self.n else 1.0

    def scores(self, query: str) -> list[tuple[float, int]]:
        q = list(dict.fromkeys(words(query)))
        if not q or not self.n:
            return []
        out = []
        for i, counts in enumerate(self.tf):
            s, hit = 0.0, 0
            length = len(self.terms[i]) or 1
            for t in q:
                f = counts.get(t, 0)
                if not f:
                    continue
                hit += 1
                idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * length / self.avg))
            if s > 0:
                # every word of the question found in the passage: a small bonus (a passage that answers it whole)
                out.append((s * (1.0 + 0.15 * (hit == len(q) and len(q) > 1)), i))
        out.sort(key=lambda x: (-x[0], x[1]))
        return out

    def search(self, query: str, k: int = HITS, per_part: int = 2) -> list[dict]:
        """The k best passages, at most ``per_part`` from the same part of the same document (diversity)."""
        got, seen = [], {}
        for score, i in self.scores(query):
            p = self.items[i]
            key = (p.get("base"), p.get("doc"), p.get("part"))
            if seen.get(key, 0) >= per_part:
                continue
            seen[key] = seen.get(key, 0) + 1
            got.append({**p, "score": round(score, 4)})
            if len(got) >= k:
                break
        return got


def fit(hits: list[dict], budget: int = HIT_CHARS) -> list[dict]:
    """The hits whose text fits ``budget`` characters together (the best first; one at least, cut if it must)."""
    out, used = [], 0
    for h in hits:
        text = str(h.get("text") or "")
        if used + len(text) > budget:
            if not out:
                out.append({**h, "text": text[:budget]})
            break
        out.append(h)
        used += len(text)
    return out


# ------------------------------------------------------------------ « Bird sur mesure »: the validators

_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:[  .]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?![\w])")
_NAME = re.compile(r"(?<![\w'’])([A-ZÀ-ÖØ-Þ][\w’'\-]{2,}(?:\s+[A-ZÀ-ÖØ-Þ][\w’'\-]{2,})*)")
_SENT_START = re.compile(r"(?:^|[.!?…:]\s+|\n\s*|[«\"(]\s*)$")
_TITLE = re.compile(r"(?:^|\s)(?:M|MM|Mr|Mrs|Ms|Dr|Pr|St|Ste|Me|Mgr)\.\s+$")  # « M. Martin »: a name, not a sentence
MIN_Q, MAX_Q = 12, 300
MIN_A, MAX_A = 20, 1500


def _num_norm(s: str) -> str:
    s = s.replace(" ", "").replace(" ", "").replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    return s.replace(",", ".").rstrip("0").rstrip(".") if ("," in s or "." in s) else s


def figures(text: str) -> set[str]:
    return {_num_norm(m.group(1)) for m in _NUM.finditer(str(text or ""))}


def names(text: str) -> set[str]:
    """Capitalised words that are not the first word of a sentence: names of people, places, products."""
    text = str(text or "")
    out = set()
    for m in _NAME.finditer(text):
        if _SENT_START.search(text[: m.start()]) and not _TITLE.search(text[: m.start()]):
            continue
        out.add(fold(m.group(1)).strip())
    return {n for n in out if n and n not in _STOP}


def grounding(answer: str, source: str) -> dict:
    """Which figures and names of the answer are NOT in the source passage (folded, numbers normalised)."""
    src_fold = " " + fold(source) + " "
    src_figs = figures(source)
    missing_figs = sorted(f for f in figures(answer) if f not in src_figs)
    missing_names = sorted(n for n in names(answer) if f" {n} " not in src_fold)
    return {"figures": missing_figs, "names": missing_names, "ok": not missing_figs and not missing_names}


def _shingles(text: str) -> set[str]:
    w = words(text)
    return {" ".join(w[i : i + 2]) for i in range(max(1, len(w) - 1))} if w else set()


def similar(a: str, b: str) -> float:
    sa, sb = _shingles(a), _shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


DUP = 0.6  # two questions sharing this share of their word pairs are the same question


def check_pair(pair: dict, source: str, lang: str = "fr") -> list[dict]:
    """The issues of one example ({q, a}) against its source passage: [{code, detail?}], empty when it is ready.
    Codes: ungrounded_figure, ungrounded_name, short_q, long_q, short_a, long_a, language."""
    from birds.harness.lang import guess

    q, a = str(pair.get("q") or "").strip(), str(pair.get("a") or "").strip()
    issues = []
    g = grounding(a, source)
    if g["figures"]:
        issues.append({"code": "ungrounded_figure", "detail": ", ".join(g["figures"][:5])})
    if g["names"]:
        issues.append({"code": "ungrounded_name", "detail": ", ".join(g["names"][:5])})
    if len(q) < MIN_Q:
        issues.append({"code": "short_q"})
    elif len(q) > MAX_Q:
        issues.append({"code": "long_q"})
    if len(a) < MIN_A:
        issues.append({"code": "short_a"})
    elif len(a) > MAX_A:
        issues.append({"code": "long_a"})
    seen = {guess(q), guess(a)} - {None}
    if seen and lang not in seen:
        issues.append({"code": "language", "detail": "/".join(sorted(seen))})
    return issues


def check_dataset(pairs: list[dict], sources: dict[str, str], lang: str = "fr") -> list[list[dict]]:
    """The issues of every pair (same order); a pair whose question repeats an earlier one gets « duplicate »;
    a pair whose source passage is unknown gets « no_source »."""
    out, kept = [], []
    for p in pairs:
        src = sources.get(str(p.get("source") or ""))
        issues = [{"code": "no_source"}] if src is None else check_pair(p, src, lang)
        q = str(p.get("q") or "")
        twin = next((i for i, k in enumerate(kept) if similar(q, k) >= DUP), None)
        if twin is not None:
            issues.append({"code": "duplicate", "detail": str(twin + 1)})
        kept.append(q)
        out.append(issues)
    return out
