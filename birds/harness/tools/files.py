"""read_file (workspace only) and the generators make_slides / make_document / make_sheet."""

from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path

from birds.attachment_limits import MAX_ATTACHMENT_BYTES
from birds.harness import wordbody
from birds.harness.guard import Blocked, ToolError

# the files of a code page in the canvas are text too (live 02/12/2026: « Lecture du document canvas/kit.css —
# échec » twice, « unsupported file type: .css », and style.css or script.js were just as unreadable)
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".log", ".yaml", ".yml", ".xml", ".html", ".htm", ".css",
                 ".js", ".mjs", ".ts", ".svg", ".py", ".sql", ".sh", ".mmd"}  # fmt: skip
OUT_DIR = "bird_out"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif"}


def safe_path(workspace: Path, path: str) -> Path:
    """Resolve `path` inside the workspace. Symlinks are followed BEFORE the check, so a link pointing out is refused."""
    root = workspace.resolve()
    p = Path(path)
    full = (p if p.is_absolute() else root / p).resolve()
    if full != root and root not in full.parents:
        raise Blocked("path is outside the workspace")
    return full


def _need(module: str, package: str):
    try:
        return __import__(module)
    except ImportError:
        raise ToolError(f"this file type needs the '{package}' package, which is not installed") from None


SCANNED_CHARS = 40  # a PDF page with less extractable text than this, and an image on it, is a scanned image


class PageText(str):
    """PDF text layer with page-local metadata. None means annotation inspection was inconclusive."""

    has_image: bool = True
    has_form_fields: bool | None = False


def _has_form_fields(page) -> bool | None:
    """Identify widgets, including those with an inherited field type. Never read names or values."""
    annotations = page.get("/Annots")
    if annotations is None:
        return False
    try:
        for i, ref in enumerate(annotations.get_object()):
            if i >= 512:  # Bound extra object resolution on pages with many links.
                return None
            if ref.get_object().get("/Subtype") == "/Widget":
                return True
    except Exception:  # noqa: BLE001 - malformed annotation references must not hide readable page text
        return None
    return False


def _has_image(page) -> bool:
    """The page draws an image XObject (or a form, which may hold one): a short text layer may then be a scan."""
    try:
        xobjects = page.get("/Resources", {}).get_object().get("/XObject")
        if xobjects is None:
            return False
        for ref in xobjects.get_object().values():
            sub = ref.get_object().get("/Subtype")
            if sub in ("/Image", "/Form"):
                return True
        return False
    except Exception:  # noqa: BLE001 - when in doubt, the page may be a scan
        return True


def pdf_pages(p: Path, *, max_pages: int | None = None, deadline: float | None = None) -> list[str]:
    """The text layer of each page ('' for a scanned page), as ``PageText``. ``max_pages`` /
    ``deadline`` (time.monotonic()): ValueError beyond them (a crafted PDF must not hold a worker for minutes)."""
    reader = _need("pypdf", "pypdf").PdfReader(str(p))
    pages = reader.pages
    if max_pages is not None and len(pages) > max_pages:
        raise ValueError(f"more than {max_pages} pages")
    out = []
    for page in pages:
        if deadline is not None and time.monotonic() > deadline:
            raise ValueError("the PDF takes too long to read")
        t = PageText((page.extract_text() or "").strip())
        t.has_image = _has_image(page) if len(t) < SCANNED_CHARS else True
        t.has_form_fields = _has_form_fields(page)
        out.append(t)
    return out


def is_text_page(text: str) -> bool:
    """A page read from its text layer: enough text, or a short text with no image on the page (a short invoice
    page, a cover). Otherwise it is a scan, read as an image."""
    return bool(text) and (len(text) >= SCANNED_CHARS or not getattr(text, "has_image", True))


def pdf_scanned(pages: list[str]) -> list[int]:
    """1-based numbers of the pages that carry (almost) no text: scans or photos to be read as images."""
    return [i for i, t in enumerate(pages, 1) if not is_text_page(t)]


def pdf_sidecar(p: Path) -> Path:
    """Where the transcriptions of a PDF's scanned pages are kept for read_file (written by the web backend)."""
    return p.with_name(f".{p.name}.pages.json")


def render_pdf_page(p: Path, number: int, max_side: int = 1568) -> str:
    """One page as a JPEG data URL for the vision model (pypdfium2; long side ``max_side`` px)."""
    import base64
    import io

    pdfium = _need("pypdfium2", "pypdfium2")
    doc = pdfium.PdfDocument(str(p))
    try:
        page = doc[number - 1]
        w, h = page.get_size()
        image = page.render(scale=max_side / max(w, h)).to_pil().convert("RGB")
    finally:
        doc.close()
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# Office files are zip archives: a few hundred KB can unpack to gigabytes (a "zip bomb" took 57 s and 674 MB of RAM
# for a 735 KB xlsx). The archive is checked before any parser opens it, and the text stops at TEXT_CAP characters.
ZIP_MAX_BYTES = 50_000_000
ZIP_MAX_RATIO = 100
TEXT_CAP = 200_000
TOO_BIG = "fichier trop volumineux une fois décompressé (file too large once decompressed)"


def _check_zip(p: Path) -> None:
    import zipfile

    try:
        with zipfile.ZipFile(p) as zf:
            infos = zf.infolist()
    except (zipfile.BadZipFile, OSError):
        raise ToolError(f"this {p.suffix} file is damaged or is not a real Office file") from None
    total = sum(i.file_size for i in infos)
    packed = max(1, sum(i.compress_size for i in infos))
    if total > ZIP_MAX_BYTES or (total > 2_000_000 and total / packed > ZIP_MAX_RATIO):
        raise ToolError(TOO_BIG)


def _truncated(parts: list[str], lines: int) -> str:
    return "\n".join(parts) + f"\n… (tronqué après {lines} lignes / truncated after {lines} lines)"


def _capped(parts, cap: int) -> str:
    """Join text lines, stopping once ``cap`` characters are reached (with a note saying where it stopped)."""
    out, size = [], 0
    for line in parts:
        if size + len(line) > cap:
            return _truncated(out, len(out))
        out.append(line)
        size += len(line) + 1
    return "\n".join(out)


