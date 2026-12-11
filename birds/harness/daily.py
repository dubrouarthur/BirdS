"""Everyday calculators: the sums people ask an assistant again and again, worked out exactly by the harness.

Six of them, each read in the user's own words (``detect``) and shown as a calculator card (``card``) whose fields
can be changed afterwards: the browser sends the new values to POST /api/calc and the same code computes again
(``from_values``), so the card and the chat can never disagree and no model is called.

- ``energy``: basal metabolic rate and daily energy need (Mifflin-St Jeor equation, 1990);
- ``heart``: estimated maximum heart rate and training zones (Tanaka, Monahan & Seals, 2001);
- ``savings``: compound interest on a capital, with an optional monthly deposit;
- ``split``: a bill shared between several people, with an optional tip;
- ``fuel``: the fuel and the cost of a trip;
- ``pace``: running pace and speed from a distance and a time.

Nothing is assumed silently: a value the user did not give is either required (no card) or shown as an editable
field with a note saying which default was taken. The two health cards state their source and that they are
estimates for adults, not a diagnosis.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

KINDS = ("energy", "heart", "savings", "split", "fuel", "pace")

_N = r"\d+(?:[.,]\d+)?"
_BIG = r"(?:\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
_NOT = re.compile(
    r"\b(?:r[ée]dige|[ée]cri[st]|mail|courriel|e-mail|lettre|pr[ée]sentation|diapo|slides?|rapport|tableur|excel|"
    r"graphique|courbe|chart|graph|plot|draft|write|pourquoi|why|recherche|search)\b",
    re.I,
)

ACTIVITY = (  # key, factor, fr, en
    ("sedentary", Decimal("1.2"), "Sédentaire (peu ou pas d'exercice)", "Sedentary (little or no exercise)"),
    ("light", Decimal("1.375"), "Légère (1 à 3 séances par semaine)", "Light (1 to 3 sessions a week)"),
    ("moderate", Decimal("1.55"), "Modérée (3 à 5 séances par semaine)", "Moderate (3 to 5 sessions a week)"),
    ("active", Decimal("1.725"), "Soutenue (6 à 7 séances par semaine)", "Active (6 to 7 sessions a week)"),
    ("very", Decimal("1.9"), "Très soutenue (travail physique, sport intensif)", "Very active (physical job, hard training)"),
)  # fmt: skip
ZONES = (  # share of the maximum heart rate: (low, high, fr, en)
    (50, 60, "Zone 1 : récupération", "Zone 1: recovery"),
    (60, 70, "Zone 2 : endurance fondamentale", "Zone 2: easy endurance"),
    (70, 80, "Zone 3 : endurance active", "Zone 3: tempo"),
    (80, 90, "Zone 4 : seuil", "Zone 4: threshold"),
    (90, 100, "Zone 5 : effort maximal", "Zone 5: maximum effort"),
)


def _d(raw) -> Decimal | None:
    s = re.sub(r"[   ]", "", str(raw if raw is not None else "").strip()).replace(",", ".")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _q(v: Decimal, places: int = 2) -> Decimal:
    return v.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


# ------------------------------------------------------------------ reading the user's words

_KG = re.compile(r"(?P<kg>\d{2,3}(?:[.,]\d)?)\s?(?:kg|kilos?|kilogrammes?|kilograms?)\b", re.I)
_HEIGHT = re.compile(
    r"(?P<m>[12])\s?m(?:[èe]tres?)?\s?(?P<cm2>\d{2})\b|(?P<dec>[12][.,]\d{1,2})\s?(?:m|m[èe]tres?|meters?)\b"
    r"|(?P<cm>\d{3})\s?(?:cm|centim[èe]tres?|centimeters?)\b", re.I)  # fmt: skip
_AGE = re.compile(r"(?P<age>\d{1,3})\s?(?:ans|an|years?(?:[\s-]old)?|yo|y/o)\b", re.I)
_MALE = re.compile(r"\b(?:homme|masculin|gar[çc]on|man|male|guy)\b", re.I)
_FEMALE = re.compile(r"\b(?:femme|f[ée]minin|fille|woman|female)\b", re.I)
_ENERGY = re.compile(
    r"\b(?:m[ée]tabolisme\s+(?:de\s+base|basal)|besoins?\s+(?:calori\w+|[ée]nerg[ée]ti\w+|journaliers?\s+en\s+calories|"
    r"en\s+calories)|d[ée]pense\s+[ée]nerg[ée]tique|calories\s+(?:par|/)\s?jour|"
    r"combien\s+de\s+calories\b[^.?!]{0,60}\b(?:jour|journ[ée]e|quotidien\w*)|"
    r"bmr|tdee|basal\s+metabolic\s+rate|(?:daily\s+)?calorie\s+(?:needs?|requirements?|intake)|calories\s+(?:a|per)\s+day|"
    r"how\s+many\s+calories\b[^.?!]{0,60}\b(?:day|daily))\b",
    re.I,
)
_ACT = (
    ("very", re.compile(r"tr[èe]s\s+(?:acti\w+|sporti\w+)|very\s+active|athl[èe]te|sport\s+intensif", re.I)),
    ("sedentary", re.compile(r"s[ée]dentaire|sedentary|peu\s+acti\w+|pas\s+de\s+sport|no\s+exercise|bureau|desk\s+job", re.I)),
    ("light", re.compile(r"l[ée]g[èe]rement\s+acti\w+|activit[ée]\s+l[ée]g[èe]re|lightly\s+active|light\s+activity", re.I)),
    ("moderate", re.compile(r"mod[ée]r[ée]\w*|moderate\w*", re.I)),
    ("active", re.compile(r"\bacti(?:f|ve)\b|sporti(?:f|ve)\b", re.I)),
)  # fmt: skip
_HEART = re.compile(
    r"\b(?:fr[ée]quence\s+cardiaque\s+max\w*|fc\s?max|fcm|zones?\s+(?:cardiaques?|d['’]entra[îi]nement|de\s+fr[ée]quence)|"
    r"max(?:imum)?\s+heart\s+rate|heart[\s-]rate\s+zones?|training\s+zones?)\b",
    re.I,
)
_LOAN = re.compile(r"\b(?:pr[êe]t|emprunt\w*|cr[ée]dit|loan|mortgage|mensualit[ée]s?|monthly\s+payment|rembours\w+)\b", re.I)
_SAVE = re.compile(
    r"\b(?:plac\w+|[ée]pargn\w+|int[ée]r[êe]ts?\s+compos[ée]s?|investi\w*|capitalis\w+|livret|"
    r"compound\s+interest|invest\w*|sav(?:e|ing|ings)|deposit)\b",
    re.I,
)
_MONEY = re.compile(rf"(?P<a>{_BIG})\s?(?P<am>k|m)?\s?(?:€|euros?\b|eur\b|\$|dollars?\b)", re.I)
_RATE = re.compile(rf"(?P<r>{_N})\s?%", re.I)
_YEARS = re.compile(r"(?P<y>\d{1,2})\s?(?:ans|ann[ée]es|years?)\b", re.I)
_MONTHLY = re.compile(
    rf"(?P<a>{_BIG})\s?(?:€|euros?|\$)\s?(?:par\s+mois|/\s?mois|mensuel\w*|chaque\s+mois|tous\s+les\s+mois|"
    r"per\s+month|a\s+month|/\s?month|monthly|every\s+month)",
    re.I,
)
_SPLIT = re.compile(
    r"\b(?:partag\w+|divis\w+|r[ée]parti\w+|chacun|par\s+personne|par\s+t[êe]te|split\w*|shar(?:e|ing)|"
    r"per\s+person|each|per\s+head)\b",
    re.I,
)
_PEOPLE = re.compile(
    r"(?:\b(?:à|a|en|entre|pour|between|among|by|for)\s+(?P<n>\d{1,3})\b(?!\s?(?:%|€|euros?|\$|[.,]\d))"
    r"|\b(?P<n2>\d{1,3})\s+(?:personnes?|amis?|convives?|coloc\w*|people|persons?|friends|ways|of\s+us))",
    re.I,
)
_TIP = re.compile(rf"(?:pourboire|tip|service)\D{{0,12}}(?P<p>{_N})\s?%|(?P<p2>{_N})\s?%\s+(?:de\s+)?(?:pourboire|tip|service)", re.I)
_KM = re.compile(rf"(?P<km>{_BIG})\s?(?:km|kilom[èe]tres?|kilometers?|kilometres?)\b(?!\s?/\s?h)", re.I)
_CONSO = re.compile(
    rf"(?P<c>{_N})\s?(?:l|litres?|liters?)\s?(?:/|aux|au|par|per|pour)\s?(?:les\s+)?100(?:\s?km)?", re.I)  # fmt: skip
_LITRE_PRICE = re.compile(
    r"(?P<p>\d[.,]\d{1,3})\s?(?:€|euros?|\$)\s?(?:/|le|par|per|a|du)?\s?(?:l|litres?|liters?)\b"
    r"|(?:litre|liter|essence|gazole|diesel|carburant|sp\s?9[58]|e10|e85|fuel|gas|petrol)\D{0,20}(?P<p2>\d[.,]\d{1,3})\s?(?:€|euros?|\$)",
    re.I,
)
_PACE = re.compile(r"\b(?:allure|vitesse(?:\s+moyenne)?|min\s?/\s?km|pace|average\s+speed|how\s+fast)\b", re.I)
_RACE = re.compile(r"\b(?P<half>semi(?:[\s-]marathon)?|half(?:[\s-]marathon)?)\b|\b(?P<full>marathon)\b", re.I)
_TIME = re.compile(
    r"(?P<h>\d{1,2})\s?(?:h|heures?|hours?|hrs?)\s?(?:(?P<m>\d{1,2})(?:\s?(?:min(?:utes?)?|mn|m|['′]))?)?"
    r"(?:\s?(?P<s>\d{1,2})\s?(?:s|sec(?:ondes?|onds?)?|[\"″]))?"
    r"|(?P<m2>\d{1,3})\s?(?:min(?:utes?)?|mn|['′])\s?(?:(?P<s2>\d{1,2})(?:\s?(?:s|sec(?:ondes?|onds?)?|[\"″]))?)?"
    r"|(?P<c1>\d{1,2}):(?P<c2>\d{2})(?::(?P<c3>\d{2}))?",
    re.I,
)
MARATHON = Decimal("42.195")
HALF = Decimal("21.0975")


def _height_cm(t: str) -> Decimal | None:
    h = _HEIGHT.search(t)
    if not h:
        return None
    if h["m"]:
        return Decimal(int(h["m"]) * 100 + int(h["cm2"]))
    if h["dec"]:
        v = _d(h["dec"])
        return v * 100 if v is not None else None
    return Decimal(h["cm"])


def _money(m: re.Match | None) -> Decimal | None:
    if not m:
        return None
    v = _d(m["a"])
    mult = {"k": Decimal(1000), "m": Decimal(1_000_000)}.get((m.groupdict().get("am") or "").lower(), Decimal(1))
    return None if v is None else v * mult


def detect(text: str, lang: str = "fr") -> dict | None:
    """The everyday calculation asked in these words, with its values, or None."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 400 or not re.search(r"\d", t) or _NOT.search(t):
        return None
    if lang == "en":  # « 5,000 $ » is five thousand in English
        t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)
    for read in (_energy, _heart, _fuel, _pace, _savings, _split):
        got = read(t)
        if got:
            # the currency is the user's own: « a 120 $ bill » stays in dollars
            dollars = re.search(r"\$|\bdollars?\b", t, re.I) and not re.search(r"€|\beuros?\b|\beur\b", t, re.I)
            return clean({**got, "cur": "$" if dollars else "€"})
    return None


