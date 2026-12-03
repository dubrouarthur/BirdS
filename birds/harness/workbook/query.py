"""Queries on the workbook's own tables, computed by the harness: a short pipeline of typed steps (filter, join
across sheets, lookup, computed column, group, pivot, sort, top, distinct, select), validated before it runs.

Every output row keeps its provenance: the source rows that fed it (« Ventes!F4,F6,F11 »), so the card can say
« Calculé par Bird sur Ventes!A3:H15 (12 lignes) » and each figure can be traced. ``write_result`` writes a result
into the workbook — as live formulas (SUMIFS / COUNTIFS / AVERAGEIFS, checked by the evaluator against the computed
values) or as values.
"""

from __future__ import annotations

import datetime as dt
import math
import statistics
from collections import defaultdict

from birds.harness.analysis.cells import plain
from birds.harness.workbook import formula as F
from birds.harness.workbook import values as V
from birds.harness.workbook.numfmt import from_serial, is_date_format, to_serial
from birds.harness.workbook.refs import Area, cell_name, col_letter, compress, quote_sheet

MAX_STEPS = 8
MAX_CONDS = 3
MAX_AGGS = 6
MAX_GROUPS = 60
MAX_IN = 50_000
MAX_SHOWN = 5_000
CMPS = ("eq", "ne", "gt", "ge", "lt", "le", "in", "contains", "starts", "empty", "not_empty", "between", "year", "month")
FNS = ("sum", "mean", "median", "count", "distinct", "min", "max")
STEP_OPS = ("filter", "join", "lookup", "compute", "group", "pivot", "sort", "top", "distinct", "select")
CHARTS = ("auto", "bar", "hbar", "line", "area", "scatter", "donut", "stacked", "combo", "heatmap", "none")
FN_FR = {"sum": "total", "mean": "moyenne", "median": "médiane", "count": "nombre", "distinct": "nb distinct",
         "min": "minimum", "max": "maximum"}  # fmt: skip
FN_EN = {"sum": "total", "mean": "average", "median": "median", "count": "count", "distinct": "distinct count",
         "min": "minimum", "max": "maximum"}  # fmt: skip


class QueryError(ValueError):
    def __init__(self, msg: str, fr: str = ""):
        super().__init__(msg)
        self.fr = fr or msg


class _Rows:
    def __init__(self, cols: list[str], rows: list[dict], fmts: dict, label: str, sheet: str):
        self.cols, self.rows, self.fmts, self.label, self.sheet = cols, rows, fmts, label, sheet


def _source(state, src) -> _Rows:
    from birds.harness.workbook.model import Region

    if not isinstance(src, dict) or len(src) != 1:
        raise QueryError("source: {region|table|name}", "source : {region|table|name}")
    kind, ref = next(iter(src.items()))
    m = state.map
    g: Region | None = None
    if kind == "table":
        g = next((x for x in m.all_regions() if x.table and x.table.lower() == str(ref).lower()), None)
    elif kind in ("region", "name"):
        if kind == "name":
            nref = state.book.name_ref(str(ref))
            ref = nref or ref
        g = m.region(str(ref))
    if g is None:
        raise QueryError(f"unknown source {ref!r}", f"source inconnue « {ref} »")
    if g.n > MAX_IN:
        raise QueryError("more than 50 000 rows", "plus de 50 000 lignes")
    book = state.book
    cols = [ci.header for ci in g.columns]
    fmts = {ci.header: ci.fmt for ci in g.columns}
    rows = []
    for r in range(g.r0, g.r1 + 1):
        row = {}
        empty = True
        for ci in g.columns:
            v = book.value(g.sheet, r, ci.c)
            if isinstance(v, float) and is_date_format(book.fmt(g.sheet, r, ci.c)):
                v = from_serial(v)
            if v is not None:
                empty = False
            row[ci.header] = v
        if empty:
            continue
        row["_src"] = [(g.sheet, r)]
        rows.append(row)
    return _Rows(cols, rows, fmts, Area(g.sheet, g.header, g.c0, g.r1, g.c1).text(), g.sheet)


def _col(t: _Rows, name) -> str:
    if not isinstance(name, str):
        raise QueryError("a column name is needed", "il faut un nom de colonne")
    if name in t.cols:
        return name
    k = plain(name)
    for c in t.cols:
        if plain(c) == k:
            return c
    raise QueryError(f"unknown column {name!r}", f"colonne inconnue « {name} »")


