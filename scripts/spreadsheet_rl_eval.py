"""External benchmark for the workbook harness: a fixed sample of Spreadsheet-RL's evaluation tasks.

Source: Spreadsheet-RL (Chi et al., 2026, arXiv:2605.22642), dataset ``Spreadsheet-RL/Spreadsheet-RL`` on Hugging
Face, CC-BY-SA-4.0; the tasks of its ``test_verified`` split come from SpreadsheetBench-Verified. EVALUATION ONLY:
nothing of it is training data, nothing of it is kept in this repository (the tasks are downloaded to a directory
outside the checkout and read from there). The files are untrusted: they are only parsed (openpyxl through
``workbook.model``), never executed; run this script with ``python -I``-style isolation of the data directory.

    .venv/bin/python scripts/spreadsheet_rl_eval.py --tasks <dir> --rules
    BIRD_API_KEY=… .venv/bin/python scripts/spreadsheet_rl_eval.py --tasks <dir> --base-url https://…/v1 --model …

``<dir>`` holds one folder per task with ``instruction.json`` (``instruction``, ``answer_position``),
``input.xlsx`` and ``target.xlsx``. For each task: the instruction is given to Bird's workbook turn
(``workbook.hooks.prepare``: the planner — rules only, or the real model with its read → plan → check rounds),
the patch it produced is applied (as « Appliquer » would), the workbook is recalculated by Bird's engine and the
cells of ``answer_position`` are compared with the target workbook's (their rule: every cell of the answer range
equal; numbers within 1e-6 relative, texts trimmed, empty = empty).

Verdicts: ``pass`` (every answer cell equal), ``wrong`` (a version was made, cells differ), ``none`` (no edit came
out), ``unread`` (Bird could not open the workbook or the answer range). A pass that needed no edit (the input
already equals the target on the range) is counted apart as ``trivial`` and is not a pass.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _areas(position: str, default_sheet: str):
    from birds.harness.workbook.refs import parse_area, split_sheet

    out = []
    for part in [p.strip() for p in str(position).split(",") if p.strip()]:
        sheet, ref = split_sheet(part)
        out.append((sheet or default_sheet, parse_area(ref.replace("$", ""))))
    return out


def _norm(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return v
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, dt.datetime | dt.date):
        return str(v)[:19].replace(" 00:00:00", "")
    s = str(v).strip()
    if re.fullmatch(r"[+-]?\d+(\.\d+)?", s):
        return float(s)
    return s


def _same(a, b) -> bool:
    a, b = _norm(a), _norm(b)
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))
    return a == b


def _read(book, areas, cached: bool):
    out = {}
    for sheet, a in areas:
        if not book.has_sheet(sheet):
            raise KeyError(sheet)
        name = book.sheet_name(sheet)
        for r in range(a.r0, a.r1 + 1):
            for c in range(a.c0, a.c1 + 1):
                v = book.cached(name, r, c) if cached and book.is_formula(name, r, c) else None
                out[(name.lower(), r, c)] = v if v is not None else book.value(name, r, c)
    return out


def run_task(folder: Path, llm, tok, mode: str, structured: str, budget: float) -> dict:
    from birds.harness.workbook import hooks, ops
    from birds.harness.workbook.model import open_book

    ins = json.loads((folder / "instruction.json").read_text(encoding="utf-8"))
    row = {"id": folder.name, "type": ins.get("type") or ins.get("instruction_type") or ""}
    try:
        target = open_book(folder / "target.xlsx")
        first = open_book(folder / "input.xlsx")
        areas = _areas(ins["answer_position"], ins.get("answer_sheet") or first.sheets[0].name)
        want = _read(target, areas, cached=True)
        had = _read(first, areas, cached=True)
    except Exception as e:  # noqa: BLE001 - a workbook Bird cannot open, a range it cannot read
        return {**row, "verdict": "unread", "why": f"{type(e).__name__}: {e}"[:120]}
    row["cells"] = len(want)
    if all(_same(had[k], want[k]) for k in want):
        return {**row, "verdict": "trivial"}
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        shutil.copy(folder / "input.xlsx", ws / "data.xlsx")
        t0 = time.monotonic()
        try:
            prep = hooks.prepare(ws, ["data.xlsx"], ins["instruction"], "en", llm=llm, tok=tok, mode=mode,
                                 structured=structured, budget=budget)  # fmt: skip
        except Exception as e:  # noqa: BLE001
            return {**row, "verdict": "none", "why": f"prepare: {type(e).__name__}: {e}"[:160]}
        row["seconds"] = round(time.monotonic() - t0, 1)
        card = getattr(prep, "card", None) or {}
        row["planned"] = {k: v for k, v in (getattr(prep, "planned", None) or {}).items()
                          if k in ("mode", "source", "rounds", "look", "refused", "fallback")}  # fmt: skip
        patch = (card.get("patch") or {}).get("ops")
        if not patch:
            return {**row, "verdict": "none", "intent": card.get("intent") or type(prep).__name__}
        row["ops"] = [o.get("op") for o in patch.get("ops") or []]
        try:
            st, _ = hooks.load(ws / "data.xlsx", "data.xlsx", [], "en")
            ops.apply(st, ops.validate({k: v for k, v in patch.items() if k in ("title", "ops")}, st), lang="en")
            got = _read(st.book, areas, cached=False)
        except Exception as e:  # noqa: BLE001
            return {**row, "verdict": "wrong", "why": f"apply: {type(e).__name__}: {e}"[:160]}
    bad = [k for k in want if not _same(got.get(k), want[k])]
    row["equal"] = len(want) - len(bad)
    row["verdict"] = "pass" if not bad else "wrong"
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL", ""))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird-s-4b"))
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--structured", default="structured_outputs")
    ap.add_argument("--budget", type=float, default=60.0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    llm = tok = None
    mode = "rules"
    if not a.rules:
        if not a.base_url:
            print("--rules, or --base-url (and BIRD_API_KEY): the real endpoint")
            return 2
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        llm = CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY") or None, timeout=180.0)
        tok = TemplateTokenizer()
        mode = "hybrid"
    folders = sorted(p for p in Path(a.tasks).iterdir() if (p / "instruction.json").exists() and
                     (p / "input.xlsx").exists() and (p / "target.xlsx").exists())  # fmt: skip
    if a.limit:
        folders = folders[: a.limit]
    rows = []
    for f in folders:
        row = run_task(f, llm, tok, mode, "" if a.rules else a.structured, a.budget)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    count = lambda v: sum(1 for r in rows if r["verdict"] == v)  # noqa: E731
    judged = len(rows) - count("trivial") - count("unread")
    summary = {"tasks": len(rows), "judged": judged, "pass": count("pass"), "wrong": count("wrong"),
               "none": count("none"), "trivial": count("trivial"), "unread": count("unread"),
               "pass_rate": round(count("pass") / judged, 3) if judged else None, "mode": mode}  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
