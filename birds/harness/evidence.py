"""Structured evidence for requests that promise a time series.

A successful search is an action, not proof that the requested answer can be made. This module keeps the requested
periods apart from the observations actually found. Every observation retains its raw value, unit, scope, source and
quote; coverage, gaps and conflicting restatements are computed deterministically. It deliberately does not turn a
number that merely happens to sit next to a year into a financial observation.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date


@dataclass(frozen=True)
class Requirement:
    years: tuple[int, ...]
    metric: str
    public: bool = True
    assumption: str = ""


@dataclass(frozen=True)
class Observation:
    year: int
    raw_value: str
    value_million: float
    unit: str
    scope: str
    source: str
    quote: str


def _fold(text: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower())
                   if unicodedata.category(c) != "Mn")  # fmt: skip


def series_request(request: str, *, today: date | None = None) -> Requirement | None:
    """The continuous annual series promised by the request, or None for private data / no continuous range.

    « the last N years » means the last N *completed* calendar years. An ambiguous company « annual results »
    request defaults explicitly to revenue; net income remains available when the user names it. This is a planning
    assumption to state in the answer, not a licence to invent observations.
    """
    from birds.harness import persist

    text = " ".join(str(request or "").split())
    folded = _fold(text)
    if not text or persist.own_data(text) or persist.private_ask(text):
        return None
    today = today or date.today()
    end = today.year - 1
    years: tuple[int, ...] = ()
    m = re.search(r"\b(\d{1,2})\s+derni(?:er|ere|ers|eres)?s?\s+annees?\b", folded)
    if m is None:
        m = re.search(r"\blast\s+(\d{1,2})\s+(?:completed\s+)?years?\b", folded)
    if m is not None:
        count = int(m.group(1))
        if 1 <= count <= 50:
            years = tuple(range(end - count + 1, end + 1))
    if not years:
        m = re.search(r"\b(?:de|from|entre|between)\s+((?:19|20)\d\d)\s*(?:a|à|au|to|et|and|-)\s*((?:19|20)\d\d)\b",
                      folded)  # fmt: skip
        if m is None:
            m = re.search(r"\b((?:19|20)\d\d)\s*[-–—]\s*((?:19|20)\d\d)\b", folded)
        if m is not None:
            first, last = int(m.group(1)), int(m.group(2))
            if first <= last and last - first < 50:
                years = tuple(range(first, last + 1))
    if not years:
        m = re.search(r"\b(?:depuis|since)\s+((?:19|20)\d\d)\b", folded)
        # « depuis 2019 » alone only sets the start of a trend: an exhaustive per-year requirement needs an
        # explicit wording (« le CA par année depuis 2019 »), else three sourced points already answer it
        exhaustive = re.search(
            r"\bpar\s+annee\b|\bchaque\s+annee\b|\btoutes\s+les\s+annees\b|\bannuel(?:le)?s?\b|\bpar\s+an\b|"
            r"\bper\s+year\b|\bevery\s+year\b|\beach\s+year\b|\byearly\b|\bannual\b",
            folded,
        )
        if m is not None and exhaustive and end >= int(m.group(1)) and end - int(m.group(1)) < 50:
            years = tuple(range(int(m.group(1)), end + 1))
    if not years:
        return None
    if re.search(r"\bresultat\s+net\b|\bnet\s+(?:income|profit|earnings)\b", folded):
        metric = "net_income"
    elif re.search(r"\bchiffre\s+d['’ ]?affaires\b|\brevenue\b|\bnet\s+sales\b|\bventes\b", folded):
        metric = "revenue"
    elif re.search(r"\bresultats?\s+annuels?\b|\bannual\s+(?:results?|performance)\b", folded):
        metric, assumption = "revenue", "annual results interpreted as revenue"
    else:
        metric, assumption = "value", ""
    return Requirement(years, metric, True, locals().get("assumption", ""))


_REVENUE = re.compile(r"\bchiffre\s+d['’\s]?affaires\b|\brevenue\b|\bnet\s+sales\b|\bventes\b", re.I)
_NET_INCOME = re.compile(r"\br[ée]sultat\s+net\b|\bnet\s+(?:income|profit|earnings)\b", re.I)
_NUMBER = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u202f]\d{3})+(?:[.,]\d+)?|(?<![\d.,])\d+(?:[.,]\d+)?")


def _metric_found(text: str, metric: str) -> bool:
    if metric == "revenue":
        return bool(_REVENUE.search(text))
    if metric == "net_income":
        return bool(_NET_INCOME.search(text))
    return bool(re.search(r"\b(?:ann[ée]e|year|montant|amount|value|valeur|population|total)\b", text, re.I))


def _unit(text: str) -> tuple[str, float] | None:
    """Unit and multiplier to millions of its currency; None means no usable unit was stated."""
    currency = "EUR" if re.search(r"€|\beuros?\b|\beur\b", text, re.I) else (
        "USD" if re.search(r"\$|\busd\b|\bdollars?\b", text, re.I) else "")
    if re.search(r"\bmilliards?\b|\bbillions?\b|\bbn\b|\bmrds?\b|\bmds?\s*(?:€|eur\b|d['’]euros)", text, re.I):
        return (("billion " + currency).strip(), 1000.0)
    if re.search(r"\bmillions?\b|\bm€|\bm\s*(?:eur|euros?)\b|\beur\s*m\b|\b€\s*m\b", text, re.I):
        return (("million " + currency).strip(), 1.0)
    if currency:
        return (currency, 1 / 1_000_000)
    return None


def _number(raw: str, unit: str) -> float | None:
    compact = raw.replace(" ", "").replace("\u202f", "")
    try:
        if "," in compact and "." in compact:
            compact = compact.replace(",", "") if compact.rfind(".") > compact.rfind(",") else compact.replace(".", "").replace(",", ".")
        elif "," in compact:
            compact = compact.replace(",", ".")
        elif unit.startswith("million") and re.fullmatch(r"\d+\.\d{3}", compact):
            compact = compact.replace(".", "")  # French table convention: 27.376 M€ = 27 376 M€
        return float(compact)
    except ValueError:
        return None


def extract(req: Requirement, text: str, source: str) -> list[Observation]:
    """Observations supported by a metric-bearing line or table header and an explicit unit.

    The extractor is intentionally conservative. It handles ordinary prose and two-column annual tables; it leaves
    complex multi-column statements for page-specific reading instead of guessing which column was requested.
    """
    out: list[Observation] = []
    header = ""
    wanted = set(req.years)
    for line in str(text or "").splitlines():
        clean = line.strip()
        if not clean:
            header = ""
            continue
        years = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", clean)]
        requested = [y for y in years if y in wanted]
        if not requested:
            if _metric_found(clean, req.metric):
                header = clean[-500:]
            continue
        if len(set(years)) != 1:  # a range or a multi-year row is not one observation
            continue
        year = requested[0]
        year_match = re.search(rf"(?<!\d){year}(?!\d)", clean)
        table_row = bool(re.match(rf"^\s*{year}\s*(?:\||;|\t)\s*{_NUMBER.pattern}", clean))
        context = f"{header}\n{clean}" if header else clean
        if not _metric_found(clean, req.metric) and not (header and table_row):
            continue
        if not _metric_found(context, req.metric):
            continue
        unit = _unit(clean) or _unit(header)
        if unit is None:
            continue
        unit_name, multiplier = unit
        tail = clean[year_match.end():]
        match = _NUMBER.search(tail)
        if match is None:  # « revenue of €27bn in 2024 »
            match = _NUMBER.search(clean[:year_match.start()])
        if match is None:
            continue
        raw = match.group(0)
        value = _number(raw, unit_name)
        if value is None or value < 0:
            continue
        out.append(Observation(year, raw, value * multiplier, unit_name, req.metric, str(source or ""), clean[:500]))
    # Identical repetitions in a page add no new evidence; equivalent values in another unit remain comparable.
    unique = []
    seen = set()
    for obs in out:
        key = (obs.year, round(obs.value_million, 6), obs.unit.rsplit(" ", 1)[-1], obs.source, obs.quote)
        if key not in seen:
            seen.add(key)
            unique.append(obs)
    return unique


def assess(req: Requirement, observations: list[Observation]) -> dict:
    """Coverage and gaps. A conflict is never silently resolved by picking whichever value came last."""
    sourced = [o for o in observations if o.year in req.years and o.source and o.scope == req.metric]
    by_year: dict[int, list[Observation]] = {}
    for obs in sourced:
        by_year.setdefault(obs.year, []).append(obs)
    conflicts = []
    for year, rows in by_year.items():
        values = [o.value_million for o in rows]
        if values and max(values) - min(values) > max(0.01, max(abs(v) for v in values) * 0.001):
            conflicts.append(year)
    covered = sorted(by_year)
    missing = [y for y in req.years if y not in by_year]
    return {
        "public": req.public,
        "metric": req.metric,
        "assumption": req.assumption,
        "years": list(req.years),
        "covered": covered,
        "missing": missing,
        "conflicts": sorted(conflicts),
        "complete": not missing and not conflicts and len(covered) == len(req.years),
        "observations": [asdict(o) for o in sourced],
    }


def capture(ctx, text: str, source: str) -> dict | None:
    """Add the observations of one snippet/page to the run's structured evidence store, when relevant."""
    req = series_request(getattr(ctx, "request", ""))
    if req is None:
        return None
    previous = getattr(ctx, "evidence", None) or {}
    rows = [Observation(**o) for o in previous.get("observations", [])]
    rows.extend(extract(req, text, source))
    state = assess(req, rows)
    ctx.evidence = state
    return state


