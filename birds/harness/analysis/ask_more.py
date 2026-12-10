"""More of the fixed templates of ``ask.py``: what the words of a question say beyond « sum by category ».

Each function reads one thing in the question and returns a piece of a query (or None): a period named (« au
deuxième trimestre », « les 3 derniers mois », « depuis 2022 »), two periods to compare (« T1 2025 / T1 2024 »,
« le premier et le second semestre »), a threshold (« de plus de 5 000 € »), a yes / no column (« des cadres »),
« femmes » / « hommes », a second sheet's measure (« par rapport au budget »). As everything in ``ask.py`` they are
hints for the model's planner and the fallback when it is unavailable: the model decides.
"""

from __future__ import annotations

import re

from birds.harness.analysis.cells import MONTHS, as_float, plain
from birds.harness.analysis.profile import Column, Frame

# words that ask for a computation by themselves (added to ask._ASK)
MORE_ASK = re.compile(
    r"\b(?:aberrant\w*|atypique\w*|anormal\w*|anomal\w*|outliers?|extr[eê]mes?|diff[ée]rent\w*|distinct\w*|uniques?|"
    r"effectifs?|headcount|croissance|growth|variation|progression|[ée]cart|gap|d[ée]pass\w*|exceed\w*|over\s+budget|"
    r"consommation|consomm[ée]\w*|(?:depuis|since|avant|before|apr[eè]s|after)\s+(?:19|20)\d\d|"
    r"\d+\s+derni[eè]re?s?|(?:last|past)\s+\d+|qui\s+(?:gagne|touche|vend|rapporte|co[uû]te|d[ée]pense|a\s+l[ea])|"
    r"who\s+(?:earns|sells|sold|has|spent|makes|is\s+paid)|semestr\w*|half|cumulative|running|ytd|year\s+to\s+date|"
    r"month.over.month|mom|masse|le\s+plus|le\s+moins|most|least|fewest|highest|lowest)\b", re.I)  # fmt: skip
WHICH_PERIOD = re.compile(r"\b(?:quel|which|what)\s+(mois|month|trimestre|quarter|jour|day|semaine|week)\b|"
                          r"\b(?:quelle|which|what)\s+(ann[ée]e|year|semaine|week)\b", re.I)  # fmt: skip
OUTLIERS = re.compile(r"\b(?:aberrant\w*|atypique\w*|anormal\w*|anomalies?|outliers?|valeurs?\s+extr[eê]mes?|"
                      r"hors\s+norme)\b", re.I)  # fmt: skip
CUMUL = re.compile(r"\b(?:cumul\w*|running\s+total|cumulative|year\s+to\s+date|ytd)\b", re.I)
CHANGE = re.compile(r"\b(?:croissance|growth|variation|[ée]volution\s+en\s*%|percent(?:age)?\s+change|%\s+change|"
                    r"month.over.month|mom|d['’]un\s+mois\s+(?:[àa]|sur)\s+l['’]autre|d['’]une\s+p[ée]riode\s+"
                    r"[àa]\s+l['’]autre|d['’]une\s+ann[ée]e\s+(?:[àa]|sur)\s+l['’]autre|d['’]un\s+trimestre\s+[àa]\s+"
                    r"l['’]autre|taux\s+de\s+croissance)\b", re.I)  # fmt: skip
WEEKDAY = re.compile(r"\b(?:jours?\s+de\s+(?:la\s+)?semaine|weekdays?|days?\s+of\s+the\s+week)\b", re.I)
HALF = re.compile(r"\b(?:par\s+semestre|semestriel\w*|half.yearly|by\s+half|per\s+half)\b", re.I)
HEADCOUNT = re.compile(r"\b(?:effectifs?|headcount|nombre\s+de\s+(?:salari[ée]s|personnes|employ[ée]s|"
                       r"collaborateurs)|number\s+of\s+(?:employees|people|staff))\b", re.I)  # fmt: skip
PEOPLE = re.compile(r"\b(?:personnes?|salari[ée]s?|employ[ée]s?|collaborateurs?|gens|people|employees|staff|"
                    r"effectifs?|headcount|embauch\w*|recrut\w*|hired|hires?)\b", re.I)  # fmt: skip
