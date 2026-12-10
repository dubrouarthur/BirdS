"""How a result was computed, in one line the card shows under it: the formula in words, the filters, the rows
counted, and what the reader did to the file on the way (spellings read as one group, a column looked up in another
sheet). Written by the harness from the query it ran: never by the model.

    Somme de « CA (€) » par « Région » ; part = valeur ÷ total × 100. Filtres : Date en 2025. 268 lignes utilisées
    sur 480 (212 hors filtres).
"""

from __future__ import annotations

from birds.harness.analysis.cells import fmt_number
from birds.harness.analysis.profile import Frame

_AGG = {
    "fr": {"sum": "Somme de « {m} »", "mean": "Moyenne de « {m} » (somme ÷ nombre de valeurs)",
           "median": "Médiane de « {m} » (valeur du milieu)", "count": "Nombre de lignes",
           "distinct": "Nombre de valeurs différentes de « {m} »", "min": "Minimum de « {m} »",
           "max": "Maximum de « {m} »"},
    "en": {"sum": "Sum of “{m}”", "mean": "Mean of “{m}” (sum ÷ number of values)",
           "median": "Median of “{m}” (middle value)", "count": "Number of rows",
           "distinct": "Number of different values of “{m}”", "min": "Minimum of “{m}”", "max": "Maximum of “{m}”"},
}  # fmt: skip
_W = {
    "fr": {"by": " par « {x} »", "per_period": " par {x}", "pivot": " et par « {x} »",
           "share": "part = valeur ÷ total des groupes × 100",
           "change": "évolution = (période − période précédente) ÷ |période précédente| × 100",
           "cumul": "cumul = somme depuis la première période", "window": "moyenne mobile sur {n} périodes",
           "top": "les {n} premiers", "bottom": "les {n} derniers", "tied": "{n} autre(s) à égalité à la dernière place",
           "rank": "rang : les ex æquo partagent leur place", "per": "{lead} « {by} » dans chaque « {per} »",
           "against": "écart = valeur − « {ref} » (feuille « {sheet} », {rows} lignes) ; consommé = valeur ÷ « {ref} » × 100",
           "over": "seulement les dépassements (écart > 0)", "under": "seulement en dessous (écart < 0)",
           "part": "Part = lignes retenues ÷ lignes du tableau × 100, soit {a} ÷ {b}",
           "part_sum": "Part = somme de « {m} » des lignes retenues ÷ somme du tableau × 100, soit {a} ÷ {b}",
           "out_span": "{n} hors filtres et périodes",
           "compare": "même calcul sur chaque période ; évolution = (2e − 1re) ÷ |1re| × 100",
           "corr": "Coefficient de corrélation de Pearson entre « {x} » et « {y} » (de −1 à 1)",
           "describe": "Quartiles de « {m} » par interpolation linéaire",
           "outliers": "Règle de Tukey sur « {m} » : hors de [Q1 − 1,5 × écart interquartile ; Q3 + 1,5 × écart "
                       "interquartile], soit hors de [{lo} ; {hi}]",
           "outliers_few": "Règle de Tukey sur « {m} » : pas assez de valeurs",
           "rows_desc": "Lignes triées par « {m} » décroissant", "rows_asc": "Lignes triées par « {m} » croissant",
           "measures": "{agg} de chaque colonne", "filters": "Filtres : {x}", "rows": "lignes", "values": "valeurs",
           "used": "{u} lignes utilisées sur {t}", "used1": "1 ligne utilisée sur {t}", "all": "les {t} lignes utilisées",
           "out": "{n} hors filtres", "empty": "{n} sans valeur",
           "merged": "Libellés regroupés : {x}", "lookup": "« {c} » lu dans la feuille « {s} »"},
    "en": {"by": " by “{x}”", "per_period": " by {x}", "pivot": " and by “{x}”",
           "share": "share = value ÷ total of the groups × 100",
           "change": "change = (period − previous period) ÷ |previous period| × 100",
           "cumul": "running total = sum since the first period", "window": "moving average over {n} periods",
           "top": "the first {n}", "bottom": "the last {n}", "tied": "{n} more tied at the last place",
           "rank": "rank: ties share their place", "per": "{lead} “{by}” within each “{per}”",
           "against": "gap = value − “{ref}” (sheet “{sheet}”, {rows} rows); used = value ÷ “{ref}” × 100",
           "over": "only those over (gap > 0)", "under": "only those under (gap < 0)",
           "part": "Share = rows kept ÷ rows of the table × 100, that is {a} ÷ {b}",
           "part_sum": "Share = sum of “{m}” over the rows kept ÷ sum over the table × 100, that is {a} ÷ {b}",
           "out_span": "{n} outside the filters and periods",
           "compare": "same computation over each period; change = (2nd − 1st) ÷ |1st| × 100",
           "corr": "Pearson correlation coefficient between “{x}” and “{y}” (from −1 to 1)",
           "describe": "Quartiles of “{m}” by linear interpolation",
           "outliers": "Tukey's rule on “{m}”: outside [Q1 − 1.5 × interquartile range; Q3 + 1.5 × interquartile "
                       "range], that is outside [{lo}; {hi}]",
           "outliers_few": "Tukey's rule on “{m}”: not enough values",
           "rows_desc": "Rows sorted by “{m}”, highest first", "rows_asc": "Rows sorted by “{m}”, lowest first",
           "measures": "{agg} of each column", "filters": "Filters: {x}", "rows": "rows", "values": "values",
           "used": "{u} rows used out of {t}", "used1": "1 row used out of {t}", "all": "all {t} rows used",
           "out": "{n} outside the filters", "empty": "{n} without a value",
           "merged": "Spellings grouped: {x}", "lookup": "“{c}” read from the sheet “{s}”"},
}  # fmt: skip


