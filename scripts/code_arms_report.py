"""The table of scripts/code_arms_eval.py's rows (JSON lines), one line per label (arm), with the spread across draws.

    .venv/bin/python scripts/code_arms_report.py out/arms/single.jsonl [--turn N]

Per label: pages made, pages that render, pages with a JavaScript error, pages that pass every check, features,
design (0-5, mean), cut pages, output tokens (median), wall time and time to the first word (median), and the
passes-all count of each draw (its spread is the variance the verdict must beat).
"""

from __future__ import annotations

import argparse
import json
import statistics as st
from collections import defaultdict


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 1) if xs else None


def table(rows: list[dict]) -> str:
    by = defaultdict(list)
    for r in rows:
        by[r["label"]].append(r)
    head = ("| bras | pages | rendues | erreurs JS | tout passe | fonctions | design | coupées | jetons sortis (méd.) "
            "| temps s (méd.) | 1er mot s (méd.) | tout passe par tirage |")  # fmt: skip
    out = [head, "|" + "---|" * 12]
    for label, rs in by.items():
        n = len(rs)
        draws = defaultdict(list)
        for r in rs:
            draws[r["draw"]].append(r)
        per = " / ".join(f"{sum(1 for r in d if r['pass_all'])}/{len(d)}" for _, d in sorted(draws.items()))
        out.append(
            f"| {label} | {sum(r['canvas'] for r in rs)}/{n} | {sum(bool(r['renders']) for r in rs)}/{n} "
            f"| {sum(1 for r in rs if r.get('js_errors'))}/{n} | {sum(bool(r['pass_all']) for r in rs)}/{n} "
            f"| {sum(bool(r['features']) for r in rs)}/{n} "
            f"| {round(sum(r.get('design') or 0 for r in rs) / max(1, n), 2)} | {sum(bool(r['cut']) for r in rs)}/{n} "
            f"| {med(r.get('completion_tokens') for r in rs)} | {med(r.get('seconds') for r in rs)} "
            f"| {med(r.get('ttft') for r in rs)} | {per} |"
        )
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("rows")
    ap.add_argument("--turn", type=int, default=None, help="sessions: only this turn (0, 1, 2)")
    ap.add_argument("--case", default="", help="only these cases (comma separated)")
    a = ap.parse_args()
    rows = [json.loads(x) for x in open(a.rows, encoding="utf-8") if x.strip()]
    if a.turn is not None:
        rows = [r for r in rows if r.get("turn", 0) == a.turn]
    if a.case:
        keep = set(a.case.split(","))
        rows = [r for r in rows if r["case"] in keep]
    print(table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