def _pdf(p: Path, cap: int | None = None) -> str:
    import json

    cap = cap or TEXT_CAP
    pages = pdf_pages(p)
    side = pdf_sidecar(p)
    read = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    parts, unknown = [], []
    for i, text in enumerate(pages, 1):
        fields = getattr(text, "has_form_fields", False)
        # Keep the warning inside this page's segment, including for OCR and read_file(pages=...).
        warning = ""
        if fields is not False:
            status = "Form fields detected" if fields else "Could not check for form fields"
            warning = f"[{status}. The text may omit field values. Do not assume missing values are blank.]"
        if is_text_page(text):
            label, body = f"[page {i}]", text
        elif read.get(str(i)):
            label, body = f"[page {i}, scanned, read as an image]", read[str(i)].strip()
        elif fields and not text.has_image:
            label, body = f"[page {i}]", ""
        else:
            unknown.append(i)
            label, body = f"[page {i}: scanned image, its text could not be read]", ""
        parts.append("\n".join(part for part in (label, warning, body) if part))
        if sum(len(x) for x in parts) > cap:
            parts.append(f"… (tronqué après {i} pages / truncated after {i} pages)")
            break
    if unknown:
        parts.insert(
            0,
            f"Note: {len(unknown)} page(s) of this PDF ({', '.join(map(str, unknown[:20]))}) are images without a "
            "text layer and could not be read. Their content is unknown: say so, never guess or invent it.",
        )
    return "\n\n".join(parts)


def _docx(p: Path, cap: int | None = None) -> str:
    _check_zip(p)
    doc = _need("docx", "python-docx").Document(str(p))

    def lines():
        for par in doc.paragraphs:
            if par.text.strip():
                style = par.style.name or ""
                yield ("#" * int(style[-1]) + " " if re.fullmatch(r"Heading \d", style) else "") + par.text
        for table in doc.tables:
            for row in table.rows:
                yield " | ".join(c.text.strip() for c in row.cells)

    return _capped(lines(), cap or TEXT_CAP)


def _xlsx(p: Path, cap: int | None = None) -> str:
    if p.suffix.lower() == ".xls":
        from birds.harness.workbook.legacy import normalized

        with normalized(p) as (source, _):
            return _xlsx(source, cap)
    _check_zip(p)
    wb = _need("openpyxl", "openpyxl").load_workbook(str(p), read_only=True, data_only=True)

    def lines():
        for ws in wb.worksheets:
            yield f"[sheet {ws.title}]"
            for row in ws.iter_rows(values_only=True):  # read lazily: stops reading the file once capped
                if any(c is not None for c in row):
                    yield " | ".join("" if c is None else str(c) for c in row)

    try:
        return _capped(lines(), cap or TEXT_CAP)
    finally:
        wb.close()


def _pptx(p: Path, cap: int | None = None) -> str:
    _check_zip(p)
    prs = _need("pptx", "python-pptx").Presentation(str(p))

    def lines():
        for i, slide in enumerate(prs.slides, 1):
            yield f"[slide {i}]"
            for sh in slide.shapes:
                if sh.has_text_frame and sh.text_frame.text.strip():
                    yield sh.text_frame.text.strip()

    return _capped(lines(), cap or TEXT_CAP)


READERS = {".pdf": _pdf, ".docx": _docx, ".xlsx": _xlsx, ".xlsm": _xlsx, ".xls": _xlsx, ".pptx": _pptx}  # .xlsm: macros never run


def _more_readers() -> None:
    """OpenDocument, .rtf, .epub, .eml, a .zip's listing and more code / text files (tools/morefiles.py, audit of
    11/12/2026: read_file answered « unsupported file type » for all of them)."""
    from birds.harness.tools import morefiles

    READERS.update(morefiles.READERS)
    TEXT_SUFFIXES.update(morefiles.MORE_TEXT)


_more_readers()

# Page windows (Bird Documents API, docs/API.md): ``pages="3-5,9"`` keeps those PDF pages, pptx slides or xlsx sheets
# (by their order) and ends with a marker saying what was read and where to go on, so a long document is read in
# windows and never silently cut. The labels are the readers' own ([page i], [slide i], [sheet X]).
_LABEL = re.compile(r"^\[(?:(page|slide) (\d+)(?:[,:][^\]\n]*)?|sheet ([^\]\n]+))\]", re.M)
PAGES_SPEC = re.compile(r"^\s*\d{1,4}(?:\s*-\s*\d{1,4})?(?:\s*,\s*\d{1,4}(?:\s*-\s*\d{1,4})?){0,49}\s*$")


def parse_pages(spec: str, total: int | None = None) -> list[int]:
    """``"3-5,9"`` -> [3, 4, 5, 9] (1-based, sorted, within ``total`` when given). Raises ValueError when invalid."""
    if not isinstance(spec, str) or not PAGES_SPEC.match(spec):
        raise ValueError("pages must look like 1-5,9")
    out: set[int] = set()
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        lo, hi = int(a), int(b or a)
        if lo < 1 or hi < lo:
            raise ValueError("pages must look like 1-5,9")
        out.update(range(lo, min(hi, total or hi, lo + 2000) + 1))
    return sorted(n for n in out if total is None or n <= total)


def page_spans(numbers) -> str:
    """[3, 4, 5, 9] -> "3-5,9"."""
    out, run = [], []
    for n in sorted(set(numbers)):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [n]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ",".join(out)


def segments(text: str) -> tuple[str, list[tuple[int, str, str]]]:
    """(text before the first label, [(number, label line, segment text)]): pages, slides, or sheets by order."""
    marks = list(_LABEL.finditer(text))
    if not marks:
        return text, []
    out = []
    for k, m in enumerate(marks):
        end = marks[k + 1].start() if k + 1 < len(marks) else len(text)
        number = int(m.group(2)) if m.group(2) else k + 1
        out.append((number, m.group(0), text[m.start() : end].rstrip()))
    return text[: marks[0].start()], out


def window(text: str, spec: str) -> str:
    """Only the asked pages (slides, sheets) of a reader's text, then the marker
    ``[pages lues : 3-5 sur 14 ; suite : pages="6-8"]``."""
    head, parts = segments(text)
    if not parts:
        return text
    total = max(n for n, _, _ in parts)
    want = parse_pages(spec, total)
    kept = [seg for n, _, seg in parts if n in want]
    note = head.strip() if head.strip().startswith("Note:") else ""
    rest = [n for n, _, _ in parts if n > (want[-1] if want else 0)]
    nxt = f' ; suite : pages="{page_spans(rest[: max(1, len(want))])}"' if rest else ""
    marker = f"[pages lues : {page_spans(want) or '-'} sur {total}{nxt}]"
    return "\n\n".join(([note] if note else []) + kept + [marker])


