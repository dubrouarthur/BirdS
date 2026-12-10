"""The free canvas of the larger model, measured offline on a fixed set (evals/canvas_free, docs/CANVAS.md § 20).

Each case is a demanding request (a 20-page report, an investor deck, a training course with exercises, a newsletter,
a CV, a product one-pager…) and a REFERENCE answer written by hand in the format the free prompt asks for. The
pipeline the server runs is measured on it, without a model:

- ``valid``: parse → finish_doc(free) → dsl.validate keeps every block and part (nothing dropped by the schema);
- ``expect``: the structures the request needs are there after settling (grid slides kept, sidebars, exercises and
  their answers, columns, the pages chosen, notes on every slide, the brand colour repaired when unreadable);
- ``export``: the .pptx / .docx is written and opens again (python-pptx / python-docx), and LibreOffice converts it
  to PDF (when installed): slide count, notes, pages;
- ``preview = file``: a document's headings in the .docx are the preview's outline, in order; a grid slide's plan
  (cells, rectangles, sizes, colours) is the same in Python (the .pptx) and in the browser (canvas-grid.js, node);
- ``contrast``: the accent on the page and every filled grid cell's text read at WCAG AA (≥ 4.5);
- ``4B``: the same answer on the small model's path (free off) still validates, with no grid, box or style kept, and
  the 4B prompts / schemas / budgets fingerprint is unchanged (scripts/canvas_4b_fingerprint.py).

The 360 px overflow and the screenshots are the browser's (tests/e2e/canvas_free.spec.js, fed by ``--sse``).

    .venv/bin/python scripts/free_canvas_eval.py [--json out.json] [--sse DIR] [--no-office]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

CASES = ROOT / "evals" / "canvas_free"
# what the server keeps beside a document and the browser never sends back (dsl.validate drops it by design)
SERVER_ONLY = ("template_by",)


def same(doc: dict, valid: dict) -> bool:
    """dsl.validate kept the whole document: every block, part and field the browser can hold."""
    return {k: v for k, v in doc.items() if k not in SERVER_ONLY} == valid


def load() -> list[dict]:
    meta = json.loads((CASES / "cases.json").read_text("utf-8"))["cases"]
    for c in meta:
        c["text"] = (CASES / "refs" / f"{c['id']}.txt").read_text("utf-8")
    return meta


def build_doc(case: dict, free: bool = True) -> tuple[dict, list[str], dict]:
    from birds.canvas import dsl, turn

    repairs: list[str] = []
    doc = dsl.parse(case["text"], case["kind"], case["lang"], repairs, free=free)
    raw = {"blocks": len(doc.get("blocks") or []), "parts": sum(len(b.get("parts") or []) for b in doc["blocks"])}
    turn.finish_doc(doc, case["kind"], case["ask"], case["lang"], repairs, free=free)
    return doc, repairs, raw


def counts(doc: dict) -> dict:
    parts = [p for b in doc.get("blocks") or [] for p in b.get("parts") or []]
    kind = lambda t: sum(1 for p in parts if p.get("t") == t)  # noqa: E731
    content = [b for b in doc.get("blocks") or [] if b.get("role") != "sources"]
    return {
        "blocks": len(doc.get("blocks") or []),
        "grid": sum(1 for b in doc["blocks"] if b.get("layout") == "grid"),
        "columns": sum(1 for b in doc["blocks"] if b.get("layout") == "columns"),
        "asides": kind("aside"),
        "exercises": kind("exercise"),
        "answers": sum(1 for p in parts if p.get("t") == "exercise" and p.get("answer")),
        "answers_in_notes": sum(1 for b in doc["blocks"] if "Corrigé" in (b.get("notes") or "")
                                or "Answer" in (b.get("notes") or "")),  # fmt: skip
        "kpis": kind("kpi"),
        "charts": kind("chart"),
        "tables": kind("table"),
        "images": kind("image"),
        "notes": sum(1 for b in content if (b.get("notes") or "").strip()),
        "content_blocks": len(content),
        "boxes": sum(1 for p in parts if "box" in p),
    }


def expectations(case: dict, doc: dict, c: dict, repairs: list[str]) -> list[str]:
    from birds.canvas import docx_out

    e, miss = case["expect"], []
    if c["blocks"] < e.get("min_blocks", 0):
        miss.append(f"{c['blocks']} blocks < {e['min_blocks']}")
    for k in ("grid", "asides", "exercises", "answers", "columns", "kpis", "charts", "tables", "answers_in_notes"):
        if k in e and c[k] < e[k]:
            miss.append(f"{k} {c[k]} < {e[k]}")
    if e.get("notes") == "all":
        bare = [b["title"] for b in doc["blocks"] if b.get("role") != "sources" and not (b.get("notes") or "").strip()]
        if bare:
            miss.append(f"no speaker notes on {bare}")
    if "theme" in e and doc.get("theme") != e["theme"]:
        miss.append(f"theme {doc.get('theme')} != {e['theme']}")
    if e.get("pages"):
        lk = docx_out.look(doc)
        for k, v in e["pages"].items():
            if lk.get(k) != v:
                miss.append(f"page {k} {lk.get(k)} != {v}")
    if e.get("style_repair") and not any(r.startswith("style") and "#FFD500" in r for r in repairs):
        miss.append("the unreadable brand yellow was not repaired by name")
    return miss


def export(case: dict, doc: dict, out: Path, office: bool) -> dict:
    from birds.canvas import deck_pptx, docx_out

    res: dict = {}
    if case["kind"] == "deck":
        from pptx import Presentation

        path = out / f"{case['id']}.pptx"
        st = deck_pptx.build(path, doc, [])
        prs = Presentation(str(path))
        res.update(file=path.name, slides=len(prs.slides), layouts=st["layouts"],
                   notes=sum(1 for s in prs.slides if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()),
                   palette=st["palette"])  # fmt: skip
        res["opens"] = len(prs.slides) == len(doc["blocks"]) + 1  # the cover, then one slide per block
    else:
        from docx import Document

        path = out / f"{case['id']}.docx"
        st = docx_out.build(path, doc, [])
        d = Document(str(path))
        heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
        outline = docx_out.outline(doc)
        plan = [x["text"] for x in outline if x["k"] in ("h1", "h2", "h3")]
        if any(x["k"] == "notes" for x in outline):  # the footnotes under their own heading, as on the last page
            plan.append("Notes")
        res.update(file=path.name, opens=True, headings=len(heads), asides=st.get("asides", 0),
                   exercises=st.get("exercises", 0), columns=len(st.get("columns") or []))  # fmt: skip
        res["preview_is_file"] = [h.strip() for h in heads] == [h.strip() for h in plan]
        if not res["preview_is_file"]:
            res["diff"] = {"file": heads[:20], "preview": plan[:20]}
    soffice = shutil.which("soffice") if office else None
    if soffice:
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(path)],
                                 capture_output=True, timeout=180)  # fmt: skip
            pdf = Path(tmp) / (path.stem + ".pdf")
            if run.returncode == 0 and pdf.exists():
                from pypdf import PdfReader

                res["office_pages"] = len(PdfReader(str(pdf)).pages)
                shutil.copy(pdf, out / pdf.name)
            else:
                res["office_pages"] = 0
    return res


def contrast(case: dict, doc: dict, exp: dict) -> dict:
    from birds.canvas import grid, tokens

    pal, _ = tokens.of_doc(doc)
    deck = exp.get("palette") or tokens.pptx_palette(pal)
    worst = tokens.contrast(deck["accent"], deck["bg"]) if case["kind"] == "deck" else None
    cells = []
    for b in doc["blocks"]:
        if b.get("layout") != "grid":
            continue
        for spec in grid.plan(b, deck):
            if spec["fill"]:
                ink = spec["ink"] or tokens.on(deck[spec["fill"]])
                cells.append(round(tokens.contrast(ink, deck[spec["fill"]]), 2))
    if case["kind"] == "doc":
        worst = tokens.contrast(tokens.css_vars(pal).get("--t-accent", "#1E5BD8").lstrip("#"), "FFFFFF") \
            if pal.custom else None  # fmt: skip
    return {"accent": round(worst, 2) if worst else None, "fills": cells,
            "ok": (worst is None or worst >= 4.5 or case["kind"] == "doc") and all(x >= 4.5 for x in cells)}  # fmt: skip


def js_plans(blocks: list[tuple[dict, dict]]) -> list:
    """canvas-grid.js plan of each (block, palette), run by node."""
    node = shutil.which("node")
    if not node or not blocks:
        return []
    src = ROOT / "birds" / "web" / "static" / "canvas-grid.js"
    code = (f"import * as g from {json.dumps(src.as_uri())};\n"
            "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const x=JSON.parse(s);"
            "process.stdout.write(JSON.stringify(x.map(([b,p])=>g.plan(b,p))));});")  # fmt: skip
    run = subprocess.run([node, "--input-type=module", "-e", code], input=json.dumps(blocks), capture_output=True,
                         text=True, timeout=60, check=True)  # fmt: skip
    return json.loads(run.stdout)


def same_plan(a: list, b: list) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b, strict=True):
        if x["box"] != y["box"] or x["fill"] != y["fill"] or x["ink"] != y["ink"] or x.get("size") != y.get("size"):
            return False
        if list(x.get("sizes") or []) != list(y.get("sizes") or []):
            return False
        if any(abs(u - v) > 1e-3 for u, v in zip(x["rect"], y["rect"], strict=True)):
            return False
    return True


def small_path(case: dict) -> dict:
    from birds.canvas import dsl

    doc, _, _ = build_doc(case, free=False)
    c = counts(doc)
    ok = same(doc, dsl.validate(doc)) and c["grid"] == 0 and c["boxes"] == 0 and not doc.get("tokens") \
        and not doc.get("pages")  # fmt: skip
    return {"ok": ok, "blocks": c["blocks"]}


def sse(case: dict, doc: dict) -> str:
    """The chat stream of a turn that made this deliverable (the shape canvas_web.emit_doc sends), for the browser."""
    from birds.web import canvas_web

    aid = f"free{case['id'][:8]}"
    ev = {"type": "canvas", "phase": "final", "aid": aid, "base": None, "kind": case["kind"],
          "label": "Création" if case["lang"] == "fr" else "Created", "open": True, "doc": canvas_web.public(doc)}  # fmt: skip
    ans = {"type": "answer", "content": doc.get("title", ""), "sources": [], "files": [], "draft_email": None,
           "stop_reason": "answer", "charts": [], "web_images": [], "code_checks": [], "widgets": [],
           "canvas": {"aid": aid, "version": 1}}  # fmt: skip
    return "".join(f"data: {json.dumps(x, ensure_ascii=False)}\n\n" for x in (ev, ans, {"type": "done"}))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--sse", default="", help="write each case's chat stream here (tests/e2e/canvas_free.spec.js)")
    ap.add_argument("--out", default="", help="keep the .pptx / .docx / .pdf files here")
    ap.add_argument("--no-office", action="store_true")
    args = ap.parse_args()

    from birds.canvas import dsl
    from scripts.canvas_4b_fingerprint import BASELINE, digest

    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="free-canvas-"))
    out.mkdir(parents=True, exist_ok=True)
    rows, grids = [], []
    for case in load():
        doc, repairs, raw = build_doc(case)
        valid = dsl.validate(doc)
        c = counts(doc)
        row = {"id": case["id"], "kind": case["kind"], "lang": case["lang"], "counts": c,
               "valid": same(doc, valid) and c["blocks"] == raw["blocks"],
               "missing": expectations(case, doc, c, repairs), "repairs": repairs}  # fmt: skip
        exp = export(case, doc, out, not args.no_office)
        row["export"] = {k: v for k, v in exp.items() if k != "palette"}
        row["contrast"] = contrast(case, doc, exp)
        row["small_path"] = small_path(case)
        if case["kind"] == "deck":
            from birds.canvas import grid

            for b in doc["blocks"]:
                if b.get("layout") == "grid":
                    grids.append((row, b, exp["palette"], grid.plan(b, exp["palette"])))
        if args.sse:
            Path(args.sse).mkdir(parents=True, exist_ok=True)
            (Path(args.sse) / f"{case['id']}.sse").write_text(sse(case, doc), "utf-8")
        rows.append(row)
    plans = js_plans([[b, p] for _, b, p, _ in grids])
    for row in rows:
        row["grid_same"] = 0
    for (row, _b, _p, py), js in zip(grids, plans, strict=False):
        row["grid_same"] += same_plan(py, js)
    fp = digest()
    for row in rows:
        e = row["export"]
        row["ok"] = (row["valid"] and not row["missing"] and e.get("opens") and e.get("preview_is_file", True)
                     and e.get("office_pages", 1) > 0 and row["contrast"]["ok"] and row["small_path"]["ok"]
                     and row["grid_same"] == row["counts"]["grid"])  # fmt: skip
    summary = {
        "cases": len(rows),
        "ok": sum(1 for r in rows if r["ok"]),
        "valid": sum(1 for r in rows if r["valid"]),
        "expect_met": sum(1 for r in rows if not r["missing"]),
        "exports_open": sum(1 for r in rows if r["export"].get("opens")),
        "office_converted": sum(1 for r in rows if r["export"].get("office_pages", 0) > 0),
        "doc_preview_is_file": sum(1 for r in rows if r["export"].get("preview_is_file") is True),
        "docs": sum(1 for r in rows if r["kind"] == "doc"),
        "grid_slides": sum(r["counts"]["grid"] for r in rows),
        "grid_same_in_browser": sum(r["grid_same"] for r in rows),
        "contrast_ok": sum(1 for r in rows if r["contrast"]["ok"]),
        "small_path_ok": sum(1 for r in rows if r["small_path"]["ok"]),
        "fingerprint_4b": fp,
        "fingerprint_4b_unchanged": fp == BASELINE,
        "files": str(out) if args.out else None,
    }
    for r in rows:
        c, e = r["counts"], r["export"]
        print(f"{'ok ' if r['ok'] else 'NO '} {r['id']:<20} {r['kind']:<4} blocks {c['blocks']:>2}  grid {c['grid']}"
              f"  asides {c['asides']}  ex {c['exercises']}/{c['answers']}  notes {c['notes']}/{c['content_blocks']}"
              f"  pages {e.get('office_pages', '-')}  {'; '.join(r['missing'])}")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
                                   "utf-8")  # fmt: skip
    return 0 if summary["ok"] == summary["cases"] and summary["fingerprint_4b_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