def _energy(t: str) -> dict | None:
    if not _ENERGY.search(t):
        return None
    w, cm, a = _KG.search(t), _height_cm(t), _AGE.search(t)
    male, female = bool(_MALE.search(t)), bool(_FEMALE.search(t))
    if not (w and cm and a) or male == female:  # the equation needs the sex: asked for, never guessed
        return None
    act = next((k for k, rx in _ACT if rx.search(t)), None)
    return {"kind": "energy", "sex": "m" if male else "f", "kg": _d(w["kg"]), "cm": cm, "age": Decimal(a["age"]),
            "activity": act or "sedentary", "assumed": act is None}  # fmt: skip


def _heart(t: str) -> dict | None:
    a = _AGE.search(t)
    if not (_HEART.search(t) and a):
        return None
    return {"kind": "heart", "age": Decimal(a["age"])}


def _savings(t: str) -> dict | None:
    if not _SAVE.search(t) or _LOAN.search(t):
        return None
    monthly_m = _MONTHLY.search(t)
    rest = t[: monthly_m.start()] + " " + t[monthly_m.end():] if monthly_m else t
    capital, r, y = _money(_MONEY.search(rest)), _RATE.search(t), _YEARS.search(t)
    monthly = _d(monthly_m["a"]) if monthly_m else None
    if not (r and y) or (capital is None and monthly is None):
        return None
    return {"kind": "savings", "capital": capital or Decimal(0), "rate": _d(r["r"]), "years": Decimal(y["y"]),
            "monthly": monthly or Decimal(0)}  # fmt: skip