def _earlier_files(root: Path) -> list[Path]:
    """Files returned by the browser for this conversation, newest copy per name.

    Keep them outside ATTACH_DIRS. These are outputs, never trusted uploads.
    """
    from birds.harness.tools.actions import made_groups

    return [p for _, group in made_groups(root) for p in group.values() if root in p.resolve().parents]


def _attached(ctx, asked: str) -> Path | None:
    """The workspace file the model meant: same name, wherever it said it was. Live 28/11/2026, « Traduis ce mail en
    anglais » with mail.txt: read_file failed and the answer said « je n'ai pas accès à votre bureau local » (a
    path the model made up). Only a file of the workspace with that exact name (case aside) is ever read."""
    name = re.split(r"[\\/]", str(asked or "").strip())[-1].strip().lower()
    if not name:
        return None
    root = ctx.workspace.resolve()
    found = [f for f in _near_files(root) if f.name.lower() == name]
    if not found:
        found = [f for f in _earlier_files(root) if f.name.lower() == name]
    return found[0].resolve() if len(found) == 1 and root in found[0].resolve().parents else None


# where the app puts the attached files (birds.web.backends.ATTACH_DIR) and the open deliverable's files, read-only
# (birds.web.canvas_web.materialize: « read_file index.html » reads the page shown in the canvas)
ATTACH_DIRS = ("", "pieces-jointes", "canvas")


def _near_files(root: Path) -> list[Path]:
    """The files at the top of the workspace and in its attachments folder (never a walk of a whole folder)."""
    out = []
    for sub in ATTACH_DIRS:
        d = root / sub
        if d.is_dir():
            out += sorted(f for f in d.iterdir() if f.is_file() and not f.name.startswith("."))[:200]
    return out


def _workspace_names(ctx, limit: int = 8) -> list[str]:
    root = ctx.workspace.resolve()
    names = [str(f.relative_to(root)) for f in _near_files(root)]
    # Agent._needless checks this before read_file. The editor sends earlier
    # deliverables via made[], often with no new attachments at all.
    if len(names) < limit:
        names.extend(p.name for p in _earlier_files(root) if p.name not in names)
    return names[:limit]


def _asked_name(asked) -> str:
    """The plain file name the model asked for when it gave no folder (« ./notes.csv » counts), else ''."""
    name = str(asked or "").strip()
    name = name[2:] if name.startswith("./") else name
    return "" if not name or re.search(r"[\\/]", name) else name


def _run_result(ctx, asked) -> Path | None:
    """The file a run of THIS request wrote on Bird's sandbox and the harness brought back (bird_out/runner), by its
    plain name. Live 16/12/2026: read_file right after a run answered « file not found in the workspace », because
    only the attachments and the earlier deliveries were looked at. A program's output: never the person's own file."""
    name = _asked_name(asked) or re.split(r"[\\/]", str(asked or "").strip())[-1].strip()
    if not name:
        return None
    from birds.harness.tools.actions import RUNNER_DIR

    root = ctx.workspace.resolve()
    prefix = f"{OUT_DIR}/{RUNNER_DIR}/"
    for rel in reversed(list(getattr(ctx, "files", None) or [])):
        f = root / rel
        if (rel.startswith(prefix) and Path(rel).name.lower() == name.lower() and f.is_file() and not f.is_symlink()
                and root in f.resolve().parents):
            return f.resolve()
    return None


def _console_text(ctx, asked) -> str | None:
    """A text file of the console's working folder (what an earlier command of the conversation left there), read
    from the sandbox itself: one short read-only request, bounded like any read. None when there is no such file,
    no sandbox, or it is not plain text. A private machine is never started for a read: only one this request
    already works on is asked."""
    from birds.harness import runner
    from birds.harness.tools.actions import _RUNNER_NAME

    cfg = ctx.config
    name = _asked_name(asked)
    if not name or not runner.configured(cfg) or not _RUNNER_NAME.fullmatch(name):
        return None
    if Path(name).suffix.lower() not in TEXT_SUFFIXES and Path(name).suffix:
        return None
    if getattr(cfg, "runner_lease", None) is not None and getattr(ctx, "_runner_sent", None) is None:
        return None
    try:
        data = runner.get_file(cfg, runner.session_of(cfg, ctx), name, client=runner._client(), optional_check=True)
    except runner.RunnerError:
        return None
    if len(data) > ctx.config.max_file_bytes:
        raise ToolError(f"file too large ({len(data)} bytes; limit {ctx.config.max_file_bytes})")
    from birds.harness.textcodec import decode_bytes

    return decode_bytes(data)[0]


def console_candidate(ctx, asked) -> bool:
    """A plain text file name that the console's working folder may hold (Agent._needless lets read_file look)."""
    from birds.harness import runner
    from birds.harness.tools.actions import _RUNNER_NAME

    name = _asked_name(asked)
    return bool(name and runner.configured(ctx.config) and _RUNNER_NAME.fullmatch(name)
                and Path(name).suffix.lower() in TEXT_SUFFIXES)


def _console_hint(ctx, any_file: bool = True) -> str:
    """Where a file a program wrote really is, when read_file did not find it (a fact: a sandbox is configured)."""
    from birds.harness import runner

    if not runner.configured(ctx.config):
        return ""
    return (("" if any_file else " (no file is attached to this conversation; the user attaches one with the paperclip)") + (". A file that run_python or run_command wrote is in the console's working folder, not in this workspace: "
            "list it there (run_command: ls -la) and read it there (run_command: cat NAME, or print it from "
            "run_python); a program run earlier is not saved as a file unless it wrote one"))


def _no_rebuild(ctx, tool: str) -> None:
    """Refused when a file of this kind was edited in place in this turn (officetools.no_rebuild says why)."""
    if getattr(ctx, "office_reports", None) or tool in ("make_document", "make_slides"):
        from birds.harness import officetools

        officetools.no_rebuild(ctx, tool)
    if getattr(ctx, "agent_first", False):
        from birds.harness import agentfirst

        if writer := agentfirst.native_writers(ctx).get(tool):
            raise ToolError(agentfirst.writer_help(writer))
    if tool == "make_sheet" and getattr(ctx, "agent_first", False):
        # a table already open in Bird's spreadsheet is changed with edit_workbook (workbook/agenttool.py)
        from birds.harness.workbook import agenttool

        agenttool.no_new_table(ctx, tool)