_PEOPLE_COL = re.compile(r"\b(?:nom|prenom|matricule|salarie|employe|collaborateur|name|employee|staff)\b")
WHO = re.compile(r"\b(?:qui|who)\b", re.I)
SUPER = re.compile(r"\ble\s+plus\b|\bla\s+plus\b|\bles\s+plus\b|\b(?:highest|most|biggest|largest|greatest)\b", re.I)
SUPER_LOW = re.compile(r"(?<!au\s)\ble\s+moins\b|\bla\s+moins\b|\bles\s+moins\b|\b(?:lowest|least|fewest|"
                       r"smallest)\b|\bplus\s+(?:bas|basse|faible|petit)\w*", re.I)  # fmt: skip
AGAINST = re.compile(r"\b(?:[ée]carts?|gap|d[ée]pass\w*|exceed\w*|over\s+budget|consommation|consomm[ée]\w*|"
                     r"par\s+rapport\s+(?:au|aux|[àa]\s+la)|versus|vs\.?|compar\w*|against|r[ée]alis[ée])\b", re.I)  # fmt: skip
OVER = re.compile(r"\b(?:d[ée]pass\w*|exceed\w*|over\s+budget|au-dessus\s+du\s+budget|hors\s+budget)\b", re.I)
UNDER = re.compile(r"\b(?:sous\s+le\s+budget|under\s+budget|en\s+dessous\s+du\s+budget|sous-consomm\w*)\b", re.I)

_ORD = {"premier": 1, "1er": 1, "first": 1, "1st": 1, "deuxieme": 2, "second": 2, "seconde": 2, "2e": 2, "2eme": 2,
        "2nd": 2, "troisieme": 3, "3e": 3, "3eme": 3, "third": 3, "3rd": 3, "quatrieme": 4, "4e": 4, "4eme": 4,
        "fourth": 4, "4th": 4, "dernier": -1, "last": -1}  # fmt: skip
_ORD_RX = "|".join(sorted(_ORD, key=len, reverse=True))
_YEAR_RX = r"(?:19|20)\d\d"
_MONTH_NAMES = {k: v for k, v in MONTHS.items() if (len(k) > 4 or k in ("mai", "may", "mars", "juin", "aout", "june",
                                                                        "july")) and k != "sept"}  # fmt: skip
_MONTH_RX = "|".join(sorted(_MONTH_NAMES, key=len, reverse=True))
# « premier trimestre 2025 », « 1er et 2e trimestres », « T1 2025 », « Q3 », « S1 », « mars 2025 », « janvier »
_SPANS = re.compile(
    rf"\b(?P<o1>{_ORD_RX})(?:\s+(?:et|and|au|vs|contre|to)\s+(?:le\s+|the\s+|au\s+|du\s+)?(?P<o2>{_ORD_RX}))?\s+"
    rf"(?P<g>trimestres?|quarters?|semestres?|half(?:-years?)?)(?:\s+(?:de\s+|of\s+)?(?P<y>{_YEAR_RX}))?"
    rf"|\b(?P<tq>[tq])(?P<tn>[1-4])(?:\s*(?P<ty>{_YEAR_RX}))?\b"
    rf"|\b(?P<sh>[sh])(?P<sn>[12])(?:\s*(?P<sy>{_YEAR_RX}))?\b"
    rf"|\b(?P<m>{_MONTH_RX})(?:\s+(?P<my>{_YEAR_RX}))?\b")  # fmt: skip


def spans(text: str) -> list[tuple[str, str]]:
    """[(grain, span as ``query_more`` reads it)] for each period named: (« quarter », « 2025-T1 » or « T1 »)."""
    out: list[tuple[str, str]] = []
    t = plain(text)
    for m in _SPANS.finditer(t):
        if m.group("g"):
            grain = "quarter" if m.group("g")[0] in "tq" else "half"
            letter = "T" if grain == "quarter" else "S"
            last = 4 if grain == "quarter" else 2
            for o in (m.group("o1"), m.group("o2")):
                if not o:
                    continue
                k = _ORD[o] if _ORD[o] > 0 else last
                if k <= last:
                    out.append((grain, f"{m.group('y')}-{letter}{k}" if m.group("y") else f"{letter}{k}"))
        elif m.group("tq"):
            out.append(("quarter", f"{m.group('ty')}-T{m.group('tn')}" if m.group("ty") else f"T{m.group('tn')}"))
        elif m.group("sh"):
            out.append(("half", f"{m.group('sy')}-S{m.group('sn')}" if m.group("sy") else f"S{m.group('sn')}"))
        elif m.group("m"):
            k = _MONTH_NAMES[m.group("m")]
            if not m.group("my") and not re.search(
                    rf"(?:\b(?:en|mois de|in|de|entre|et|and|between|a|to|vs|of|for|du mois d)\s+|d')"
                    rf"{m.group('m')}\b", t):  # fmt: skip
                continue  # « Mars » the product, « may » the verb, « Avril » a first name: a month needs its « en »
            out.append(("month", f"{m.group('my')}-{k:02d}" if m.group("my") else m.group("m")))
    return out