def _split(t: str) -> dict | None:
    if not _SPLIT.search(t):
        return None
    total = _money(_MONEY.search(t))
    people = next((int(m["n"] or m["n2"]) for m in _PEOPLE.finditer(t)), None)
    if total is None or people is None:
        return None
    tip_m = _TIP.search(t)
    return {"kind": "split", "total": total, "people": Decimal(people),
            "tip": _d(tip_m["p"] or tip_m["p2"]) if tip_m else Decimal(0)}  # fmt: skip


def _fuel(t: str) -> dict | None:
    km, c, p = _KM.search(t), _CONSO.search(t), _LITRE_PRICE.search(t)
    if not (km and c and p):
        return None
    return {"kind": "fuel", "km": _d(km["km"]), "conso": _d(c["c"]), "price": _d(p["p"] or p["p2"])}


def _pace(t: str) -> dict | None:
    if not _PACE.search(t):
        return None
    km_m, race = _KM.search(t), _RACE.search(t)
    km = _d(km_m["km"]) if km_m else (HALF if race and race["half"] else MARATHON if race else None)
    rest = t[: km_m.start()] + " " + t[km_m.end():] if km_m else t
    tm = next((m for m in _TIME.finditer(rest) if m.group(0).strip()), None)
    if km is None or tm is None:
        return None
    if tm["c1"] is not None:
        a, b, c = int(tm["c1"]), int(tm["c2"]), tm["c3"]
        h, mi, s = (a, b, int(c)) if c is not None else (0, a, b)
    elif tm["h"] is not None:
        h, mi, s = int(tm["h"]), int(tm["m"] or 0), int(tm["s"] or 0)
    else:
        h, mi, s = 0, int(tm["m2"]), int(tm["s2"] or 0)
    return {"kind": "pace", "km": km, "h": Decimal(h), "min": Decimal(mi), "s": Decimal(s)}


