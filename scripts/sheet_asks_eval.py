"""Talking to a spreadsheet as one does in Excel: 36 fixed asks on « commandes.xlsx », with and without a selection.

  # the fixed rules only (no network)
  .venv/bin/python scripts/sheet_asks_eval.py --rules
  # Bird plans (one structured call per ask): needs a live endpoint
  BIRD_BASE_URL=https://…/v1 BIRD_MODEL=… .venv/bin/python scripts/sheet_asks_eval.py
  # the same asks against another checkout (the « before » run)
  SHEETS_EVAL_CODE=/path/to/checkout .venv/bin/python scripts/sheet_asks_eval.py --rules

Each ask goes through the turn's own entry (birds.harness.analysis.hooks.prepare, which hands the workbook module
its part) with the selection the page would send. What is judged is what Bird DID, never a sentence: the operation
applied to the sheet and its target, or the figure computed (truth: tests/fixtures/data/make_commandes_fixture.py,
plain Python). Verdicts: ok, wrong (another operation, range or figure), none (nothing done).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures" / "data"))
sys.path.insert(0, os.environ.get("SHEETS_EVAL_CODE") or str(ROOT))

import make_commandes_fixture as FX  # noqa: E402

DATA = ROOT / "tests" / "fixtures" / "data"
R = FX.records()
SHEET = "Commandes"


def col(name, rows=R):
    return [r[name] for r in rows]


def by(key, val, fn=math.fsum):
    out: dict = {}
    for r in R:
        out.setdefault(r[key], []).append(r[val])
    return {k: fn(v) for k, v in out.items()}


def rng(op) -> str:
    return str(op.get("range") or op.get("region") or op.get("data") or op.get("col") or "")


def covers(op, cols: str, rows: tuple[int, int] | None = None) -> bool:
    """Whether the op's range is in these columns (« F », « A:H ») and, when given, exactly these rows."""
    import re

    ref = rng(op).split("!")[-1].replace("$", "")
    m = re.fullmatch(r"([A-Z]+)(\d+)?(?::([A-Z]+)(\d+)?)?", ref)
    if not m:
        return False
    c0, r0, c1, r1 = m.group(1), m.group(2), m.group(3) or m.group(1), m.group(4) or m.group(2)
    want = cols.split(":")
    if (c0, c1) != (want[0], want[-1]):
        return False
    return rows is None or (r0 is not None and (int(r0), int(r1)) == rows)