def _own(ctx, p: Path) -> bool:
    """``p`` is a file the person attached to this conversation (the top of a request's folder, or the attachments
    folder of a kept workspace): never the open deliverable's files (canvas/), which Bird wrote, possibly from web
    pages. ``Agent._read_untrusted`` reads this (ctx.read_own) to tell the person's own file from third-party text."""
    root = ctx.workspace.resolve()
    return p.resolve().parent in (root, root / "pieces-jointes")


def _check_read_size(ctx, path: Path) -> None:
    size = path.stat().st_size
    limit = ctx.config.max_file_bytes
    if size > limit and path.resolve() in getattr(ctx.config, "upload_paths", ()):
        limit = MAX_ATTACHMENT_BYTES
    if size > limit:
        raise ToolError(f"file too large ({size} bytes; limit {limit})")


def _office_map(args: dict, ctx) -> str | None:
    """An office file read by the agent (Bird 35B, « l'agent a la main »): its structural map with ids, the newest
    version of the file, by pages (officetools.read_map). None: not an office file of the conversation, or a turn
    that keeps the plain readers (the 4B's trained path, the Documents API's page windows)."""
    if not getattr(ctx, "agent_first", False):
        return None
    start, ctx.read_start = int(getattr(ctx, "read_start", 0) or 0), 0
    focus, ctx.read_focus = getattr(ctx, "read_focus", None), {}
    if args.get("pages"):
        if focus:
            raise ToolError("use either pages or an Office target, not both")
        return None
    from birds.harness import officetools

    got = officetools.resolve_for(ctx, str(args.get("path") or ""))
    if got is None:
        if focus:
            raise ToolError("a targeted read needs an existing .pptx or .xlsx file; check its path")
        return None
    path, version, fam = got
    _check_read_size(ctx, path)
    # the person's file, or a version Bird made from it: theirs (see _own)
    ctx.read_own = any(_own(ctx, f) for f in fam.values())
    return officetools.read_map(ctx, path, version, fam, start, focus=focus)


def read_file(args: dict, ctx) -> str:
    ctx.read_own = False
    mapped = _office_map(args, ctx)
    if mapped is not None:
        return mapped
    p = None
    # Page-window reads and non-agent map readers must use the same source as edits.
    if str(args["path"]).lower().endswith((".pptx", ".docx")):
        from birds.harness import officetools

        if officetools.review_request(ctx) and (got := officetools.resolve_for(ctx, args["path"])):
            p = got[0]
    if p is None:
        try:
            p = safe_path(ctx.workspace, args["path"])
        except Blocked:
            p = None
    if p is None or not (p.is_file() or (p.suffix.lower() in IMAGE_SUFFIXES and p.with_name(p.name + ".txt").is_file())):
        p = _attached(ctx, args["path"]) or p
    if p is None or not (p.is_file() or (p.suffix.lower() in IMAGE_SUFFIXES and p.with_name(p.name + ".txt").is_file())):
        # what a run of this request wrote (brought back under bird_out/runner), then the console's own working folder
        p = _run_result(ctx, args["path"]) or p
        if (p is None or not p.is_file()) and (text := _console_text(ctx, args["path"])) is not None:
            return text.strip() or "(the file has no extractable text)"
    if p is None:
        raise Blocked("path is outside the workspace")
    if p.suffix.lower() in IMAGE_SUFFIXES and not p.is_file():
        side = p.with_name(p.name + ".txt")  # an image sent with the message: what the model read in it
        if side.is_file():
            return side.read_text(encoding="utf-8").strip() or "(the image has no readable text)"
    if not p.is_file():
        names = _workspace_names(ctx)
        raise ToolError(f"file not found in the workspace: {args['path']}"
                        + (f" (files here: {', '.join(names)})" if names else "") + _console_hint(ctx, bool(names)))  # fmt: skip
    suffix = p.suffix.lower()
    ctx.read_own = _own(ctx, p)
    _check_read_size(ctx, p)
    if suffix in READERS:
        try:
            text = READERS[suffix](p)
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"could not read this {suffix} file ({type(e).__name__})") from e
        # a page window, asked by the caller of the API for this file (Config.read_pages) or in the arguments
        spec = args.get("pages") or (getattr(ctx.config, "read_pages", None) or {}).get(p.name)
        if spec and suffix in (".pdf", ".pptx", ".xlsx", ".xlsm", ".xls"):
            try:
                text = window(text, str(spec))
            except ValueError as e:
                raise ToolError(str(e)) from None
    elif suffix in TEXT_SUFFIXES or not suffix:
        from birds.harness.textcodec import decode_bytes

        text = decode_bytes(p.read_bytes())[0]  # a UTF-16 export reads as text, never « D\x00a\x00t\x00e »
    else:
        from birds.harness import runner as _runner

        if _runner.computer_only(p.name) and _runner.configured(ctx.config):
            # an archive, an old Office file, a database: nothing to read as text, work for the remote computer
            raise ToolError(f"{p.name} cannot be read as text. It is in the working folder of your console: use "
                            "run_command (unzip -l, file, sqlite3 …) or file_job (office_to_pdf) on it.")
        raise ToolError(f"unsupported file type: {suffix}")
    return text.strip() or "(the file has no extractable text)"


def _new_path(ctx, title: str, suffix: str) -> Path:
    """A fresh file under <workspace>/bird_out; the name is derived from the title but never chosen by the model."""
    slug = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")[:40] or "bird"
    out = ctx.workspace.resolve() / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 0
    while (p := out / f"{slug}-{stamp}{f'-{n}' if n else ''}{suffix}").exists():
        n += 1
    return p


def _done(ctx, p: Path, summary: str) -> str:
    rel = str(p.relative_to(ctx.workspace.resolve()))
    ctx.files.append(rel)
    if getattr(ctx, "step_info", None) and "preview" in ctx.step_info:
        ctx.step_info["preview_file"] = p.name
    return f"File created and shown to the user as a download card: {p.name} ({summary}). Do not write its path."


def _show(ctx, preview: dict) -> None:
    """What the file really holds (final slides, blocks, displayed cells), for the chat preview of the download."""
    ctx.step_info = {**(getattr(ctx, "step_info", None) or {}), "preview": preview}


MEDIA_SECONDS = 20.0  # at most this long fetching web pictures and map tiles for one file


