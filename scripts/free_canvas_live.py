"""Live measure of the free canvas with the real larger model, before / after, on the fixed set of evals/canvas_free.

Each case's request is sent as ONE chat request to an app built from the environment (the server's own pipeline,
nothing simulated), once with the free canvas off (``BIRD_CANVAS_FREE=0``: the constrained path, « before ») and once
on (« after »). The deliverable the server sends is then checked as the offline measure checks the references
(scripts/free_canvas_eval.py): schema, export written and reopened, LibreOffice conversion, preview = file (document
headings, grid plans Python = browser), contrast AA; and counted: slides / sections, grid slides, sidebars, exercises
and answers, notes, the pages and style the model chose, repairs, seconds.

    BIRD_BASE_URL=https://…/v1 BIRD_MODEL=adubrou/bird-35b-v3-full BIRD_API_KEY=… BIRD_SERVED_MODEL=bird-35b \\
        .venv/bin/python scripts/free_canvas_live.py --arm after --json docs/measures/canvas-free-live-after.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=("before", "after"), required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--only", default="", help="case ids, comma separated")
    ap.add_argument("--out", default="", help="keep the files and the documents here")
    args = ap.parse_args()
    os.environ["BIRD_CANVAS_FREE"] = "1" if args.arm == "after" else "0"
    os.environ.setdefault("BIRD_RATE_LIMIT", "0")
    if not os.environ.get("BIRD_BASE_URL"):
        print("set BIRD_BASE_URL (and BIRD_MODEL, BIRD_SERVED_MODEL=bird-35b): this script measures the real model")
        return 2

    from birds.canvas import dsl, grid
    from scripts import free_canvas_eval as ev
    from scripts.progressive_eval import app_post

    post = app_post()
    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix=f"free-live-{args.arm}-"))
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for case in ev.load():
        if args.only and case["id"] not in args.only.split(","):
            continue
        t0 = time.monotonic()
        events = []
        try:
            for e, _ in post({"messages": [{"role": "user", "content": case["ask"]}], "lang": case["lang"]}):
                events.append(e)
        except Exception as exc:  # noqa: BLE001 - a failed request is a measured failure, never a crash
            events.append({"type": "error", "code": type(exc).__name__, "message": str(exc)[:200]})
        seconds = round(time.monotonic() - t0, 1)
        finals = [e for e in events if e.get("type") == "canvas" and e.get("phase") == "final" and e.get("doc")]
        row = {"id": case["id"], "kind": case["kind"], "arm": args.arm, "seconds": seconds,
               "error": next((e.get("code") for e in events if e.get("type") == "error"), None),
               "canvas": bool(finals)}  # fmt: skip
        print(f"{args.arm} {case['id']}: {seconds}s canvas={bool(finals)} error={row['error']}", flush=True)
        if finals:
            sent = finals[-1]["doc"]
            sent.pop("gridpal", None)
            sent.pop("look", None)
            doc = dsl.validate(sent)
            (out / f"{case['id']}.json").write_text(json.dumps(sent, ensure_ascii=False, indent=1), "utf-8")
            c = ev.counts(doc)
            row["kind_made"] = doc.get("kind")
            row["counts"] = c
            row["valid"] = ev.same(sent, doc) or ev.same(doc, dsl.validate(doc))
            row["tokens"] = doc.get("tokens") or {}
            row["pages"] = doc.get("pages") or {}
            row["missing_vs_reference"] = ev.expectations(case, doc, c, [])
            if doc.get("kind") in ("deck", "doc"):
                case2 = {**case, "kind": doc["kind"]}
                try:
                    exp = ev.export(case2, doc, out, True)
                except Exception as exc:  # noqa: BLE001
                    exp = {"opens": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
                row["export"] = {k: v for k, v in exp.items() if k != "palette"}
                if exp.get("opens"):
                    row["contrast"] = ev.contrast(case2, doc, exp)
                    plans = [(b, exp["palette"]) for b in doc["blocks"] if b.get("layout") == "grid"] \
                        if exp.get("palette") else []  # fmt: skip
                    js = ev.js_plans([[b, p] for b, p in plans])
                    row["grid_same"] = sum(ev.same_plan(grid.plan(b, p), j) for (b, p), j in zip(plans, js, strict=False))
            row["ok"] = bool(row.get("valid") and row.get("export", {}).get("opens")
                             and row.get("export", {}).get("preview_is_file", True)
                             and row.get("export", {}).get("office_pages", 1) > 0
                             and row.get("contrast", {}).get("ok", False)
                             and row.get("grid_same", 0) == row["counts"]["grid"])  # fmt: skip
        else:
            row["ok"] = False
        rows.append(row)
    summary = {"arm": args.arm, "cases": len(rows), "ok": sum(1 for r in rows if r["ok"]),
               "canvas": sum(1 for r in rows if r["canvas"]),
               "seconds_mean": round(sum(r["seconds"] for r in rows) / max(1, len(rows)), 1)}  # fmt: skip
    for k in ("blocks", "grid", "asides", "exercises", "answers", "notes", "columns", "charts", "tables", "kpis"):
        summary[k] = sum(r.get("counts", {}).get(k, 0) for r in rows)
    summary["styled"] = sum(1 for r in rows if r.get("tokens"))
    summary["pages_chosen"] = sum(1 for r in rows if r.get("pages"))
    summary["meets_reference_expectations"] = sum(1 for r in rows if r.get("canvas") and not r.get("missing_vs_reference"))
    print(json.dumps(summary, ensure_ascii=False))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
                                   "utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