# (id, lang, ask, selection | None, check)
#   ("value", x)                  the figure x is computed (a scalar, a result row, a written cell)
#   ("rows", {label: x})          each label's figure, in a result table or a written summary
#   ("op", name, test | None)     this operation is applied to the sheet (test: on the op's arguments)
#   ("explain", "H5")             the cell's formula is explained from the workbook
#   ("chart",)                    a chart is drawn (in the sheet, or the result's chart)
CASES = [
    # ---- with a selection
    ("s_sum", "fr", "fais la somme de la sélection", "E2:E11", ("value", sum(col("Qté")[:10]))),
    ("s_mean", "fr", "moyenne de la sélection", "F2:F21", ("value", statistics.fmean(col("Prix unitaire")))),
    ("s_en_sum", "en", "sum of the selection", "H2:H6", ("value", math.fsum(col("Montant")[:5]))),
    ("s_sum_block", "fr", "somme de ces cellules", "E2:F4",
     ("value", math.fsum(col("Qté")[:3]) + math.fsum(col("Prix unitaire")[:3]))),
    ("s_en_mean", "en", "average of these cells", "H2:H11", ("value", statistics.fmean(col("Montant")[:10]))),
    ("s_max", "fr", "quel est le maximum ici ?", "H2:H21", ("value", max(col("Montant")))),
    ("s_count", "fr", "combien de cellules remplies dans la sélection ?", "B2:B11", ("value", 10)),
    ("s_explain", "fr", "explique cette cellule", "H5", ("explain", "H5")),
    ("s_en_explain", "en", "explain this formula", "H12", ("explain", "H12")),
    ("s_chart", "fr", "mets ça en graphique", "D1:E21", ("chart",)),
    ("s_en_chart", "en", "chart this", "B1:B21", ("chart",)),
    ("s_sort", "fr", "trie cette colonne", "F2:F21", ("op", "sort_range", lambda o: "Prix" in json.dumps(o, ensure_ascii=False))),
    ("s_en_sort", "en", "sort this column descending", "E1:E21",
     ("op", "sort_range", lambda o: "Qt" in json.dumps(o, ensure_ascii=False) and "desc" in json.dumps(o))),
    ("s_bold", "fr", "mets en gras", "A1:H1", ("op", "style", lambda o: o.get("bold") is True and covers(o, "A:H", (1, 1)))),
    ("s_euros", "fr", "mets ça en euros", "F2:F21", ("op", "number_format", lambda o: covers(o, "F") and "eur" in str(o.get("format")))),
    ("s_en_fill", "en", "highlight these cells in yellow", "G2:G21", ("op", "style", lambda o: covers(o, "G") and o.get("fill"))),
    ("s_center", "fr", "centre le texte", "C2:C21", ("op", "style", lambda o: o.get("align") == "center" and covers(o, "C"))),
    ("s_clear", "fr", "efface ces cellules", "G20:G21", ("op", "clear", lambda o: covers(o, "G", (20, 21)))),
    # ---- without a selection: act on the sheet
    ("dedupe", "fr", "supprime les doublons", None, ("op", "dedupe", None)),
    ("en_dedupe", "en", "remove duplicate rows", None, ("op", "dedupe", None)),
    ("add_col", "fr", "ajoute une colonne TVA égale à 20 % du montant", None,
     ("op", "add_column", lambda o: "TVA" in str(o.get("header")) and "H" in str(o.get("formula")).upper())),
    ("en_add_col", "en", "add a column Net equal to Montant times 0.9", None,
     ("op", "add_column", lambda o: "Net" in str(o.get("header")) and "0.9" in str(o.get("formula")))),
    ("total_row", "fr", "ajoute une ligne de total sous le tableau", None,
     ("op", "set_formula", lambda o: "SUM" in str(o.get("formula")).upper() and "22" in rng(o))),
    ("sort_date", "fr", "trie par date décroissante", None,
     ("op", "sort_range", lambda o: "Date" in json.dumps(o, ensure_ascii=False) and "desc" in json.dumps(o))),
    ("en_sort_amount", "en", "sort by Montant from largest to smallest", None,
     ("op", "sort_range", lambda o: "Montant" in json.dumps(o, ensure_ascii=False) and "desc" in json.dumps(o))),
    ("freeze", "fr", "fige la première ligne", None, ("op", "freeze", None)),
    ("fmt_col", "fr", "mets la colonne Prix unitaire en euros", None,
     ("op", "number_format", lambda o: covers(o, "F") and "eur" in str(o.get("format")))),
    ("cond", "fr", "mets en rouge les quantités supérieures à 10", None,
     ("op", "cond_format", lambda o: covers(o, "E") and str(o.get("value")) in ("10", "10.0"))),
    ("formula_cell", "fr", "écris en J1 la formule qui additionne les montants", None,
     ("op", "set_formula", lambda o: "J1" in rng(o) and "SUM(" in str(o.get("formula")).upper())),
    ("en_if", "en", 'add a column Size: "Large" when Qté is above 10, else "Small"', None,
     ("op", "add_column", lambda o: "IF(" in str(o.get("formula")).upper())),
    ("lookup", "fr", "ajoute une colonne Tarif qui va chercher le tarif du produit dans la feuille Tarifs", None,
     ("op", "add_column", lambda o: any(k in str(o.get("formula")).upper() for k in ("LOOKUP", "INDEX")))),
    ("to_table", "fr", "convertis la plage en tableau Excel", None, ("op", "to_table", None)),
    ("pivot_sheet", "fr", "fais un tableau croisé du montant par région et produit dans une nouvelle feuille", None,
     ("op", "write_query", None)),
    # ---- without a selection: compute
    ("group", "fr", "total du montant par région", None, ("rows", by("Région", "Montant"))),
    ("en_group", "en", "average quantity by product", None, ("rows", by("Produit", "Qté", statistics.fmean))),
    ("en_total", "en", "what is the total amount?", None, ("value", math.fsum(col("Montant")))),
    ("chart_group", "fr", "fais un graphique du montant par région", None, ("chart",)),
    ("filter_sum", "fr", "total des montants des commandes payées", None,
     ("value", math.fsum(r["Montant"] for r in R if r["Statut"] == "Payée"))),
]  # fmt: skip


def close(a, b) -> bool:
    return isinstance(a, int | float) and not isinstance(a, bool) and abs(a - b) <= max(0.006, 1e-4 * abs(b))


def numbers(prep) -> list[float]:
    out: list = []
    card = prep.card or {}
    if getattr(prep, "workbook", False):
        q = card.get("query") or {}
        for row in q.get("rows") or []:
            out += [x for x in row if isinstance(x, int | float)]
        out += list(getattr(prep, "allowed", None) or [])
        for c in ((card.get("patch") or {}).get("diff") or {}).get("cells") or []:
            out += [c.get(k) for k in ("after", "value", "new") if isinstance(c.get(k), int | float)]
        for c in (card.get("explain") or {}).get("cells") or []:
            out.append(c.get("value"))
        sel = card.get("selection_stats") or {}
        out += [v for v in sel.values() if isinstance(v, int | float)]
    res = getattr(prep, "result", None) or {}
    if res.get("scalar") is not None:
        out.append(res["scalar"])
    for row in res.get("rows") or []:
        out += [x for x in row if isinstance(x, int | float)]
    return [x for x in out if isinstance(x, int | float) and not isinstance(x, bool)]