def _num(v):
    if isinstance(v, dt.datetime | dt.date):
        return to_serial(v)
    x = V.num(v) if v is not None else None
    return x if V.is_num(x) else None


def _match(v, cmp: str, target) -> bool:
    if cmp == "empty":
        return v is None or v == ""
    if cmp == "not_empty":
        return not (v is None or v == "")
    if v is None:
        return cmp == "ne"
    if cmp in ("year", "month"):
        if not isinstance(v, dt.datetime | dt.date):
            return False
        want = target if isinstance(target, list) else [target]
        got = v.year if cmp == "year" else v.month
        return any(_num(w) == got for w in want)
    if cmp == "in":
        items = target if isinstance(target, list) else [target]
        return any(_eq(v, x) for x in items)
    if cmp == "contains":
        return plain(str(target)) in plain(str(v))
    if cmp == "starts":
        return plain(str(v)).startswith(plain(str(target)))
    if cmp == "between":
        if not isinstance(target, list) or len(target) != 2:
            raise QueryError("between: [low, high]", "between : [bas, haut]")
        return _cmp(v, target[0]) >= 0 and _cmp(v, target[1]) <= 0
    k = _cmp(v, target)
    return {"eq": k == 0, "ne": k != 0, "gt": k > 0, "ge": k >= 0, "lt": k < 0, "le": k <= 0}[cmp]


def _eq(a, b) -> bool:
    return _cmp(a, b) == 0


def _cmp(a, b) -> int:
    na, nb = _num(a), _num(b)
    if isinstance(b, str) and isinstance(a, dt.datetime | dt.date):
        from birds.harness.workbook.ops import _parse_date_text

        d = _parse_date_text(b)
        nb = to_serial(d) if d else None
    if na is not None and nb is not None and not (isinstance(a, str) and isinstance(b, str)):
        return (na > nb) - (na < nb)
    sa, sb = plain(str(a)), plain(str(b))
    return (sa > sb) - (sa < sb)


def _agg(xs: list, fn: str):
    if fn == "count":
        return float(len([x for x in xs if x is not None]))
    if fn == "distinct":
        return float(len({plain(str(x)) for x in xs if x is not None}))
    nums = [n for n in (_num(x) for x in xs) if n is not None]
    if not nums:
        return None
    if fn == "sum":
        return math.fsum(nums)
    if fn == "mean":
        return math.fsum(nums) / len(nums)
    if fn == "median":
        return float(statistics.median(nums))
    if fn == "min":
        return min(nums)
    return max(nums)


def _key(v):
    if isinstance(v, dt.datetime | dt.date):
        return ("d", to_serial(v))
    if isinstance(v, str):
        return ("s", plain(v))
    return ("n", v)


