"""Every figure of a commentary is found in the engine's output, with its unit, or its sentence goes (generic).

``reconcile_figures(text, allowed)`` splits a model's commentary into sentences and list lines, keeps those whose
every number is found among ``allowed`` (with the rounding a reader writes: « 8 500 € » → « 8,5 k€ », « 63 jours »
for 63.5, a share in %), and drops the others. It returns the kept text with the counts, so a card can say « 6
chiffres sur 6 retrouvés ». Built on ``analysis.verify`` (the same tolerance as the data card); it knows nothing of
accounting: any module with a deterministic result can call it.

``allowed`` is either a flat list (any figure may match any number), or pools by unit, so a figure is only found
where it means the same thing:

    {"amount": [...], "pct": [...], "change": [...], "days": [...], "months": [...], "count": [...]}

« 9 000 € » is looked for among the amounts only, « 12 % » among the shares (or, after « progresse », « hausse »,
« vs »…, among the changes), « 63 jours » among the durations in days, « 2 mois » among the months; a bare number
among the amounts, counts and days. ``forbid``: a pattern of notions the engine never computes (« BFR »…): a
sentence that names one with a figure goes, whatever the figure.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from birds.harness.analysis.verify import _NUM, _bare, _tolerance, check_numbers, numbers_in

_SENTENCE = re.compile(r"(?<=[.!?])[ \t]+(?=[A-ZÀ-ÖØ-Þ«*\d€$])")
_DAYS = re.compile(r"^\s*(?:jours?|j\b|days?|d\b)", re.I)
_MONTHS = re.compile(r"^\s*(?:mois|months?|ans?\b|années?|years?|semaines?|weeks?|trimestres?|quarters?)", re.I)
_CHANGE = re.compile(r"progress|hausse|baisse|augment|recul|diminu|croiss|chute|bondi|grimp|[ée]volu|par rapport|"
                     r"sur un an|d'une année|vs\.?\b|\bn ?- ?1\b|grow|grew|increas|decreas|\bdrop|\bris[ei]|\bfell\b|"
                     r"\bfall|compared|year on year|year-on-year|\bup\b|\bdown\b", re.I)  # fmt: skip
_UNITS = ("amount", "pct", "change", "days", "months", "count")


@dataclass
class Reconciled:
    text: str  # the commentary without the sentences that carried an unmatched figure
    figures: int = 0  # figures written in the kept text that count (not « 3 premiers », not a bare year)
    matched: int = 0  # figures of the whole commentary found in ``allowed``
    unmatched: list[str] = field(default_factory=list)  # as written
    dropped: int = 0  # sentences or lines taken out

    @property
    def clean(self) -> bool:
        return not self.unmatched


def counted(text: str, extra_ok: int = 12) -> int:
    """How many figures of ``text`` a check counts (small bare counts and years are not figures)."""
    n = 0
    for v, raw in numbers_in(text):
        bare = not re.search(r"[%€$£]|\d\s?(?:k|M|Md)\b|[.,]\d", raw)
        if bare and float(v).is_integer() and (0 <= v <= extra_ok or 1900 <= v <= 2100):
            continue
        n += 1
    return n


def _pool(values) -> list[float]:
    out = sorted({float(a) for a in values or [] if isinstance(a, int | float) and not isinstance(a, bool)
                  and math.isfinite(a)})  # fmt: skip
    return out + [abs(a) for a in out if a < 0]


def unit_of(sentence: str, start: int, end: int, raw: str) -> str | None:
    """The unit a number is written with: amount, pct, change, days, months, or None (bare)."""
    before, after = sentence[max(0, start - 2):start], sentence[end:end + 14]
    if "%" in raw:
        return "change" if _CHANGE.search(sentence[max(0, start - 60):start]) else "pct"
    if re.search(r"[€$£]", raw) or re.search(r"[€$£]\s?$", before) or re.search(r"\d\s?(?:k|K|M|Md)\b", raw):
        return "amount"
    if _DAYS.match(after):
        return "days"
    if _MONTHS.match(after):
        return "months"
    return None


def check_typed(sentence: str, pools: dict, request: str = "", extra_ok: int = 12) -> list[str]:
    """The numbers of ``sentence`` (as written) not found in the pool of their unit (nor in ``request``)."""
    given = [v for v, _ in numbers_in(request)]
    p = {k: _pool(pools.get(k)) for k in _UNITS}
    bad = []
    for m in _NUM.finditer(sentence or ""):
        raw = m.group(0).strip()
        got = numbers_in(raw)
        if not got:
            continue
        v = got[0][0]
        unit = unit_of(sentence, m.start(), m.end(), raw)
        if unit is None and float(v).is_integer() and (0 <= v <= extra_ok or 1900 <= v <= 2100) and _bare(raw):
            continue  # « les 3 premiers », « en 2025 »
        tol = _tolerance(v, raw)
        if unit is None:
            pool = p["amount"] + p["count"] + p["days"]
        elif unit == "pct":
            pool = p["pct"] + p["change"]
        else:
            pool = p[unit]
        if any(abs(v - a) <= tol for a in pool) or any(abs(v - a) <= tol for a in given):
            continue
        word = (_DAYS if unit == "days" else _MONTHS).match(sentence[m.end():]) if unit in ("days", "months") else None
        bad.append(raw + (" " + word.group(0).strip() if word else ""))
    return bad


def reconcile_figures(text: str, allowed, request: str = "", *, forbid: re.Pattern | None = None) -> Reconciled:
    """(see the module). ``request``: the user's own words, whose figures may be quoted back. The text keeps its
    lines (a list stays a list); a line whose every sentence went is taken out."""
    typed = isinstance(allowed, dict)
    lines_out, unmatched, matched, dropped = [], [], 0, 0
    for line in (text or "").split("\n"):
        if not line.strip():
            lines_out.append("")
            continue
        kept = []
        for p in _SENTENCE.split(line):
            bad = check_typed(p, allowed, request) if typed else check_numbers(p, allowed, request)
            total = counted(p)
            if not bad and forbid is not None and total and forbid.search(p):
                bad = [raw for _v, raw in numbers_in(p)][:1] or [p[:40]]
            if bad:
                unmatched += bad
                matched += max(0, total - len(bad))
                dropped += 1
            else:
                matched += total
                kept.append(p)
        if kept:
            lines_out.append(" ".join(kept))
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines_out)).strip()
    return Reconciled(out, counted(out), matched, unmatched, dropped)


__all__ = ["Reconciled", "check_typed", "counted", "reconcile_figures", "unit_of"]