# ------------------------------------------------------------------ validation (the words and the card's fields)

_BOUNDS = {
    "energy": {"kg": (20, 400), "cm": (100, 250), "age": (15, 110)},
    "heart": {"age": (10, 110)},
    "savings": {"capital": (0, 10**12), "rate": (0, 50), "years": (1, 80), "monthly": (0, 10**9)},
    "split": {"total": (0.01, 10**9), "people": (2, 1000), "tip": (0, 100)},
    "fuel": {"km": (0.1, 100000), "conso": (0.5, 60), "price": (0.1, 20)},
    "pace": {"km": (0.1, 1000), "h": (0, 240), "min": (0, 599), "s": (0, 59)},
}


def clean(got: dict) -> dict | None:
    """``got`` with every number inside its bounds (Decimals), or None: the one gate for the chat and the card."""
    k = got.get("kind")
    if k not in _BOUNDS:
        return None
    out = {"kind": k}
    if k in ("savings", "split", "fuel"):
        out["cur"] = "$" if got.get("cur") == "$" else "€"
    for key, (lo, hi) in _BOUNDS[k].items():
        v = got.get(key)
        v = v if isinstance(v, Decimal) else _d(v)
        if v is None or not (Decimal(str(lo)) <= v <= Decimal(str(hi))):
            return None
        out[key] = v
    if k == "energy":
        if got.get("sex") not in ("m", "f") or got.get("activity") not in {a[0] for a in ACTIVITY}:
            return None
        out |= {"sex": got["sex"], "activity": got["activity"], "assumed": bool(got.get("assumed"))}
    if k in ("heart", "split") or k == "energy":
        for key in ("age", "people"):
            if key in out and out[key] != out[key].to_integral_value():
                return None
    if k == "savings" and out["capital"] == 0 and out["monthly"] == 0:
        return None
    if k == "pace" and out["h"] * 3600 + out["min"] * 60 + out["s"] <= 0:
        return None
    return out