def run_query(state, q: dict, lang: str = "fr") -> dict:
    """The result of query ``q``: {title, columns, rows, cite, source, n_in, kind, unit, notes}."""
    if not isinstance(q, dict):
        raise QueryError("a query is an object", "une requête est un objet")
    extra = set(q) - {"source", "steps", "chart"}
    if extra:
        raise QueryError(f"unknown keys {sorted(extra)}", f"clés inconnues {sorted(extra)}")
    steps = q.get("steps") or []
    if not isinstance(steps, list) or len(steps) > MAX_STEPS:
        raise QueryError(f"at most {MAX_STEPS} steps", f"{MAX_STEPS} étapes au plus")
    if q.get("chart") is not None and q.get("chart") not in CHARTS:
        raise QueryError("unknown chart", "graphique inconnu")
    t = _source(state, q.get("source"))
    n_in = len(t.rows)
    source_label = t.label
    notes: list[str] = []
    kind = "table"
    title_parts: list[str] = []
    fr = lang != "en"
    unit = ""
    group_info: dict | None = None
    filters: list = []
    for st in steps:
        if not isinstance(st, dict) or st.get("op") not in STEP_OPS:
            raise QueryError("unknown step", "étape inconnue")
        op = st["op"]
        if op == "filter":
            where = st.get("where") or []
            if not isinstance(where, list) or not 1 <= len(where) <= MAX_CONDS:
                raise QueryError("filter: 1 to 3 conditions", "filtre : 1 à 3 conditions")
            conds = []
            for w in where:
                if not isinstance(w, dict) or w.get("cmp") not in CMPS:
                    raise QueryError("filter: {col, cmp, value}", "filtre : {col, cmp, value}")
                conds.append((_col(t, w.get("col")), w["cmp"], w.get("value")))
            mode_any = st.get("mode") == "any"
            keep = []
            for row in t.rows:
                hits = [_match(row.get(c), cmp, v) for c, cmp, v in conds]
                if (any(hits) if mode_any else all(hits)):
                    keep.append(row)
            t.rows = keep
            for c, cmp, v in conds:
                filters.append((c, cmp, v))
                sym = {"eq": "=", "ne": "≠", "gt": ">", "ge": "≥", "lt": "<", "le": "≤"}.get(cmp, cmp)
                notes.append(f"{c} {sym} {v if not isinstance(v, list) else ', '.join(map(str, v))}")
        elif op in ("join", "lookup"):
            other_src = st.get("with") if op == "join" else st.get("in")
            o = _source(state, other_src)
            if op == "join":
                on = st.get("on") or []
                if not isinstance(on, list) or not 1 <= len(on) <= 2 or not all(isinstance(p, list) and len(p) == 2
                                                                                 for p in on):  # fmt: skip
                    raise QueryError("join on [[left, right]]", "jointure : on [[gauche, droite]]")
                pairs = [(_col(t, a), _col(o, b)) for a, b in on]
                take = [_col(o, c) for c in st.get("take") or [c for c in o.cols if c not in {b for _, b in pairs}]]
                how = st.get("how") or "left"
            else:
                pairs = [(_col(t, st.get("key")), _col(o, st.get("match")))]
                take = [_col(o, st.get("return"))]
                how = "left"
            index: dict = {}
            for orow in o.rows:
                index.setdefault(tuple(_key(orow.get(b)) for _, b in pairs), orow)
            out_rows = []
            for row in t.rows:
                hit = index.get(tuple(_key(row.get(a)) for a, _ in pairs))
                if hit is None and how == "inner":
                    continue
                new = dict(row)
                for c in take:
                    name = st.get("as") if op == "lookup" and st.get("as") else c
                    new[name] = hit.get(c) if hit else None
                if hit:
                    new["_src"] = row["_src"] + hit["_src"]
                out_rows.append(new)
            for c in take:
                name = st.get("as") if op == "lookup" and st.get("as") else c
                if name not in t.cols:
                    t.cols.append(name)
                    t.fmts[name] = o.fmts.get(c, "")
            t.rows = out_rows
            notes.append(("jointure avec " if fr else "joined with ") + o.label)
        elif op == "compute":
            name = str(st.get("as") or "").strip()[:60]
            expr = str(st.get("expr") or "")
            if not name or not expr:
                raise QueryError("compute: {as, expr}", "calcul : {as, expr}")
            import re

            refs = re.findall(r"\[([^\[\]]+)\]", expr)
            cols = {r: _col(t, r) for r in refs}
            eng = F.Engine(state.book)
            for row in t.rows:
                text = expr if expr.startswith("=") else "=" + expr
                for r_, c in cols.items():
                    text = text.replace(f"[{r_}]", _literal(row.get(c)))
                v = eng.formula(F.to_store(text), t.sheet, 1, 1)
                row[name] = None if isinstance(v, V.XLError) else v
            if name not in t.cols:
                t.cols.append(name)
        elif op == "group":
            by = [_col(t, b) for b in (st.get("by") or [])]
            aggs = st.get("aggs") or [{"fn": "count"}]
            if len(by) > 2 or not 1 <= len(aggs) <= MAX_AGGS:
                raise QueryError("group: 0 to 2 keys, 1 to 6 aggregates", "regroupement : 0 à 2 clés, 1 à 6 agrégats")
            specs = []
            for a in aggs:
                fn = a.get("fn") or "sum"
                if fn not in FNS:
                    raise QueryError(f"unknown function {fn!r}", f"fonction inconnue « {fn} »")
                col = _col(t, a["col"]) if a.get("col") else None
                if col is None and fn != "count":
                    raise QueryError("an aggregate needs a column", "un agrégat demande une colonne")
                label = a.get("as") or (f"{col} ({(FN_FR if fr else FN_EN)[fn]})" if col and fn != "sum" else
                                        col or ("Nombre" if fr else "Count"))  # fmt: skip
                specs.append((col, fn, str(label)[:60]))
            groups: dict = defaultdict(list)
            labels: dict = {}
            for row in t.rows:
                k = tuple(_key(row.get(b)) for b in by)
                groups[k].append(row)
                labels.setdefault(k, [row.get(b) for b in by])
            if len(groups) > MAX_GROUPS and by:
                raise QueryError(f"more than {MAX_GROUPS} groups", f"plus de {MAX_GROUPS} groupes")
            new_rows = []
            for k, rows in groups.items():
                out = {b: labels[k][i] for i, b in enumerate(by)}
                for col, fn, label in specs:
                    out[label] = _agg([r.get(col) for r in rows] if col else [1] * len(rows), fn)
                out["_src"] = [s for r in rows for s in r["_src"]]
                new_rows.append(out)
            t.cols = by + [s[2] for s in specs]
            t.fmts = {**{b: t.fmts.get(b, "") for b in by}, **{s[2]: (t.fmts.get(s[0], "") if s[1] not in
                                                                    ("count", "distinct") else "0") for s in specs}}  # fmt: skip
            t.rows = new_rows
            first = specs[0]
            unit = "€" if "€" in (t.fmts.get(first[2]) or "") else ""
            kind = "category" if by else "scalar"
            if by and any(isinstance(labels[k][0], dt.datetime | dt.date) for k in labels):
                kind = "time"
            group_info = {"by": by, "specs": specs, "filters": list(filters), "source": source_label}
            title_parts = [f"{first[2]}" + ((" par " if fr else " by ") + " et ".join(by) if by else "")]
        elif op == "pivot":
            rows_c, cols_c, val_c = _col(t, st.get("rows")), _col(t, st.get("cols")), _col(t, st.get("value"))
            fn = st.get("fn") or "sum"
            if fn not in FNS:
                raise QueryError(f"unknown function {fn!r}", f"fonction inconnue « {fn} »")
            cells: dict = defaultdict(list)
            srcs: dict = defaultdict(list)
            rlab, clab = {}, {}
            for row in t.rows:
                rk, ck = _key(row.get(rows_c)), _key(row.get(cols_c))
                rlab.setdefault(rk, row.get(rows_c))
                clab.setdefault(ck, row.get(cols_c))
                cells[(rk, ck)].append(row.get(val_c))
                srcs[rk] += row["_src"]
            if len(rlab) > MAX_GROUPS or len(clab) > 24:
                raise QueryError("too many groups for a pivot", "trop de groupes pour un tableau croisé")
            ckeys = sorted(clab, key=lambda k: (k[0], k[1] if k[1] is not None else ""))
            new_rows = []
            for rk in sorted(rlab, key=lambda k: (k[0], k[1] if k[1] is not None else "")):
                out = {rows_c: rlab[rk]}
                for ck in ckeys:
                    out[str(clab[ck])] = _agg(cells.get((rk, ck), []), fn)
                out["_src"] = srcs[rk]
                new_rows.append(out)
            t.cols = [rows_c] + [str(clab[ck]) for ck in ckeys]
            fmt = t.fmts.get(val_c, "")
            t.fmts = {c: fmt for c in t.cols}
            t.rows = new_rows
            kind = "pivot"
            unit = "€" if "€" in fmt else ""
            group_info = {"pivot": (rows_c, cols_c, val_c, fn), "filters": list(filters), "source": source_label}
            title_parts = [f"{val_c} ({(FN_FR if fr else FN_EN)[fn]}) " + (f"par {rows_c} et {cols_c}" if fr else
                                                                        f"by {rows_c} and {cols_c}")]  # fmt: skip
        elif op == "sort":
            by = st.get("by") or []
            if not isinstance(by, list) or not 1 <= len(by) <= 3:
                raise QueryError("sort by 1 to 3 columns", "tri : 1 à 3 colonnes")
            for b in reversed(by):
                c = _col(t, b.get("col"))
                desc = b.get("dir") == "desc"
                present = [r for r in t.rows if r.get(c) is not None]
                missing = [r for r in t.rows if r.get(c) is None]
                present.sort(key=lambda r: _key(r.get(c)), reverse=desc)
                t.rows = present + missing
            if kind == "category":
                kind = "ranking"
        elif op == "top":
            n = st.get("n")
            if not isinstance(n, int) or not 1 <= n <= 1000:
                raise QueryError("top: n from 1 to 1000", "top : n de 1 à 1000")
            t.rows = t.rows[:n]
            notes.append(f"top {n}")
        elif op == "distinct":
            cols = [_col(t, c) for c in st.get("cols") or t.cols]
            seen: dict = {}
            for row in t.rows:
                k = tuple(_key(row.get(c)) for c in cols)
                if k in seen:
                    seen[k]["_src"] += row["_src"]
                else:
                    seen[k] = {**{c: row.get(c) for c in cols}, "_src": list(row["_src"])}
            t.rows = list(seen.values())
            t.cols = cols
        elif op == "select":
            cols = [_col(t, c) for c in st.get("cols") or []]
            if not cols:
                raise QueryError("select: columns", "sélection : colonnes")
            t.cols = cols
    rows_out = t.rows[:MAX_SHOWN]
    cite = [compress([(r, 1) for s, r in row["_src"] if s == t.sheet], None, 3) for row in rows_out]
    cite = [_cite_text(row["_src"], state) for row in rows_out]
    title = title_parts[0] if title_parts else (("Lignes de " if fr else "Rows of ") + source_label)
    if notes and title_parts:
        title += " (" + ", ".join(notes[:3]) + ")"
    columns = list(t.cols)
    data = [[_out(row.get(c)) for c in columns] for row in rows_out]
    used_rows = sorted({(s, r) for row in t.rows for s, r in row["_src"]})
    return {"title": title, "columns": columns, "rows": data, "cite": cite, "source": source_label, "n_in": n_in,
            "n_out": len(t.rows), "n_used": len(used_rows), "kind": kind, "unit": unit, "notes": notes,
            "fmts": [t.fmts.get(c, "") for c in columns], "shown": len(rows_out), "group": group_info,
            "chart": q.get("chart") or "auto"}  # fmt: skip


