"""Live Word / Excel documents through the real web stack, rendered page by page (docs/measures/documents-native-2026-12-11.md).

    source env.sh   # the live endpoint (BIRD_MODEL_35B_FAST_*, BIRD_MODEL_EVAL...)
    .venv/bin/python scripts/docs_native_live.py --label before --shots docs/screenshots/documents-before-2026-12-11
    .venv/bin/python scripts/docs_native_live.py --render out/docs-native/before --shots docs/screenshots/...

Each case of ``evals/docs_native/cases.json`` is ONE new-document request posted to ``/api/chat`` of an app built from
the environment, as the page sends it (scripts/documents_journeys.py: ``Page``, ``run_turn``, a local Bird Runner).
The file the person would hold (the answer's .docx / .xlsx / .pdf, else the canvas export) is saved, then rendered by
LibreOffice headless (-> pdf -> one PNG per page, 1240 px wide) so that a person LOOKS at it; a workbook is also
recalculated by LibreOffice (its formulas' errors counted). ``doc_facts`` / ``book_facts`` read the file back with
python-docx / openpyxl. Nothing is judged by this script: the rubric is scored in the measures page from the PNGs.
``--follow`` adds the case's second turn (« ajoute une section », « ajoute un onglet »…) on the same conversation.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
CASES = ROOT / "evals/docs_native/cases.json"
MAX_PAGES = 12
PLACEHOLDER = re.compile(r"(?i)\[[^\]]{1,40}\]|\b(?:à compléter|à préciser|à définir|xxx+|lorem ipsum|tbd)\b|_{4,}|…{2,}")


def doc_facts(data: bytes) -> dict:
    """A .docx read back: headings by level, styles, tables, pictures and charts, header / footer, page and TOC
    fields, fonts and sizes, placeholders."""
    from docx import Document

    d = Document(io.BytesIO(data))
    body = d.element.body
    xml = body.xml
    heads: dict[str, int] = {}
    styles: dict[str, int] = {}
    words = paras = lists = 0
    sizes, fonts = set(), set()
    holders = []
    for p in d.paragraphs:
        t = p.text.strip()
        name = p.style.name if p.style is not None else ""
        if not t:
            continue
        paras += 1
        words += len(t.split())
        styles[name] = styles.get(name, 0) + 1
        if re.match(r"(?i)(heading|titre)\s*\d", name):
            lvl = re.sub(r"\D", "", name)[:1]
            heads[lvl] = heads.get(lvl, 0) + 1
        if "List" in name or "Liste" in name or p._p.pPr is not None and p._p.pPr.numPr is not None:
            lists += 1
        for r in p.runs:
            if r.font.size:
                sizes.add(r.font.size.pt)
            if r.font.name:
                fonts.add(r.font.name)
        holders += PLACEHOLDER.findall(t)
    tables = []
    for t in d.tables:
        tables.append([len(t.rows), len(t.columns)])
        for row in t.rows:
            for c in row.cells:
                words += len(c.text.split())
                holders += PLACEHOLDER.findall(c.text)
    rels = [r.reltype.rsplit("/", 1)[-1] for r in d.part.rels.values()]
    hdr = " ".join(p.text for s in d.sections for p in s.header.paragraphs).strip()
    ftr_xml = " ".join(s.footer._element.xml for s in d.sections if s.footer is not None)
    ftr = " ".join(p.text for s in d.sections for p in s.footer.paragraphs).strip()
    return {"paragraphs": paras, "words": words, "headings": heads, "styles": styles, "list_paragraphs": lists,
            "tables": tables, "pictures": rels.count("image"), "charts": rels.count("chart"),
            "sections": len(d.sections), "header": hdr[:120], "footer": ftr[:120],
            "page_field": bool(re.search(r"\bPAGE\b", ftr_xml)), "toc_field": "TOC \\" in xml or " TOC " in xml,
            "page_breaks": xml.count('w:type="page"'), "font_sizes": sorted(sizes), "fonts": sorted(fonts),
            "placeholders": holders[:20], "n_placeholders": len(holders)}  # fmt: skip


def book_facts(data: bytes, recalc: bytes | None) -> dict:
    """A .xlsx read back: per sheet, its size, formulas, Excel tables, charts, conditional formats, frozen panes,
    number formats; the workbook's defined names; after LibreOffice's recalculation, the cells in error."""
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data))
    sheets = []
    for ws in wb.worksheets:
        formulas = numbers = texts = 0
        fmts = set()
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if v is None:
                    continue
                if isinstance(v, str) and v.startswith("="):
                    formulas += 1
                elif isinstance(v, (int, float)):
                    numbers += 1
                else:
                    texts += 1
                if c.number_format and c.number_format != "General":
                    fmts.add(c.number_format)
        sheets.append({"name": ws.title, "rows": ws.max_row, "cols": ws.max_column, "formulas": formulas,
                       "numbers": numbers, "texts": texts, "tables": list(ws.tables.keys()),
                       "charts": len(getattr(ws, "_charts", [])), "cond_formats": len(ws.conditional_formatting),
                       "freeze": str(ws.freeze_panes or ""), "validations": len(ws.data_validations.dataValidation),
                       "number_formats": sorted(fmts)[:8], "merged": len(ws.merged_cells.ranges)})  # fmt: skip
    errors = []
    if recalc:
        rb = openpyxl.load_workbook(io.BytesIO(recalc), data_only=True)
        for ws in rb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and re.fullmatch(r"#(?:REF!|DIV/0!|NAME\?|VALUE!|N/A|NUM!|NULL!)",
                                                                  c.value):  # fmt: skip
                        errors.append(f"{ws.title}!{c.coordinate} {c.value}")
    return {"sheets": sheets, "defined_names": list(wb.defined_names.keys()), "errors_after_recalc": errors[:20],
            "n_errors": len(errors)}  # fmt: skip


def lo(args: list[str], tmp: str) -> None:
    """LibreOffice headless with Bird's render profile in French (docrender._profile): « 131 500 € », as the chat."""
    from birds.harness.docrender import _profile

    user = Path(tmp) / "lo" / "user"
    user.mkdir(parents=True, exist_ok=True)
    (user / "registrymodifications.xcu").write_text(_profile("fr"), encoding="utf-8")
    subprocess.run(["soffice", "--headless", "--norestore", f"-env:UserInstallation=file://{Path(tmp) / 'lo'}", *args],
                   env={**os.environ, "HOME": tmp}, check=True, capture_output=True, timeout=180)  # fmt: skip


