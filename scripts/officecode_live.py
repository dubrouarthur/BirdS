"""Live measure on Bird 35B of « documents are code » (birds/canvas/officecode.py), before / after, on four fixed asks
the owner named: a deck with shapes and a diagram, a report with a table and a chart, a budget sheet with formulas,
and editing an attached .docx.

« before »: the same ask sent as one chat request to an app built from the environment (the server's own pipeline
today: the office tools and the canvas DSL; the attached .docx is sent as an attachment), the delivered file taken
from the answer. « after »: the model writes the file's Python source, checked and run on a Bird Runner started here
on a local port (deploy/runner/runner.py, the service the image runs), the file validated, an error sent back once.
Counted on the real files, nothing judged by hand: opens, LibreOffice pages, slides, drawn shapes / arrows /
connectors, native charts, pictures, tables, formulas, and for the edit: asked changes present, the rest and its
formatting kept. ``--out`` keeps the files, their scripts and PDF renders to look at.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=adubrou/bird-35b-v3-full BIRD_API_KEY=… BIRD_SERVED_MODEL=bird-35b \\
        .venv/bin/python scripts/officecode_live.py --arm after --json docs/measures/officecode-live-after.json
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

CASES = [
    {"id": "deck-schema", "kind": "deck",
     "ask": "Fais une présentation PowerPoint de 5 diapositives sur le cycle de l'eau, avec une diapositive schéma : "
            "quatre formes reliées par des flèches (évaporation, condensation, précipitations, ruissellement)."},
    {"id": "report-chart", "kind": "doc",
     "ask": "Rédige un rapport Word d'activité 2025 pour une association de quartier : 120 adhérents, 3 ateliers, "
            "budget 18 000 €. Mets un tableau des ateliers (couture 40 inscrits, cuisine 50, informatique 30) et un "
            "graphique des inscrits par atelier."},
    {"id": "budget-formulas", "kind": "sheet",
     "ask": "Fais un tableur Excel de budget mensuel : revenus 2 100 € ; loyer 950, courses 400, transport 80, "
            "loisirs 120, épargne 200. Total des dépenses, reste à vivre et pourcentage de chaque poste, en formules."},
    {"id": "edit-docx", "kind": "doc", "attached": True,
     "ask": "Dans le fichier joint, remplace « progresse » par « double », ajoute une ligne « 2026 / 5 M€ » au "
            "tableau et mets la phrase de conclusion en italique."},
]  # fmt: skip


def attached_docx() -> bytes:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.add_heading("Rapport annuel 2025", 1)
    r = d.add_paragraph().add_run("Le chiffre d'affaires progresse nettement.")
    r.bold, r.font.size = True, Pt(13)
    d.add_paragraph("Deux nouveaux clients", style="List Bullet")
    d.add_paragraph("Conclusion : une année solide.")
    t = d.add_table(rows=2, cols=2, style="Table Grid")
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Année", "CA", "2025", "4,2 M€"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def counts(kind: str, data: bytes) -> dict:
    """What the file holds, read with its own library."""
    if kind == "deck":
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        prs = Presentation(io.BytesIO(data))
        c = {"slides": len(prs.slides), "shapes": 0, "arrows": 0, "connectors": 0, "charts": 0, "pictures": 0,
             "tables": 0, "notes": 0}  # fmt: skip

        def walk(shapes):
            for sh in shapes:
                t = sh.shape_type
                if t == MSO_SHAPE_TYPE.GROUP:
                    walk(sh.shapes)
                elif t == MSO_SHAPE_TYPE.AUTO_SHAPE:
                    c["shapes"] += 1
                    try:
                        c["arrows"] += "ARROW" in str(sh.auto_shape_type)
                    except (ValueError, NotImplementedError):
                        pass
                elif getattr(sh, "is_connector", False) or t == MSO_SHAPE_TYPE.LINE:
                    c["connectors"] += 1
                elif getattr(sh, "has_chart", False) and sh.has_chart:
                    c["charts"] += 1
                elif t == MSO_SHAPE_TYPE.PICTURE:
                    c["pictures"] += 1
                elif getattr(sh, "has_table", False) and sh.has_table:
                    c["tables"] += 1

        for s in prs.slides:
            walk(s.shapes)
            c["notes"] += bool(s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())
        return c
    if kind == "doc":
        from docx import Document

        d = Document(io.BytesIO(data))
        return {"headings": sum(p.style.name.startswith(("Heading", "Title")) for p in d.paragraphs),
                "paragraphs": sum(bool(p.text.strip()) for p in d.paragraphs), "tables": len(d.tables),
                "pictures": len(d.inline_shapes),
                "charts": sum(n.startswith("word/charts/") for n in _names(data))}  # fmt: skip
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data))
    f = sum(isinstance(c.value, str) and c.value.startswith("=") for ws in wb for row in ws.iter_rows() for c in row)
    return {"sheets": len(wb.worksheets), "formulas": f, "charts": sum(len(ws._charts) for ws in wb),
            "number_formats": sum(c.number_format != "General" for ws in wb for row in ws.iter_rows() for c in row)}


def _names(data: bytes) -> list[str]:
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.namelist()


def edit_checks(data: bytes) -> dict:
    from docx import Document

    d = Document(io.BytesIO(data))
    text = "\n".join(p.text for p in d.paragraphs)
    p2 = next((p for p in d.paragraphs if "chiffre d'affaires" in p.text), None)
    concl = next((p for p in d.paragraphs if p.text.startswith("Conclusion")), None)
    rows = [[c.text for c in r.cells] for t in d.tables for r in t.rows]
    return {"double": "double" in text and "progresse" not in text,
            "row_2026": any("2026" in r[0] and "5" in "".join(r[1:]) for r in rows if r),
            "conclusion_italic": bool(concl and concl.runs and all(r.italic for r in concl.runs if r.text.strip())),
            "bold_13pt_kept": bool(p2 and p2.runs and p2.runs[0].bold and p2.runs[0].font.size
                                   and p2.runs[0].font.size.pt == 13),
            "heading_kept": any(p.style.name == "Heading 1" and p.text == "Rapport annuel 2025" for p in d.paragraphs),
            "bullet_kept": any(p.style.name == "List Bullet" for p in d.paragraphs),
            "table_style_kept": bool(d.tables) and d.tables[0].style is not None
            and d.tables[0].style.name == "Table Grid"}  # fmt: skip


def pdf_pages(path: Path, out: Path) -> int:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return -1
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([soffice, f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "pdf",
                        "--outdir", str(out), str(path)], capture_output=True, timeout=180)  # fmt: skip
    pdf = out / (path.stem + ".pdf")
    if not pdf.exists():
        return 0
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", "50", "-png", str(pdf), str(out / path.stem)], capture_output=True,
                       timeout=120)  # fmt: skip
    from pypdf import PdfReader

    return len(PdfReader(str(pdf)).pages)


def start_runner(work: Path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = base64.urlsafe_b64encode(os.urandom(24)).decode()
    env = {"PATH": os.environ.get("PATH", ""), "RUNNER_TOKEN": token, "RUNNER_WORK": str(work), "PORT": str(port)}
    p = subprocess.Popen([sys.executable, "-I", str(ROOT / "deploy/runner/runner.py")], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    import httpx

    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/healthz", timeout=1).status_code == 200:
                return p, url, token
        except httpx.HTTPError:
            time.sleep(0.1)
    p.kill()
    raise SystemExit("the runner did not start")


def model_call(max_tokens: int = 6000):
    import httpx

    from birds.harness import models
    from birds.harness.template import TemplateTokenizer

    m = models.spec("bird-35b")
    tok = models.tokenizer_for(TemplateTokenizer(), m, own=models.template_of(m))
    base = os.environ["BIRD_BASE_URL"].rstrip("/")
    key = os.environ.get("BIRD_API_KEY", "")

    def ask(system: str, user: str) -> str:
        prompt = tok.apply_chat_template([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                         tokenize=False, add_generation_prompt=True, **dict(m.thinking_off))  # fmt: skip
        body = {"model": os.environ.get("BIRD_MODEL", "adubrou/bird-35b-v3-full"), "prompt": prompt,
                "max_tokens": max_tokens, "temperature": 0.2, "stop": ["<|im_end|>"]}  # fmt: skip
        r = httpx.post(base + "/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=300)
        r.raise_for_status()
        return r.json()["choices"][0]["text"]

    return ask


def before(case: dict, post) -> tuple[bytes | None, dict]:
    body = {"messages": [{"role": "user", "content": case["ask"]}], "lang": "fr"}
    if case.get("attached"):
        body["attachments"] = [{"name": "rapport.docx", "encoding": "base64",
                                "content": base64.b64encode(attached_docx()).decode(), "fresh": True}]  # fmt: skip
    t0, files, tools, canvas = time.monotonic(), [], [], False
    for e, _ in post(body):
        if e.get("type") == "step" and e.get("status") == "done":
            tools.append(e.get("tool"))
        if e.get("type") == "canvas" and e.get("phase") == "final":
            canvas = True
        if e.get("type") == "answer":
            files = e.get("files") or []
    ext = {"deck": ".pptx", "doc": ".docx", "sheet": ".xlsx"}[case["kind"]]
    f = next((f for f in files if f.get("name", "").endswith(ext) and f.get("data")), None)
    info = {"seconds": round(time.monotonic() - t0, 1), "tools": tools, "canvas": canvas,
            "files": [f.get("name") for f in files]}  # fmt: skip
    return (base64.b64decode(f["data"]) if f else None), info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=("before", "after"), required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_SERVED_MODEL=bird-35b): this script measures the real model")
        return 2
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    from birds.canvas import officecode
    from birds.harness.config import Config

    out = Path(args.out or tempfile.mkdtemp(prefix=f"officecode-{args.arm}-"))
    out.mkdir(parents=True, exist_ok=True)
    rows, proc = [], None
    if args.arm == "after":
        proc, url, token = start_runner(out / "runner-work")
        cfg = Config(workspace=out / "ws", audit_file=None, runner_url=url, runner_token=token)
        ask = model_call()
    else:
        from scripts.progressive_eval import app_post

        post = app_post()
    try:
        for case in CASES:
            if args.only and case["id"] not in args.only.split(","):
                continue
            row = {"id": case["id"], "arm": args.arm}
            if args.arm == "after":
                made = officecode.make(cfg, ask, case["ask"], case["kind"], "fr",
                                       attached=attached_docx() if case.get("attached") else None,
                                       session=case["id"])  # fmt: skip
                data = made.data
                row.update(seconds=made.seconds, attempts=made.attempts, errors=made.errors, code_lines=len(
                    made.code.splitlines()))  # fmt: skip
                (out / f"{case['id']}.py").write_text(made.code, "utf-8")
            else:
                data, info = before(case, post)
                row.update(info)
            ext = officecode.EXT[case["kind"]]
            row["opens"] = bool(data) and not officecode.validate(data, case["kind"])
            if row["opens"]:
                path = out / f"{case['id']}.{ext}"
                path.write_bytes(data)
                row["counts"] = counts(case["kind"], data)
                row["pdf_pages"] = pdf_pages(path, out)
                if case.get("attached"):
                    row["edit"] = edit_checks(data)
            print(json.dumps(row, ensure_ascii=False)[:600], flush=True)
            rows.append(row)
    finally:
        if proc:
            proc.kill()
    summary = {"arm": args.arm, "cases": len(rows), "opens": sum(r["opens"] for r in rows),
               "seconds_mean": round(sum(r.get("seconds", 0) for r in rows) / max(1, len(rows)), 1)}  # fmt: skip
    for k in ("shapes", "arrows", "connectors", "charts", "pictures", "tables", "formulas", "slides"):
        summary[k] = sum(r.get("counts", {}).get(k, 0) for r in rows)
    edit = next((r.get("edit") for r in rows if r.get("edit")), None)
    if edit:
        summary["edit_checks"] = f"{sum(edit.values())}/{len(edit)}"
    if args.arm == "after":
        summary["self_healed"] = sum(1 for r in rows if r.get("attempts") == 2 and r["opens"])
    print(json.dumps(summary, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
                                   "utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
