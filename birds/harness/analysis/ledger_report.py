"""The engine's output for one FEC: SIG cascade, bank by month, DSO / DPO, top tiers, balance check (JSON-safe).

Everything here comes from ``ledger_fec.Ledger`` (exact cents) and the versioned mapping of ``ledger_sig``. The card,
the model's note, the allowed figures of the commentary check and the .xlsx export all read this one dict, so a
figure can only be shown, quoted or exported if the engine computed it.
"""

from __future__ import annotations

import calendar
import datetime as dt

from birds.harness.analysis import ledger_sig as S
from birds.harness.analysis.ledger_fec import Ledger

TOP = 10
MAX_UNBALANCED = 8
MONTHS = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}


def eur(c: int) -> float:
    """Cents → euros (a float with at most 2 decimals, for the browser and the model)."""
    return round(c / 100, 2)


def period_of(led: Ledger) -> dict:
    """The financial year: from the first day of the first entry's month to the last day of the last one's."""
    start = led.start.replace(day=1)
    end = led.end.replace(day=calendar.monthrange(led.end.year, led.end.month)[1])
    days = (end - start).days + 1
    calendar_year = start.month == 1 and end.month == 12 and start.year == end.year
    return {"start": start.isoformat(), "end": end.isoformat(), "days": days, "year": end.year,
            "calendar": calendar_year}  # fmt: skip


def period_label(p: dict, lang: str = "fr") -> str:
    end = dt.date.fromisoformat(p["end"])
    if p.get("calendar"):
        return f"exercice {p['year']}" if lang != "en" else f"financial year {p['year']}"
    return (f"exercice clos le {end.strftime('%d/%m/%Y')}" if lang != "en" else
            f"financial year ended {end.strftime('%d/%m/%Y')}")  # fmt: skip


def month_label(key: str, lang: str = "fr") -> str:
    y, m = key.split("-")
    return f"{MONTHS['en' if lang == 'en' else 'fr'][int(m) - 1]} {y}"