def file_media(ctx, topic: str, *, web: bool = True) -> list:
    """The pictures a deck or document of this run can use: the user's attached images, free-licence pictures the
    research step saw (Wikimedia Commons, licence checked, credited), the charts drawn in the run and a map of the
    places found. Each source that fails is left out; the file is made anyway."""
    import time

    from birds.harness import office_media as om

    t0 = time.monotonic()
    media: list = om.generated_images(ctx)
    try:
        media += om.user_images(ctx.workspace, getattr(ctx, "request", "") or "")
    except OSError:
        pass
    for i, spec in enumerate(getattr(ctx, "charts", None) or [], 1):
        # a chart of the model's own figures (flagged « unverified » in the chat) never goes into a file, where
        # nothing would say so: only figures of the person, a file, the web or open data (chart.chart_source)
        if om.chart_spec_ok(spec) and spec.get("source") != "model":
            media.append(om.chart_media(spec, f"c{i}", getattr(ctx, "lang", "fr") or "fr"))
    http = getattr(ctx, "http", None)
    fetch = om.Fetcher(http, ctx.config) if http is not None and web else None
    if fetch is not None and getattr(ctx, "images", None):
        from urllib.parse import unquote

        prefix = "https://commons.wikimedia.org/wiki/File:"
        existing = {unquote(m.source[len(prefix):]).replace(" ", "_") for m in getattr(ctx, "office_photos", None) or []
                    if getattr(m, "source", "").startswith(prefix)}
        media += om.web_images(ctx.images, fetch, topic, limit=3, deadline=t0 + MEDIA_SECONDS, exclude=existing)
    places = getattr(ctx, "places", None) or []
    if fetch is not None and places and time.monotonic() - t0 < MEDIA_SECONDS:
        m = om.map_image(places, fetch, "m1", title=str(places[0].get("near") or ""))
        if m is not None:
            media.append(m)
    return om.budget(media)


def read_sources(ctx) -> list[dict]:
    """The pages read in this run, numbered as the answer cites them, with their titles when the page gave one."""
    titles = {}
    for kind, text in getattr(ctx, "fetched", None) or []:
        m = re.match(r"URL: (\S+)\nTitle: ([^\n]+)", text or "") if kind == "web" else None
        if m:
            titles[m.group(1)] = m.group(2).strip()
    out = []
    for n, url in enumerate(getattr(ctx, "sources", None) or [], 1):
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            host = re.sub(r"^www\.", "", url.split("/")[2]) if url.count("/") >= 2 else url
            out.append({"n": n, "title": titles.get(url) or host, "url": url})
    return out


def _options(args: dict, ctx=None) -> dict:
    """What the editor chose (harness-level arguments, never offered to the model), and the figures the run holds:
    a chart read from the model's bullets or tables is drawn only from those (``known``: the person's words, their
    files, the pages and tools of the run; ``user``: the person's own words, « Source : vos chiffres »)."""
    out = {}
    for k in ("cover", "agenda", "closing", "toc"):
        if k in args:
            out[k] = args[k]
    if ctx is not None:
        user = "\n".join([getattr(ctx, "request", "") or "", getattr(ctx, "said", "") or ""])
        fetched = [str(t) for _, t in getattr(ctx, "fetched", None) or []]
        # the series the run's tools returned (get_statistics, quotes, a chart of the person's figures): real figures
        # too; a chart of the model's own figures is not a source
        series = [" ".join(" ".join(str(x) for x in r) for r in c.get("rows") or [] if isinstance(r, list))
                  for c in getattr(ctx, "charts", None) or [] if isinstance(c, dict) and c.get("source") != "model"]
        sheet = getattr(ctx, "grounding", None)
        out["known"] = "\n".join([user, getattr(ctx, "message", "") or "", *fetched, *series,
                                  str(getattr(sheet, "corpus", "") or "")])  # fmt: skip
        out["user"] = user
        out["series"] = [c for c in getattr(ctx, "charts", None) or [] if isinstance(c, dict) and c.get("data_source")]
    return out


def _added_note(added: list[str], media: list, lang: str, *, document: bool = False) -> str:
    names = {"agenda": "an agenda", "sources": "a sources slide", "credits": "an image credits slide",
             "closing": "a closing slide", "chart": "a chart slide", "map": "a map", "grid": "a picture grid",
             "image": "a picture slide"}  # fmt: skip
    if document:
        names.update(sources="a sources section", credits="an image credits section")
    parts = [names[a] for a in dict.fromkeys(added) if a in names]
    kinds = [m.kind for m in media]
    if kinds.count("user"):
        parts.append(f"{kinds.count('user')} picture(s) the user attached")
    if kinds.count("web"):
        parts.append(f"{kinds.count('web')} free-licence web picture(s), credited")
    if kinds.count("map"):
        parts.append("a map (© OpenStreetMap contributors)")
    return f" The harness added: {', '.join(parts)}." if parts else ""


def _ground(tool: str, args: dict, ctx) -> tuple[dict, str]:
    """Research before writing (birds/harness/grounding.py): a deck or a document about a researched subject keeps
    only the dates, figures and quotations its sources or the user's own words carry, and a deck lists those
    sources on its last slide (tool data, never the model's text). With no source found, the same audit runs on the
    user's words alone and the cover says it was written without research. On a canvas edit, what the version being
    edited already held is never re-audited. Returns (arguments, a note for the step)."""
    sheet = getattr(ctx, "grounding", None)
    if sheet is None:
        return args, ""
    from birds.harness import crew_checks as cc
    from birds.harness import grounding

    cfg = getattr(ctx, "config", None)
    fetched = getattr(ctx, "fetched", None) or []
    words = "\n".join([getattr(ctx, "request", "") or "", getattr(ctx, "said", "") or "",
                       *(t for k, t in fetched if k == "file")])  # fmt: skip
    keep = getattr(cfg, "canvas_keep", "") or ""
    extra = "\n".join(t for k, t in fetched if k == "web")
    out, audit = grounding.audit_args(tool, args, grounding.evidence(sheet, words, keep, extra))
    lang = getattr(ctx, "lang", "fr")
    if sheet.found and not out.get("sources"):  # the run's sources (as cited), the sheet's with title and licence
        lic = {s["url"]: s for s in sheet.sources}
        out["sources"] = [{**r, "title": (f"{lic[r['url']]['title']} ({lic[r['url']]['licence']})" if
                                          lic[r["url"]].get("licence") else lic[r["url"]]["title"])}
                          if r["url"] in lic else r for r in read_sources(ctx)]  # fmt: skip
    if not sheet.found and (getattr(cfg, "canvas_mode", "") or "create") == "create":
        warn = ("Rédigé sans recherche — noms et dates à vérifier" if lang != "en" else
                "Written without research — check names and dates")  # fmt: skip
        sub = str(out.get("subtitle") or "")
        if cc.fold(warn) not in cc.fold(sub):
            out["subtitle"] = f"{sub} · {warn}" if sub else warn
    if audit.removed or audit.trimmed:
        ctx.grounding_audit = audit.as_dict()
    if audit.removed:
        return out, (f" {audit.removed} point(s) without a source (date, figure or quotation) removed." if lang == "en"
                     else f" {audit.removed} point(s) sans source (date, chiffre ou citation) retiré(s).")  # fmt: skip
    return out, ""


