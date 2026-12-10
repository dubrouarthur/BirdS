"""From a question about a table to a query (``query.py``), with fixed templates: no model is involved.

« quel est le CA moyen par mois ? »      -> mean of CA, period month
« top 5 des produits »                   -> sum of the main measure by Produit, top 5
« compare 2024 et 2025 »                 -> compare the main measure, years 2024 and 2025
« répartition des ventes par région »    -> sum by Région, with shares
« combien de clients ? »                 -> distinct count of Client
« corrélation entre prix et volume »     -> Pearson r of Prix and Volume

A question that asks for no computation (« résume ce fichier ») gives None: the model answers it as before.
"""

from __future__ import annotations

import re

from birds.harness.analysis.cells import LEVEL_UNITS, plain
from birds.harness.analysis.profile import Column, Frame

_STOP = {"de", "du", "des", "la", "le", "les", "l", "d", "un", "une", "en", "et", "par", "pour", "a", "au", "aux",
         "the", "of", "by", "per", "in", "and", "total", "nombre", "nb", "montant", "ht", "ttc", "k", "m", "eur",
         "moyen", "moyenne", "quel", "quelle", "est", "sur", "dans", "avec", "brut", "brute", "net", "nette",
         "annuel", "annuelle", "mensuel", "mensuelle"}  # fmt: skip
SYNONYMS = [
    {"temperature", "temperatures", "temp"},
    {"pression", "pressure"},
    {"pluie", "pluies", "rain", "rainfall", "precipitation", "precipitations"},
    {"vent", "wind"},
    {"humidite", "humidity"},
    {"nuages", "nuage", "clouds", "cloud", "nebulosite"},
    {
        "ca",
        "chiffre",
        "affaires",
        "ventes",
        "vente",
        "revenue",
        "revenues",
        "sales",
        "turnover",
        "recette",
        "recettes",
        "facture",
        "factures",
        "facturation",
        "encaissement",
        "encaissements",
    },
    {
        "produit",
        "produits",
        "article",
        "articles",
        "item",
        "items",
        "product",
        "products",
        "sku",
        "reference",
        "references",
        "gamme",
        "offre",
        "offres",
    },
    {"client", "clients", "customer", "customers", "compte", "comptes", "acheteur", "acheteurs"},
    {
        "region",
        "regions",
        "zone",
        "zones",
        "secteur",
        "secteurs",
        "area",
        "territoire",
        "territoires",
        "agence",
        "agences",
    },
    {"prix", "price", "prices", "tarif", "tarifs", "pu", "unitaire"},
    {
        "quantite",
        "quantites",
        "qte",
        "volume",
        "volumes",
        "unites",
        "units",
        "qty",
        "quantity",
        "pieces",
        "vendu",
        "vendus",
        "vendues",
        "sold",
    },
    {"marge", "marges", "margin", "profit", "benefice", "benefices", "resultat"},
    {"vendeur", "vendeurs", "commercial", "commerciaux", "seller", "sellers", "rep", "reps", "salesperson"},
    {"pays", "country", "countries"},
    {"ville", "villes", "city", "cities", "commune", "communes"},
    {"categorie", "categories", "category", "famille", "familles", "type", "types", "segment", "segments"},
    {"cout", "couts", "cost", "costs", "depense", "depenses", "charge", "charges", "spend", "budget"},
    {"canal", "canaux", "channel", "channels", "source", "sources"},
    {"employe", "employes", "salarie", "salaries", "employee", "employees", "collaborateur", "collaborateurs"},
    {"salaire", "salaires", "salary", "remuneration", "remunerations", "paie", "pay", "wage", "wages",
     "salariale", "gagne", "gagnent", "earn", "earns", "paid", "paye", "payes"},
    {"poste", "postes", "fonction", "fonctions", "metier", "metiers", "job", "jobs", "title", "titles", "role",
     "roles", "emploi", "emplois"},
    {"service", "services", "departement", "departements", "department", "departments", "equipe", "equipes", "team",
     "teams"},
    {"site", "sites", "etablissement", "etablissements", "location", "locations", "office", "offices", "bureau",
     "bureaux"},
    {"magasin", "magasins", "boutique", "boutiques", "store", "stores", "shop", "shops"},
    {"fournisseur", "fournisseurs", "supplier", "suppliers", "vendor", "vendors", "prestataire", "prestataires"},
    {"age", "ages", "old"},
    {"sexe", "genre", "gender", "sex"},
    {"entree", "embauche", "embauches", "embauchees", "arrivee", "hire", "hires", "hired",
     "recrutement", "recrutements"},
    {"ticket", "tickets", "passages", "receipts"},
    {"note", "notes", "score", "scores", "satisfaction", "nps"},
    {"commande", "commandes", "order", "orders"},
    # durations (« total d'heures de vol » names « Temps Total » or « Durée »)
    {"heure", "heures", "hour", "hours", "temps", "duree", "durees", "duration", "durations"},
]
_HOUR_WORDS = SYNONYMS[-1]
_TOTAL_TIME = re.compile(r"\b(?:duree|duration|temps|total|totale|elapsed|(?:block|flight|total)\s+time|heures)\b")
_TOTAL_WORD = re.compile(r"\b(?:total|totale|totaux|block|flight)\b")
_MAIN_MEASURE = re.compile(r"\b(?:ca|chiffre|ventes?|montant|revenue|sales|total|turnover|recettes?|amount)\b")
_ASK = re.compile(
    r"\b(?:moyen(?:ne)?s?|average|mean|avg|m[ée]dian\w*|totale?s?|somme|cumul\w*|sum|combien|how\s+(?:many|much)|"
    r"nombre|count|max\w*|min\w*|top|flop|meilleur\w*|pires?|best|worst|plus\s+(?:gros|grand|[ée]lev[ée]|vendu|"
    r"rentable|fort|faible|petit)\w*|moins\s+\w+|highest|lowest|largest|biggest|compar\w*|vs|versus|[ée]volution|"
    r"tendance|trend|over\s+time|par\s+(?:mois|an|ann[ée]e|trimestre|semaine|jour)|mensuel\w*|monthly|annuel\w*|"
    r"yearly|trimestriel\w*|quarterly|hebdo\w*|weekly|r[ée]partition|breakdown|part\s+de|parts|proportion|"
    r"pourcentage|share|corr[ée]lation|correlation|lien\s+entre|relation\s+entre|distribution|dispersion|"
    r"classement|ranking|rank|group\w*|regroup\w*|par\s+\w+|by\s+\w+|per\s+\w+|for\s+each|pour\s+chaque|"
    r"selon|calcul\w*|calculate|compute|quel(?:le)?s?\s+(?:est|sont)\s+(?:le|la|les)\s+\w+|which|quels?)\b",
    re.I,
)
_NOT_ASK = re.compile(
    r"\b(?:r[ée]sum\w*|summari[sz]\w*|traduis\w*|translate|r[ée]dige\w*|[ée]cris|write|corrige\w*|explique\w*|"
    r"reformule\w*|mail|e-mail|lettre)\b",
    re.I,
)
_TOP = re.compile(
    r"\btop\s*(\d{1,2}|ten|dix|cinq|five|three|trois)\b|\b(?:les\s+)?(\d{1,2}|trois|cinq|dix)\s+(?:meilleur\w*|"
    r"premi\w*|plus\s+\w+|principa\w*|pires?|derni\w*|best|top|biggest|largest|first|worst)|"
    r"\b(?:the\s+)?(\d{1,2})\s+(?:best|top|largest|biggest|highest|lowest|worst)\b|"
    r"\b(?:les|the|ses|nos|mes)\s+(\d{1,2})\s+(?!(?:derniers?\s+)?(?:mois|ans?|ann[ée]es|jours|semaines|months|years|days|weeks)\b)[a-zà-ÿ]",
    re.I,
)
_WORD_N = {"ten": 10, "dix": 10, "cinq": 5, "five": 5, "three": 3, "trois": 3}
_ASC = re.compile(r"\b(?:flop|pires?|worst|moins\s+(?:vendu|rentable|cher|bon)\w*|lowest|plus\s+(?:faible|bas|petit)\w*|"
                  r"derniers?)\b", re.I)  # fmt: skip
