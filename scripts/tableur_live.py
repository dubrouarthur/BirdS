"""One spreadsheet system, live (docs/measures/tableur-2026-12-12.md): the tables of ``evals/tableur/cases.json``.

    source env.sh   # the live endpoint (BIRD_MODEL_35B_FAST_*, BIRD_MODEL_EVAL...)
    .venv/bin/python scripts/tableur_live.py --label after [--only ventes-boutique] [--runs 3] [--follow]

Each run is ONE fresh conversation posted to ``/api/chat`` of an app built from the environment, with the body the
page sends (scripts/documents_journeys.py ``Page``: the files Bird delivered earlier come back as ``made``), and a
local Bird Runner of this tree (production has BIRD_RUNNER_URL set). ``--follow`` adds the case's next turns
(« ajoute une ligne Total », « fais-en un graphique ») on the same conversation.

Read per turn, from what the page receives: the tools called (steps), a canvas « Tableau » if any (the retired
mini-sheet), the Classeur card (``made``: file, version, « Valeurs d'exemple », what is still missing), the chips, the
answer, and the delivered .xlsx read back by Bird's own check (birds/harness/workbook/made.py: every named column
filled, every formula computed) and by openpyxl (rows, formulas, a total row, charts). Nothing is judged by a person
here: the table of the measures page is written from ``report.json``. The events are kept for the screenshots
(scripts/tableur_shots.js replays them in the real page, no model call).
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
CASES = ROOT / "evals/tableur/cases.json"
READY = re.compile(r"(?i)\b(?:prêt|prête|complet|complète|terminé|ready|complete|finished)\b")


def book_facts(data: bytes) -> dict:
    """The workbook as the person holds it: per sheet its size, formulas, a « Total » row, its charts; and Bird's
    own check (made.check: a named column empty, all zeros, a formula in error, one row under a total)."""
    import openpyxl

    from birds.harness.workbook import made

    wb = openpyxl.load_workbook(io.BytesIO(data))
    sheets = []
    for ws in wb.worksheets:
        cells = [c for r in ws.iter_rows() for c in r]
        formulas = [c for c in cells if isinstance(c.value, str) and c.value.startswith("=")]
        total = any(isinstance(c.value, str) and re.match(r"(?i)^\s*total", c.value) for c in cells if c.column <= 2)
        sheets.append({"name": ws.title, "dims": ws.dimensions, "rows": ws.max_row, "cols": ws.max_column,
                       "formulas": len(formulas), "total_row": total, "charts": len(getattr(ws, "_charts", []))})
    defects = made.check_bytes(data)
    return {"sheets": sheets, "defects": [{"code": d["code"], "where": d.get("ref") or d.get("where") or
                                           f"{d.get('sheet')}!{d.get('col')}"}
                                          for d in defects], "defect_text": made.model_text(defects)}


def run_turn(client, page, ask: str, out: Path, tag: str) -> dict:
    from documents_journeys import events_of

    body = page.body(ask)
    body["lang"] = page.case.get("lang", "fr")
    t0 = time.monotonic()
    r = client.post("/api/chat", json=body)
    secs = round(time.monotonic() - t0, 1)
    evs = events_of(r.text)
    ans = next((e for e in evs if e.get("type") == "answer"), {})
    content = str(ans.get("content") or "")
    widgets = [w for w in ans.get("widgets") or [] if isinstance(w, dict)]
    files = [f for f in ans.get("files") or [] if isinstance(f, dict) and f.get("data")]
    steps = [e for e in evs if e.get("type") == "step" and e.get("status") != "running"]
    canv = [e for e in evs if e.get("type") == "canvas" and (e.get("doc") or {}).get("kind")]
    card = next((w for w in widgets if w.get("type") == "workbook" and w.get("made")), None)
    row = {"ask": ask, "status": r.status_code, "seconds": secs,
           "tools": [[e.get("tool"), e.get("status")] for e in steps if e.get("tool")],
           "canvas": sorted({str(e["doc"]["kind"]) for e in canv}),
           "card": {"file": card["made"].get("file"), "version": card.get("version"), "sample": bool(card.get("sample")),
                    "missing": card.get("missing") or [], "chips": [c.get("label") for c in card.get("chips") or []]}
           if card else None,
           "widgets": [w.get("type") for w in widgets], "files": [f["name"] for f in files],
           "chips": [str(it.get("label") or it)[:70] for e in evs if e.get("type") == "suggestions"
                     for it in e.get("items") or []],
           "notices": [e.get("code") for e in evs if e.get("type") == "notice"],
           "error": next((str(e.get("message") or e.get("code") or e)[:300] for e in evs if e.get("type") == "error"), ""),
           "answer": content[:1500]}  # fmt: skip
    book = next((f for f in files[::-1] if f["name"].lower().endswith(".xlsx")), None)
    if book is not None:
        data = base64.b64decode(book["data"])
        (out / f"{tag}-{book['name']}").write_bytes(data)
        row["book"] = book_facts(data)
        page.made = [{"name": book["name"], "content": book["data"], "turn": len(page.messages) + 1},
                     *[m for m in page.made if m["name"] != book["name"]]]  # fmt: skip
    # « prêt » / « ready » said while the file still has a defect: never allowed
    row["ready_with_defects"] = bool(row.get("book", {}).get("defects") and READY.search(content))
    page.messages += [{"role": "user", "content": ask}, {"role": "assistant", "content": content}]
    (out / f"{tag}.events.json").write_text(json.dumps(
        [e for e in evs if e.get("type") not in ("delta", "reasoning_live", "heartbeat", "ping")],
        ensure_ascii=False, indent=1, default=str)[:900_000], encoding="utf-8")  # fmt: skip
    return row


def verdict(row: dict, case: dict, first: bool) -> dict:
    """What the measures page counts for one turn (from the row only)."""
    tools = [t for t, _ in row.get("tools") or []]
    book = row.get("book") or {}
    return {
        "native": "make_excel" in tools or "edit_office_file" in tools,
        "old_sheet": "make_sheet" in tools or "sheet" in (row.get("canvas") or []),
        "classeur_card": bool(row.get("card")),
        "file": bool(book),
        "clean": bool(book) and not book.get("defects"),
        "sample_label": bool((row.get("card") or {}).get("sample")),
        "ready_with_defects": row.get("ready_with_defects", False),
        "chips": len(row.get("chips") or []),
        "version": (row.get("card") or {}).get("version"),
        "first": first,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--label", default="after")
    ap.add_argument("--out", default="out/tableur")
    ap.add_argument("--only", default="")
    ap.add_argument("--runs", type=int, default=0, help="runs per case (default: the case's own « runs »)")
    ap.add_argument("--follow", action="store_true", help="also the case's next turns on the same conversation")
    ap.add_argument("--no-runner", action="store_true", help="no Bird Runner: make_excel is not offered")
    a = ap.parse_args()
    from documents_journeys import Page, start_runner

    cases = json.loads(CASES.read_text("utf-8"))["cases"]
    only = {x for x in a.only.split(",") if x}
    out = (ROOT / a.out / a.label).resolve()
    out.mkdir(parents=True, exist_ok=True)
    proc = None
    if not a.no_runner:
        # the runner's per-session user must traverse every parent of its work folder (production: /work, 0711)
        work = Path(os.environ.get("TABLEUR_RUNNER_WORK") or out / "runner-work")
        work.mkdir(parents=True, exist_ok=True)
        work.chmod(0o711)
        proc, url, token = start_runner(work)
        os.environ.update({"BIRD_RUNNER_URL": url, "BIRD_RUNNER_TOKEN": token})
    from fastapi.testclient import TestClient

    from birds.web.entry import create_app_from_env

    report = {"label": a.label, "model": os.environ.get("BIRD_MODEL_EVAL") and "eval" or "default",
              "runner": not a.no_runner, "runs": []}  # fmt: skip
    try:
        with TestClient(create_app_from_env()) as client:
            for case in cases:
                if only and case["id"] not in only:
                    continue
                for k in range(a.runs or int(case.get("runs") or 1)):
                    page = Page({"id": case["id"]})
                    page.case = case
                    asks = [case["ask"], *(case.get("follow") or [] if a.follow else [])]
                    turns = []
                    for i, ask in enumerate(asks, 1):
                        try:
                            row = run_turn(client, page, ask, out, f"{case['id']}-r{k + 1}-t{i}")
                        except Exception as e:  # noqa: BLE001 - a crash is a result, the next run still goes
                            row = {"ask": ask, "crash": repr(e)[:400]}
                        row["verdict"] = verdict(row, case, i == 1)
                        turns.append(row)
                        v = row["verdict"]
                        print(json.dumps({"case": case["id"], "run": k + 1, "turn": i, "s": row.get("seconds"),
                                          "tools": row.get("tools"), "canvas": row.get("canvas"),
                                          "card": row.get("card"), "defects": (row.get("book") or {}).get("defects"),
                                          "sheets": (row.get("book") or {}).get("sheets"), "verdict": v,
                                          "error": row.get("error") or row.get("crash"),
                                          "answer": str(row.get("answer") or "")[:300]}, ensure_ascii=False),
                              flush=True)  # fmt: skip
                    report["runs"].append({"case": case["id"], "run": k + 1, "turns": turns})
                    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str),
                                                     encoding="utf-8")  # fmt: skip
    finally:
        if proc is not None:
            proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