NAMED_PICTURES = 6  # pictures of the conversation one document places by name


def named_pictures(sections: list[dict], ctx) -> tuple[list[dict], list]:
    """(sections, media): a line « ![Ventes par mois](figure-1.png) » that names a picture OF THE CONVERSATION (a
    figure a run drew on the remote computer, a photo sent with the message, a converted page) becomes a figure of
    its section, with its caption. The name is matched against the files the conversation holds (never opened as a
    path); the picture is decoded and re-encoded (office_media.prepare: metadata dropped, size bounded). A line
    that names anything else is left as the model wrote it."""
    from birds.canvas import files as convfiles
    from birds.harness import office_media as om
    from birds.harness.tools.actions import conversation_pictures

    if not any("](" in str(s.get("content") or "") for s in sections if isinstance(s, dict)):
        return sections, []
    try:
        have = conversation_pictures(ctx)
    except OSError:
        return sections, []
    by_fold = {convfiles._fold(n): (n, f) for n, f in reversed(list(have.items()))}
    out, media, placed = [], [], {}
    for s in sections:
        if not isinstance(s, dict):
            out.append(s)
            continue
        ids: list[str] = []

        def take(m: re.Match, ids: list[str] = ids) -> str:
            name = convfiles.file_name(m.group(2))
            hit = by_fold.get(convfiles._fold(name)) if name else None
            if hit is None:
                return m.group(0)
            if hit[0] not in placed:
                if len(placed) >= NAMED_PICTURES:
                    return ""
                alt = m.group(1).strip()
                alt = convfiles.label_of(hit[0]) if not alt or convfiles.file_name(alt) else alt
                try:
                    raw = hit[1].read_bytes()[:20_000_000]
                    pic = om.prepare(raw, f"f{len(placed) + 1}", "user", alt=alt[:160], title=hit[0][:120])
                except (om.ImageError, OSError):
                    return m.group(0)
                placed[hit[0]] = pic
                media.append(pic)
            ids.append(placed[hit[0]].id)
            return ""

        content = wordbody.PICTURE_LINE.sub(take, str(s.get("content") or ""))
        if ids:
            figures = [*(f for f in s.get("figures") or [] if isinstance(f, str)), *dict.fromkeys(ids)]
            out.append({**s, "content": re.sub(r"\n{3,}", "\n\n", content).strip(), "figures": figures})
        else:
            out.append(s)
    return out, media


def _deck_theme(deck: dict, asked: str | None, request: str, title: str) -> tuple[str | None, str]:
    """(the theme name ``build`` takes, the base theme when an accent made a one-off theme, else ''). An accent
    colour is the base theme's palette with that accent (birds/canvas/tokens.resolve: contrast kept), registered
    under a one-off name for the time of the build (office.THEMES is read by name), then removed."""
    from birds.canvas import tokens
    from birds.harness import office as _office

    base = deck.get("theme") or asked
    if not deck.get("accent"):
        return base, ""
    base = base if base in tokens.PRESETS else _office.pick_theme(request + " " + title, None)
    name = f"{base}-{deck['accent']}-{time.monotonic_ns()}"
    _office.THEMES[name] = tokens.office_c(tokens.resolve({"base": base, "accent": "#" + deck["accent"]})[0])
    return name, base


def make_slides(args: dict, ctx) -> str:
    _no_rebuild(ctx, "make_slides")
    args, grounded = _ground("make_slides", args, ctx)
    if (sink := getattr(ctx.config, "canvas_sink", None)) is not None:  # a canvas turn (birds.canvas.turn)
        return sink("make_slides", args, ctx)
    _need("pptx", "python-pptx")
    from birds.harness.office import KEY_FIGURES, figure_bullets, missing_figures, plain
    from birds.harness.office_deck import build

    deck_note = ""
    if getattr(ctx, "agent_first", False):
        # the agent's deck is checked before it is built, its defects go back for a fix round (tools/deckcheck.py;
        # owner's report 11/12/2026: 3 slides, a « … » subtitle, two thin slides, shipped as they were)
        from birds.harness.tools import deckcheck

        try:
            args, deck_note = deckcheck.review(args, ctx, (getattr(ctx, "deck_options", None) or {}).get("total"))
        except ToolError:
            ctx.deck_options = None  # this call's look and count: the corrected call gives its own
            raise
    slides = [dict(s) for s in args["slides"]]
    # A small model drops figures the user gave ("CA 1,2 M€ (+8 %), marge 31 %") and then says they are in the
    # deck. Every figure of the request that is nowhere in the slides goes on a key-figures slide, first.
    missing = missing_figures(getattr(ctx, "request", "") or "", slides, args["title"])
    added = ""
    if missing:
        lang = getattr(ctx, "lang", "fr")
        slides.insert(0, {"title": KEY_FIGURES[lang if lang in KEY_FIGURES else "fr"],
                          "bullets": figure_bullets(ctx.request, missing)})
        added = f" A 'key figures' slide was added first with figures from the request that were missing: " \
                f"{', '.join(missing)}."
    lang = getattr(ctx, "lang", "fr") or "fr"
    topic = " ".join([args["title"]] + [str(s.get("title") or "") for s in slides])
    media = args.pop("_media", None)
    if media is None:
        media = file_media(ctx, topic)
    # the look and the exact number of slides the model asked for (agentfirst.take_extra; live 11/12/2026: « thème
    # bleu » refused by the schema, « 8 diapos » built as 11 with a cover, an agenda and a closing slide)
    deck, ctx.deck_options = dict(getattr(ctx, "deck_options", None) or {}), None
    options = _options(args, ctx)
    total = deck.get("total")
    if total:
        if len(slides) + 1 > total:
            raise ToolError(f"total is {total} but {len(slides)} slides were given: with the title slide the deck "
                            f"would have {len(slides) + 1}. Give {total - 1} slides (the title slide is made from "
                            "`title`), merging or dropping the least useful ones.")  # fmt: skip
        options.update(agenda=False, closing=False, fixed_total=total)  # nothing added beyond the number asked
    p = _new_path(ctx, args["title"], ".pptx")
    preview: dict = {}
    theme, custom = _deck_theme(deck, args.get("theme"), getattr(ctx, "request", "") or "", args["title"])
    try:
        out = build(p, args["title"], slides, args.get("subtitle") or "", lang, preview, media=media,
                    theme=theme, sources=args.get("sources") or read_sources(ctx),
                    request=getattr(ctx, "request", "") or "", options=options)  # fmt: skip
    finally:
        if custom:
            from birds.harness import office as _office

            _office.THEMES.pop(theme, None)
    if custom:
        out["theme"] = custom
        if isinstance(out.get("plan"), dict) and "theme" in out["plan"]:
            out["plan"]["theme"] = custom  # a later edit of the plan rebuilds with a theme that exists
        preview["theme"] = custom  # the preview names a theme the page knows (the base), with the accent's colours
    _show(ctx, preview)
    ctx.deck_built = True
    n = out["total"]
    titles = "; ".join(f"{i}. {plain(str(s.get('title') or ''))[:60]}" for i, s in enumerate(slides, 2))
    extra = f", {n - 1} in all after splitting and additions" if n - 1 != len(slides) else ""
    if total:
        extra += (f". The file holds exactly the {total} slides asked" if n == total else
                  f". The file holds {n} slides, not the {total} asked (" +
                  (", ".join(out["added"]) + " added" if out["added"] else "a long slide was split"
                   if n > total else "fewer slides were given") + "): say so")  # fmt: skip
    if deck.get("theme") or deck.get("accent"):
        extra += ". Look: theme " + str(custom or theme) + (f", accent {deck['accent']}" if deck.get("accent") else "")
    return _done(ctx, p, f"title slide + {len(slides)} slides{extra}") + (
        f"\nSlides: {titles}.{added}{_added_note(out['added'], media, lang)}\n"
        "Describe the deck from this list only: do not claim content that is not in it."
    ) + deck_note + grounded


