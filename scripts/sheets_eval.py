"""Before / after of Bird's computations on spreadsheets: a fixed set of realistic questions (French and English)
over four files of tests/fixtures/data, each one judged on the FIGURES of the answer, not on the shape of the plan.

  ventes.csv            480 sales (dates, regions, products, customers, sales reps)
  rh_effectifs.csv      a staff list (dates written « 3 mars 2021 », pay « 2 850,00 € », part time « 80 % », blanks)
  export_magasins.csv   a messy till export (title lines, header pasted twice, « n.c. », « (120,00) € », « LYON »)
  budget_suivi.xlsx     three sheets (« Réalisé », « Budget », « Services »): some questions need a join

What each answer must be is computed here from ``sheets_truth.json`` (the clean records the fixtures were written
from, tests/fixtures/data/make_sheets_fixtures.py) with a few lines of plain Python: never with Bird's reader or
engine. A case is ``ok`` when the result shown holds these figures, ``wrong`` when a result is shown with other
figures (the worst outcome: a confident wrong number), ``none`` when nothing was computed, ``asked`` when Bird asked
which column was meant.

  # the fixed rules only (no network)
  .venv/bin/python scripts/sheets_eval.py --rules
  # Bird chooses the analysis (one short structured call per case)
  BIRD_BASE_URL=https://…/v1 BIRD_MODEL=… .venv/bin/python scripts/sheets_eval.py --only v_ --out out/sheets.jsonl

The API key is read from BIRD_API_KEY (never on the command line).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# SHEETS_EVAL_CODE=<another checkout>: the same questions and files against that code (the « before » run)
sys.path.insert(0, os.environ.get("SHEETS_EVAL_CODE") or str(ROOT))

DATA = ROOT / "tests" / "fixtures" / "data"
FILES = {"v": "ventes.csv", "rh": "rh_effectifs.csv", "m": "export_magasins.csv", "b": "budget_suivi.xlsx"}
_T = json.loads((DATA / "sheets_truth.json").read_text(encoding="utf-8"))
V, RH, M = _T["ventes"], _T["rh"], _T["magasins"]
REAL, BUDGET, SERVICES = _T["budget"]["realise"], _T["budget"]["budget"], _T["budget"]["services"]
DIRECTION = {s["Service"]: s["Direction"] for s in SERVICES}


# ---------------------------------------------------------------- the truth, in plain Python


def grp(rows, key, val=None, fn=math.fsum) -> dict:
    """{key: fn(values)}; ``key`` and ``val`` are a field name or a function; rows whose key or value is None are
    left out (an empty cell is in no group)."""
    k = key if callable(key) else (lambda r: r[key])
    v = (lambda r: 1) if val is None else val if callable(val) else (lambda r: r[val])
    out = defaultdict(list)
    for r in rows:
        if k(r) is not None and v(r) is not None:
            out[k(r)].append(v(r))
    return {a: fn(b) for a, b in out.items()}


def tot(rows, val) -> float:
    return math.fsum(r[val] for r in rows if r[val] is not None)


def month(r, f="Date") -> str:
    return r[f][:7]


def quarter(r, f="Date") -> str:
    return f"{r[f][:4]}-T{(int(r[f][5:7]) - 1) // 3 + 1}"


def year(r, f="Date") -> int:
    return int(r[f][:4])


def ordered(d: dict) -> list:
    return [d[k] for k in sorted(d)]


def top(d: dict, n: int, low: bool = False) -> dict:
    return dict(sorted(d.items(), key=lambda kv: kv[1], reverse=not low)[:n])


def share(d: dict) -> dict:
    t = math.fsum(d.values())
    return {k: 100 * v / t for k, v in d.items()}


def pct(a: float, b: float) -> float:
    return 100 * (b - a) / abs(a)


def cumul(xs: list) -> list:
    out, s = [], 0.0
    for x in xs:
        s += x
        out.append(s)
    return out


def outliers(xs: list) -> list:
    """Tukey's rule, as the card states it: outside [Q1 − 1,5 × IQR ; Q3 + 1,5 × IQR], quartiles by linear
    interpolation (the « inclusive » method, Excel's QUARTILE.INC)."""
    q1, _, q3 = statistics.quantiles(xs, n=4, method="inclusive")
    lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    return sorted(x for x in xs if x < lo or x > hi)


mean, med = statistics.fmean, statistics.median
V24 = [r for r in V if year(r) == 2024]
V25 = [r for r in V if year(r) == 2025]
PAID = [r for r in RH if r["Salaire brut"] is not None]
_real_service = grp(REAL, "Service", "Montant")
_budget_service = grp(BUDGET, "Service", "Budget annuel")
_real_poste = grp(REAL, "Poste", "Montant")
_budget_poste = grp(BUDGET, "Poste", "Budget annuel")
_month_ca = grp(V, month, "CA")
_m_month = grp(M, "Mois", "CA TTC")
_weekday = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _wd(r) -> str:
    import datetime as dt

    return _weekday[dt.date.fromisoformat(r["Date"]).weekday()]


# ---------------------------------------------------------------- the cases
# (id, file, lang, question, expectation). Expectations:
#   ("scalar", v)                 one figure
#   ("rows", {label: v | [v…]})   each label's row holds these figures; "exact": the labels shown are exactly these
#   ("series", [v…])              a column of the result is this list, in this order
#   ("has", [v…])                 the result holds each of these figures
#   ("order", [labels…])          the first labels shown, in this order
#   ("none",)                     no computation (the model answers alone)
#   ("ask",)                      Bird asks which column is meant, and computes nothing
# the cases of the live before / after (one planner call each): every class of question, the four files
LIVE = ("v_mean_region", "v_top5_clients", "v_share_region", "v_pivot", "v_filter3", "v_growth_years", "v_cumul",
        "v_top_per_group", "v_outliers", "v_quarter_vs", "v_en_mean_rep", "v_en_growth", "v_en_best_region",
        "v_count_above", "v_last3", "v_weekday", "rh_median_cadres", "rh_payroll", "rh_pivot_sex", "rh_since",
        "rh_top5_pay", "rh_best_paid", "rh_en_headcount", "rh_part_time", "rh_filter3", "rh_summary_no", "m_total",
        "m_by_store", "m_q2", "m_halves", "m_ambiguous", "m_missing", "b_gap_service", "b_by_direction",
        "b_top_supplier", "b_over")  # fmt: skip

CASES = [
    # ---- ventes.csv
    ("v_mean_region", "v", "fr", "CA moyen par région", ("rows", grp(V, "Région", "CA", mean), "exact")),
    ("v_top5_clients", "v", "fr", "top 5 clients par chiffre d'affaires", ("rows", top(grp(V, "Client", "CA"), 5), "exact")),
    ("v_monthly", "v", "fr", "évolution mensuelle du CA", ("series", ordered(_month_ca))),
    ("v_share_region", "v", "fr", "quelle part du total fait chaque région ?", ("rows", share(grp(V, "Région", "CA")), "exact")),
    ("v_median_product", "v", "fr", "médiane du CA par produit", ("rows", grp(V, "Produit", "CA", med), "exact")),
    ("v_distinct_clients", "v", "fr", "combien de clients différents ?", ("scalar", len({r["Client"] for r in V}))),
    ("v_pivot", "v", "fr", "CA par région et par produit",
     ("rows", {reg: list(grp([r for r in V if r["Région"] == reg], "Produit", "CA").values()) for reg in {r["Région"] for r in V}})),
    ("v_filter2", "v", "fr", "quel est le CA du Nord en 2025 ?", ("scalar", tot([r for r in V25 if r["Région"] == "Nord"], "CA"))),
    ("v_filter3", "v", "fr", "CA des produits Alpha et Beta dans le Sud en 2024",
     ("has", [tot([r for r in V24 if r["Région"] == "Sud" and r["Produit"] in ("Alpha", "Beta")], "CA")])),
    ("v_quarter", "v", "fr", "CA par trimestre", ("series", ordered(grp(V, quarter, "CA")))),
    ("v_growth_years", "v", "fr", "quelle est la croissance du CA entre 2024 et 2025 ?",
     ("has", [tot(V24, "CA"), tot(V25, "CA"), pct(tot(V24, "CA"), tot(V25, "CA"))])),
    ("v_cumul", "v", "fr", "cumul du CA mois par mois", ("series", cumul(ordered(_month_ca)))),
    ("v_rank_reps", "v", "fr", "classement des commerciaux par CA",
     ("order", list(top(grp(V, "Commercial", "CA"), 4)))),
    ("v_top_per_group", "v", "fr", "les 2 meilleurs produits de chaque région",
     ("rows", {reg: list(top(grp([r for r in V if r["Région"] == reg], "Produit", "CA"), 2).values())
               for reg in {r["Région"] for r in V}})),
    ("v_corr", "v", "fr", "y a-t-il une corrélation entre la quantité et le CA ?",
     ("has", [statistics.correlation([r["Quantité"] for r in V], [r["CA"] for r in V])])),
    ("v_outliers", "v", "fr", "y a-t-il des valeurs aberrantes dans le CA ?",
     ("has", [len(outliers([r["CA"] for r in V])), max(r["CA"] for r in V)])),
    ("v_quarter_vs", "v", "fr", "compare le premier trimestre 2025 au premier trimestre 2024",
     ("has", [tot([r for r in V if quarter(r) == "2024-T1"], "CA"), tot([r for r in V if quarter(r) == "2025-T1"], "CA"),
              pct(tot([r for r in V if quarter(r) == "2024-T1"], "CA"), tot([r for r in V if quarter(r) == "2025-T1"], "CA"))])),
    ("v_en_mean_rep", "v", "en", "average revenue per order for each sales rep", ("rows", grp(V, "Commercial", "CA", mean), "exact")),
    ("v_en_growth", "v", "en", "month-over-month revenue growth in %",
     ("series", [pct(a, b) for a, b in zip(ordered(_month_ca), ordered(_month_ca)[1:], strict=False)])),
    ("v_en_best_region", "v", "en", "which region has the highest revenue?", ("order", list(top(grp(V, "Région", "CA"), 1)))),
    ("v_count_above", "v", "fr", "combien de commandes de plus de 5 000 € ?", ("scalar", sum(r["CA"] > 5000 for r in V))),
    ("v_best_month", "v", "fr", "quel mois a été le meilleur ?", ("has", [max(_month_ca.values())])),
    ("v_qty_rep_2025", "v", "fr", "quantité totale vendue par commercial en 2025", ("rows", grp(V25, "Commercial", "Quantité"), "exact")),
    ("v_last3", "v", "fr", "CA des 3 derniers mois", ("has", [tot([r for r in V if month(r) >= "2025-10"], "CA")])),
    ("v_weekday", "v", "fr", "nombre de commandes par jour de la semaine", ("rows", grp(V, _wd), "exact")),
    ("v_en_top3_products_qty", "v", "en", "top 3 products by units sold", ("rows", top(grp(V, "Produit", "Quantité"), 3), "exact")),
    ("v_flop", "v", "fr", "les 3 clients qui rapportent le moins", ("rows", top(grp(V, "Client", "CA"), 3, low=True), "exact")),
    ("v_discount_mean", "v", "fr", "remise moyenne par commercial", ("rows", grp(V, "Commercial", "Remise", mean), "exact")),
    ("v_big_orders", "v", "fr", "les 3 plus grosses commandes", ("has", sorted(r["CA"] for r in V)[-3:])),
    # ---- rh_effectifs.csv
    ("rh_mean_service", "rh", "fr", "salaire moyen par service", ("rows", grp(PAID, "Service", "Salaire brut", mean), "exact")),
    ("rh_median_cadres", "rh", "fr", "quel est le salaire médian des cadres ?",
     ("scalar", med([r["Salaire brut"] for r in PAID if r["Cadre"]]))),
    ("rh_count_site", "rh", "fr", "combien de salariés par site ?", ("rows", grp(RH, "Site"), "exact")),
    ("rh_payroll", "rh", "fr", "quelle est la masse salariale totale ?", ("scalar", tot(RH, "Salaire brut"))),
    ("rh_pivot_sex", "rh", "fr", "effectif par service et par sexe",
     ("rows", {s: list(grp([r for r in RH if r["Service"] == s], "Sexe").values()) for s in {r["Service"] for r in RH}})),
    ("rh_since", "rh", "fr", "combien de personnes embauchées depuis 2022 ?",
     ("scalar", sum(r["Date d'entrée"] >= "2022" for r in RH))),
    ("rh_hires_year", "rh", "fr", "nombre d'embauches par année", ("series", ordered(grp(RH, lambda r: year(r, "Date d'entrée"))))),
    ("rh_top5_pay", "rh", "fr", "les 5 salaires les plus élevés", ("has", sorted(r["Salaire brut"] for r in PAID)[-5:])),
    ("rh_best_paid", "rh", "fr", "qui gagne le plus ?", ("order", [max(PAID, key=lambda r: r["Salaire brut"])["Nom"]])),
    ("rh_gap_sex", "rh", "fr", "écart de salaire moyen entre les hommes et les femmes",
     ("rows", grp(PAID, "Sexe", "Salaire brut", mean), "exact")),
    ("rh_en_headcount", "rh", "en", "headcount by department", ("rows", grp(RH, "Service"), "exact")),
    ("rh_en_age_site", "rh", "en", "average age by site", ("rows", grp(RH, "Site", "Âge", mean), "exact")),
    ("rh_outliers", "rh", "fr", "repère les salaires aberrants",
     ("has", [14500.0, len(outliers([r["Salaire brut"] for r in PAID]))])),
    ("rh_part_time", "rh", "fr", "quelle est la part des salariés à temps partiel ?",
     ("has", [100 * sum(r["Temps de travail"] < 100 for r in RH) / len(RH)])),
    ("rh_filter3", "rh", "fr", "salaire moyen des femmes cadres à Lyon",
     ("scalar", mean([r["Salaire brut"] for r in PAID if r["Sexe"] == "F" and r["Cadre"] and r["Site"] == "Lyon"]))),
    ("rh_min_max_service", "rh", "fr", "salaire le plus bas par service", ("rows", grp(PAID, "Service", "Salaire brut", min), "exact")),
    ("rh_en_distinct_jobs", "rh", "en", "how many different job titles are there?", ("scalar", len({r["Poste"] for r in RH}))),
    ("rh_summary_no", "rh", "fr", "résume ce fichier en trois phrases", ("none",)),
    ("rh_mail_no", "rh", "fr", "rédige un mail pour présenter ce fichier à la direction", ("none",)),
    # ---- export_magasins.csv (messy)
    ("m_total", "m", "fr", "quel est le CA TTC total ?", ("scalar", tot(M, "CA TTC"))),
    ("m_by_store", "m", "fr", "CA TTC par magasin", ("rows", grp(M, "Magasin", "CA TTC"), "exact")),
    ("m_margin_cat", "m", "fr", "marge moyenne par catégorie", ("rows", grp(M, "Catégorie", "Marge", mean), "exact")),
    ("m_monthly_lyon", "m", "fr", "évolution mensuelle du CA TTC à Lyon",
     ("series", ordered(grp([r for r in M if r["Magasin"] == "Lyon"], "Mois", "CA TTC")))),
    ("m_best_tickets", "m", "fr", "quel magasin a le plus de tickets ?", ("order", list(top(grp(M, "Magasin", "Nb tickets"), 1)))),
    ("m_q2", "m", "fr", "CA TTC du deuxième trimestre",
     ("has", [tot([r for r in M if "2025-04" <= r["Mois"] <= "2025-06"], "CA TTC")])),
    ("m_halves", "m", "fr", "compare le CA TTC du premier et du second semestre",
     ("has", [tot([r for r in M if r["Mois"] <= "2025-06"], "CA TTC"), tot([r for r in M if r["Mois"] > "2025-06"], "CA TTC")])),
    ("m_en_share_cat", "m", "en", "share of CA TTC by category", ("rows", share(grp(M, "Catégorie", "CA TTC")), "exact")),
    ("m_jan_dec", "m", "fr", "variation du CA TTC entre janvier et décembre",
     ("has", [pct(_m_month["2025-01"], _m_month["2025-12"])])),
    ("m_tickets_store_cat", "m", "fr", "nombre de tickets par magasin et par catégorie",
     ("rows", {s: list(grp([r for r in M if r["Magasin"] == s], "Catégorie", "Nb tickets").values())
               for s in {r["Magasin"] for r in M}}, "exact")),
    ("m_margin_rate", "m", "fr", "taux de marge moyen par magasin", ("rows", grp(M, "Magasin", "Taux de marge", mean), "exact")),
    ("m_ambiguous", "m", "fr", "CA par magasin", ("ask",)),
    ("m_missing", "m", "fr", "CA TTC par vendeur", ("ask",)),
    ("m_en_translate_no", "m", "en", "translate the column headers into English", ("none",)),
    # ---- budget_suivi.xlsx (three sheets)
    ("b_by_item", "b", "fr", "total des dépenses par poste", ("rows", _real_poste, "exact")),
    ("b_service_quarter", "b", "fr", "montant par service et par trimestre",
     ("rows", {s: list(grp([r for r in REAL if r["Service"] == s], quarter, "Montant").values()) for s in _real_service})),
    ("b_gap_service", "b", "fr", "écart entre le budget et le réalisé par service",
     ("rows", {s: [_budget_service[s], _real_service[s], _real_service[s] - _budget_service[s]] for s in _real_service}, "exact")),
    ("b_by_direction", "b", "fr", "dépenses par direction", ("rows", grp(REAL, lambda r: DIRECTION[r["Service"]], "Montant"), "exact")),
    ("b_top_supplier", "b", "fr", "quel fournisseur coûte le plus cher ?", ("order", list(top(grp(REAL, "Fournisseur", "Montant"), 1)))),
    ("b_monthly_it", "b", "fr", "dépenses mensuelles du service Informatique",
     ("series", ordered(grp([r for r in REAL if r["Service"] == "Informatique"], month, "Montant")))),
    ("b_en_top3", "b", "en", "top 3 suppliers by total amount", ("rows", top(grp(REAL, "Fournisseur", "Montant"), 3), "exact")),
    ("b_over", "b", "fr", "quels postes dépassent leur budget ?",
     ("rows", {p: [_real_poste[p]] for p in _real_poste if _real_poste[p] > _budget_poste[p]}, "exact")),
    ("b_rate", "b", "fr", "taux de consommation du budget par service",
     ("rows", {s: 100 * _real_service[s] / _budget_service[s] for s in _real_service}, "exact")),
    ("b_mean_item", "b", "fr", "montant moyen d'une dépense par poste", ("rows", grp(REAL, "Poste", "Montant", mean), "exact")),
]  # fmt: skip


# ---------------------------------------------------------------- the judge


def plain(s) -> str:
    return " ".join(unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().split())


def _nums(result: dict) -> list[float]:
    out = []
    for r in result.get("rows") or []:
        out += [float(x) for x in r if isinstance(x, int | float) and not isinstance(x, bool)]
    for k in ("scalar", "total", "change_pct", "r"):
        if isinstance(result.get(k), int | float):
            out.append(float(result[k]))
    out += [float(x) for x in result.get("totals") or [] if isinstance(x, int | float)]
    out += [float(x) for x in (result.get("figures") or {}).values() if isinstance(x, int | float)]
    return out


def near(a: float, b: float) -> bool:
    """Equal as shown: to the cent, or to one decimal for a percentage or an average the engine rounds."""
    return abs(a - b) <= 0.0051 + 1e-9 * abs(b) or (abs(b) < 1000 and abs(a - round(b, 1)) <= 1e-6) \
        or abs(a - round(b, 3)) <= 1e-9  # fmt: skip


def _in(v: float, xs: list[float]) -> bool:
    return any(near(x, float(v)) for x in xs)


def judge(result: dict | None, asked: bool, expect: tuple) -> str:
    kind = expect[0]
    if kind == "none":
        return "ok" if result is None and not asked else "wrong"
    if kind == "ask":
        return "ok" if asked and result is None else ("wrong" if result is not None else "none")
    if asked:
        return "asked"
    if result is None:
        return "none"
    rows = result.get("rows") or []
    nums = _nums(result)
    if kind == "scalar":
        return "ok" if len(rows) <= 1 and _in(expect[1], nums) else "wrong"
    if kind == "has":
        return "ok" if all(_in(v, nums) for v in expect[1]) else "wrong"
    if kind == "order":
        got = [plain(r[0]) for r in rows[: len(expect[1])]]
        return "ok" if got == [plain(x) for x in expect[1]] else "wrong"
    if kind == "series":
        want = expect[1]
        for j in range(1, max((len(r) for r in rows), default=0)):
            col = [r[j] for r in rows if j < len(r)]
            if len(col) == len(want) + 1 and col[0] is None:
                col = col[1:]  # a change column: no figure for the first period
            if len(col) == len(want) and all(isinstance(x, int | float) and near(float(x), w)
                                             for x, w in zip(col, want, strict=True)):  # fmt: skip
                return "ok"
        return "wrong"
    if kind == "rows":
        want = expect[1]
        by_label: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            cells = [float(x) for x in r[1:] if isinstance(x, int | float) and not isinstance(x, bool)]
            by_label[plain(r[0])] += cells
        heads = {plain(c): [float(r[j]) for r in rows if j < len(r) and isinstance(r[j], int | float)]
                 for j, c in enumerate(result.get("columns") or []) if j}  # fmt: skip
        if want and all(plain(k) in heads for k in want):
            by_label = heads  # the same cross-tab, turned (« Trimestre | Commercial | RH … »)
        for label, v in want.items():
            vs = v if isinstance(v, list) else [v]
            if not all(_in(x, by_label.get(plain(label), [])) for x in vs):
                return "wrong"
        if len(expect) > 2 and {plain(k) for k in want} != set(by_label):
            return "wrong"
        return "ok"
    raise ValueError(kind)


# ---------------------------------------------------------------- the run


def answer_of(prep) -> tuple[dict | None, bool, str]:
    """(result shown, whether Bird asked instead, a short description) of one prepared turn."""
    if prep is None:
        return None, False, ""
    ask = getattr(prep, "ask", None)
    if ask:
        return None, True, "ask: " + str(ask.get("question"))[:80]
    res = getattr(prep, "result", None)
    if res is None:
        return None, False, ""
    return res, False, str(res.get("title") or "")[:80]


def run_case(case, llm=None, tok=None, mode="rules", structured="", budget=60.0) -> dict:
    from birds.harness.analysis import hooks

    cid, fx, lang, text, expect = case
    prep = hooks.prepare(DATA, [FILES[fx]], text, lang, llm=llm, tok=tok, mode=mode, structured=structured,
                         budget=budget)  # fmt: skip
    result, asked, what = answer_of(prep)
    planned = getattr(prep, "planned", None) or {}
    return {"id": cid, "file": FILES[fx], "lang": lang, "text": text, "verdict": judge(result, asked, expect),
            "expect": expect[0], "shown": what, "source": planned.get("source"),
            "plan": (getattr(prep, "plan", None) or {}).get("query") if prep is not None else None}  # fmt: skip


def summarize(rows: list[dict]) -> dict:
    out = {"cases": len(rows)}
    for v in ("ok", "wrong", "none", "asked"):
        out[v] = sum(r["verdict"] == v for r in rows)
    out["by_file"] = {f: f"{sum(r['verdict'] == 'ok' for r in rows if r['file'] == f)}/"
                         f"{sum(r['file'] == f for r in rows)}" for f in FILES.values()
                      if any(r["file"] == f for r in rows)}  # fmt: skip
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("BIRD_BASE_URL", ""))
    ap.add_argument("--model", default=os.environ.get("BIRD_MODEL", "bird-s-4b"))
    ap.add_argument("--rules", action="store_true", help="the fixed rules only, no network")
    ap.add_argument("--live", action="store_true", help="the 36 cases of the live before / after (LIVE)")
    ap.add_argument("--only", default="", help="case ids starting with one of these (comma separated)")
    ap.add_argument("--structured", default="structured_outputs")
    ap.add_argument("--mode", choices=["model", "hybrid"], default="hybrid")
    ap.add_argument("--budget", type=float, default=60.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    cases = [c for c in CASES if not a.only or c[0].startswith(tuple(a.only.split(",")))]
    if a.live:
        cases = [c for c in cases if c[0] in LIVE]
    llm = tok = None
    if not a.rules:
        if not a.base_url:
            ap.error("--base-url (or BIRD_BASE_URL) is required, or --rules")
        from birds.harness.llm import CompletionsClient
        from birds.harness.template import TemplateTokenizer

        tok = TemplateTokenizer()
        llm = CompletionsClient(a.base_url, a.model, os.environ.get("BIRD_API_KEY") or None, timeout=180.0)
    rows = []
    for c in cases:
        row = run_case(c, llm, tok, "rules" if a.rules else a.mode, "" if a.structured == "none" else a.structured,
                       a.budget)  # fmt: skip
        rows.append(row)
        print(f"{row['verdict']:6} {row['id']:24} {row['text'][:58]:58} → {row['shown']}", file=sys.stderr, flush=True)
    print(json.dumps(summarize(rows), ensure_ascii=False))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