def _cite_text(src: list, state) -> str:
    by_sheet: dict = defaultdict(list)
    for s, r in src:
        by_sheet[s].append(r)
    parts = []
    for s, rows in by_sheet.items():
        rows = sorted(set(rows))
        runs, start, prev = [], rows[0], rows[0]
        for r in rows[1:] + [None]:
            if r is not None and r == prev + 1:
                prev = r
                continue
            runs.append(f"{start}" if start == prev else f"{start}-{prev}")
            if r is not None:
                start = prev = r
        label = "lignes" if len(rows) > 1 else "ligne"
        parts.append(f"{quote_sheet(s)}!{label} " + ",".join(runs[:6]) + ("…" if len(runs) > 6 else ""))
    return " ; ".join(parts)


def _literal(v) -> str:
    if v is None:
        return "0"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, dt.datetime | dt.date):
        return repr(to_serial(v))
    if isinstance(v, int | float):
        return repr(float(v))
    if isinstance(v, V.XLError):
        return v.code
    return '"' + str(v).replace('"', '""') + '"'


def _out(v):
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d") if not (v.hour or v.minute) else v.isoformat(timespec="minutes")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 10)
    if isinstance(v, V.XLError):
        return v.code
    return v


def chart_of(res: dict, lang: str, name: str) -> dict | None:
    """The chart of a grouped result (the existing chart rules: bars, a line over time, stacked for a pivot)."""
    if res["kind"] not in ("category", "ranking", "time", "pivot") or not res["rows"] or res.get("chart") == "none":
        return None
    from birds.harness.analysis.charts import chart_from_result
    from birds.harness.analysis.hooks import _chart_type

    width = 2 if res["kind"] != "pivot" else len(res["columns"])
    rows = [r[:width] for r in res["rows"] if all(isinstance(x, int | float) or x is None for x in r[1:width])]
    if not rows:
        return None
    fake = {"kind": res["kind"] if res["kind"] != "pivot" else "category", "columns": res["columns"][:width],
            "rows": rows, "title": res["title"], "unit": res["unit"], "query": {}}  # fmt: skip
    want = res.get("chart") if res.get("chart") not in (None, "auto") else None
    try:
        spec = chart_from_result(fake, lang, "analysis", name, type_=_chart_type({"chart": want}, fake) if want else None)
    except Exception:  # noqa: BLE001 - a result the chart rules refuse: the grid alone
        return None
    spec["id"] = "wbq"
    return spec