COMPARE = re.compile(r"\b(?:compar\w*|vs\.?|versus|contre|par\s+rapport|entre|between|variation|[ée]volution|"
                     r"croissance|growth|diff[ée]rence|[ée]cart|against|from)\b", re.I)  # fmt: skip


def span_filters(time: str, found: list[tuple[str, str]]) -> list[dict]:
    """One period named, as filters: « T2 2025 » -> quarter 2 and year 2025."""
    if len(found) != 1:
        return []
    grain, span = found[0]
    m = re.fullmatch(rf"(?:({_YEAR_RX})-)?(?:[TS])?(\d{{1,2}})", span)
    if m:
        year, k = m.group(1), int(m.group(2))
    else:
        year, k = None, _MONTH_NAMES.get(plain(span))
    if k is None:
        return []
    out = [{"col": time, "op": grain, "value": k}]
    if year:
        out.append({"col": time, "op": "year", "value": int(year)})
    return out


_LAST = re.compile(r"\b(?:les\s+|des\s+|the\s+|sur\s+les\s+)?(\d{1,3})\s+derni[eè]re?s?\s+(jours|semaines|mois|"
                   r"ann[ée]es|ans)\b|\b(?:last|past)\s+(\d{1,3})\s+(days|weeks|months|years)\b|"
                   r"\b(dernier\s+mois|derni[eè]re\s+semaine|derni[eè]re\s+ann[ée]e|last\s+month|last\s+week|"
                   r"last\s+year)\b", re.I)  # fmt: skip
_UNIT = {"jours": "day", "days": "day", "semaines": "week", "weeks": "week", "mois": "month", "months": "month",
         "annees": "year", "ans": "year", "years": "year"}  # fmt: skip
_SINCE = re.compile(rf"\b(depuis|since|[àa]\s+partir\s+de|from|apr[eè]s|after|avant|before|jusqu['’]en|until)\s+"
                    rf"(?:le\s+d[ée]but\s+de\s+|the\s+start\s+of\s+)?({_YEAR_RX})\b", re.I)  # fmt: skip


def date_filters(time: str, text: str) -> list[dict]:
    """« les 3 derniers mois », « depuis 2022 », « avant 2020 »."""
    out = []
    m = _LAST.search(text)
    if m:
        if m.group(5):
            unit = "month" if re.search(r"mois|month", m.group(5), re.I) else "week" if re.search(
                r"semaine|week", m.group(5), re.I) else "year"  # fmt: skip
            out.append({"col": time, "op": "last", "value": 1, "unit": unit})
        else:
            n = int(m.group(1) or m.group(3))
            out.append({"col": time, "op": "last", "value": n, "unit": _UNIT[plain(m.group(2) or m.group(4))]})
    m = _SINCE.search(text)
    if m:
        word, y = plain(m.group(1)), int(m.group(2))
        if word in ("depuis", "since", "a partir de", "from"):
            out.append({"col": time, "op": "ge", "value": f"{y}-01-01"})
        elif word in ("apres", "after"):
            out.append({"col": time, "op": "ge", "value": f"{y + 1}-01-01"})
        elif word in ("avant", "before"):
            out.append({"col": time, "op": "lt", "value": f"{y}-01-01"})
        else:
            out.append({"col": time, "op": "lt", "value": f"{y + 1}-01-01"})
    return out


_NUMBER = r"(\d[\d\s  .,]*\d|\d)\s*(k€|k|m€|€|euros?|eur|\$|%|ans|years?(?:\s+old)?|h|heures|hours)?"
_THRESH = re.compile(
    r"(?P<gt>\bplus\s+de|\bsup[ée]rieure?s?\s+[àa]|\bau-dessus\s+de|\bau\s+del[àa]\s+de|\bmore\s+than|\bover|\babove|"
    r"\bgreater\s+than|\bd[ée]pass\w+|>)\s*" + _NUMBER +
    r"|(?P<ge>\bau\s+moins|\bat\s+least|≥|>=)\s*" + _NUMBER +
    r"|(?P<lt>\bmoins\s+de|\binf[ée]rieure?s?\s+[àa]|\ben\s+dessous\s+de|\bless\s+than|\bunder|\bbelow|<)\s*" + _NUMBER,
    re.I)  # fmt: skip