def state(ctx) -> dict | None:
    """The run's evidence assessment, computed once even when no tool captured a parseable observation."""
    current = getattr(ctx, "evidence", None)
    if current:
        return current
    req = series_request(getattr(ctx, "request", ""))
    if req is None:
        return None
    ctx.evidence = assess(req, [])
    return ctx.evidence


def incomplete(ctx) -> bool:
    current = state(ctx)
    return bool(current and current.get("public") and not current.get("complete"))


def note(current: dict, lang: str = "fr") -> str:
    """Compact acquired / missing / next-action state for a small model."""
    if not current:
        return ""
    covered, missing = current.get("covered", []), current.get("missing", [])
    conflicts = current.get("conflicts", [])
    if lang == "en":
        text = f"Evidence: {len(covered)}/{len(current.get('years', []))} requested years sourced"
        if missing:
            text += "; missing years: " + ", ".join(map(str, missing))
        if conflicts:
            text += "; conflicting values: " + ", ".join(map(str, conflicts))
        return text + ". Read an official annual report or reformulate; do not invent values or ask for public data."
    text = f"Preuves : {len(covered)}/{len(current.get('years', []))} années demandées sourcées"
    if missing:
        text += " ; années manquantes : " + ", ".join(map(str, missing))
    if conflicts:
        text += " ; valeurs contradictoires : " + ", ".join(map(str, conflicts))
    return text + ". Lis un rapport annuel officiel ou reformule ; n'invente rien et ne redemande pas ces données publiques."