_MEAN = re.compile(r"\b(?:moyen(?:ne)?s?|average|mean|avg|en\s+moyenne)\b", re.I)
_MEDIAN = re.compile(r"\bm[ée]dian\w*\b", re.I)
_MAX = re.compile(r"\b(?:max(?:imum|imal\w*)?|record|highest|plus\s+(?:haut|[ée]lev[ée])\w*)\b", re.I)
_MIN = re.compile(r"\b(?:min(?:imum|imal\w*)?|lowest|plus\s+(?:bas|faible)\w*)\b", re.I)
_COUNT = re.compile(r"\b(?:combien\s+(?:de|d['’])|how\s+many|nombre\s+(?:de|d['’])|count\s+of|number\s+of)\s*(\w+)?",
                    re.I)  # fmt: skip
_SHARE = re.compile(r"\b(?:r[ée]partition|breakdown|parts?\s+(?:de|du|des|par)|proportion|pourcentage|share|"
                    r"camembert|donut|pie)\b", re.I)  # fmt: skip
_CORR = re.compile(r"\b(?:corr[ée]l\w*|correlat\w*|lien\s+entre|relation\s+entre|relationship\s+between|"
                   r"(?:x|scatter|nuage))\b", re.I)  # fmt: skip
_DIST = re.compile(r"\b(?:distribution|dispersion|histogramme\s+(?:de|des|du)|box\s*plot|bo[iî]te\s+[àa]\s+"
                   r"moustaches|quartiles?)\b", re.I)  # fmt: skip
_TREND = re.compile(r"\b(?:[ée]volution|tendance|trend|over\s+time|au\s+fil\s+du\s+temps|courbe|historique|"
                    r"chronolog\w*|progress\w*)\b", re.I)  # fmt: skip
_PERIOD = [
    ("month", re.compile(r"\b(?:par\s+mois|mensuel\w*|monthly|per\s+month|by\s+month|chaque\s+mois|mois\s+par\s+mois)\b", re.I)),
    ("quarter", re.compile(r"\b(?:par\s+trimestre|trimestriel\w*|quarterly|per\s+quarter|by\s+quarter)\b", re.I)),
    ("year", re.compile(r"\b(?:par\s+an(?:n[ée]e)?s?|annuel\w*|yearly|per\s+year|by\s+year|chaque\s+ann[ée]e|"
                        r"ann[ée]e\s+par\s+ann[ée]e)\b", re.I)),
    ("week", re.compile(r"\b(?:par\s+semaine|hebdo\w*|weekly|per\s+week|by\s+week)\b", re.I)),
    ("day", re.compile(r"\b(?:par\s+jour|quotidien\w*|journalier\w*|daily|per\s+day|by\s+day)\b", re.I)),
]  # fmt: skip
_BY = re.compile(r"\b(?:par|by|per|pour\s+chaque|for\s+each|de\s+chaque|dans\s+chaque|in\s+each|within\s+each|selon|"
                 r"suivant|across|entre\s+les)\s+(?:les?\s+|la\s+|l['’]|"
                 r"des\s+|the\s+|each\s+)?([\w'’-]+(?:\s+(?!(?:par|by|per|pour|for|dans|in|within|et|and)\b)[\w'’-]+)?)",
                 re.I)  # fmt: skip