def recalc(path: Path) -> bytes | None:
    """The workbook as LibreOffice recalculates it (openpyxl writes formulas without their values)."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            lo(["--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", tmp, str(path)], tmp)
            return (Path(tmp) / (path.stem + ".xlsx")).read_bytes()
        except (subprocess.SubprocessError, OSError):
            return None


def render(path: Path, shots: Path, tag: str) -> tuple[list[str], int]:
    """LibreOffice headless: file -> pdf -> PNG per page (pdftoppm, 1240 px wide, MAX_PAGES at most). Returns the PNG
    names and the PDF's page count."""
    shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        if path.suffix.lower() == ".pdf":
            pdf = path
        else:
            lo(["--convert-to", "pdf", "--outdir", tmp, str(path)], tmp)
            pdf = Path(tmp) / (path.stem + ".pdf")
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        pages = int((re.search(r"Pages:\s+(\d+)", info) or [0, 0])[1])
        subprocess.run(["pdftoppm", "-png", "-r", "110", "-l", str(MAX_PAGES), str(pdf), str(Path(tmp) / tag)],
                       check=True, timeout=180)  # fmt: skip
        names = []
        for i, p in enumerate(sorted(Path(tmp).glob(f"{tag}-*.png")), 1):
            name = f"{tag}-{i:02d}.png"
            shutil.copy(p, shots / name)
            names.append(name)
        return names, pages


def contact(shots: Path, tag: str, names: list[str]) -> str:
    """Every page on one sheet (ImageMagick montage), to look at the whole document at once."""
    if not names or not shutil.which("montage"):
        return ""
    sheet = f"{tag}-all.png"
    subprocess.run(["montage", *[str(shots / n) for n in names], "-tile", "4x", "-geometry", "420x594+8+8",
                    "-background", "#888888", str(shots / sheet)], check=True, timeout=120)  # fmt: skip
    return sheet