# ---------------------------------------------------------------- writing a result into the workbook


def write_result(state, res: dict, sheet: str, r0: int, c0: int, *, as_formulas: bool, touched: set) -> dict:
    from openpyxl.styles import Font, PatternFill

    ws = state.wb[sheet]
    cols, rows = res["columns"], res["rows"]
    if len(rows) > 5000 or len(cols) > 60:
        raise QueryError("result too large to write", "résultat trop grand pour être écrit")
    for j, c in enumerate(cols):
        cell = ws.cell(r0, c0 + j, str(c))
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DCE6F2")
        touched.add((sheet, r0, c0 + j))
    info = res.get("group") or {}
    plan = _formula_plan(state, info) if as_formulas else None
    n_formulas = 0
    fn_used = None
    unchecked = []
    for i, row in enumerate(rows):
        r = r0 + 1 + i
        for j, v in enumerate(row):
            c = c0 + j
            cell = ws.cell(r, c)
            if plan and j >= len(info.get("by") or []) and plan.get(j) is not None:
                f = plan[j](r, c0)
                cell.value = f
                n_formulas += 1
                fn_used = plan["fn"]
            else:
                if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
                    v = "'" + v
                if isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-":
                    try:
                        v = dt.datetime.fromisoformat(v)
                        cell.number_format = "dd/mm/yyyy"
                    except ValueError:
                        pass
                cell.value = v
            fmt = (res.get("fmts") or [""] * len(cols))[j]
            if fmt and fmt != "General" and not isinstance(cell.value, dt.datetime):
                cell.number_format = fmt
            touched.add((sheet, r, c))
    for j in range(len(cols)):
        width = max([len(str(cols[j]))] + [len(str(row[j])) for row in rows[:200]]) * 1.2 + 2
        ws.column_dimensions[col_letter(c0 + j)].width = max(10, min(40, width))
    if n_formulas:  # the gate: the formulas give the values the harness computed
        state.refresh()
        eng = F.Engine(state.book)
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                if plan.get(j) is None or j < len(info.get("by") or []):
                    continue
                got = eng.value(sheet, r0 + 1 + i, c0 + j)
                want = v if v is not None else 0.0
                if not (isinstance(got, float) and isinstance(want, int | float) and abs(got - want) <= 1e-6 *
                        max(1, abs(want))):  # fmt: skip
                    for ii, rr in enumerate(rows):  # the formulas do not reproduce the result: the values instead
                        for jj, vv in enumerate(rr):
                            if plan.get(jj) is not None and jj >= len(info.get("by") or []):
                                ws.cell(r0 + 1 + ii, c0 + jj).value = vv
                    n_formulas, fn_used = 0, None
                    break
            if not n_formulas:
                break
    end = cell_name(r0 + len(rows), c0 + len(cols) - 1)
    return {"range": f"{quote_sheet(sheet)}!{cell_name(r0, c0)}:{end}", "formulas": n_formulas, "n": len(rows),
            "fn": fn_used, "unchecked": unchecked}  # fmt: skip