def make_document(args: dict, ctx) -> str:
    _no_rebuild(ctx, "make_document")
    if getattr(ctx, "agent_first", False):
        from birds.harness.tools import deckcheck

        deckcheck.no_other_file(ctx, "make_document")  # a deck sent back for a fix is not swapped for a document
    args, grounded = _ground("make_document", args, ctx)
    if (sink := getattr(ctx.config, "canvas_sink", None)) is not None:  # a canvas turn (birds.canvas.turn)
        return sink("make_document", args, ctx)
    _need("docx", "python-docx")
    from birds.harness.office import build_docx

    lang = getattr(ctx, "lang", "fr") or "fr"
    topic = " ".join([args["title"]] + [str(s.get("heading") or "") for s in args["sections"]])
    media = args.pop("_media", None)
    if media is None:
        media = file_media(ctx, topic)
    # The document's own language (an English report asked in a French conversation): the takeaway Bird writes
    # under each chart is in it, never in the conversation's (audit 16/12/2026: « En North, Orders en tête »).
    from birds.harness import lang as _detect
    from birds.harness import office_media as _om

    written = _detect.guess((topic + "\n" + " ".join(str(s.get("content") or "") for s in args["sections"]
                                                     if isinstance(s, dict)))[:6000])
    if written and written != lang:
        _om.captions_in(media, written)
    # a picture of the conversation named in a section (« ![légende](figure-1.png) »): that section's figure
    sections, named = named_pictures(args["sections"], ctx)
    if named:
        from birds.harness.office_media import budget

        titles = {m.title for m in named}  # a photo sent with the message and named in a section: placed once
        media = budget([*named, *(m for m in media if not (m.kind == "user" and m.title in titles))])
        kept = {m.id for m in media}
        sections = [{**s, "figures": [f for f in s["figures"] if not f.startswith("f") or f in kept]}
                    if isinstance(s, dict) and "figures" in s else s for s in sections]
    p = _new_path(ctx, args["title"], ".docx")
    preview: dict = {}
    stats = build_docx(p, args["title"], sections, args.get("subtitle") or "", preview, media=media, review_body=True,
                       theme=args.get("theme"), sources=args.get("sources") or read_sources(ctx), lang=lang,
                       request=getattr(ctx, "request", "") or "", options=_options(args, ctx))  # fmt: skip
    _show(ctx, preview)
    if getattr(ctx, "doc_next", None):  # the agent's follow-ups for this document (docturn.take): its chips
        ctx.step_info = {**(ctx.step_info or {}), "next": ctx.doc_next}
        ctx.doc_next = None
    tables = f", {stats['tables']} table(s)" if stats["tables"] else ""
    figs = f", {stats['figures']} figure(s)" if stats.get("figures") else ""
    return _done(ctx, p, f"{len(args['sections'])} sections{tables}{figs}") + _added_note(
        stats.get("added", []), media, lang, document=True
    ) + grounded


# the person asked for a sheet to fill in themselves (« un modèle vide », « à remplir », « a blank template »): the
# one case where a sheet with no rows is the deliverable (a hint read on the request, never a trigger)
# (« modèle » alone is not one: « les métriques d'entraînement du modèle »)
_BLANK_ASK = re.compile(r"(?i)\b(?:vierges?|vides?|[àa]\s+(?:remplir|compl[ée]ter)|blank|empty|to\s+fill(?:\s+in)?|"
                        r"fill[\s-]in)\b")
EMPTY_SHEET = ("The sheet has no rows: never an empty spreadsheet. Write the rows from the content you know (one row "
               "per item, every column filled), or answer inline with a filled Markdown table if no spreadsheet "
               "file was asked for.")


def sheet_rows_empty(args: dict) -> bool:
    """No row with a value: a sheet of headers only (« tableau des métriques », live 04/12/2026: 0 ligne)."""
    rows = args.get("rows") if isinstance(args, dict) else None
    return not any(isinstance(r, list) and any(str(c if c is not None else "").strip() for c in r)
                   for r in (rows if isinstance(rows, list) else []))  # fmt: skip


HOLDER_SHEET = ("Every cell of the sheet is a placeholder (« à compléter », « TBD »): never a spreadsheet to fill in "
                "by the person. Write the real values from the results (search or read a page first if they are "
                "missing), and say plainly which value you could not find.")


def sheet_rows_placeholders(args: dict) -> bool:
    """At least two rows and no real value beyond the first column (« À compléter | à compléter »)."""
    from birds.harness.persist import _HOLDER_CELL

    rows = [r for r in (args.get("rows") if isinstance(args, dict) and isinstance(args.get("rows"), list) else [])
            if isinstance(r, list) and len(r) >= 2]  # fmt: skip
    return len(rows) >= 2 and all(all(_HOLDER_CELL.match(str(c if c is not None else "")) or not str(c or "").strip()
                                      for c in r[1:]) for r in rows)  # fmt: skip


