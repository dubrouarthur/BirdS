"""File jobs on Bird's remote computer: the conversions people ask for, as vetted programs the harness runs itself.

« Convertis ce PDF en JPEG », « fusionne ces deux PDF », « passe ce CSV en Excel »: a small model should not have to
write the program each time (and get an option wrong once in ten). Each job here is a fixed, tested Python program
with a few checked parameters; the harness sends the conversation's files to Bird Runner, runs the program there
(``birds.harness.tools.actions.runner_run``: isolated, no network) and brings the results back as downloads. The
model only chooses the job and its parameters; it never writes the code, and file names reach the program as JSON
data, never as code.

``JOBS`` is the catalogue (name, labels, accepted inputs, parameters); ``program(job, files, params)`` builds the
code; ``check(job, files, params)`` validates before anything is sent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff")
TABLES = (".csv", ".tsv", ".xlsx", ".json")
OFFICE = (".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods", ".md", ".html", ".htm",
          ".txt")  # fmt: skip
MAX_PAGES = 60  # pages of a PDF turned into pictures in one job
MAX_OCR_PAGES = 20  # pages of a scanned PDF read in one job (a few seconds each)
MAX_INPUTS = 8


@dataclass(frozen=True)
class Param:
    kind: str  # "enum" | "int" | "ranges"
    default: object
    choices: tuple = ()
    lo: int = 0
    hi: int = 0


@dataclass(frozen=True)
class Job:
    name: str
    fr: str
    en: str
    inputs: tuple  # accepted suffixes
    min_files: int = 1
    max_files: int = 1
    params: dict = field(default_factory=dict)
    timeout: float = 0.0  # seconds the job may run; 0: the deployment's ordinary limit (Config.python_wall_s)


JOBS = {j.name: j for j in (
    Job("pdf_to_images", "PDF en images", "PDF to images", (".pdf",),
        params={"format": Param("enum", "jpg", ("jpg", "png")), "dpi": Param("int", 150, lo=72, hi=300)}),
    Job("pdf_to_pptx", "PDF en PowerPoint · pages en images", "PDF to PowerPoint · pages as images",
        (".pdf",), timeout=55.0),
    Job("images_to_pdf", "Images en un PDF", "Images to one PDF", IMAGES, max_files=MAX_INPUTS),
    Job("merge_pdf", "Fusion de PDF", "Merge PDFs", (".pdf",), min_files=2, max_files=MAX_INPUTS),
    Job("split_pdf", "Extraction de pages d'un PDF", "Extract pages of a PDF", (".pdf",),
        params={"pages": Param("ranges", "")}),
    Job("convert_image", "Conversion d'image", "Image conversion", IMAGES, max_files=MAX_INPUTS,
        params={"format": Param("enum", "jpg", ("jpg", "png", "webp")), "max_side": Param("int", 0, lo=0, hi=8000)}),
    Job("convert_table", "Conversion de tableau", "Table conversion", TABLES,
        params={"format": Param("enum", "xlsx", ("xlsx", "csv", "json"))}),
    Job("zip_files", "Archive ZIP", "ZIP archive", (), max_files=MAX_INPUTS),
    # LibreOffice, Ghostscript and Tesseract are programs of the remote computer (deploy/runner/Dockerfile): a job
    # says so in one line when its program is missing; none of them needs the network
    Job("office_to_pdf", "Document en PDF", "Document to PDF", OFFICE, max_files=MAX_INPUTS, timeout=55.0),
    Job("compress_pdf", "PDF allégé", "Smaller PDF", (".pdf",),
        params={"quality": Param("enum", "ebook", ("screen", "ebook", "printer"))}, timeout=45.0),
    Job("ocr_pdf_or_image", "Texte reconnu (OCR)", "Recognised text (OCR)", (".pdf", *IMAGES), timeout=55.0),
)}  # fmt: skip

_RANGES = re.compile(r"\s*\d{1,4}(?:\s*-\s*\d{1,4})?(?:\s*,\s*\d{1,4}(?:\s*-\s*\d{1,4})?){0,19}\s*")


class JobError(ValueError):
    """The job cannot run as asked; the message is for the model (English, one line)."""


def check(job: str, files: list[str], params: dict | None = None) -> tuple[Job, list[str], dict]:
    """(job, files, cleaned params), or JobError: nothing unchecked reaches the remote computer."""
    j = JOBS.get(str(job))
    if j is None:
        raise JobError(f"unknown job: {job} (jobs: {', '.join(JOBS)})")
    names = [str(f) for f in files or []]
    if j.inputs:
        names = [n for n in names if n.lower().endswith(j.inputs)]
    if len(names) < j.min_files:
        what = " or ".join(j.inputs) or "any"
        raise JobError(f"{j.name} needs {j.min_files} file(s) of type {what}; found {len(names)} in the conversation")
    names = names[: j.max_files]
    given = dict(params or {})
    clean = {}
    for key, p in j.params.items():
        v = given.get(key, p.default)
        if p.kind == "enum":
            v = str(v).lower().lstrip(".").replace("jpeg", "jpg")
            if v not in p.choices:
                raise JobError(f"{key} must be one of: {', '.join(p.choices)}")
        elif p.kind == "int":
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise JobError(f"{key} must be a whole number") from None
            if not p.lo <= v <= p.hi:
                raise JobError(f"{key} must be between {p.lo} and {p.hi}")
        elif p.kind == "ranges":
            v = str(v or "").strip()
            if not v or not _RANGES.fullmatch(v):
                raise JobError(f"{key} must list pages like 1-3,5")
        clean[key] = v
    return j, names, clean


# a PDF job chosen while the files at hand are all pictures: the picture job that does the same thing (live
# 09/12/2026: « compresse cette image » → compress_pdf, « fusionne ces deux fichiers en un seul pdf » on two pictures
# → merge_pdf, both ended on « aucun fichier ne convient »)
_FOR_PICTURES = {
    "compress_pdf": ("convert_image", {"format": "jpg", "max_side": 1600}),
    "merge_pdf": ("images_to_pdf", {}),
}


def adapt(job: str, files: list[str], params: dict | None = None) -> tuple[str, dict]:
    """(job, params) as the files at hand can take them: the job itself when it fits; its picture twin when it is a
    PDF job and only pictures are there; a resized picture keeps its own format when none was asked."""
    given = dict(params or {})
    names = [str(f) for f in files or []]
    try:
        check(job, names, given)
    except JobError:
        twin = _FOR_PICTURES.get(str(job))
        if twin and not any(n.lower().endswith(".pdf") for n in names):
            try:
                check(twin[0], names, twin[1])
                return twin[0], dict(twin[1])
            except JobError:
                pass
        return job, given
    if job == "convert_image" and "format" not in given and given.get("max_side"):
        first = next((n.lower().rsplit(".", 1)[-1] for n in names if n.lower().endswith(IMAGES)), "")
        first = first.replace("jpeg", "jpg")
        if first in ("jpg", "png", "webp"):
            given["format"] = first
    return job, given


_HEAD = '''import json, os, sys
ARGS = json.loads({args!r})
FILES, P = ARGS["files"], ARGS["params"]
def stem(name):
    return os.path.splitext(os.path.basename(name))[0]
def done(*names):
    print("OK " + json.dumps(list(names), ensure_ascii=False))
def _why(error):
    # one plain line instead of a traceback, for the failures a person's file causes (filejobs.reason reads it)
    text, name = str(error), type(error).__name__
    which = FILES[0] if len(FILES) == 1 else "one of the files"
    for f in FILES:
        if isinstance(error, FileNotFoundError) and not os.path.exists(f):
            sys.exit(f"the file {f} is not on this computer")
        if f in text or getattr(error, "filename", None) in (f, os.path.abspath(f)):
            which = f
    low = text.lower()
    if "password" in low or "decrypt" in low or "encrypted" in low:
        sys.exit(f"the file {which} is protected by a password")
    if isinstance(error, MemoryError) or "decompression bomb" in low:
        sys.exit(f"the file {which} is too large to be processed here")
    if name in ("PdfiumError", "PdfReadError", "PdfStreamError", "EmptyFileError", "UnidentifiedImageError",
                "BadZipFile", "InvalidFileException", "JSONDecodeError", "UnicodeDecodeError", "ParserError"):
        sys.exit(f"the file {which} could not be read: it is damaged or not what its name says")
for _f in FILES:
    if os.path.isfile(_f) and os.path.getsize(_f) == 0:
        sys.exit(f"the file {_f} is empty")
'''

_BODY = {
    "pdf_to_images": '''
import pypdfium2 as pdfium, zipfile
pdf = pdfium.PdfDocument(FILES[0])
n = len(pdf)
if n > {max_pages}:
    sys.exit(f"the PDF has {{n}} pages; at most {max_pages} are converted at once")
ext = P["format"]
out = []
for i in range(n):
    image = pdf[i].render(scale=P["dpi"] / 72).to_pil()
    name = f"{{stem(FILES[0])}}-page-{{i + 1:02d}}.{{ext}}"
    if ext == "jpg":
        image.convert("RGB").save(name, "JPEG", quality=88, optimize=True)
    else:
        image.save(name, "PNG", optimize=True)
    out.append(name)
if len(out) > 6:  # many pages: one archive instead of a pile of downloads
    archive = f"{{stem(FILES[0])}}-pages-{{ext}}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
        for name in out:
            z.write(name)
            os.remove(name)
    print(f"{{n}} pages")
    done(archive)
else:
    print(f"{{n}} pages")
    done(*out)
''',
    "pdf_to_pptx": '''
from io import BytesIO
import math
import pypdfium2 as pdfium
from PIL import Image
from pptx import Presentation

def picture(im, budget):
    # Prefer lossless text and diagrams. Dense scans may need JPEG and downsampling
    # to fit the chat's download budget. Never crop a page or drop the last slides.
    stream = BytesIO()
    im.save(stream, "PNG", compress_level=3)
    if stream.tell() <= budget:
        return stream
    for quality in (93, 85, 78, 75, 72, 70):
        stream = BytesIO()
        im.save(stream, "JPEG", quality=quality)
        if stream.tell() <= budget:
            return stream
        scale = max(0.45, min(0.85, math.sqrt(budget / stream.tell())))
        im = im.resize(tuple(max(1, round(d * scale)) for d in im.size), Image.Resampling.LANCZOS)
    sys.exit("the PDF is too large to convert without losing detail")

pdf = pdfium.PdfDocument(FILES[0])
n = len(pdf)
if not n:
    sys.exit("the PDF is empty")
if n > {max_pages}:
    sys.exit(f"the PDF has {{n}} pages; at most {max_pages} are converted at once")
pdf.init_forms()
deck = Presentation()
# A PowerPoint deck has one page size. Preserve the first page in points
# within PowerPoint's legal dimensions, then centre any other aspect ratios.
remaining = 3_000_000 - 60_000 - 2_000 * n
for i in range(n):
    page = pdf[i]
    w, h = page.get_size()
    if not all(math.isfinite(x) and x > 0 for x in (w, h)):
        sys.exit("the PDF page size could not be read")
    if not i:
        factor = min(56 / max(w, h), max(1 / min(w, h), 1 / 72))
        sw, sh = [max(914400, round(x * factor * 914400)) for x in (w, h)]
        deck.slide_width, deck.slide_height = sw, sh
    scale = min(3, 2400 / max(w, h))
    bitmap = page.render(scale=scale, draw_annots=True)
    image = bitmap.to_pil().convert("RGB")
    bitmap.close()
    page.close()
    stream = picture(image, remaining // (n - i))
    remaining -= stream.tell()
    fit = min(sw / w, sh / h)
    width, height = max(1, round(w * fit)), max(1, round(h * fit))
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(stream, (sw-width)//2, (sh-height)//2, width, height)
pdf.close()
result = BytesIO()
deck.save(result)
if result.tell() > 3_000_000:
    sys.exit("the presentation is too large to transfer")
for version in range(1, 101):
    name = stem(FILES[0]) + ("" if version == 1 else f"-pages-{{version}}") + ".pptx"
    try:
        with open(name, "xb") as out:
            out.write(result.getbuffer())
        break
    except FileExistsError:
        continue
else:
    sys.exit("too many previous copies of this presentation")
print(f"{{n}} pages, {{n}} PowerPoint slides. Tell the user this is a visual copy: one full-page image per slide, "
      "not editable object by object.")
done(name)
''',
    "images_to_pdf": '''
from PIL import Image
pages = [Image.open(f).convert("RGB") for f in FILES]
name = f"{stem(FILES[0])}.pdf" if len(FILES) == 1 else "images.pdf"
pages[0].save(name, "PDF", save_all=True, append_images=pages[1:], resolution=150)
print(f"{len(pages)} pages")
done(name)
''',
    "merge_pdf": '''
from pypdf import PdfReader, PdfWriter
w = PdfWriter()
total = 0
for f in FILES:
    r = PdfReader(f)
    total += len(r.pages)
    for page in r.pages:
        w.add_page(page)
name = "fusion.pdf"
with open(name, "wb") as fh:
    w.write(fh)
print(f"{len(FILES)} files, {total} pages")
done(name)
''',
    "split_pdf": '''
from pypdf import PdfReader, PdfWriter
r = PdfReader(FILES[0])
n = len(r.pages)
wanted = []
for part in P["pages"].replace(" ", "").split(","):
    a, _, b = part.partition("-")
    a, b = int(a), int(b or a)
    if not 1 <= a <= b <= n:
        sys.exit(f"pages {part} are outside the document (it has {n} pages)")
    wanted += range(a, b + 1)
w = PdfWriter()
for i in wanted:
    w.add_page(r.pages[i - 1])
name = f"{stem(FILES[0])}-pages-{P['pages'].replace(' ', '').replace(',', '_')}.pdf"
with open(name, "wb") as fh:
    w.write(fh)
print(f"{len(wanted)} of {n} pages")
done(name)
''',
    "convert_image": '''
from PIL import Image
ext = P["format"]
out = []
for f in FILES:
    im = Image.open(f)
    if P["max_side"] and max(im.size) > P["max_side"]:
        im.thumbnail((P["max_side"], P["max_side"]))
    name = f"{stem(f)}.{ext}"
    if os.path.abspath(name) == os.path.abspath(f):
        name = f"{stem(f)}-converti.{ext}"
    if ext == "jpg":
        im.convert("RGB").save(name, "JPEG", quality=88, optimize=True)
    else:
        im.save(name, ext.upper())
    print(f"{f}: {im.size[0]}x{im.size[1]}")
    out.append(name)
done(*out)
''',
    "convert_table": '''
import csv
src, ext = FILES[0], P["format"]
kind = os.path.splitext(src)[1].lower()
if kind == ".xlsx":
    from openpyxl import load_workbook
    ws = load_workbook(src, read_only=True, data_only=True).active
    rows = [["" if c is None else c for c in row] for row in ws.iter_rows(values_only=True)]
elif kind == ".json":
    data = json.load(open(src, encoding="utf-8"))
    if not (isinstance(data, list) and data and all(isinstance(d, dict) for d in data)):
        sys.exit("the JSON file must be a list of objects")
    keys = list(dict.fromkeys(k for d in data for k in d))
    rows = [keys] + [[d.get(k, "") for k in keys] for d in data]
else:
    text = open(src, encoding="utf-8-sig", newline="").read()
    sep = "\\t" if kind == ".tsv" else max(";,\\t|", key=text[:4000].count)
    rows = list(csv.reader(text.splitlines(), delimiter=sep))
name = f"{stem(src)}.{ext}"
if os.path.abspath(name) == os.path.abspath(src):
    sys.exit(f"the file is already in the {ext} format")
if ext == "xlsx":
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(list(row))
    wb.save(name)
elif ext == "csv":
    with open(name, "w", encoding="utf-8-sig", newline="") as fh:
        csv.writer(fh, delimiter=";").writerows(rows)
else:
    head = [str(h) for h in rows[0]] if rows else []
    json.dump([dict(zip(head, r)) for r in rows[1:]], open(name, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
print(f"{max(len(rows) - 1, 0)} rows, {len(rows[0]) if rows else 0} columns")
done(name)
''',
    "zip_files": '''
import zipfile
name = "archive.zip"
with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(f)
print(f"{len(FILES)} files")
done(name)
''',
    # one LibreOffice per file, its profile in a hidden folder of the working folder (HOME is the working folder:
    # nothing is written elsewhere), removed at the end. Markdown goes through pandoc when it is there.
    "office_to_pdf": '''
import shutil, subprocess
exe = shutil.which("soffice") or shutil.which("libreoffice")
if not exe:
    sys.exit("LibreOffice is not installed on this computer")
here = os.getcwd()
env = dict(os.environ, HOME=here)
profile = "-env:UserInstallation=file://" + os.path.join(here, ".bird-lo")
def last(r, default):
    return (r.stderr.strip().splitlines() or [default])[-1][:160]
# a hardened profile, written before LibreOffice starts: no macro of a document ever runs (very high security,
# execution disabled), no link to another file or to a server is followed or refreshed
os.makedirs(".bird-lo/user", exist_ok=True)
with open(".bird-lo/user/registrymodifications.xcu", "w", encoding="utf-8") as fh:
    fh.write({lo_profile!r})
out = []
try:
    for f in FILES:
        src, kind = f, os.path.splitext(f)[1].lower()
        if kind == ".md" and shutil.which("pandoc"):
            src = ".bird-md.html"
            r = subprocess.run(["pandoc", "-f", "markdown", "-t", "html", "-s", "--metadata", "title=" + stem(f),
                                "-o", src, os.path.abspath(f)], env=env, capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"could not read {f}: {last(r, 'pandoc failed')}")
        cmd = [exe, "--headless", "--norestore", "--nolockcheck", profile]
        if kind in (".txt", ".md") and src == f:
            cmd.append("--infilter=Text (encoded):UTF8,LF,,,")
        made = os.path.splitext(os.path.basename(src))[0] + ".pdf"
        r = subprocess.run([*cmd, "--convert-to", "pdf", "--outdir", here, os.path.abspath(src)], env=env,
                           capture_output=True, text=True)
        if r.returncode or not os.path.isfile(made):
            sys.exit(f"could not convert {f}: {last(r, 'no PDF was written')}")
        name = f"{stem(f)}.pdf"
        if made != name:
            os.replace(made, name)
        print(f"{f}: {os.path.getsize(name) // 1024 or 1} kB")
        out.append(name)
finally:
    shutil.rmtree(".bird-lo", ignore_errors=True)
    if os.path.exists(".bird-md.html"):
        os.remove(".bird-md.html")
done(*out)
''',
    "compress_pdf": '''
import shutil, subprocess
exe = shutil.which("gs")
if not exe:
    sys.exit("Ghostscript is not installed on this computer")
src = FILES[0]
name = f"{stem(src)}-leger.pdf"
r = subprocess.run([exe, "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5", "-dPDFSETTINGS=/" + P["quality"],
                    "-dNOPAUSE", "-dQUIET", "-dBATCH", "-dSAFER", "-sOutputFile=" + name, os.path.abspath(src)],
                   capture_output=True, text=True)
if r.returncode or not os.path.isfile(name):
    sys.exit(f"could not compress {src}: {(r.stderr.strip().splitlines() or ['no PDF was written'])[-1][:160]}")
before, after = os.path.getsize(src), os.path.getsize(name)
if after >= before:
    os.remove(name)
    sys.exit(f"the PDF is already compact ({before // 1024} kB): no smaller version at quality {P['quality']}")
print(f"{before // 1024} kB -> {after // 1024} kB ({100 - after * 100 // before} % smaller)")
done(name)
''',
    "ocr_pdf_or_image": '''
import shutil, subprocess
exe = shutil.which("tesseract")
if not exe:
    sys.exit("Tesseract is not installed on this computer")
have = subprocess.run([exe, "--list-langs"], capture_output=True, text=True).stdout.split()
langs = "+".join(l for l in ("fra", "eng") if l in have)
if not langs:
    sys.exit("Tesseract has neither French nor English here")
src = FILES[0]
pages = []
if src.lower().endswith(".pdf"):
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(src)
    if len(pdf) > {max_ocr}:
        sys.exit(f"the PDF has {{len(pdf)}} pages; at most {max_ocr} are read at once")
    for i in range(len(pdf)):
        page = f".bird-ocr-{{i + 1}}.png"
        pdf[i].render(scale=200 / 72).to_pil().convert("L").save(page)
        pages.append(page)
else:
    pages.append(src)
texts = []
try:
    for page in pages:
        r = subprocess.run([exe, os.path.abspath(page), "stdout", "-l", langs], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"could not read {{src}}: {{(r.stderr.strip().splitlines() or ['tesseract failed'])[-1][:160]}}")
        texts.append(r.stdout.strip())
finally:
    for page in pages:
        if page.startswith(".bird-ocr-"):
            os.remove(page)
text = (chr(10) * 2).join(t for t in texts if t)
if not text:
    sys.exit("no text was recognised in this file")
name = f"{{stem(src)}}-texte.txt"
with open(name, "w", encoding="utf-8") as fh:
    fh.write(text + chr(10))
print(f"{{len(pages)}} pages, {{len(text.split())}} words")
done(name)
''',
}


def _lo_item(path: str, name: str, value: str) -> str:
    return (f'<item oor:path="/org.openoffice.Office.{path}"><prop oor:name="{name}" oor:op="fuse">'
            f"<value>{value}</value></prop></item>\n")


# LibreOffice's settings for a conversion (office_to_pdf): macros off whatever the document says, links never updated
LO_PROFILE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
    'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
    + _lo_item("Common/Security/Scripting", "MacroSecurityLevel", "3")
    + _lo_item("Common/Security/Scripting", "DisableMacrosExecution", "true")
    + _lo_item("Common/Security/Scripting", "BlockUntrustedRefererLinks", "true")
    + _lo_item("Writer/Content/Update", "Link", "0")
    + _lo_item("Calc/Content/Update", "Link", "1")
    + "</oor:items>\n"
)


def program(job: str, files: list[str], params: dict | None = None) -> str:
    """The Python program of a checked job; file names and parameters travel as one JSON literal."""
    j, names, clean = check(job, files, params)
    args = json.dumps({"files": names, "params": clean}, ensure_ascii=False)
    body = _BODY[j.name]
    if j.name in ("pdf_to_images", "pdf_to_pptx"):
        body = body.format(max_pages=MAX_PAGES)
    elif j.name == "ocr_pdf_or_image":
        body = body.format(max_ocr=MAX_OCR_PAGES)
    elif j.name == "office_to_pdf":
        body = body.replace("{lo_profile!r}", repr(LO_PROFILE))
    # the job runs under one handler: a file that cannot be opened ends in one plain line, never a traceback
    lines = "".join("    " + line if line.strip() else line for line in body.splitlines(keepends=True))
    return (_HEAD.replace("{args!r}", repr(args)) + "try:\n" + lines.rstrip("\n")
            + "\nexcept Exception as _error:\n    _why(_error)\n    raise\n")


# What a job that could not run says to the person, in their language (the model reads the English line): the
# line a program exits with, or the check's own refusal. (pattern, French, English); {0}, {1}: its numbers.
_REASONS = (
    (r"protected by a password", "Ce fichier est protégé par un mot de passe : Bird ne peut pas l'ouvrir.",
     "This file is protected by a password: Bird cannot open it."),
    (r"\bis empty\b", "Ce fichier est vide.", "This file is empty."),
    (r"could not be read", "Ce fichier est illisible : il est abîmé ou n'est pas du type annoncé.",
     "This file cannot be read: it is damaged or not of the type its name says."),
    (r"has (\d+) pages; at most (\d+)", "Ce PDF a {0} pages : la limite est de {1} pages à la fois.",
     "This PDF has {0} pages: the limit is {1} pages at once."),
    (r"outside the document \(it has (\d+) pages\)", "Ces pages n'existent pas : le document a {0} pages.",
     "These pages do not exist: the document has {0} pages."),
    (r"is not installed|has neither", "Cette tâche n'est pas encore installée sur l'ordinateur distant de Bird.",
     "This job is not installed on Bird's remote computer yet."),
    (r"already compact", "Ce PDF est déjà compact : aucune version plus légère.",
     "This PDF is already compact: no smaller version."),
    (r"no text was recognised", "Aucun texte reconnu dans ce fichier.", "No text was recognised in this file."),
    (r"already in the", "Le fichier est déjà dans ce format.", "The file is already in this format."),
    (r"larger than (\d+) MB|too large", "Ce fichier est trop volumineux pour cette tâche.",
     "This file is too large for this job."),
    (r"needs \d+ file", "Aucun fichier de la conversation ne convient à cette tâche.",
     "No file of the conversation fits this job."),
    (r"must be|must list|unknown job", "La tâche demandée n'est pas possible avec ces réglages.",
     "The job asked is not possible with these settings."),
)


def reason(line: str, lang: str = "fr") -> str:
    """One calm sentence, French or English, for a job that did not complete (``line``: what its program or the
    check said). Never the program's own words: an unknown failure is « La tâche n'a pas abouti »."""
    for pattern, fr, en in _REASONS:
        if m := re.search(pattern, str(line or "")):
            return (en if lang == "en" else fr).format(*m.groups())
    return "The job did not complete." if lang == "en" else "La tâche n'a pas abouti."


def results(stdout: str) -> list[str]:
    """The files a job says it made (its last « OK [...] » line), or []."""
    for line in reversed(str(stdout or "").splitlines()):
        if line.startswith("OK "):
            try:
                got = json.loads(line[3:])
            except ValueError:
                return []
            return [str(n) for n in got] if isinstance(got, list) else []
    return []