def row_map(prep) -> dict:
    card, res = prep.card or {}, getattr(prep, "result", None) or {}
    rows = (card.get("query") or {}).get("rows") or res.get("rows") or []
    return {str(r[0]): [x for x in r[1:] if isinstance(x, int | float)] for r in rows if r}


def judge(prep, check) -> tuple[str, str]:
    if prep is None:
        return "none", ""
    card = prep.card or {}
    wb = getattr(prep, "workbook", False)
    patch = card.get("patch") or {}
    ops = (patch.get("ops") or {}).get("ops") or []
    res = getattr(prep, "result", None) or {}
    shown = (f"{card.get('intent')} " + ", ".join(f"{o['op']}({rng(o)})" for o in ops) + (
        "" if patch.get("applied") or not ops else f" [{patch.get('confirm') or card.get('error') or 'not applied'}]")
        if wb else str(res.get("title") or ("ask" if getattr(prep, "ask", None) else "")))  # fmt: skip
    kind = check[0]
    if kind == "value":
        got = numbers(prep) if (not wb or card.get("intent") != "audit") else []
        if not got:
            return "none", shown
        # the figure itself, as the result (never one cell among a whole table echoed back)
        direct = [res.get("scalar")] + [x for x in (card.get("selection_stats") or {}).values()] + [
            x for row in ((card.get("query") or {}).get("rows") or [])[:2] for x in row]  # fmt: skip
        return ("ok" if any(close(x, check[1]) for x in direct) else "wrong"), shown
    if kind == "rows":
        got = row_map(prep)
        if not got:
            return "none", shown
        return ("ok" if all(any(close(x, v) for x in got.get(k, [])) for k, v in check[1].items()) else "wrong"), shown
    if kind == "explain":
        ex = card.get("explain") or {}
        if not ex:
            return ("none" if not wb and not res else "wrong"), shown
        return ("ok" if str(ex.get("range", "")).replace("$", "").endswith("!" + check[1]) else "wrong"), shown
    if kind == "chart":
        drawn = any(o["op"] == "add_chart" for o in ops) and patch.get("applied") or (
            (card.get("answer") or {}).get("chart") or (card.get("query") or {}).get("chart"))  # fmt: skip
        if drawn:
            return "ok", shown
        return ("none" if not ops and not res else "wrong"), shown
    name, test = check[1], check[2]
    if not ops:
        return ("none" if not res and card.get("intent") in (None, "audit") or not wb else "wrong"), shown
    hit = [o for o in ops if o["op"] == name and (test is None or test(o))]
    applied = patch.get("applied") or bool(patch.get("confirm"))  # a destructive edit waits for « Appliquer »
    return ("ok" if hit and applied else "wrong"), shown


def run_case(case, llm=None, tok=None, mode="rules", structured="", budget=60.0) -> dict:
    from birds.harness.analysis import hooks

    cid, lang, text, sel, check = case
    kw = {"selection": {FX.NAME: {"sheet": SHEET, "range": sel}}} if sel else {}
    try:
        prep = hooks.prepare(DATA, [FX.NAME], text, lang, llm=llm, tok=tok, mode=mode, structured=structured,
                             budget=budget, **kw)  # fmt: skip
        verdict, shown = judge(prep, check)
    except Exception as e:  # noqa: BLE001 - a crash is a result of the measure
        verdict, shown = "none", f"crash: {type(e).__name__}: {e}"[:120]
    return {"id": cid, "lang": lang, "text": text, "selection": sel, "verdict": verdict, "shown": shown[:160]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL", ""))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird-s-4b"))
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--structured", default="structured_outputs")
    ap.add_argument("--budget", type=float, default=60.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    if not (DATA / FX.NAME).is_file():
        FX.build()
    cases = [c for c in CASES if not a.only or c[0].startswith(tuple(a.only.split(",")))]
    llm = tok = None
    if not a.rules:
        if not a.base_url:
            ap.error("--base-url (or BIRD_BASE_URL) is required, or --rules")
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        tok = TemplateTokenizer()
        llm = CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY") or None, timeout=180.0)
    rows = []
    for case in cases:
        row = run_case(case, llm, tok, "rules" if a.rules else "hybrid", "" if a.rules else a.structured, a.budget)
        rows.append(row)
        print(f"{row['verdict']:6} {row['id']:15} {(row['selection'] or '-'):8} {row['text'][:52]:52} → {row['shown'][:90]}")
    total = {"cases": len(rows), **{v: sum(r["verdict"] == v for r in rows) for v in ("ok", "wrong", "none")},
             "with_selection": f"{sum(r['verdict'] == 'ok' for r in rows if r['selection'])}/"
                               f"{sum(bool(r['selection']) for r in rows)}"}  # fmt: skip
    print(json.dumps(total, ensure_ascii=False))
    if a.out:
        Path(a.out).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows + [total]) + "\n",
                               encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