def blank_sheet_asked(request: str) -> bool:
    return bool(_BLANK_ASK.search(request or ""))


# ---- agent vs Qwen Code (live 11/12/2026, J5 after 2): « =SUMIF(B2:B9,">0") » written in B9 and « =B10+B11 » in
# B11, then « totaux et solde calculés par des formules »: a formula that contains its own cell is refused with the
# rows' numbers, like Qwen Code's exact tool errors, so the model fixes the ranges instead of announcing them done
_REF = re.compile(r"(?<![A-Za-z0-9_!])\$?([A-Z]{1,3})\$?(\d{1,6})(?::\$?([A-Z]{1,3})\$?(\d{1,6}))?")


def _col_letter(j: int) -> str:
    out = ""
    j += 1
    while j:
        j, r = divmod(j - 1, 26)
        out = chr(65 + r) + out
    return out


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def circular_formulas(args: dict) -> str:
    """The fix to give when a formula cell refers to itself (row 1 is the header), or ''."""
    rows = args.get("rows") if isinstance(args, dict) and isinstance(args.get("rows"), list) else []
    bad = []
    for i, row in enumerate(r for r in rows if isinstance(r, list)):
        for j, v in enumerate(row):
            if not (isinstance(v, str) and v.startswith("=")):
                continue
            body = re.sub(r'"[^"]*"', "", v)  # « ">0" » is a criterion, never a cell
            for m in _REF.finditer(body):
                c1, r1 = _col_index(m.group(1)), int(m.group(2))
                c2, r2 = (_col_index(m.group(3)), int(m.group(4))) if m.group(3) else (c1, r1)
                if min(c1, c2) <= j <= max(c1, c2) and min(r1, r2) <= i + 2 <= max(r1, r2):
                    bad.append(f"{_col_letter(j)}{i + 2} {v} contains its own cell {_col_letter(j)}{i + 2}")
                    break
    if not bad:
        return ""
    names = [f"« {str(r[0])[:30]} » row {i + 2}" for i, r in enumerate(x for x in rows if isinstance(x, list))
             if r and str(r[0] if r[0] is not None else "").strip()][:40]  # fmt: skip
    return (f"No file made: {'; '.join(bad[:3])} (a circular reference: Excel shows 0 or an error). Row 1 is the "
            f"header: {', '.join(names)}. Fix the ranges and call make_sheet again.")


# ---- end agent vs Qwen Code


def make_sheet(args: dict, ctx) -> str:
    if getattr(ctx, "agent_first", False) and getattr(ctx, "docs_native", False):
        # one spreadsheet (owner 12/12/2026): where native Excel runs, a new table is make_excel, never this template
        raise ToolError("make_sheet is not available here: a new table or workbook is make_excel (native Excel "
                        "written as code). Call make_excel now with its script.")  # fmt: skip
    _no_rebuild(ctx, "make_sheet")
    if sheet_rows_empty(args) and not blank_sheet_asked(getattr(ctx, "request", "") or ""):
        # the harness refuses the empty deliverable; the model retries with its rows or a Markdown table
        raise ToolError(EMPTY_SHEET)
    if sheet_rows_placeholders(args) and not blank_sheet_asked(getattr(ctx, "request", "") or ""):
        raise ToolError(HOLDER_SHEET)
    if circle := circular_formulas(args):  # agent vs Qwen Code: a total that counts itself is no total
        raise ToolError(circle)
    if (sink := getattr(ctx.config, "canvas_sink", None)) is not None:  # a canvas turn (birds.canvas.turn)
        return sink("make_sheet", args, ctx)
    _need("openpyxl", "openpyxl")
    from birds.harness.office import build_xlsx

    p = _new_path(ctx, args["title"], ".xlsx")
    preview: dict = {}
    stats = build_xlsx(p, args["title"], args["columns"], args["rows"], preview, getattr(ctx, "lang", "fr") or "fr")
    # ---- one spreadsheet (workbook/made.py, owner 12/12/2026): the file read back by Bird, column by column (a
    # « Variation » named and left empty in its 12 rows was delivered as « prêt »); the exact defect goes back once
    from birds.harness.workbook import made

    defects = [] if blank_sheet_asked(getattr(ctx, "request", "") or "") else made.check_file(p)
    if defects and not getattr(ctx, "sheet_checked", False):
        try:
            ctx.sheet_checked = True
        except AttributeError:
            pass
        p.unlink(missing_ok=True)
        raise ToolError("No file made: Bird read the sheet back and found:\n- " + "\n- ".join(made.model_text(defects))
                        + "\nFix the rows and call make_sheet again now with every column filled.")  # fmt: skip
    _show(ctx, preview)
    card = made.deliver(ctx, p, tool="make_sheet", defects=defects, title=str(args["title"]))
    if card is not None and card.get("sample"):
        made.note_sample(p, getattr(ctx, "lang", "fr") or "fr")
    # ---- end one spreadsheet
    extra = f", {stats['formulas']} formula(s)" if stats["formulas"] else ""
    if stats["blocked_formulas"]:
        extra += f", {stats['blocked_formulas']} formula(s) reaching outside the file written as text"
    # ---- agent vs Qwen Code (live 11/12/2026, J5): the result says what is NOT in the file, so the answer cannot
    # claim totals « calculés par des formules » over a sheet of plain values
    if not stats["formulas"] and getattr(ctx, "agent_first", False):
        extra += ", no formula: values only, nothing is computed in the file"
    # ---- end agent vs Qwen Code
    out = _done(ctx, p, f"{len(args['columns'])} columns, {len(args['rows'])} rows{extra}")
    if card is not None:  # one spreadsheet: shown in Bird's Classeur, not as a download card
        out = out.replace("shown to the user as a download card", "opened for the person in Bird's spreadsheet "
                          "(the Classeur, with its download)")  # fmt: skip
        if card.get("sample"):
            out += ("\nBird labelled the figures « Valeurs d'exemple » on the card and in the file (they come from no "
                    "source): say they are example values to replace.")  # fmt: skip
    if defects:
        out += ("\nStill wrong in the file, said on its card: " + "; ".join(made.model_text(defects)) + ". Say "
                "plainly in your answer what is missing; never call the sheet ready or complete.")  # fmt: skip
    return out