def threshold(f: Frame, text: str, measure: Column | None, score) -> dict | None:
    """« de plus de 5 000 € », « âgés de moins de 30 ans », « over 10 units »: a filter on a numeric column — the one
    named just before, else the one with the unit written, else the measure of the question."""
    m = _THRESH.search(text)
    if not m:
        return None
    g = [x for x in m.groups() if x is not None]
    op = "gt" if m.group("gt") else "ge" if m.group("ge") else "lt"
    raw = g[1] if len(g) > 1 else ""
    unit = plain(g[2]) if len(g) > 2 else ""
    v = as_float(raw.replace(" ", " ").replace(" ", " ").strip(), ",")
    if v is None:
        return None
    if unit in ("k€", "k"):
        v, unit = v * 1000, "€"
    if unit in ("m€",):
        v, unit = v * 1e6, "€"
    nums = [c for c in f.columns if c.type == "number"]
    before = set(re.split(r"[^a-z0-9]+", plain(text[: m.start()])[-40:]))
    col = next((c for c in nums if score(c, before) > 0.5), None)
    if col is None and unit in ("€", "euro", "euros", "eur", "$"):
        col = measure if measure is not None and measure.unit in ("€", "$") else next(
            (c for c in nums if c.unit in ("€", "$", "k€")), None)  # fmt: skip
    if col is None and unit.startswith(("ans", "year")):
        col = next((c for c in nums if re.search(r"\b(?:age|ages|anciennete|seniority)\b", plain(c.name))), None)
    if col is None and unit == "%":
        col = next((c for c in nums if c.unit == "%"), None)
    if col is None and not unit:
        col = measure
    if col is None:
        return None
    return {"col": col.name, "op": op, "value": int(v) if float(v).is_integer() else v}


_NOT = r"(?:non|pas|hors|sans|not|non-|except|excluding)\s*-?\s*"


def bool_filters(f: Frame, text: str, skip: set[str], score) -> list[dict]:
    """« des cadres », « les non-cadres »: a yes / no column named in the question filters on yes (or no)."""
    out = []
    t = plain(text)
    words = set(re.split(r"[^a-z0-9]+", t))
    for c in f.columns:
        if c.type != "bool" or c.name in skip or score(c, words) <= 0.5:
            continue
        stem = plain(re.sub(r"\([^)]*\)", " ", c.name)).split()
        stem = stem[0][:5] if stem else ""
        neg = bool(stem and re.search(rf"\b{_NOT}{re.escape(stem)}", t))
        out.append({"col": c.name, "op": "eq", "value": "non" if neg else "oui"})
    return out


_FEMALE = re.compile(r"\b(?:femmes?|f[ée]minin\w*|women|woman|females?|salari[ée]es)\b", re.I)
_MALE = re.compile(r"\b(?:hommes?|masculin\w*|men|man|males?)\b", re.I)


def gender(f: Frame, text: str) -> tuple[Column | None, str | None]:
    """(the gender column, the value asked for or None when both are named): « femmes » -> Sexe = F."""
    fem, mal = bool(_FEMALE.search(text)), bool(_MALE.search(text))
    if not (fem or mal):
        return None, None
    for c in f.columns:
        if c.type != "category":
            continue
        vals = {plain(v): v for v in c.values if v is not None}
        if not 2 <= len(vals) <= 4:
            continue
        f_val = next((vals[k] for k in ("f", "femme", "femmes", "female", "feminin", "w", "woman") if k in vals), None)
        m_val = next((vals[k] for k in ("h", "m", "homme", "hommes", "male", "masculin", "man") if k in vals), None)
        if f_val is None or m_val is None:
            continue
        if fem and mal:
            return c, None
        return c, str(f_val if fem else m_val)
    return None, None


def people_table(f: Frame) -> bool:
    """A table whose rows are people (a « Nom », « Matricule », « Salarié » column): « combien de personnes » counts
    its rows."""
    return any(_PEOPLE_COL.search(plain(c.name)) for c in f.columns)


def against_column(f: Frame, text: str, score) -> str | None:
    """The other sheet's measure a question sets the main table against (« par rapport au budget »)."""
    from birds.harness.analysis.query_more import against_columns

    if not f.others or not AGAINST.search(text):
        return None
    words = set(re.split(r"[^a-z0-9]+", plain(text)))
    best, top = None, 0.5
    for o in f.others:
        for c in o.columns:
            if c.type == "number" and c.name in against_columns(f):
                s = score(c, words)
                if s > top:
                    best, top = c.name, s
    return best