def from_values(kind: str, values: dict) -> dict | None:
    """The calculation for the card's fields (POST /api/calc): the same gate as the words."""
    return clean({"kind": kind, **{str(k): v for k, v in (values or {}).items() if k != "kind"}})


# ------------------------------------------------------------------ the sums

def compute(got: dict) -> dict:
    """The exact results as Decimals."""
    k = got["kind"]
    if k == "energy":
        bmr = 10 * got["kg"] + Decimal("6.25") * got["cm"] - 5 * got["age"] + (5 if got["sex"] == "m" else -161)
        factor = next(a[1] for a in ACTIVITY if a[0] == got["activity"])
        return {"bmr": bmr, "need": bmr * factor, "factor": factor}
    if k == "heart":
        return {"max": Decimal(208) - Decimal("0.7") * got["age"]}
    if k == "savings":
        c, r, n, m = got["capital"], got["rate"] / 100, got["years"], got["monthly"]
        months = int(n * 12)
        i = (1 + r) ** (Decimal(1) / 12) - 1  # the monthly rate equivalent to the annual one
        grown = c * (1 + r) ** n
        deposits = m * months if i == 0 else m * ((1 + i) ** months - 1) / i
        paid = c + m * months
        return {"final": grown + deposits, "paid": paid, "interest": grown + deposits - paid}
    if k == "split":
        tip = got["total"] * got["tip"] / 100
        total = got["total"] + tip
        return {"each": total / got["people"], "tip": tip, "total": total}
    if k == "fuel":
        litres = got["km"] * got["conso"] / 100
        return {"litres": litres, "cost": litres * got["price"], "per100": got["conso"] * got["price"]}
    if k == "pace":
        secs = got["h"] * 3600 + got["min"] * 60 + got["s"]
        per_km = secs / got["km"]
        return {"secs": secs, "per_km": per_km, "speed": got["km"] / (secs / 3600), "half": per_km * HALF,
                "marathon": per_km * MARATHON}  # fmt: skip
    raise ValueError(k)


def clock(seconds: Decimal, lang: str = "fr", short: bool = False) -> str:
    """« 4 min 52 s » / « 1 h 42 min 37 s » (``short``: a pace, « 4:52 »)."""
    total = int(seconds.to_integral_value(ROUND_HALF_UP))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if short:
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
    if h:
        return f"{h} h {m:02d} min {s:02d} s"
    return f"{m} min {s:02d} s"


_TITLES = {
    "energy": ("Besoin énergétique quotidien", "Daily energy need"),
    "heart": ("Fréquence cardiaque et zones d'entraînement", "Heart rate and training zones"),
    "savings": ("Épargne : intérêts composés", "Savings: compound interest"),
    "split": ("Partage de l'addition", "Splitting the bill"),
    "fuel": ("Coût du trajet en carburant", "Fuel cost of a trip"),
    "pace": ("Allure de course", "Running pace"),
}