def _formula_plan(state, info: dict) -> dict | None:
    """Column index → a function (row, first col) giving the SUMIFS / COUNTIFS / AVERAGEIFS formula of a grouped
    result, when the group comes straight from one region (filters « = » only, no join, no computed column)."""
    from birds.harness.workbook.refs import parse_area

    if not info or "by" not in info or len(info["by"]) != 1 or not info.get("source"):
        return None
    if any(cmp != "eq" for _, cmp, _ in info.get("filters") or []):
        return None
    try:
        src = parse_area(info["source"])
    except Exception:  # noqa: BLE001
        return None
    g = state.map.region(info["source"])
    if g is None:
        return None

    def col_range(name):
        ci = g.col(name)
        if ci is None:
            return None
        return f"{quote_sheet(g.sheet)}!${ci.letter}${g.r0}:${ci.letter}${g.r1}"

    by = col_range(info["by"][0])
    if by is None:
        return None
    extra = ""
    for c, _cmp, v in info.get("filters") or []:
        rng = col_range(c)
        if rng is None or isinstance(v, list):
            return None
        extra += f",{rng}," + (repr(float(v)) if isinstance(v, int | float) else '"' + str(v).replace('"', '""') + '"')
    plan: dict = {}
    fns = set()
    for j, (col, fn, _label) in enumerate(info["specs"], start=1):
        if fn not in ("sum", "count", "mean", "min", "max"):
            return None
        val = col_range(col) if col else None
        if fn != "count" and val is None:
            return None
        name = {"sum": "SUMIFS", "mean": "AVERAGEIFS", "min": "_xlfn.MINIFS", "max": "_xlfn.MAXIFS"}.get(fn, "COUNTIFS")
        fns.add(name.replace("_xlfn.", ""))

        def make(r, c0, name=name, val=val):
            key = f"${col_letter(c0)}{r}"
            if name == "COUNTIFS":
                return f"=COUNTIFS({by},{key}{extra})"
            return f"={name}({val},{by},{key}{extra})"

        plan[j] = make
    plan["fn"] = sorted(fns)[0] if len(fns) == 1 else "SUMIFS"
    _ = src
    return plan


__all__ = ["CMPS", "FNS", "QueryError", "STEP_OPS", "chart_of", "run_query", "write_result"]