_YEARS2 = re.compile(r"\b((?:19|20)\d\d)\b\s*(?:et|à|a|avec|vs\.?|versus|contre|and|to|-|/)\s*((?:19|20)\d\d)\b", re.I)
_VS_YEAR = re.compile(r"\b(?:par\s+rapport\s+[àa]|compar\w*\s+[àa]|vs\.?|versus|than|compared\s+(?:to|with))\s+"
                      r"((?:19|20)\d\d)\b", re.I)  # fmt: skip
_YEAR = re.compile(r"\b(?:en|in|pour|for|de|sur|during|année|annee)\s+((?:19|20)\d\d)\b", re.I)


def tokens(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", plain(text)) if w]


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def _family(w: str) -> set[str]:
    for fam in SYNONYMS:
        if w in fam:
            return fam
    return {w}


def column_score(c: Column, words: set[str]) -> float:
    """How strongly the question names this column (its header words, singular/plural, synonyms)."""
    name_words = [w for w in tokens(re.sub(r"\([^)]*\)", " ", c.name)) if w not in _STOP and len(w) > 1]
    if not name_words:
        return 0.0
    stems = {_stem(w) for w in words}
    abbreviated = set(tokens(" ".join(re.findall(r"(\w+)\.", c.name))))  # « Temp. », « Qté. »: cut short
    hit = 0.0
    for w in name_words:
        if w in words or _stem(w) in stems:
            hit += 1
        elif any(_stem(x) in stems or x in words for x in _family(w)):
            hit += 0.8
        elif len(w) >= 5 and any(x.startswith(w[:5]) for x in words if len(x) >= 5):
            hit += 0.6
        elif (len(w) >= 3 and w in abbreviated and any(x.startswith(w) for x in words)) or \
                any(len(x) >= 4 and w.startswith(x) and x not in _STOP for x in words):  # fmt: skip
            hit += 0.6  # « Temp. » for « température »; « temp », « press » for « Température », « Pression »
    return hit / len(name_words) + 0.01 * hit


def _exact(c: Column, words: set[str]) -> int:
    """How many of the header's own words the question writes (« CA TTC » beside « CA HT »: « ttc » tells them
    apart, though it is too common a word to name a column by itself)."""
    return sum(w in words for w in tokens(re.sub(r"\([^)]*\)", " ", c.name)))


def _named(f: Frame, words: set[str], kinds: tuple[str, ...], exclude: set[str] = frozenset()) -> Column | None:
    best, score = None, (0.5, 0)
    for c in f.columns:
        if c.type not in kinds or c.name in exclude:
            continue
        s = (column_score(c, words), _exact(c, words))
        if s[0] > 0.5 and s > score:
            best, score = c, s
    return best


def tied(f: Frame, words: set[str], kinds: tuple[str, ...]) -> list[Column]:
    """The columns the words name equally well (« CA » with « CA HT » and « CA TTC » side by side): two or more
    means the question does not say which one."""
    scored = [((column_score(c, words), _exact(c, words)), c) for c in f.columns if c.type in kinds]
    scored = [(s, c) for s, c in scored if s[0] > 0.5]
    if not scored:
        return []
    top = max(s for s, _ in scored)
    best = [c for s, c in scored if s == top]
    # the same words of the question must be what names each of them (« quantité et CA » names two columns, one
    # each: nothing to ask)
    return [c for c in best if _hits(c, words) == _hits(best[0], words)]


def _hits(c: Column, words: set[str]) -> frozenset:
    """The words of the question that name this column (directly, in the plural, or by a synonym)."""
    stems = {_stem(w): w for w in words}
    out = set()
    for w in tokens(re.sub(r"\([^)]*\)", " ", c.name)):
        if w in _STOP or len(w) < 2:
            continue
        if w in words or _stem(w) in stems:
            out.add(_stem(w))
        else:
            out |= {_stem(x) for x in _family(w) if x in words or _stem(x) in stems}
    return frozenset(out)


def main_measure(f: Frame) -> Column | None:
    nums = [c for c in f.columns if c.type == "number" and not c.cumulative] or \
        [c for c in f.columns if c.type == "number"]  # fmt: skip
    if not nums:
        return None
    hours = [c for c in nums if c.unit == "h"]
    if hours:
        # a logbook, a timesheet: the column named as the total time (« Temps Total », « Durée », « Block time »)
        # first, else the largest sum (the total is at least each of its parts: night, IFR…)
        named = [c for c in hours if _TOTAL_TIME.search(plain(c.name))]
        return max(named or hours, key=lambda c: (bool(_TOTAL_WORD.search(plain(c.name))),
                                                   sum(v for v in c.values if v is not None)))  # fmt: skip
    for c in nums:
        if _MAIN_MEASURE.search(plain(c.name)):
            return c
    for c in nums:
        if c.unit in ("€", "$", "£", "k€", "M€", "CHF"):
            return c
    return next((c for c in nums if c.unit != "%"), nums[0])


def main_dimension(f: Frame) -> Column | None:
    dims = [c for c in f.columns if c.type in ("category", "bool")]
    if not dims:
        return None
    fit = [c for c in dims if 2 <= len({v for v in c.values if v is not None}) <= 12]
    return (fit or dims)[0]


def _value_filters(f: Frame, text: str, skip: set[str]) -> list[dict]:
    """« dans le Nord », « pour le produit Alpha »: a category value written in the question becomes a filter."""
    low = f" {plain(text)} "
    raw = f" {text} "
    out = []
    for c in f.columns:
        if c.type != "category" or c.name in skip:
            continue
        vals = {plain(v): v for v in c.values if v is not None}
        if len(vals) > 300:
            continue
        hits = []
        for pv, orig in vals.items():
            if len(pv) < 2:
                continue
            if len(pv) >= 4 and pv not in _STOP and re.search(rf"[^a-z0-9]{re.escape(pv)}(?:e?s)?[^a-z0-9]", low):
                hits.append(orig)  # « dans le nord »
            elif re.search(rf"(?<!\w){re.escape(str(orig))}(?!\w)", raw):
                hits.append(orig)  # « Est », « RH »: short values only with their own capitals
        if 1 <= len(hits) <= 3 and len(hits) < len(vals):
            out.append({"col": c.name, "op": "eq" if len(hits) == 1 else "in", "value": hits[0] if len(hits) == 1
                        else hits})  # fmt: skip
    return out


_FILE = re.compile(r"\b(?:fichiers?|tableaux?|tableurs?|feuilles?|onglets?|donn[ée]es|csv|xlsx?|excel|export|"
                   r"files?|tables?|sheets?|spreadsheets?|data(?:set)?|jeu\s+de\s+donn[ée]es)\b", re.I)  # fmt: skip
_ROWS = re.compile(r"\b(?:lignes?|rows?|enregistrements?|entr[ée]es|records?|observations?|commandes?|orders?|"
                   r"transactions?)\b", re.I)  # a row of a sales export is an order
# the words that ask for a computation by themselves; « combien », « quel », « meilleur », « total » do not (« quelle
# est la meilleure façon de présenter ce fichier ? », « what is the total population of France? »)
_STRONG = re.compile(
    r"\b(?:moyen(?:ne)?s?|average|mean|avg|m[ée]dian\w*|somme|cumul\w*|sum|top\s*\d*|flop|classement|ranking|"
    r"calcul\w*|calculate|compute|totale?s?\s+(?:de|du|des|of)\b)",
    re.I,
)


def refers_to_table(f: Frame, text: str, *, compute: bool = True) -> bool:
    """Whether ``text`` is about the table: it names a column (header, synonym), one of its values, a year or a
    period of its dates, its rows, or the file itself — with a word that asks for a computation when ``compute``
    (« résume ce fichier » is about it, but asks for none). A question with an attachment in the conversation is not
    about it by default (« Combien font 17 x 23 ? »)."""
    if not text:
        return False
    words = set(tokens(text))
    if any(column_score(c, words) > 0.5 for c in f.columns) or _ROWS.search(text):
        return True
    from birds.harness.analysis import ask_more as M

    if M.PEOPLE.search(text) and M.people_table(f):
        return True  # « combien de personnes embauchées depuis 2022 ? » on a staff list: its rows are people
    if any(c.type == "number" and column_score(c, words) > 0.5 for o in f.others for c in o.columns):
        return True  # « par rapport au budget »: a measure of another sheet of the workbook
    if any(c.type == "date" for c in f.columns) and (M.spans(text) or M.WHICH_PERIOD.search(text)):
        return True
    if any(c.type == "date" for c in f.columns) and (
        _YEARS2.search(text) or _VS_YEAR.search(text) or _YEAR.search(text) or any(rx.search(text) for _, rx in _PERIOD)
    ):
        return True
    if _value_filters(f, text, set()):
        return True
    return bool(_FILE.search(text) and (not compute or _STRONG.search(text) or _SHARE.search(text) or _CORR.search(text)
                                        or _DIST.search(text) or _TREND.search(text)))  # fmt: skip


def plan_question(f: Frame, text: str) -> dict | None:
    """{"query": ..., "why": ...} for an analytical question about ``f``, or None."""
    from birds.harness.analysis import ask_more as M
    from birds.harness.analysis.query_more import label_column

    if not text or _NOT_ASK.search(text) and not re.search(r"\b(?:calcul|combien|top)\w*", text, re.I):
        return None
    words = set(tokens(text))
    times = [c for c in f.columns if c.type == "date"]
    measure_named = _named(f, words, ("number",))
    found = M.spans(text) if times else []
    if not _ASK.search(text) and not M.MORE_ASK.search(text):
        # « CA des produits Alpha et Beta dans le Sud en 2024 »: a measure named with what narrows it, nothing else
        if measure_named is None or len(words) > 14 or not (
                _value_filters(f, text, {measure_named.name}) or times and (_YEAR.search(text) or found)):  # fmt: skip
            return None
    if not refers_to_table(f, text):
        return None  # « quel / combien » alone is no computation on the table (review 28/11/2026)
    # ---- correlation of two measures
    if _CORR.search(text):
        a = measure_named
        b = _named(f, words, ("number",), {a.name} if a else set())
        nums = [c for c in f.columns if c.type == "number"]
        if a and not b and len(nums) == 2:
            b = next(c for c in nums if c is not a)
        if not a and len(nums) == 2:
            a, b = nums
        if a and b:
            return {"query": {"op": "corr", "x": a.name, "y": b.name}, "why": "correlation"}
    # ---- what narrows the rows: a category value, a yes / no column, « femmes », a threshold, a period
    sex, sex_value = M.gender(f, text)
    narrow: list[dict] = []
    if sex is not None and sex_value is not None:
        narrow.append({"col": sex.name, "op": "eq", "value": sex_value})
    limit = M.threshold(f, text, measure_named or main_measure(f), column_score)
    if limit:
        narrow.append(limit)
    # ---- outliers, distribution of one measure
    if M.OUTLIERS.search(text) and (measure_named or main_measure(f)):
        q = {"op": "outliers", "measure": (measure_named or main_measure(f)).name}
        extra = narrow + _value_filters(f, text, {q["measure"]})
        return {"query": {**q, **({"filters": extra[:MAX_RULE_FILTERS]} if extra else {})}, "why": "outliers"}
    if _DIST.search(text) and (measure_named or main_measure(f)):
        return {"query": {"op": "describe", "measure": (measure_named or main_measure(f)).name}, "why": "describe"}
    q: dict = {"op": "aggregate"}
    filters: list[dict] = []
    # ---- compare two years, or two periods (« T1 2025 / T1 2024 », « le premier et le second semestre »)
    m = _YEARS2.search(text)
    vs = _VS_YEAR.search(text)
    compare_years = None
    compare_spans = None
    if times and len(found) == 2 and found[0][0] == found[1][0] and found[0][1] != found[1][1] and \
            M.COMPARE.search(text):  # fmt: skip
        compare_spans = [s for _, s in found]
        if all(re.match(r"\d{4}-", s) for s in compare_spans):
            compare_spans.sort()  # « compare 2025 à 2024 »: the earlier period first, the change reads forward
    elif (
        times
        and m
        and re.search(r"compar|vs|versus|contre|[ée]volution|entre|between|diff|progress|and|et", text, re.I)
    ):
        compare_years = [int(m.group(1)), int(m.group(2))]
    elif times and vs:
        other = [int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", text) if int(y) != int(vs.group(1))]
        have = sorted({v.year for v in times[0].values if v is not None})
        b = other[0] if other else (have[-1] if have else None)
        if b and b != int(vs.group(1)):
            compare_years = sorted([int(vs.group(1)), b])
    elif times and re.search(r"\bcompar\w*\b.*\b(?:ann[ée]es?|years?|n-1|an\s+dernier|last\s+year)\b|\bn\s*-\s*1\b|"
                             r"\byoy\b|year.over.year", text, re.I):  # fmt: skip
        have = sorted({v.year for v in times[0].values if v is not None})
        if len(have) >= 2:
            compare_years = have[-2:]
    comparing = bool(compare_years or compare_spans)
    # ---- aggregate
    agg = "sum"
    if _MEDIAN.search(text):
        agg = "median"
    elif _MEAN.search(text):
        agg = "mean"
    elif re.search(r"\bmax(?:imum|imale?s?|i)?\b", text, re.I):
        agg = "max"  # « pression max », « max temperature »: the extreme value itself, asked in so many words
    elif re.search(r"\bmin(?:imum|imale?s?|i)?\b", text, re.I):
        agg = "min"
    count = _COUNT.search(text)
    count_col = None
    if count and set(tokens(count.group(1) or "")) & _HOUR_WORDS and any(c.unit == "h" for c in f.columns):
        count = None  # « combien d'heures en CDB ? » asks for a sum of hours, never a count of departure times
    if count:
        what = set(tokens(count.group(1) or ""))
        count_col = _named(f, what | words, ("category", "id", "text"))
        different = re.search(r"\b(?:diff[ée]rent\w*|distinct\w*|uniques?)\b", text, re.I)
        if count_col and (column_score(count_col, what) > 0.5 or different):
            agg = "distinct"
        elif not measure_named or column_score(measure_named, what) <= 0.5:
            agg, count_col = "count", None
    elif M.HEADCOUNT.search(text) and M.people_table(f) and agg == "sum":
        agg = "count"  # « effectif par service », « headcount by department »: the rows are people
    measure = measure_named or (main_measure(f) if agg not in ("count",) else None)
    if agg == "distinct":
        measure = count_col
    if agg == "count" and not count and measure_named is None:
        measure = None
    if measure is None and agg not in ("count", "distinct"):
        if not f.by_role("measure"):
            agg = "count"
        else:
            return None
    if measure is not None and agg == "sum" and measure.unit in LEVEL_UNITS and measure.unit != "%" and \
            not re.search(r"\b(?:somme|sum|total\w*|cumul\w*)\b", text, re.I):  # fmt: skip
        agg = "mean"  # « la pression », « la température »: a level is averaged unless a sum is asked in so many words
    if measure is not None and agg == "sum" and measure.unit == "%":
        if _SHARE.search(text) and measure_named is not None:
            return None  # « la part des temps partiels »: no share of a column of percentages by a fixed rule
        agg = "mean"  # percentages are never added up (« taux de marge par magasin »: the mean rate, said as such)
    # ---- group by a period or a dimension
    period = "weekday" if M.WEEKDAY.search(text) else "half" if M.HALF.search(text) else \
        next((p for p, rx in _PERIOD if rx.search(text)), None)  # fmt: skip
    dims: list[Column] = []
    for bm in _BY.finditer(text):
        target = set(tokens(bm.group(1)))
        if not target or target <= {"mois", "an", "annee", "trimestre", "semaine", "jour", "month", "year", "week",
                                    "day", "quarter", "semestre", "de", "la", "of", "the"}:  # fmt: skip
            continue
        c = _named(f, target, ("category", "bool", "id", "text"), {measure.name} if measure else set())
        if c and c not in dims:
            dims.append(c)
            # « par région et produit », « by region and product »: the second name of the same « par »
            rest = re.match(r"\s*(?:et|and|,|puis|x)\s+(?:par\s+|by\s+|per\s+)?(?:les?\s+|la\s+|l['’]|the\s+)?([\w'’-]+)",
                            text[bm.end(1) - len(bm.group(1)) + _first_len(bm.group(1), c, f):], re.I)  # fmt: skip
            if rest:
                c2 = _named(f, set(tokens(rest.group(1))), ("category", "bool", "id", "text"),
                            {measure.name if measure else "", c.name})  # fmt: skip
                if c2 and c2 not in dims:
                    dims.append(c2)
    by = dims[0] if dims else None
    pivot = dims[1] if len(dims) > 1 and by is not None and dims[1].type in ("category", "bool") else None
    explicit = by is not None
    if sex is not None and sex_value is None and by is None:
        by = sex  # « entre les hommes et les femmes »: both named, the column is the group
    low = bool(_ASC.search(text) or M.SUPER_LOW.search(text))
    if by is not None and measure is not None and agg == "sum" and not _TOP.search(text):
        # « salaire le plus bas par service »: the extreme inside each group, never the group with the lowest total
        if _MIN.search(text) or M.SUPER_LOW.search(text) and re.search(r"plus\s+(?:bas|basse|faible|petit)", text, re.I):
            agg = "min"
        elif _MAX.search(text):
            agg = "max"
    top = None if M._LAST.search(text) else _TOP.search(text)  # « les 3 derniers mois » is a period, not a top 3
    topn = None
    if top:
        g = next(x for x in top.groups() if x)
        topn = _WORD_N.get(g.lower(), None) or int(g)
    elif re.search(r"\b(?:meilleur|best|plus\s+(?:gros|grand|vendu|rentable)|premier(?!\s+(?:trimestre|semestre|mois|jour|quarter|half))|biggest|largest|top)\b", text, re.I) \
            and not period and not _TREND.search(text) and not comparing:  # fmt: skip
        topn = 1 if re.search(r"\b(?:le|la|the|quel(?:le)?)\s+(?:meilleur|best|plus|premier|biggest|largest)", text,
                              re.I) else None  # fmt: skip
        if topn is None:
            topn = 5
    superlative = bool(M.SUPER.search(text) or M.SUPER_LOW.search(text)) and agg == "sum" and not comparing
    named_dim = _named(f, words, ("category", "id", "bool"), {measure.name} if measure else set())
    per = None
    if topn and explicit and pivot is None and not period:
        # « les 2 meilleurs produits de chaque région », « top 3 clients par commercial »: the top inside each group
        other = _named(f, words, ("category", "id", "bool"), {measure.name if measure else "", by.name})
        if other is not None:
            per, by = by, other
    which = M.WHICH_PERIOD.search(text) if times and not explicit and not comparing else None
    if which and (topn or superlative) and not period:
        # « quel mois a été le meilleur ? »: the periods ranked by value, the first one kept
        period = next(p for p, rx in _STEP + [("day", re.compile(r"jour|day", re.I))] if rx.search(which.group(0)))
        topn = topn or 1
        named_dim = None
    # ---- the rows themselves: « les 5 salaires les plus élevés », « qui gagne le plus ? »
    who = bool(M.WHO.search(text)) and superlative
    if measure is not None and agg == "sum" and not explicit and not period and not comparing and \
            (who or (topn or superlative) and named_dim is None and
             (measure_named is not None or _ROWS.search(text))) and \
            (label_column(f, measure.name) is not None or _ROWS.search(text)):  # fmt: skip
        rows = {"op": "rows", "measure": measure.name, "sort": "asc" if low else "desc", "top": topn or 1}
        extra = narrow + M.bool_filters(f, text, {measure.name}, column_score) + \
            _value_filters(f, text, {measure.name})  # fmt: skip
        if extra:
            rows["filters"] = extra[:MAX_RULE_FILTERS]
        return {"query": rows, "why": "rows"}
    if which and period:
        pass
    elif superlative and not topn and not explicit and not period and named_dim is not None and by is None:
        by, topn = named_dim, 1  # « quel magasin a le plus de tickets ? », « which region has the highest revenue? »
    share = bool(_SHARE.search(text))
    if measure is not None:
        q["measure"] = measure.name
    q["agg"] = agg
    # ---- filters: a period, a year, a category value, a yes / no column
    skip = {by.name if by else "", pivot.name if pivot else "", measure.name if measure else ""}
    if times and not comparing:
        filters += M.span_filters(times[0].name, found) + M.date_filters(times[0].name, text)
        y = _YEAR.search(text)
        if y and q.get("period") != "year" and period != "year" and not any(x["op"] == "year" for x in filters):
            filters.append({"col": times[0].name, "op": "year", "value": int(y.group(1))})
    filters += [x for x in narrow if x["col"] not in skip or x["op"] not in ("eq", "in")]
    filters += M.bool_filters(f, text, skip, column_score)
    filters += _value_filters(f, text, skip | {x["col"] for x in filters if x["op"] in ("eq", "in")})
    narrowed = [x for x in filters if f.col(x["col"]).type != "date"]
    if (topn or share or re.search(r"\bclassement|ranking|rank\b", text, re.I)) and not by and not (which and period):
        by = named_dim
        if not by and share and narrowed and agg in ("sum", "count"):
            pass  # « quelle part du CA vient du Nord ? »: the part the filters keep, out of the whole
        elif not by and (share or topn):
            by = main_dimension(f) if not topn else (main_dimension(f) or next(
                (c for c in f.columns if c.type in ("id", "text")), None))  # fmt: skip
    if not period and times and (_TREND.search(text) or compare_years):
        period = None if compare_years else ""  # "" = the best grain for the span
    change = bool(M.CHANGE.search(text)) and bool(times) and not comparing and not by
    cumulative = bool(M.CUMUL.search(text)) and bool(times) and not comparing and not by and agg in ("sum", "count")
    if (change or cumulative) and period is None:
        period = next((p for p, rx in _STEP if rx.search(text)), "")
    if period is not None and not times:
        period = None
    against = None if comparing or period is not None else M.against_column(f, text, column_score)
    if against:
        from birds.harness.analysis.query_more import other_measure

        shared = [c for c in (by, named_dim, *[x for x in f.columns if x.type == "category" and not x.sheet])
                  if c is not None and other_measure(f, against, c.name)[0] is not None]  # fmt: skip
        by = shared[0] if shared else None
        if by is None:
            against = None
    if compare_spans:
        q.update({"op": "compare", "spans": compare_spans, "time": times[0].name})
        if by:
            q["by"] = by.name
            q["sort"] = "desc"
    elif compare_years:
        q["op"] = "compare"
        q["years"] = compare_years
        q["time"] = times[0].name
        q["period"] = period or "month"
        if by:
            q["by"] = by.name
            q["sort"] = "desc"
    else:
        if period is not None:
            q["time"] = times[0].name
            q["period"] = period or None
        if by:
            q["by"] = by.name
        if pivot is not None and period is None and not against:
            q["pivot"] = pivot.name
        if against:
            q["against"] = against
            if M.OVER.search(text):
                q["only"] = "over"
            elif M.UNDER.search(text):
                q["only"] = "under"
            q["sort"] = "desc"
        elif per is not None:
            q.update({"per": per.name, "top": topn, "sort": "asc" if low else "desc"})
        elif topn and (by or which and period):
            q["top"] = topn
            q["sort"] = "asc" if low else "desc"
        elif low and by and agg not in ("min", "max"):
            q["sort"] = "asc"
        if share and agg in ("sum", "count") and not against and (by and not pivot or not by and narrowed
                                                                  and period is None):  # fmt: skip
            q["share"] = True
        if change:
            q["change"] = True
        if cumulative:
            q["cumulative"] = True
        if not by and period is None and agg == "sum" and _MAX.search(text):
            q["agg"] = "max"
        elif not by and period is None and agg == "sum" and _MIN.search(text):
            q["agg"] = "min"
    if filters:
        q["filters"] = filters[:MAX_RULE_FILTERS]
    if q.get("period") is None:
        q.pop("period", None)
        if "time" in q and q["op"] != "compare":
            q["period"] = None
    if q["op"] == "aggregate" and "time" in q and q.get("period") is None:
        q.pop("period", None)
        q["period"] = _best_period(f, q["time"])
    return {"query": q, "why": "template"}


MAX_RULE_FILTERS = 4
# the step of a change or of a running total said without « par mois »: « d'un trimestre à l'autre », « mois par mois »
_STEP = [
    ("month", re.compile(r"\bmois\b|\bmonth", re.I)),
    ("quarter", re.compile(r"trimestr|quarter", re.I)),
    ("year", re.compile(r"\bann[ée]e|\byear|\byoy\b", re.I)),
    ("week", re.compile(r"semaine|week", re.I)),
]


def _first_len(target: str, c: Column, f: Frame) -> int:
    """How many characters of ``target`` (one or two words after « par ») name the column ``c``: both words when
    the first alone does not name it (« par type appareil »), else the first."""
    first = target.split()[0] if target.split() else target
    return len(first) if _named(f, set(tokens(first)), (c.type,)) is c else len(target)


def _best_period(f: Frame, time: str) -> str:
    from birds.harness.analysis.profile import best_grain

    c = f.col(time)
    return best_grain([v for v in c.values if v is not None], c.grain)


# ---------------------------------------------------------------- asking rather than guessing

# « par rapport », « par exemple », « par personne » (an average), « par commande » (a row): no column is meant
_NO_COLUMN = {"rapport", "exemple", "ordre", "defaut", "ailleurs", "contre", "consequent", "hasard", "an", "ans",
              "annee", "annees", "mois", "trimestre", "trimestres", "semestre", "semaine", "semaines", "jour", "jours",
              "periode", "periodes", "date", "dates", "personne", "tete", "habitant", "ligne", "lignes", "commande",
              "unite", "piece", "far", "default", "example", "order", "row", "rows", "unit", "item", "capita",
              "person", "head", "month", "months", "year", "years", "week", "weeks", "day", "days", "quarter",
              "quarters", "period", "periods", "time", "weekday", "pourcentage", "percentage", "valeur",
              "value", "montant", "amount", "total", "nombre", "count", "volume", "taille", "size", "tranche",
              "tranches", "rang", "rank"}  # fmt: skip
_ASK_TEXT = {
    "fr": {"missing": "Je ne trouve pas de colonne « {word} » dans « {name} ». Sur quelle colonne voulez-vous "
                      "regrouper ?",
           "missing_none": "Je ne trouve pas de colonne « {word} » dans « {name} », et aucune de ses colonnes ne se "
                           "prête à un regroupement. Ses colonnes : {cols}.",
           "ambiguous": "« {word} » peut désigner plusieurs colonnes de « {name} » : {cols}. Laquelle voulez-vous ?",
           "measure": "« {name} » a plusieurs colonnes de montants : {cols}. Sur laquelle faire le calcul ?",
           "text_col": "La colonne « {col} » de « {name} » n'est pas numérique (par exemple « {sample} ») : Bird ne "
                       "peut pas en calculer {what}, et ne calcule pas une autre colonne à sa place. Voulez-vous "
                       "{what} d'une de ces colonnes ?",
           "text_col_none": "La colonne « {col} » de « {name} » n'est pas numérique (par exemple « {sample} ») : "
                            "Bird ne peut pas en calculer {what}.",
           "what": {"mean": "la moyenne", "median": "la médiane", "sum": "la somme", "min": "le minimum",
                    "max": "le maximum"},
           "of": {"mean": "moyenne de", "median": "médiane de", "sum": "somme de", "min": "minimum de",
                  "max": "maximum de"},
           "tail": "Je préfère demander plutôt que de choisir à votre place : le calcul part dès votre réponse."},
    "en": {"missing": "I cannot find a “{word}” column in “{name}”. Which column should I group by?",
           "missing_none": "I cannot find a “{word}” column in “{name}”, and none of its columns can be grouped "
                           "by. Its columns: {cols}.",
           "ambiguous": "“{word}” can mean several columns of “{name}”: {cols}. Which one do you want?",
           "measure": "“{name}” has several amount columns: {cols}. Which one should I compute on?",
           "text_col": "The “{col}” column of “{name}” is not numeric (for example “{sample}”): Bird cannot compute "
                       "{what} of it, and does not compute another column in its place. Do you want {what} of "
                       "one of these columns?",
           "text_col_none": "The “{col}” column of “{name}” is not numeric (for example “{sample}”): Bird cannot "
                            "compute {what} of it.",
           "what": {"mean": "the average", "median": "the median", "sum": "the sum", "min": "the minimum",
                    "max": "the maximum"},
           "of": {"mean": "average of", "median": "median of", "sum": "sum of", "min": "minimum of",
                  "max": "maximum of"},
           "tail": "I would rather ask than pick for you: the computation runs as soon as you answer."},
}  # fmt: skip


def clarify(f: Frame, text: str, lang: str = "fr", name: str = "", query: dict | None = None) -> dict | None:
    """What Bird asks instead of guessing, for a question that asks for a computation: the group named after « par »
    is no column of the table (« CA par vendeur » with no such column: a planner can only name a column that
    exists, so it would pick another one silently), the words name two columns equally (« CA » with « CA HT » and
    « CA TTC »), or no measure is named and the table has several amounts. ``query``: the analysis chosen for the
    turn (its measure, when the question names none). Returns {"kind", "question", "options": [{"label", "ask"}],
    "text"} or None. A guard on a known wrong answer, never a decision: with an answer the planner decides again."""
    from birds.harness.analysis import ask_more as M

    if not text:
        return None
    lg = "en" if lang == "en" else "fr"
    w = _ASK_TEXT[lg]
    words = set(tokens(text))
    quote = (lambda x: f"“{x}”") if lg == "en" else (lambda x: f"« {x} »")
    listed = lambda cols: ", ".join(quote(c.name) for c in cols)  # noqa: E731

    def out(kind: str, question: str, options: list[dict]) -> dict:
        lines = "".join(f"\n- {o['label']}" for o in options)
        return {"kind": kind, "question": question, "options": options,
                "text": question + lines + ("\n\n" + w["tail"] if options else "")}  # fmt: skip

    # ---- the group named is no column
    values = {plain(v) for c in f.columns if c.type == "category" for v in c.values if v is not None}
    for bm in _BY.finditer(text):
        first = (bm.group(1).split() or [""])[0]
        target = set(tokens(bm.group(1)))
        if not target or target & _NO_COLUMN or M.WEEKDAY.search(bm.group(0)) or plain(first) in values or \
                M.PEOPLE.search(first) or _ROWS.search(first) or len(plain(first)) < 3 or \
                M._FEMALE.search(first) or M._MALE.search(first):  # fmt: skip
            continue
        if any(column_score(c, target) > 0.5 or column_score(c, set(tokens(first))) > 0.5
               for o in (f, *f.others) for c in o.columns):  # fmt: skip
            continue
        dims = [c for c in f.columns if c.type in ("category", "bool") and not c.clock
                and 2 <= len({v for v in c.values if v is not None}) <= 60][:4]  # fmt: skip
        if not dims:
            cols = ", ".join(c.name for c in f.columns[:12])
            return out("missing", w["missing_none"].format(word=first, name=name or f.name, cols=cols), [])
        a, b = bm.start(1), bm.start(1) + len(first)
        options = [{"label": c.name, "ask": (text[:a] + c.name + text[b:]).strip()} for c in dims]
        return out("missing", w["missing"].format(word=first, name=name or f.name), options)
    # ---- the words name two measures equally
    same = tied(f, words, ("number",))
    if len(same) >= 2:
        shared = [t for t in tokens(re.sub(r"\([^)]*\)", " ", same[0].name)) if t in words or _stem(t) in
                  {_stem(x) for x in words}]  # fmt: skip
        word = next((x for x in re.findall(r"[\w'’-]+", text) if plain(x) in shared or _stem(plain(x)) in
                     {_stem(t) for t in shared}), same[0].name.split()[0])  # fmt: skip
        options = [{"label": c.name, "ask": f"{text.strip().rstrip('?').strip()} ({c.name})"} for c in same[:4]]
        return out("ambiguous", w["ambiguous"].format(word=word, name=name or f.name, cols=listed(same[:4])), options)
    q = query or {}
    # ---- the column named is not a number: said, never another column computed in its place
    asked = "median" if _MEDIAN.search(text) else "mean" if _MEAN.search(text) else "max" if _MAX.search(text) else \
        "min" if _MIN.search(text) else "sum" if re.search(r"\b(?:somme|sum|total\w*)\b", text, re.I) else None  # fmt: skip
    if asked and q.get("op", "aggregate") == "aggregate" and q.get("measure") and \
            _named(f, words, ("number",)) is None:  # fmt: skip
        used = {q.get("by"), q.get("pivot"), q.get("per"), q.get("time"), *(x.get("col") for x in q.get("filters") or [])}
        named = _named(f, words, ("category", "text", "id"), {x for x in used if x})
        if named is not None and not named.sheet:
            sample = next((str(v) for v in named.values if v is not None), "")[:40]
            nums = [c for c in f.columns if c.type == "number" and not c.cumulative][:4]
            options = [{"label": c.name, "ask": f"{w['of'][asked]} {c.name}"} for c in nums]
            return out("not_numeric", w["text_col" if options else "text_col_none"].format(
                col=named.name, name=name or f.name, sample=sample, what=w["what"][asked]), options)  # fmt: skip
    # ---- no measure named, several amounts
    if q.get("measure") and q.get("agg") not in ("count", "distinct") and _named(f, words, ("number",)) is None:
        amounts = [c for c in f.columns if c.type == "number" and c.unit != "h" and not c.cumulative
                   and _MAIN_MEASURE.search(plain(c.name))]  # fmt: skip
        if len(amounts) >= 2 and q["measure"] in {c.name for c in amounts}:
            options = [{"label": c.name, "ask": f"{text.strip().rstrip('?').strip()} ({c.name})"} for c in amounts[:4]]
            return out("measure", w["measure"].format(name=name or f.name, cols=listed(amounts[:4])), options)
    return None
