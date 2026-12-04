"""Before / after of the workbook module (birds/harness/workbook) on fixed cases.

  # the fixed rules only (no network): intent accuracy, op validity, result exactness, change-summary correctness
  .venv/bin/python scripts/workbook_eval.py --rules
  # the operations themselves on the fixtures (audit precision / recall, ops before → after, preservation)
  .venv/bin/python scripts/workbook_eval.py --ops
  # Bird plans (one structured call per case), scored like the rules: needs a live endpoint
  BIRD_BASE_URL=https://…/v1 .venv/bin/python scripts/workbook_eval.py --cases live8

Cases: scripts/router_data.py WORKBOOK_PLAN / WORKBOOK_LIVE_8. The API key is read from BIRD_API_KEY.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import router_data as D  # noqa: E402

from birds.harness.workbook import audit as A  # noqa: E402
from birds.harness.workbook import export as E  # noqa: E402
from birds.harness.workbook import ops as O  # noqa: E402
from birds.harness.workbook import planner as P  # noqa: E402
from birds.harness.workbook import summary as S  # noqa: E402
from birds.harness.workbook.model import open_book  # noqa: E402

DATA = ROOT / "tests" / "fixtures" / "data"
VENTES = DATA / "classeur_ventes.xlsx"


def _state():
    return O.State(open_book(VENTES))


def score(case, planned: P.Planned) -> dict:
    _id, ask, intent, checks = case
    plan = planned.plan
    got = plan["intent"] if plan else "none"
    if got == "formula_help" and intent != "formula_help":
        got = "none"
    if plan is None:  # the workbook leaves the turn: a plain computation the data card plans, or nothing at all
        from birds.harness.analysis import planner as AP

        got = "query" if AP.rule_plan(_frame(), ask) else "none"
    out = {"intent_ok": got == intent, "got": got, "source": planned.source}
    if intent == "edit" and plan and plan.get("patch"):
        st = _state()
        try:
            patch = O.validate(plan["patch"], st)
            ops = {o["op"] for o in patch["ops"]}
            out["valid"] = True
            out["ops_ok"] = checks.get("ops", set()) <= ops
            res = O.apply(st, patch)
            lines = S.lines(res["facts"], "en" if ask.isascii() and " " in ask and not any(c in ask for c in "éèà") else "fr")
            cells_ok = all(st.book.raw(*_split(ref)) == want for ref, want in (checks.get("cells") or {}).items())
            out["exact"] = cells_ok
            out["summary_ok"] = all(checks.get("line", "") in " ".join(S.lines(res["facts"], lg)) for lg in ("fr",)) \
                if checks.get("line") else bool(lines)  # fmt: skip
        except O.PatchError as e:
            out.update({"valid": False, "error": str(e)})
    return out


_FRAME = None


def _frame():
    global _FRAME
    if _FRAME is None:
        from birds.harness.analysis.profile import frame_of
        from birds.harness.analysis.table import read_table

        _FRAME = frame_of(read_table(VENTES))
    return _FRAME


def _split(ref: str):
    from birds.harness.workbook.refs import parse_cell, split_sheet

    sh, a = split_sheet(ref)
    r, c = parse_cell(a)
    return sh, r, c


def run_rules(cases) -> dict:
    st = _state()
    findings = A.run(st.book, st.map)
    rows = []
    for case in cases:
        planned = P.decide(None, None, _state(), case[1], findings, mode="rules")
        rows.append({"id": case[0], "model_only": bool(case[3].get("model")), **score(case, planned)})
    return summarize(rows)


def run_scoped(cases) -> dict:
    """The Bird panel's cases (WORKBOOK_SCOPED): the same scoring, the selection given to the planner, and every op
    of the plan kept inside it (« in_selection »)."""
    st = _state()
    findings = A.run(st.book, st.map)
    rows = []
    for _id, ask, rng, intent, checks in cases:
        sheet, ref = rng.split("!")
        planned = P.decide(None, None, _state(), ask, findings, mode="rules", selection={"sheet": sheet, "range": ref})
        row = {"id": _id, "model_only": bool(checks.get("model")), **score((_id, ask, intent, checks), planned)}
        patch = (planned.plan or {}).get("patch")
        refs = [o.get("range") or o.get("region") or o.get("data") or "" for o in (patch or {}).get("ops", [])]
        if checks.get("range") and patch:
            row["in_selection"] = all(r.startswith(checks["range"]) for r in refs)
        sel = P.scope_of(_state(), {"sheet": sheet, "range": ref})
        if checks.get("wide"):  # the workbook was asked: some op outside the selection (never cut down to it)
            row["scope_ok"] = bool(patch) and any(not _inside(sel, r) for r in refs)
        if checks.get("nofix"):  # nothing fixable in the selection: no change at all, said so
            row["scope_ok"] = not patch and (planned.plan or {}).get("nofix") == sel.text()
        if checks.get("title_not"):
            titles = [o.get("title", "") for o in (patch or {}).get("ops", []) if o.get("op") == "add_chart"]
            row["scope_ok"] = bool(titles) and all(checks["title_not"] not in t for t in titles)
        rows.append(row)
    out = summarize(rows)
    out["scope_ok"] = f"{sum(1 for r in rows if r.get('scope_ok'))}/{sum(1 for r in rows if 'scope_ok' in r)}"
    out["in_selection"] = f"{sum(1 for r in rows if r.get('in_selection'))}/{sum(1 for r in rows if 'in_selection' in r)}"
    return out


def _inside(sel, ref: str) -> bool:
    """A « Ventes!F9 » op range inside the selection (an Area)."""
    from birds.harness.workbook.refs import parse_area, split_sheet

    try:
        sh, a = split_sheet(ref)
        x = parse_area(a)
    except Exception:  # noqa: BLE001
        return False
    return sh == sel.sheet and sel.r0 <= x.r0 and x.r1 <= sel.r1 and sel.c0 <= x.c0 and x.c1 <= sel.c1


def summarize(rows) -> dict:
    def rate(rs, key):
        rs = [r for r in rs if key in r]
        return f"{sum(1 for r in rs if r[key])}/{len(rs)}"

    scope = [r for r in rows if not r["model_only"]]
    return {"cases": len(rows), "intent_ok": rate(rows, "intent_ok"), "intent_ok_rules_scope": rate(scope, "intent_ok"),
            "op_valid": rate(rows, "valid"), "ops_ok": rate(rows, "ops_ok"), "exact": rate(rows, "exact"),
            "summary_ok": rate(rows, "summary_ok"),
            "misses": [r["id"] for r in rows if not r["intent_ok"]], "rows": rows}  # fmt: skip


def run_ops() -> dict:
    """The operations on the fixtures: audit precision / recall on the 12 seeded faults, preservation, replay."""
    seeded = {("INCONS", "Ventes!F9"), ("ERR", "Ventes!F10"), ("HARDCODE", "Ventes!F12"), ("LOOKUP_IDX", "Ventes!G5"),
              ("LOOKUP_APPROX", "Ventes!G7"), ("TEXTNUM", "Ventes!A8"), ("TEXTNUM", "Ventes!D6"),
              ("SHORT", "Ventes!F16"), ("DUP", "Ventes!A15"), ("ABS", "Ventes!H4"), ("ERR", "Ventes!G13"),
              ("ERR", "Ventes!H11")}  # fmt: skip
    found = A.run(open_book(VENTES))
    got = {(f["code"], f["range"].split(":")[0].split(",")[0]) for f in found}
    st = _state()
    O.apply(st, O.validate(O.fix_all(st), st))
    left = A.run(st.book, st.map)
    out = {"audit_precision": round(len(seeded & got) / max(1, len(got)), 3), "audit_recall": f"{len(seeded & got)}/12",
           "after_fix_all": [f["code"] for f in left]}  # fmt: skip
    pres = {}
    for name in ("classeur_ventes.xlsx", "classeur_macros.xlsm", "classeur_pertes.xlsx"):
        s = O.State(open_book(DATA / name))
        _, _, fname, rep = E.save(s)
        pres[name] = {"lost": rep["lost"], "predicted": rep["predicted"], "silent": {k: v for k, v in rep["lost"].items()
                                                                                   if k not in rep["predicted"]}}  # fmt: skip
    out["preservation"] = pres
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--ops", action="store_true")
    ap.add_argument("--cases", default="all", choices=("all", "live8"))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    cases = D.WORKBOOK_PLAN if args.cases == "all" else [c for c in D.WORKBOOK_PLAN if c[0] in D.WORKBOOK_LIVE_8]
    result: dict = {}
    if args.ops:
        result["ops"] = run_ops()
    if args.rules or not os.environ.get("BIRD_BASE_URL"):
        result["rules"] = run_rules(cases)
        scoped = run_scoped(D.WORKBOOK_SCOPED)
        scoped.pop("rows")
        result["scoped"] = scoped
    else:
        from birds.harness.llm import OpenAIClient  # noqa: F401 - the live run (endpoint may be paused)

        raise SystemExit("live run: use the agent's client (see scripts/data_eval.py); not run offline")
    rows = result.get("rules", {}).pop("rows", [])
    if args.out:
        Path(args.out).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
