"""A Word document or an Excel workbook written in code, rendered and checked by the harness (docs/CANVAS.md § 27).

After the model's script (birds/harness/doccode.py) has made ``out.docx`` / ``out.xlsx`` on the Bird Runner, HARNESS
code — never the model's — renders it there: LibreOffice with the hardened profile of ``filejobs.office_to_pdf`` (no
macro, no link followed, HOME inside the working folder) and the reader's locale (a French reader sees « 12 360 € »,
as in their Word or Excel), then ``pdftoppm`` makes one JPEG per page and ``pdftotext`` the text of each page; a
workbook is also recalculated by LibreOffice (openpyxl writes formulas without their values). Everything comes back
in one archive; Bird reads it as data and lists the defects a person would see, with no model:

- a Word document: blank pages, the requested page count and missing figures. Suggestions on length, contents
  and form fields go to the author separately after delivery, without triggering an automatic rewrite;
- a workbook: every cell in error after recalculation (#REF!, #DIV/0!, #NAME?…), with the formula as the script
  wrote it; a workbook of zeros; charts asked and none made; figures of the request missing.

Each defect names its place and the change expected: the model gets the list ONCE to fix its script, then the file
is delivered with what is left said. The pages are also what the person sees in the chat (the preview built from
them): the true result. The contents' page numbers, computed by LibreOffice's layout, are written back into the
Word file (``fill_toc``) so that Word shows them before any update.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import zipfile

RENDER_SECONDS = 120.0
PREVIEW_W = 900
MAX_PAGES = 14
LOCALES = {"fr": "fr-FR", "en": "en-GB"}

# the render, run on the runner by the harness: one LibreOffice conversion to PDF (and, for a workbook, one to xlsx:
# the recalculated values), then JPEG pages and the text of each page, zipped for one transfer back
_PROGRAM = r'''
import glob, json, os, re, shutil, subprocess, sys, time, zipfile
SRC, RECALC, WIDTH, MAXP = {src!r}, {recalc!r}, {width!r}, {maxp!r}
deadline = time.monotonic() + {seconds!r} - 5  # leave time to package completed outputs
exe = shutil.which("soffice") or shutil.which("libreoffice")
if not exe:
    sys.exit("LibreOffice is not installed on this computer")
here = os.getcwd()
env = dict(os.environ, HOME=here, MAX_CONCURRENCY="2", OMP_NUM_THREADS="2", SAL_USE_VCLPLUGIN="svp", MALLOC_ARENA_MAX="2", SAL_DISABLE_OPENCL="1", SC_NO_THREADED_CALCULATION="1")
os.makedirs(".bird-lo/user", exist_ok=True)
with open(".bird-lo/user/registrymodifications.xcu", "w", encoding="utf-8") as fh:
    fh.write({profile!r})
for old in glob.glob("page-*.jpg") + ["out.pdf", "render.zip", "pages.json", "recalc/out.xlsx"]:
    if os.path.exists(old):
        os.remove(old)
cmd = [exe, "--headless", "--norestore", "--nolockcheck", "-env:UserInstallation=file://" + os.path.join(here, ".bird-lo")]
def last(r):
    return ((r.stderr or "").strip().splitlines() or ["no PDF was written"])[-1][:160]
r = subprocess.run(cmd + ["--convert-to", "pdf", "--outdir", here, os.path.abspath(SRC)], env=env, capture_output=True,
                   text=True, timeout=90)
if r.returncode or not os.path.isfile("out.pdf"):
    sys.exit("render failed: " + last(r))
def optional(args, limit, **options):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    try:
        p = subprocess.run(args, capture_output=True, timeout=min(remaining, limit), **options)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return None
    return p if p.returncode == 0 else None

# A missing or slow preview utility cannot invalidate an already rendered PDF or workbook.
if RECALC:
    os.makedirs("recalc", exist_ok=True)
    RECALC = optional(cmd + ["--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                      os.path.join(here, "recalc"), os.path.abspath(SRC)], 45, env=env) is not None
info = optional(["pdfinfo", "out.pdf"], 30, text=True)
m = re.search(r"Pages:\s+(\d+)", info.stdout if info else "")
n = int(m.group(1)) if m else 0
images = optional(["pdftoppm", "-jpeg", "-jpegopt", "quality=80", "-scale-to-x", str(WIDTH), "-scale-to-y", "-1",
                   "-l", str(MAXP), "out.pdf", "page"], 90)
# Poppler emits one form feed per page, including empty pages. Keep the indexes
# aligned with the JPEGs without reopening the same PDF up to forty times.
limit = min(n, 40)
texts = [""] * limit
if limit:
    t = optional(["pdftotext", "-layout", "-f", "1", "-l", str(limit), "out.pdf", "-"], 30, text=True)
    if t:
        for i, page in enumerate(t.stdout.split("\f")[:limit]):
            texts[i] = page[:8000]
with open("pages.json", "w", encoding="utf-8") as fh:
    json.dump({"pages": n, "text": texts, "no_poppler": not shutil.which("pdftoppm")}, fh)
names = sorted(glob.glob("page-*.jpg"), key=lambda s: int(re.sub(r"\D", "", s) or 0)) if images else []
with zipfile.ZipFile("render.zip", "w") as z:
    for f in names:
        z.write(f)
    z.write("pages.json")
    if {keep_pdf!r}:
        z.write("out.pdf")
    elif not names and not shutil.which("pdftoppm") and os.path.getsize("out.pdf") <= 24000000:
        z.write("out.pdf", "preview.pdf")
    if RECALC and os.path.isfile("recalc/out.xlsx"):
        z.write("recalc/out.xlsx", "recalc.xlsx")
print("OK", n)
'''


def _profile(lang: str) -> str:
    """The conversion profile (macros off, links never updated) in the person's locale: « 131 500 € » in French.
    The locale lives under /org.openoffice.Setup/L10N, not under Office (_lo_item's root)."""
    from birds.harness.filejobs import LO_PROFILE

    loc = LOCALES.get(lang, "fr-FR")
    extra = "".join(f'<item oor:path="/org.openoffice.Setup/L10N"><prop oor:name="{k}" oor:op="fuse"><value>{loc}'
                    "</value></prop></item>\n" for k in ("ooSetupSystemLocale", "ooLocale"))  # fmt: skip
    return LO_PROFILE.replace("</oor:items>", extra + "</oor:items>")


def program(src: str, lang: str = "fr", *, keep_pdf: bool = True) -> str:
    """The render program for ``src`` (out.docx / out.xlsx) in the session folder."""
    return (_PROGRAM.replace("{src!r}", repr(src)).replace("{recalc!r}", repr(src.endswith(".xlsx")))
            .replace("{seconds!r}", repr(RENDER_SECONDS))
            .replace("{width!r}", repr(PREVIEW_W)).replace("{maxp!r}", repr(MAX_PAGES))
            .replace("{keep_pdf!r}", repr(keep_pdf)).replace("{profile!r}", repr(_profile(lang))))  # fmt: skip


class Rendered:
    """What came back: the JPEG pages, the PDF, the text of each page, the page count, the recalculated workbook."""

    def __init__(self, jpegs=None, pdf=b"", texts=None, pages=0, recalc=None):
        self.jpegs: list[bytes] = jpegs or []
        self.pdf: bytes = pdf
        self.texts: list[str] = texts or []
        self.pages: int = pages
        self.recalc: bytes | None = recalc
        self.calculated: dict = {}
        self.calc_complete = False


def render(cfg, session: str, src: str, lang: str = "fr", *, keep_pdf: bool = True) -> Rendered:
    """Render ``src`` of the session folder on the runner (harness code), and read the archive back."""
    from birds.harness import runner

    res = runner.execute(cfg, program(src, lang, keep_pdf=keep_pdf), timeout=RENDER_SECONDS, session=session)
    if res.get("exit_code") != 0:
        raise runner.RunnerError("render: " + str(res.get("stderr") or res.get("stdout") or "")[-200:])
    return unpack(runner.get_file(cfg, session, "render.zip"))


def unpack(data: bytes) -> Rendered:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        pages = sorted((n for n in names if n.startswith("page-")), key=lambda n: int(re.sub(r"\D", "", n) or 0))
        meta = json.loads(z.read("pages.json")) if "pages.json" in names else {}
        if not pages and meta.get("no_poppler") and ("preview.pdf" in names or "out.pdf" in names):
            from birds.harness import office_raster

            key = "preview.pdf" if "preview.pdf" in names else "out.pdf"
            if z.getinfo(key).file_size <= 24_000_000:
                pdf = z.read(key)
                try:
                    images, texts, count = office_raster.render(pdf, width=PREVIEW_W, limit=MAX_PAGES)
                except Exception:  # the original is still downloadable without a preview
                    pass
                else:
                    return Rendered(images, pdf if key == "out.pdf" else b"", texts, count,
                                    z.read("recalc.xlsx") if "recalc.xlsx" in names else None)
        return Rendered([z.read(n) for n in pages[:MAX_PAGES]], z.read("out.pdf") if "out.pdf" in names else b"",
                        [str(t) for t in meta.get("text") or []], int(meta.get("pages") or 0),
                        z.read("recalc.xlsx") if "recalc.xlsx" in names else None)  # fmt: skip


# ---------------------------------------------------------------- the contents' page numbers, written back


def toc_pages(texts: list[str], entries: list[dict]) -> dict[str, str]:
    """{bookmark: page} read on the rendered contents (LibreOffice computed each PAGEREF field at layout): the
    entries in order, each ending with its number. A heading may wrap on several lines."""
    def normalized(text: str) -> str:
        return " ".join(text.split()).casefold().rstrip(" .·…")

    out: dict[str, str] = {}
    lines = []
    for t in texts[:6]:
        wrapped = []
        for line in t.splitlines():
            m = re.match(r"^(.*?)[\s.·…]{2,}(\d{1,3})\s*$", line)
            if not m:
                if line.strip():
                    wrapped.append(line)
                continue
            # The first heading can follow the page header and « Sommaire ». Match whole lines so two
            # headings with the same first words can never take one another's page.
            parts = [*wrapped[-4:], m.group(1)]
            lines.append(({normalized(" ".join(parts[i:])) for i in range(len(parts))}, m.group(2)))
            wrapped = []
    k = 0
    for e in entries:
        key = normalized(str(e.get("text") or ""))
        for j in range(k, len(lines)):
            if key and key in lines[j][0]:
                out[str(e.get("bookmark"))] = lines[j][1]
                k = j + 1
                break
    return out


def fill_toc(data: bytes, pages: dict[str, str]) -> bytes:
    """The .docx with each contents line's PAGEREF cached result set to its page (Word shows it before any update)."""
    if not pages:
        return data
    from docx import Document
    from docx.oxml.ns import qn

    d = Document(io.BytesIO(data))
    body = d.element.body
    pending = None
    for el in body.iter(qn("w:instrText"), qn("w:fldChar"), qn("w:t")):
        if el.tag == qn("w:instrText"):
            m = re.search(r"PAGEREF\s+(\S+)", el.text or "")
            pending = pages.get(m.group(1)) if m else None
            seen_sep = False
        elif el.tag == qn("w:fldChar"):
            if el.get(qn("w:fldCharType")) == "separate" and pending is not None:
                seen_sep = True
            elif el.get(qn("w:fldCharType")) == "end":
                pending = None
        elif el.tag == qn("w:t") and pending is not None and seen_sep:
            el.text = pending
            pending = None
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- the checks


_PAGES_ASKED = re.compile(r"(?i)\b(\d{1,2}|une|deux|trois|quatre|cinq|one|two|three|four|five)"
                           r"(?:\s+(?:(?:seule|single)\s+)?|[-‑])pages?\b")
_NUM = {"une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_CHARTS_ASKED = re.compile(r"(?i)\b(?:graphiques?|graphes?|courbes?|camemberts?|histogrammes?|diagrammes?|charts?|"
                           r"graphs?|plots?)\b")  # fmt: skip
_ERROR = re.compile(r"^#(?:REF!|DIV/0!|NAME\?|VALUE!|N/A|NUM!|NULL!|ERR\d*)")


def pages_asked(request: str) -> int | None:
    """The page count the person named (« en deux pages », « 3 pages »): a guard against a wrong length, never a
    route."""
    m = _PAGES_ASKED.search(str(request or ""))
    if not m:
        return None
    w = m.group(1).lower()
    return int(w) if w.isdigit() else _NUM.get(w)


def _ink(jpeg: bytes) -> float:
    """Share of a page's pixels that are not paper."""
    from PIL import Image

    im = Image.open(io.BytesIO(jpeg)).convert("L")
    small = im.resize((max(1, im.width // 6), max(1, im.height // 6)))
    hist = small.histogram()
    return sum(hist[:235]) / float(max(1, small.width * small.height))


def _bottom(jpeg: bytes) -> float:
    """How far down the page its content goes (0-1), the footer's band left out."""
    from PIL import Image

    im = Image.open(io.BytesIO(jpeg)).convert("L")
    small = im.resize((max(1, im.width // 4), max(1, im.height // 4)))
    w, h = small.size
    px = small.load()
    for y in range(int(h * 0.92) - 1, -1, -1):
        if sum(1 for x in range(w) if px[x, y] < 160) >= 2:
            return (y + 1) / h
    return 0.0


def _intro(manifest: dict) -> list[str]:
    """The opening paragraphs, before the next section or table. Ignore front matter."""
    result = []
    for block in manifest.get("blocks") or []:
        kind = block.get("kind")
        if not result and kind in ("cover", "toc", "page_break"):
            continue
        if not result and kind == "heading" and str(block.get("text")).strip().casefold() in ("introduction", "intro"):
            continue
        if kind != "para":
            break
        result.append(str(block.get("text", "")))
    return result


_PRESERVE = re.compile(
    r"\b(?:garde[rz]?|conserve[rz]?|préserve[rz]?|sans (?:modifier|changer|toucher à)|"
    r"ne (?:modifie|change) pas|keep|retain|preserve|do not (?:change|edit)|leave)\s+"
    r"(?P<parts>(?:(?:le |la |l[’']|the )?(?:titre|title|intro(?:duction)?)\b(?:\s+(?:et|and)\s+|,\s*)?){1,2})"
)
_INTRO_LENGTH = re.compile(
    r"\b(?:intro(?:duction)? (?:de |en |of |in )?(\d|une|deux|trois|one|two|three) (?:phrases?|sentences?)"
    r"|(\d|one|two|three)[ -]sentence intro(?:duction)?)\b", re.I
)


def word_problems(request: str, manifest: dict, previous: dict | None) -> list[str]:
    """Explicit constraints take priority over a report's usual target length."""
    from birds.harness import wordbody

    errors = []
    # Guard empty shells without requiring a word count. A table, image, form or explicitly requested outline
    # can stand alone. Missing block metadata in an older revision is not evidence that its body is blank.
    if "blocks" in manifest:
        body = [b for b in (manifest["blocks"] or []) if b.get("kind") not in ("cover", "toc", "page_break")
                and (b.get("kind") not in ("para", "heading") or wordbody.visible(str(b.get("text") or "")))]
        cover_only = [b.get("kind") for b in manifest["blocks"] or []] == ["cover"]
        if not body and not (cover_only and wordbody.cover_requested(request, previous)):
            errors.append("the document is empty — restore the requested body content")
        elif (body and not previous and all(b.get("kind") == "heading" for b in body)
              and not wordbody.outline_requested(request) and not wordbody.cover_requested(request)):
            errors.append("the document contains only headings — add the requested content under them")
    if previous:
        for keep in _PRESERVE.finditer(request.lower()):
            parts = keep["parts"]
            if re.search(r"\b(?:titre|title)\b", parts) and previous.get("title") != manifest.get("title"):
                errors.append("restore the exact original document title")
            if "intro" in parts and _intro(previous) and _intro(previous) != _intro(manifest):
                errors.append("restore the original introduction verbatim, even when updating a table")
    length = _INTRO_LENGTH.search(request.lower())
    if length:
        count = length[1] or length[2]
        wanted = {"une": 1, "deux": 2, "trois": 3, "one": 1, "two": 2, "three": 3}.get(count, count)
        text = " ".join(_intro(manifest)).strip()
        # Only enforce an unambiguous shortage. Punctuation inside an abbreviation can inflate this count.
        if len(re.findall(r"[.!?…]+(?:[»”\"])?(?=\s|$)", text)) + int(bool(text and text[-1].isalnum())) < int(wanted):
            errors.append(f"write the requested {wanted} sentences in the introduction, before the table or sections")
    return list(dict.fromkeys(errors))


def check_doc(manifest: dict, r: Rendered, request: str = "", *, revision: bool = False) -> list[str]:
    """The defects of the rendered Word document, each « where: what — expected fix ». [] = nothing seen."""
    out: list[str] = []
    kind = str(manifest.get("kind") or "report")
    n = r.pages or len(r.jpegs)
    for i, jpg in enumerate(r.jpegs):
        try:
            if _ink(jpg) < 0.004 and not (r.texts[i].strip() if i < len(r.texts) else ""):
                out.append(f"page {i + 1}: the page is empty — remove the page break or the empty block before it")
        except Exception:  # noqa: BLE001 - an unreadable picture: no verdict
            continue
    asked = pages_asked(request)
    if (asked == 1 and n > 1 and not revision and kind in ("report", "memo", "letter", "cv")
            and not re.search(r"\b(?:ajoute\w*|ins[èe]re\w*|add|insert|at least|au moins|minimum|"
                              r"par|per|each|de garde|de couverture|de titre)\b", request, re.I)):
        out.append(f"document: {n} pages for a one-page brief. Preserve facts and sources. "
                   "Shorten repeated explanations or reduce the space taken by the cover and contents.")
    elif n and asked and abs(n - asked) > max(1, asked // 3):
        out.append(f"document: {n} pages for the {asked} asked — " + ("shorten it" if n > asked else "develop the "
                   "sections the request needs"))  # fmt: skip
    if request:
        missing = missing_figures(request, manifest)
        if missing:
            out.append("document: figures of the request are missing — " + ", ".join(missing[:6]) +
                       " — put each where it belongs (kpis, a table, a sentence)")  # fmt: skip
    return list(dict.fromkeys(out))


def doc_advice(manifest: dict, r: Rendered, request: str = "", *, revision: bool = False) -> list[str]:
    """Optional review of a finished file. A preference can never count as a failed check."""
    if revision:
        return []  # An edit must not reformat the author's other pages.
    kind = manifest.get("kind") or "report"
    n = r.pages or len(r.jpegs)
    asked = pages_asked(request)
    out = []
    if not asked and kind == "letter" and n > 1:
        out.append(f"The letter runs on {n} pages. Check whether a shorter version would serve the reader.")
    if not asked and kind == "cv":
        if n > 2:
            out.append(f"The CV runs on {n} pages. Consider highlighting the most relevant experience first.")
        elif n == 2 and len(r.texts) == 2 and len(r.texts[-1].strip().splitlines()) < 13:
            out.append("The CV's second page has few lines. Check spacing before removing content.")
        elif n == 1 and r.jpegs:
            try:
                down = _bottom(r.jpegs[0])
            except Exception:  # noqa: BLE001 - an unreadable picture: no verdict
                down = 1.0
            if down < 0.72:
                out.append(f"The CV fills {round(down * 100)} % of its page. Consider spacing or relevant supplied facts.")
    heads = [b for b in manifest.get("blocks") or [] if b.get("kind") == "heading" and b.get("level") == 1]
    if not re.search(r"\b(?:sommaire|table des matières|contents|toc)\b", request, re.I):
        if kind == "report" and n >= 5 and len(heads) >= 4 and not manifest.get("toc"):
            out.append("Consider a table of contents to help readers find sections.")
        if kind in ("report", "memo") and manifest.get("toc") and 0 < n <= 3:
            out.append("Check whether the contents page helps readers in this short document.")
    words = int(manifest.get("words") or 0)
    uses = int(manifest.get("field_uses") or 0)
    if not re.search(r"\b(?:formulaire|champs?|modèle|form|fields?|template)\b", request, re.I):
        if (kind in ("report", "memo") and uses > max(8, words // 12)) or len(manifest.get("fields") or []) > 18:
            out.append("Several fields remain. Check whether the user has already supplied their values.")
    compact = _INTRO_LENGTH.search(request) or re.search(
        r"\b(?:tableau|table|bref|court|concis|synthèse|short|brief|concise|summary)\b", request, re.I)
    if kind == "report" and words < 350 and not (asked or compact):
        out.append(f"The report has {words} words. Check coverage of the requested points without adding filler.")
    return out


def check_book(manifest: dict, r: Rendered, request: str = "") -> list[str]:
    """The defects of the recalculated workbook. [] = nothing seen."""
    out: list[str] = []
    formulas = manifest.get("formulas") or {}
    r.calculated.clear()
    r.calc_complete = False
    if r.recalc:
        import openpyxl

        from birds.harness.workbook.values import XLError

        try:
            wb = openpyxl.load_workbook(io.BytesIO(r.recalc), data_only=True)
        except Exception:  # noqa: BLE001 - no verdict on a file LibreOffice could not write
            wb = None
        errors, numbers, nonzero = [], 0, 0
        inputs = {str(x.get("name")) for x in manifest.get("sheets") or []
                  if [b.get("kind") for b in x.get("blocks") or []] == ["inputs"]}  # fmt: skip
        for ws in wb.worksheets if wb is not None else []:
            for row in ws.iter_rows():
                for c in row:
                    v = c.value
                    if v is None:
                        continue
                    key = f"{ws.title}!{c.coordinate}"
                    if key in formulas:
                        r.calculated[ws.title, c.row, c.column] = XLError(v) if c.data_type == "e" else v
                    if c.data_type == "e" or isinstance(v, str) and _ERROR.match(v):
                        errors.append(f"{key} = {v}" + (f" (formula {formulas[key]})" if key in formulas else ""))
                    elif isinstance(v, (int, float)) and not isinstance(v, bool) and ws.title not in inputs:
                        numbers += 1
                        nonzero += v != 0
        r.calc_complete = wb is not None and len(r.calculated) == len(formulas)
        if errors:
            out.append(f"workbook: {len(errors)} cell(s) in error after recalculation — " + "; ".join(errors[:6])
                       + " — fix those formulas (a column name, a division by an empty cell, a function name)")  # fmt: skip
        if numbers >= 6 and nonzero <= numbers // 10:
            out.append("workbook: every number is 0 — fill the inputs and the rows with realistic values the person "
                       "will replace (say so in a note), so the formulas and charts show something")  # fmt: skip
    for w in manifest.get("warnings") or []:
        out.append(f"workbook: {w}")
    if _CHARTS_ASKED.search(str(request or "")) and not int(manifest.get("charts") or 0):
        out.append("workbook: the person asked for charts and there is none — add s.chart(…) on the tables")
    if request:
        missing = missing_figures(request, manifest)
        if missing:
            out.append("workbook: figures of the request are missing — " + ", ".join(missing[:6]))
    return list(dict.fromkeys(out))


def cache_workbook(data: bytes, rendered: Rendered) -> bytes:
    """Keep the original XLSX parts, including charts, styles and formulas. Only cache fresh cell results."""
    import tempfile
    from pathlib import Path

    from birds.harness.workbook import made
    from birds.harness.workbook.export import write_cached

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "out.xlsx"
        path.write_bytes(data)
        if write_cached(path, made.open_checked(path), calculated=rendered.calculated):
            return path.read_bytes()
    return data


def missing_figures(request: str, manifest: dict) -> list[str]:
    """Figures of the person's request that are nowhere in the file (office.missing_figures on the manifest's text)."""
    from birds.harness.office import missing_figures as _missing

    texts = [json.dumps(manifest, ensure_ascii=False)]
    try:
        return _missing(request, [{"title": "", "bullets": texts, "notes": ""}], str(manifest.get("title") or ""))
    except Exception:  # noqa: BLE001 - a reader error never blocks a file
        return []


# ---------------------------------------------------------------- the chat preview: the rendered pages themselves


def sheet_labels(manifest: dict, texts: list[str]) -> list[str]:
    """The sheet each rendered page of a workbook belongs to (its footer names it)."""
    names = [str(s.get("name") or "") for s in manifest.get("sheets") or []]
    out, cur = [], names[0] if names else ""
    # Read the footer before the body, preferring « Ventes Est » over « Ventes » even with a non-word ending.
    choices = "|".join(re.escape(nm) for nm in sorted(filter(None, names), key=len, reverse=True))
    footer = re.compile(r"—\s*(" + choices + r")(?=\s|$)")
    for t in texts:
        for line in reversed(t.strip().splitlines()[-3:]):
            if match := footer.search(line):
                cur = match.group(1)
                break
        out.append(cur)
    return out


def preview(manifest: dict, r: Rendered, ext: str) -> dict:
    """The document preview the chat draws (previews.js docPreview, ``pages``): each page is its rendered picture,
    with its text as the picture's alternative text; a workbook's pages carry their sheet's name."""
    media, pages = {}, []
    labels = sheet_labels(manifest, r.texts) if ext == "xlsx" else []
    for i, jpg in enumerate(r.jpegs):
        key = "p" + hashlib.sha1(jpg).hexdigest()[:12]  # by content: version 2 never reuses version 1's picture
        media[key] = base64.b64encode(jpg).decode("ascii")
        alt = " ".join((r.texts[i] if i < len(r.texts) else "").split())[:400]
        page = {"img": key, "alt": alt}
        if i < len(labels):
            page["label"] = labels[i]
        pages.append(page)
    return {"kind": "document", "v": 2, "title": str(manifest.get("title") or "")[:160], "rendered": True,
            "theme": "", "blocks": [], "pages": pages, "media": media, "total": r.pages or len(r.jpegs),
            "more": max(0, (r.pages or 0) - len(r.jpegs))}  # fmt: skip


def grid_preview(data: bytes, lang: str) -> dict:
    """Small labelled worksheet excerpts if Calc is unavailable. Never replace the workbook or claim a PDF."""
    import tempfile
    from pathlib import Path

    from PIL import Image, ImageDraw, ImageFont

    from birds.harness.workbook import made

    out = {"kind": "document", "v": 2, "rendered": False, "excerpt": True, "pages": [], "media": {}}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "preview.xlsx"
        path.write_bytes(data)
        book = made.open_checked(path)
        font = ImageFont.load_default(size=17)
        for i, sheet in enumerate(book.sheets[:8]):
            if not sheet.cells:
                continue
            label = ("Sheet excerpt" if lang == "en" else "Extrait de la feuille") + " · " + sheet.name
            image = Image.new("RGB", (1056, 480), "#ffffff")
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 0, 1056, 54), fill="#102b46")
            draw.text((20, 15), label, font=font, fill="white")
            row = min(r for r, c in sheet.cells)
            col = min(c for r, c in sheet.cells)
            for y in range(12):
                if y % 2 == 0:
                    draw.rectangle((0, 56+y*34, 1056, 89+y*34), fill="#edf4f8")
                for x in range(6):
                    k = (sheet.name, row+y, col+x)
                    v = book.value(*k)
                    if k in book.engine.unchecked:
                        v = sheet.cells.get(k[1:])
                    if v is None:
                        continue
                    text = " ".join(str(getattr(v, "code", v)).split())[:80]
                    if font.getlength(text) > 154:
                        while text and font.getlength(text + "…") > 154:
                            text = text[:-1]
                        text += "…"
                    draw.text((12+x*176, 63+y*34), text, font=font, fill="#153858")
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=85)
            key = f"sheet{i}"
            out["media"][key] = base64.b64encode(buf.getvalue()).decode("ascii")
            out["pages"].append({"img": key, "label": sheet.name, "alt": label})
    out["total"] = len(out["pages"])
    return out