def look(path: Path, shots: Path, tag: str) -> dict:
    ext = path.suffix.lower().lstrip(".")
    data = path.read_bytes()
    row: dict = {"file": path.name}
    if ext == "docx":
        row["doc"] = doc_facts(data)
    elif ext == "xlsx":
        row["book"] = book_facts(data, recalc(path))
    try:
        names, pages = render(path, shots, tag)
        row.update(shots=names, pages=pages, sheet=contact(shots, tag, names))
    except (subprocess.SubprocessError, OSError) as e:
        row["render_error"] = repr(e)[:200]
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", default="before")
    ap.add_argument("--out", default="out/docs-native")
    ap.add_argument("--shots", default="docs/screenshots/documents-before-2026-12-11")
    ap.add_argument("--only", default="")
    ap.add_argument("--follow", action="store_true", help="also the case's follow-up turn (its « follow » ask)")
    ap.add_argument("--render", default="", help="a folder of an earlier run: look at its files again (no model call)")
    a = ap.parse_args()
    shots = Path(a.shots)
    if a.render:
        for p in sorted(Path(a.render).glob("*-t[0-9].*")):
            if p.suffix.lower() in (".docx", ".xlsx", ".pdf"):
                row = look(p, shots, p.stem)
                print(p.name, json.dumps({k: v for k, v in row.items() if k != "shots"}, ensure_ascii=False)[:600])
        return 0
    import documents_journeys as dj

    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)
    # a world-readable temporary folder: the runner's sandbox user must reach it and LibreOffice store there
    work = Path(tempfile.mkdtemp(prefix="bird-docs-runner-"))
    work.chmod(0o755)
    proc, url, token = dj.start_runner(work)
    os.environ.update({"BIRD_RUNNER_URL": url, "BIRD_RUNNER_TOKEN": token})
    # one shared slot (as documents_journeys --shared-slot): a queued side call does not hand the turn to the fallback
    from birds.harness import guard as _guard
    from birds.harness import models as _models
    from birds.harness import reflexion as _reflexion
    from birds.harness import selfcheck as _selfcheck

    _models.FALLBACK_KINDS = _models.FALLBACK_KINDS - {"timeout"}
    _reflexion.decide.__kwdefaults__["budget"] = 30.0
    _selfcheck.BUDGET_S = 40.0
    _log = _guard.Audit.log

    def log(self, event, _orig=_log, **kw):
        if event == "run":
            dj.RUNS.seen.append(dict(kw))
        return _orig(self, event, **kw)

    _guard.Audit.log = log
    seen: list[list[dict]] = []
    _events = dj.events_of

    def events_of(text, _orig=_events):  # the answer's files, PDF included (run_turn keeps only office files)
        evs = _orig(text)
        seen.append(evs)
        return evs

    dj.events_of = events_of
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    only = {x for x in a.only.split(",") if x}
    cases = json.loads(CASES.read_text("utf-8"))["cases"]
    report = {"label": a.label, "model": os.environ.get("BIRD_MODEL_EVAL"), "docs": []}
    try:
        with TestClient(create_app_from_env()) as client:
            for case in cases:
                if only and case["id"] not in only:
                    continue
                page = dj.Page({"id": case["id"]})
                turns = [case["ask"]] + ([case["follow"]] if a.follow and case.get("follow") else [])
                for n, ask in enumerate(turns, 1):
                    tag = f"{case['id']}-t{n}"
                    seen.clear()
                    try:
                        row = dj.run_turn(client, page, {"ask": ask}, out, tag)
                    except Exception as e:  # noqa: BLE001 - a crash is a result
                        row = {"ask": ask, "crash": repr(e)[:400]}
                    ans = next((e for evs in seen for e in evs if e.get("type") == "answer"), {})
                    for f in ans.get("files") or []:
                        if f.get("data") and str(f.get("name", "")).lower().endswith(".pdf"):
                            (out / f"{tag}.pdf").write_bytes(base64.b64decode(f["data"]))
                    previews = [f.get("preview") for f in ans.get("files") or [] if isinstance(f.get("preview"), dict)]
                    row["preview"] = [{"kind": p.get("kind"), "v": p.get("v"), "pages": len(p.get("pages") or []),
                                       "rendered": p.get("rendered")} for p in previews]  # fmt: skip
                    row.pop("facts", None)
                    files = sorted(p for p in out.glob(f"{tag}.*") if p.suffix in (".docx", ".xlsx", ".pdf"))
                    row["looked"] = [look(p, shots, f"{tag}{'-pdf' if p.suffix == '.pdf' else ''}") for p in files]
                    report["docs"].append({"id": case["id"], "turn": n, **row})
                    print(tag, row.get("seconds"), "s steps", [s for s, _ in row.get("steps") or []], "files",
                          row.get("files"), row.get("error") or row.get("crash") or "", flush=True)  # fmt: skip
    finally:
        proc.kill()
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("->", out / "report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