def method_line(f: Frame, q: dict, res: dict, lang: str = "fr") -> str:
    from birds.harness.analysis import query as Q
    from birds.harness.analysis.query_more import filters_text

    lg = "en" if lang == "en" else "fr"
    w, n = _W[lg], lambda x: fmt_number(x, lg)  # noqa: E731
    op = q["op"]
    parts: list[str] = []
    if op == "corr":
        head = w["corr"].format(x=q["x"], y=q["y"])
    elif op == "describe":
        head = w["describe"].format(m=q["measure"])
    elif op == "outliers":
        fig = res.get("figures") or {}
        head = w["outliers"].format(m=q["measure"], lo=n(fig["low"]), hi=n(fig["high"])) if "low" in fig else \
            w["outliers_few"].format(m=q["measure"])  # fmt: skip
    elif op == "rows":
        head = w["rows_desc" if q["sort"] == "desc" else "rows_asc"].format(m=q["measure"])
        parts.append(w["top" if q["sort"] == "desc" else "bottom"].format(n=q["top"]))
    elif q.get("measures"):
        head = w["measures"].format(agg=_AGG[lg][q["agg"]].format(m="…").split(" ")[0])
    elif q.get("share") and not q.get("by") and not q.get("period"):
        fig = res.get("figures") or {}
        head = w["part" if q["agg"] == "count" else "part_sum"].format(m=q.get("measure"), a=n(fig.get("part")),
                                                                       b=n(fig.get("whole")))  # fmt: skip
    else:
        head = _AGG[lg][q["agg"]].format(m=q.get("measure") or "")
        if q["agg"] == "distinct" and not q.get("measure"):
            head = _AGG[lg]["count"]
        if q.get("per"):
            lead = w["top" if q["sort"] == "desc" else "bottom"].format(n=q["top"])
            parts.append(w["per"].format(lead=lead, by=q["by"], per=q["per"]))
        else:
            _, periods = Q._names(lg)
            if q.get("period") and op == "aggregate":
                head += w["per_period"].format(x=periods[q["period"]])
            if q.get("by"):
                head += (w["pivot"] if q.get("period") and op == "aggregate" else w["by"]).format(x=q["by"])
            if q.get("pivot"):
                head += w["pivot"].format(x=q["pivot"])
        if op == "compare":
            parts.append(w["compare"])
        if q.get("share"):
            parts.append(w["share"])
        if q.get("window"):
            parts.append(w["window"].format(n=q["window"]))
        if q.get("change"):
            parts.append(w["change"])
        if q.get("cumulative"):
            parts.append(w["cumul"])
        if q.get("against"):
            other = res.get("other") or {}
            parts.append(w["against"].format(ref=q["against"], sheet=other.get("sheet", ""), rows=n(other.get("rows"))))
            if q.get("only"):
                parts.append(w[q["only"]])
        if q.get("top") and not q.get("per"):
            parts.append(w["top" if q.get("sort") != "asc" else "bottom"].format(n=q["top"]))
        if q.get("rank"):
            parts.append(w["rank"])
    if res.get("tied"):
        parts.append(w["tied"].format(n=res["tied"]))
    out = [" ; ".join([head, *parts]) if lg == "fr" else "; ".join([head, *parts])]
    if q.get("filters"):
        out.append(w["filters"].format(x=filters_text(f, q["filters"], lg)))
    total, kept, used = res.get("n_total", f.n), res.get("n", f.n), res.get("n_used", f.n)
    if used == total:
        rows = w["all"].format(t=n(total))
        rows = rows[0].upper() + rows[1:]
    else:
        rows = (w["used1"] if used == 1 else w["used"]).format(u=n(used), t=n(total))
        why = []
        if total - kept > 0:
            why.append(w["out_span" if op == "compare" else "out"].format(n=n(total - kept)))
        if kept - used > 0:
            why.append(w["empty"].format(n=n(kept - used)))
        if why:
            rows += f" ({', '.join(why)})"
    out.append(rows)
    names = [q.get(k) for k in ("by", "pivot", "per")] + [x["col"] for x in q.get("filters") or []]
    merged, looked = [], []
    for name in dict.fromkeys(x for x in names if x):
        c = f.col(name)
        for kept_as, others in list(c.merged.items())[:3]:
            merged.append(f"{kept_as} ({', '.join(others[:3])})")
        if c.sheet:
            looked.append(w["lookup"].format(c=c.name, s=c.sheet))
    if merged:
        more = sum(len(f.col(x).merged) for x in dict.fromkeys(x for x in names if x)) - len(merged)
        out.append(w["merged"].format(x=", ".join(merged) + (f" (+{more})" if more > 0 else "")))
    out += looked
    return ". ".join(out) + "."