def _display_unit(unit: str) -> str:
    return {
        "million EUR": "M€", "billion EUR": "Md€", "million USD": "M$", "billion USD": "Md$",
        "EUR": "€", "USD": "$",
    }.get(unit, unit)


def best_effort(ctx, lang: str = "fr") -> str:
    """A sourced partial series when recovery is exhausted. Only unambiguous observations are rendered; missing
    periods and conflicts stay explicit. This is a deterministic last resort, never a substitute for another useful
    action, and it never asks the user to supply public figures."""
    current = state(ctx)
    if not current or not current.get("observations"):
        return ""
    conflicts = set(current.get("conflicts") or [])
    chosen = {}
    for raw in current.get("observations") or []:
        try:
            obs = Observation(**raw)
        except (TypeError, ValueError):
            continue
        if obs.year not in conflicts and obs.year not in chosen:
            chosen[obs.year] = obs
    if not chosen:
        return ""
    en = lang == "en"
    metric = {"revenue": "Revenue" if en else "Chiffre d’affaires",
              "net_income": "Net income" if en else "Résultat net"}.get(current.get("metric"), "Value" if en else "Valeur")
    if current.get("assumption"):
        intro = ("I interpreted “annual results” as revenue. " if en else
                 "J’ai interprété « résultats annuels » comme le chiffre d’affaires. ")
    else:
        intro = ""
    intro += ("Here are the annual observations actually found and sourced:" if en else
              "Voici les observations annuelles effectivement trouvées et sourcées :")
    lines = [intro, "", ("| Year | Metric | Reported value | Source |" if en else
                         "| Année | Indicateur | Valeur publiée | Source |"),
             "|---|---|---|---|"]
    for year in sorted(chosen):
        obs = chosen[year]
        value = f"{obs.raw_value} {_display_unit(obs.unit)}".strip()
        source = f"[{'source' if en else 'source'}]({obs.source})" if obs.source.startswith(("http://", "https://")) \
            else obs.source[:100]
        lines.append(f"| {year} | {metric} | {value} | {source} |")
    missing = list(current.get("missing") or [])
    if missing:
        lines += ["", (("Missing years: " if en else "Années non obtenues : ") + ", ".join(map(str, missing)) +
                       (". They are left blank rather than invented." if en else
                        ". Elles restent indiquées comme manquantes plutôt que d’être inventées."))]
    if conflicts:
        lines += ["", (("Conflicting values left aside: " if en else "Valeurs contradictoires laissées de côté : ") +
                       ", ".join(map(str, sorted(conflicts))) + ".")]
    return "\n".join(lines)