def _months(p: dict) -> list[str]:
    s, e = dt.date.fromisoformat(p["start"]), dt.date.fromisoformat(p["end"])
    out, y, m = [], s.year, s.month
    while (y, m) <= (e.year, e.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def sig_rows(vals: dict[str, int], accounts: dict[str, list[str]], lang: str = "fr") -> list[dict]:
    """The cascade as rows: each subtotal with its parts (headings or earlier subtotals). A subtotal whose parts are
    all zero headings (no goods sold: no trading margin) is left out; the net result is always there."""
    rows = []
    subtotals = {k for k, *_ in S.CASCADE}
    for key, _fr, _en, formula in S.CASCADE:
        parts = []
        for sign, part in formula:
            if part in subtotals:
                parts.append({"key": part, "label": S.label(part, lang), "sign": sign, "value": eur(vals[part]),
                              "subtotal": True})  # fmt: skip
            elif vals.get(part):
                parts.append({"key": part, "label": S.label(part, lang), "sign": sign, "value": eur(vals[part]),
                              "accounts": accounts.get(part, [])[:12]})  # fmt: skip
        if key in ("marge_commerciale", "production_exercice", "resultat_exceptionnel") and not any(
                vals.get(h) for _s, h in formula):  # fmt: skip
            continue
        rows.append({"key": key, "label": S.label(key, lang), "value": eur(vals[key]), "parts": parts,
                     "formula": S.formula_text(key, lang)})  # fmt: skip
    return rows


def _tiers(book: dict, total: int) -> list[dict]:
    ts = sorted((t for t in book.values() if t.amount > 0), key=lambda t: (-t.amount, t.label))[:TOP]
    return [{"key": t.key, "label": t.label, "amount": eur(t.amount), "balance": eur(t.balance),
             "share": round(100 * t.amount / total, 1) if total else None, "biggest": eur(t.biggest),
             "line": t.biggest_line} for t in ts]  # fmt: skip


def _days(balance: int, flow: int, days: int) -> dict | None:
    if flow <= 0:
        return None
    return {"days": round(balance / flow * days, 1), "balance": eur(balance), "flow": eur(flow), "period_days": days}


def summarize(led: Ledger, lang: str = "fr") -> dict:
    lang = "en" if lang == "en" else "fr"
    p = period_of(led)
    result_bal = led.result_balances()  # the closing entries (6 / 7 cleared to 120 / 129) taken back out
    heads, accounts = S.headings_from_balances(result_bal)
    vals = S.cascade(heads)
    checks = S.identities(result_bal, vals)
    # bank: the closing balance of every month of the year (opening entries included in their month)
    run, months = 0, []
    for key in _months(p):
        flow = led.bank_months.get(key, 0)
        run += flow
        months.append({"m": key, "label": month_label(key, lang), "flow": eur(flow), "balance": eur(run)})
    lo = min(months, key=lambda x: x["balance"]) if months else None
    hi = max(months, key=lambda x: x["balance"]) if months else None
    cust_bal = sum(t.balance for t in led.customers.values())
    cust_flow = sum(t.amount for t in led.customers.values())
    supp_bal = -sum(t.balance for t in led.suppliers.values())
    supp_flow = sum(t.amount for t in led.suppliers.values())
    journals = []
    for code, j in sorted(led.journals.items()):
        journals.append({"code": code, "label": j["label"], "debit": eur(j["debit"]), "credit": eur(j["credit"]),
                         "gap": eur(j["debit"] - j["credit"]), "lines": j["lines"], "entries": len(j["entries"])})  # fmt: skip
    bad = [(k, v) for k, v in led.entries.items() if v[0] != v[1]]
    bad.sort(key=lambda kv: (-abs(kv[1][0] - kv[1][1]), kv[1][2]))
    gap = led.debit_total - led.credit_total
    return {
        "name": led.name,
        "period": {**p, "label": period_label(p, lang)},
        "counts": {"lines": led.lines, "entries": len(led.entries), "journals": len(led.journals),
                   "skipped": len(led.skipped), "skipped_lines": led.skipped[:10],
                   "skip_reasons": dict(sorted(led.skip_reasons.items()))},
        "closing": {"count": len(led.closing), "entries": led.closing[:MAX_UNBALANCED]},
        "format": {"encoding": led.encoding, "separator": {"\t": "tab", "|": "pipe", ";": "semicolon"}.get(led.separator,
                   led.separator), "variant": led.variant},  # fmt: skip
        "turnover": eur(vals[S.TURNOVER[0]]),
        "net": eur(vals["resultat_net"]),
        "sig": sig_rows(vals, accounts, lang),
        "values": {k: eur(v) for k, v in vals.items()},
        "identities": [{**c, "left": eur(c["left"]), "right": eur(c["right"])} for c in checks],
        "cash": {"months": months, "opening": eur(led.bank_opening), "closing": months[-1]["balance"] if months else 0.0,
                 "low": lo, "high": hi, "accounts": sorted(a for a in led.balances if a.startswith("512"))[:6]},  # fmt: skip
        "dso": _days(cust_bal, cust_flow, p["days"]),
        "dpo": _days(supp_bal, supp_flow, p["days"]),
        "customers": _tiers(led.customers, cust_flow),
        "suppliers": _tiers(led.suppliers, supp_flow),
        "balance": {"ok": gap == 0 and not bad, "debit": eur(led.debit_total), "credit": eur(led.credit_total),
                    "gap": eur(gap), "journals": journals, "unbalanced_count": len(bad),
                    "unbalanced": [{"journal": k[0], "num": k[1], "line": v[2], "gap": eur(v[0] - v[1])}
                                   for k, v in bad[:MAX_UNBALANCED]]},  # fmt: skip
        "mapping": {"version": S.MAPPING_VERSION,
                    "headings": [{"key": k, "label": S.label(k, lang), "pcg": S.HEADINGS[k][2],
                                  "found": accounts.get(k, [])[:12]} for k in S.HEADINGS]},  # fmt: skip
    }


# keys whose figures are no amount of money: counts, FEC line numbers, the year; they go in their own pools
_COUNT_KEYS = frozenset({"lines", "entries", "journals", "skipped", "count", "accounts", "unbalanced_count"})
_SKIP_KEYS = frozenset({"found", "accounts", "skipped_lines", "skip_reasons", "line", "num", "year", "days",
                        "period_days", "start", "end", "mapping", "identities", "share", "pct", "m", "key"})


def numbers(rep: dict) -> dict[str, list[float]]:
    """Every figure the engine computed for this FEC, by unit (``ledger_check``'s pools): what the model's
    commentary may quote, rounded. Line numbers, the year and the days of the year are never an amount."""
    pools: dict[str, list[float]] = {"amount": [], "pct": [], "change": [], "days": [], "months": [], "count": []}

    def walk(x, key: str = ""):
        if isinstance(x, bool):
            return
        if isinstance(x, int | float):
            if key in _COUNT_KEYS:
                pools["count"].append(float(x))
            elif key not in _SKIP_KEYS:
                pools["amount"].append(float(x))
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)

    walk({k: v for k, v in rep.items() if k not in ("mapping", "identities", "period", "format")})
    c = rep.get("counts") or {}
    pools["count"] += [float(c.get(k) or 0) for k in ("lines", "entries", "journals", "skipped")]
    b = rep.get("balance") or {}
    pools["count"] += [float(e["line"]) for e in b.get("unbalanced") or []]  # « ligne 21 » of an unbalanced entry
    pools["count"] += [float(b.get("unbalanced_count") or 0), float((rep.get("closing") or {}).get("count") or 0)]
    pools["count"] += [float(len((rep.get("cash") or {}).get("months") or []))]
    pools["months"] += [float(len((rep.get("cash") or {}).get("months") or []))]
    # the shares a reader writes: a margin in % of turnover, a customer's share
    t = rep.get("turnover") or 0
    for row in rep.get("sig") or []:
        if t:
            pools["pct"].append(round(100 * row["value"] / t, 1))
    for k in ("customers", "suppliers"):
        pools["pct"] += [float(x["share"]) for x in rep.get(k) or [] if x.get("share") is not None]
    for k in ("dso", "dpo"):
        if rep.get(k):
            pools["days"] += [float(rep[k]["days"]), float(round(rep[k]["days"])), float(rep[k]["period_days"])]
    if rep.get("period"):
        pools["days"].append(float(rep["period"]["days"]))
    return pools


def merge_pools(*pools: dict) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for p in pools:
        for k, v in (p or {}).items():
            out.setdefault(k, []).extend(v)
    return out


__all__ = ["eur", "merge_pools", "month_label", "numbers", "period_label", "sig_rows", "summarize"]