def card(got: dict, lang: str = "fr") -> dict:
    """The calculator card: {type: "calc", kind, remote: true, title, inputs, rows, formula, note, source}."""
    from birds.harness.calc import fmt

    lang = "en" if lang == "en" else "fr"
    fr = lang == "fr"
    k = got["kind"]
    cur = got.get("cur", "€")
    res = compute(got)
    inputs: list[dict] = []
    rows: list[dict] = []
    formula = note = source = ""

    def inp(key, label, unit="", **more):
        value = got[key]
        inputs.append({"key": key, "label": label, "value": f"{value.normalize():f}" if isinstance(value, Decimal)
                       else str(value), "unit": unit, **more})  # fmt: skip

    def money(v):
        return fmt(v, lang, 2, "€").replace("€", cur)

    def row(label, value, main=False):
        rows.append({"label": label, "value": value, **({"main": True} if main else {})})

    if k == "energy":
        inp("sex", "Sexe" if fr else "Sex", type="select",
            options=[{"value": "f", "label": "Femme" if fr else "Woman"}, {"value": "m", "label": "Homme" if fr else "Man"}])  # fmt: skip
        inp("kg", "Poids" if fr else "Weight", "kg")
        inp("cm", "Taille" if fr else "Height", "cm")
        inp("age", "Âge" if fr else "Age", "ans" if fr else "years")
        inp("activity", "Activité physique" if fr else "Physical activity", type="select",
            options=[{"value": a[0], "label": a[2] if fr else a[3]} for a in ACTIVITY])  # fmt: skip
        row("Dépense quotidienne estimée" if fr else "Estimated daily need",
            fmt(_q(res["need"], 0), lang, 0, "kcal/jour" if fr else "kcal/day"), main=True)  # fmt: skip
        row("Métabolisme de base (au repos)" if fr else "Basal metabolic rate (at rest)",
            fmt(_q(res["bmr"], 0), lang, 0, "kcal/jour" if fr else "kcal/day"))  # fmt: skip
        row("Coefficient d'activité" if fr else "Activity factor", "× " + fmt(res["factor"], lang, 3))
        formula = ("10 × poids + 6,25 × taille − 5 × âge + 5 (homme) ou − 161 (femme), puis × coefficient d'activité"
                   if fr else "10 × weight + 6.25 × height − 5 × age + 5 (man) or − 161 (woman), then × activity factor")  # fmt: skip
        note = ("Estimation pour l'adulte, à environ 10 % près : elle ne remplace pas l'avis d'un professionnel de "
                "santé (grossesse, maladie, sport de haut niveau)." if fr else
                "An estimate for adults, within about 10%: it does not replace a health professional's advice "
                "(pregnancy, illness, elite sport).")  # fmt: skip
        if got.get("assumed"):
            note = ("Activité « sédentaire » prise par défaut : changez-la ci-dessus. " if fr else
                    "'Sedentary' activity taken by default: change it above. ") + note  # fmt: skip
        source = "Mifflin, St Jeor et al., American Journal of Clinical Nutrition, 1990"
    elif k == "heart":
        inp("age", "Âge" if fr else "Age", "ans" if fr else "years")
        top = res["max"]
        row("Fréquence cardiaque maximale estimée" if fr else "Estimated maximum heart rate",
            fmt(_q(top, 0), lang, 0, "bpm"), main=True)  # fmt: skip
        for lo, hi, zf, ze in ZONES:
            row(f"{zf if fr else ze} ({lo}–{hi} %)" if fr else f"{ze} ({lo}–{hi}%)",
                f"{fmt(_q(top * lo / 100, 0), lang, 0)} – {fmt(_q(top * hi / 100, 0), lang, 0, 'bpm')}")  # fmt: skip
        formula = "208 − 0,7 × âge" if fr else "208 − 0.7 × age"
        note = ("Estimation statistique : la valeur réelle varie d'une dizaine de battements d'une personne à "
                "l'autre. Avant de reprendre un sport intense, demandez l'avis d'un médecin." if fr else
                "A statistical estimate: the real value varies by about ten beats from one person to another. "
                "Ask a doctor before taking up intense exercise.")  # fmt: skip
        source = "Tanaka, Monahan & Seals, Journal of the American College of Cardiology, 2001"
    elif k == "savings":
        inp("capital", "Capital de départ" if fr else "Starting capital", cur)
        inp("monthly", "Versement mensuel" if fr else "Monthly deposit", cur)
        inp("rate", "Taux annuel" if fr else "Annual rate", "%")
        inp("years", "Durée" if fr else "Term", "ans" if fr else "years")
        row("Capital final" if fr else "Final capital", money(res["final"]), main=True)
        row("Total versé" if fr else "Total paid in", money(res["paid"]))
        row("Intérêts gagnés" if fr else "Interest earned", money(res["interest"]))
        formula = ("C × (1 + t)^n + versements capitalisés chaque mois au taux équivalent" if fr
                   else "C × (1 + r)^n + deposits compounded monthly at the equivalent rate")  # fmt: skip
        note = ("Taux constant, intérêts réinvestis, versements en fin de mois ; avant impôts, prélèvements "
                "sociaux et frais." if fr else
                "Constant rate, interest reinvested, deposits at month end; before tax and fees.")  # fmt: skip
    elif k == "split":
        inp("total", "Addition" if fr else "Bill", cur)
        inp("people", "Personnes" if fr else "People")
        inp("tip", "Pourboire" if fr else "Tip", "%")
        row("Part de chacun" if fr else "Each person pays", money(res["each"]), main=True)
        row("Pourboire" if fr else "Tip", money(res["tip"]))
        row("Total à régler" if fr else "Total to pay", money(res["total"]))
        formula = "(addition + pourboire) / personnes" if fr else "(bill + tip) / people"
    elif k == "fuel":
        inp("km", "Distance", "km")
        inp("conso", "Consommation" if fr else "Consumption", "L/100 km")
        inp("price", "Prix du litre" if fr else "Price per litre", cur)
        row("Coût du trajet" if fr else "Cost of the trip", money(res["cost"]), main=True)
        row("Carburant consommé" if fr else "Fuel used", fmt(_q(res["litres"], 1), lang, 1, "L"))
        row("Coût aux 100 km" if fr else "Cost per 100 km", money(res["per100"]))
        formula = "distance × consommation / 100 × prix du litre" if fr else "distance × consumption / 100 × price per litre"
        note = ("Carburant seul : ni péages, ni usure du véhicule." if fr else "Fuel only: no tolls, no wear.")
    else:  # pace
        inp("km", "Distance", "km")
        inp("h", "Heures" if fr else "Hours", "h")
        inp("min", "Minutes", "min")
        inp("s", "Secondes" if fr else "Seconds", "s")
        row("Allure" if fr else "Pace", f"{clock(res['per_km'], lang, short=True)} min/km", main=True)
        row("Vitesse moyenne" if fr else "Average speed", fmt(_q(res["speed"], 2), lang, 2, "km/h"))
        row("Semi-marathon à cette allure" if fr else "Half marathon at this pace", clock(res["half"], lang))
        row("Marathon à cette allure" if fr else "Marathon at this pace", clock(res["marathon"], lang))
        formula = "allure = temps / distance ; vitesse = distance / temps" if fr else "pace = time / distance; speed = distance / time"
        note = ("Projections à allure constante : sur une distance plus longue, l'allure tenable est plus lente."
                if fr else "Projections at a constant pace: over a longer distance the sustainable pace is slower.")  # fmt: skip
    return {"type": "calc", "v": 1, "kind": k, "remote": True, "lang": lang, "title": _TITLES[k][0 if fr else 1],
            **({"cur": cur} if "cur" in got else {}), "inputs": inputs, "rows": rows, "formula": formula, "note": note, **({"source": source} if source else {})}  # fmt: skip
