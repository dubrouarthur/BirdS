"""Shared pieces of the corporate v2 generator (birds/synth/corporate_v2.py): context, formatting, tool results.

Everything here is deterministic given a ``random.Random``. Organisations and people are generated (fictional); the
facts of a scenario live in the user's message (or in a tool result the harness would return), and the answer only
restructures them: any figure the answer writes is either in the request or computed here (``Ctx.derive``), which
the validator checks (``corporate_v2.check``).
"""

from __future__ import annotations

import datetime
import json
import random
import re
import unicodedata
from dataclasses import dataclass, field

from birds.sources.identity import DEFAULT_SYSTEM  # the runtime prompt, byte for byte
from birds.synth import specs as S
from birds.tools import BIRD_TOOLS, EXTRA_TOOLS

SOURCE, LICENSE = "bird_corporate_v2", "apache-2.0"
EXTRA_BY_NAME = {t["function"]["name"]: t for t in EXTRA_TOOLS}
TOOLS_BY_NAME = {t["function"]["name"]: t for t in [*BIRD_TOOLS, *EXTRA_TOOLS]}

COMPANY_SYSTEM = {
    "fr": [
        "Tu es Bird, l'assistant de travail de {c} ({sector}). Reste sobre et précis.",
        "Tu es Bird, déployé auprès des équipes de {c}. Tu aides à rédiger, résumer et préparer des documents.",
        "Vous êtes Bird, l'assistant mis à disposition des collaborateurs de {c}. Allez à l'essentiel.",
        "Tu es Bird. Tu travailles pour {c}, {sector}. Dis-le quand une information te manque.",
    ],
    "en": [
        "You are Bird, the work assistant at {c} ({sector}). Stay concise and precise.",
        "You are Bird, deployed for the teams at {c}. You help draft, summarise and prepare documents.",
        "You are Bird, the assistant available to {c} staff. Get to the point.",
        "You are Bird. You work for {c} ({sector}). Say so when a piece of information is missing.",
    ],
}

# ---------------------------------------------------------------- organisations (kind, French, English, name tag)
ORGS = [
    ("pme", "PME de mécanique de précision", "precision engineering firm", ("Industrie", "Engineering")),
    ("pme", "cabinet d'expertise comptable", "accounting firm", ("Audit", "Accounting")),
    ("pme", "agence de communication", "communications agency", ("Studio", "Studio")),
    ("pme", "entreprise du bâtiment", "building contractor", ("Bâtiment", "Building")),
    ("pme", "éditeur de logiciels de gestion", "business software vendor", ("Logiciels", "Software")),
    ("pme", "négoce de matériaux", "building supplies merchant", ("Matériaux", "Supplies")),
    ("pme", "imprimerie", "printing company", ("Impressions", "Print")),
    ("pme", "société de maintenance informatique", "IT support company", ("Services", "IT Services")),
    ("pme", "bureau d'études", "engineering consultancy", ("Ingénierie", "Consulting")),
    ("pme", "réseau d'agences immobilières", "estate agency network", ("Immobilier", "Property")),
    ("pme", "hôtel-restaurant", "hotel and restaurant", ("Hôtellerie", "Hospitality")),
    ("pme", "cabinet de recrutement", "recruitment agency", ("Talents", "Talent")),
    ("pme", "fabricant de mobilier", "furniture maker", ("Mobilier", "Furniture")),
    ("eti", "groupe de transport et logistique", "transport and logistics group", ("Logistique", "Logistics")),
    ("eti", "industriel de l'agroalimentaire", "food manufacturer", ("Alimentaire", "Foods")),
    ("eti", "enseigne de distribution spécialisée", "specialist retail chain", ("Distribution", "Retail")),
    ("eti", "groupe de cliniques", "private clinics group", ("Santé", "Healthcare")),
    ("eti", "entreprise de services numériques", "IT services group", ("Numérique", "Digital")),
    ("eti", "équipementier industriel", "industrial equipment maker", ("Équipements", "Equipment")),
    ("eti", "groupe de propreté et services", "facility services group", ("Services", "Facilities")),
    ("collectivite", "communauté de communes", "district council", ("Communauté de communes", "District Council")),
    ("collectivite", "mairie", "town council", ("Ville", "Town Council")),
    ("collectivite", "syndicat intercommunal des eaux", "joint water board", ("Syndicat des eaux", "Water Board")),
    ("collectivite", "office de tourisme intercommunal", "tourist office", ("Office de tourisme", "Tourist Office")),
    ("association", "association d'aide à domicile", "home-care charity", ("Association", "Care")),
    ("association", "association d'insertion professionnelle", "employment charity", ("Association", "Works")),
    ("association", "fédération sportive départementale", "county sports federation", ("Fédération", "Sports")),
    ("association", "association culturelle", "arts association", ("Association", "Arts")),
    ("association", "banque alimentaire locale", "local food bank", ("Solidarités", "Food Bank")),
]
KIND_SHARE = (("pme", 0.42), ("eti", 0.24), ("collectivite", 0.17), ("association", 0.17))

FIRST_F_FR = ["Camille", "Léa", "Inès", "Claire", "Sophie", "Manon", "Élodie", "Nadia", "Julie", "Hélène", "Aurélie",
              "Sarah", "Lucie", "Charlotte", "Marion", "Agathe", "Fatou", "Laure", "Anne", "Margaux", "Yasmine",
              "Céline", "Pauline", "Émilie"]  # fmt: skip
FIRST_M_FR = ["Hugo", "Julien", "Thomas", "Nicolas", "Karim", "Antoine", "Mathieu", "Olivier", "Samuel", "Benoît",
              "Mehdi", "Romain", "Laurent", "Vincent", "Damien", "Gaël", "Pierre", "Yann", "Sébastien", "Franck",
              "Théo", "Bruno", "Cédric", "Alexandre"]  # fmt: skip
LAST_FR = ["Morel", "Garnier", "Roussel", "Marchand", "Perrin", "Chevalier", "Boyer", "Renaud", "Aubert", "Lemoine",
           "Colin", "Brunet", "Vidal", "Caron", "Giraud", "Barbier", "Guillot", "Poirier", "Maillard", "Besson",
           "Tessier", "Hamon", "Jacquet", "Collet", "Bouvier", "Pichon", "Lacroix", "Benali", "Dupuis", "Meunier",
           "Fleury", "Klein", "Navarro", "Diallo", "Texier", "Le Gall", "Bertin", "Cordier", "Hoarau", "Gauthier",
           "Prévost", "Delorme", "Ferrand", "Joly", "Lambert", "Masson", "Nicolas", "Pons", "Rey", "Schmitt"]  # fmt: skip
FIRST_F_EN = ["Olivia", "Priya", "Hannah", "Grace", "Nadia", "Sofia", "Megan", "Abigail", "Leila", "Freya", "Amara",
              "Isla", "Zoe", "Chloe", "Naomi", "Imogen", "Holly", "Erin", "Lucy", "Rachel", "Tessa", "Maya"]  # fmt: skip
FIRST_M_EN = ["Daniel", "Marcus", "Owen", "Liam", "Callum", "Ethan", "Rohan", "Connor", "Jacob", "Dylan", "Nathan",
              "Kieran", "Adam", "Ravi", "Gareth", "Lewis", "Samir", "Ryan", "Declan", "Scott", "Tariq", "Joel"]  # fmt: skip
LAST_EN = ["Whitfield", "Barlow", "Okafor", "Hensley", "Marsh", "Pemberton", "Doyle", "Ashworth", "Kaur", "Thornton",
           "Greaves", "Holloway", "Ibrahim", "Jarvis", "Kendrick", "Lockwood", "Merritt", "Naylor", "Osborne",
           "Prescott", "Radcliffe", "Sandhu", "Tennant", "Vaughan", "Winslow", "Yates", "Brennan", "Chowdhury",
           "Dempsey", "Finnegan", "Hartley", "Ingram", "Joshi", "Langford", "Mistry", "Norwood", "Pritchard"]  # fmt: skip

ROLES = [  # (French, English, women's form in French or "")
    ("directeur général", "managing director", "directrice générale"),
    ("responsable administratif et financier", "finance and admin manager", ""),
    ("responsable RH", "HR manager", ""),
    ("chef de projet", "project manager", "cheffe de projet"),
    ("directeur commercial", "sales director", "directrice commerciale"),
    ("assistant de direction", "executive assistant", "assistante de direction"),
    ("responsable des achats", "purchasing manager", ""),
    ("contrôleur de gestion", "financial controller", "contrôleuse de gestion"),
    ("responsable qualité", "quality manager", ""),
    ("chargé de communication", "communications officer", "chargée de communication"),
    ("responsable d'agence", "branch manager", ""),
    ("juriste", "in-house lawyer", ""),
    ("directeur des opérations", "operations director", "directrice des opérations"),
    ("responsable marketing", "marketing manager", ""),
    ("chargé d'affaires", "business developer", "chargée d'affaires"),
    ("responsable service client", "customer service manager", ""),
    ("office manager", "office manager", ""),
    ("secrétaire général", "company secretary", "secrétaire générale"),
    ("responsable logistique", "logistics manager", ""),
    ("directeur des services", "head of services", "directrice des services"),
]
COLLECTIVITE_ROLES = [
    ("directeur général des services", "chief executive", "directrice générale des services"),
    ("chargé de mission développement économique", "economic development officer",
     "chargée de mission développement économique"),
    ("responsable des marchés publics", "procurement manager", ""),
    ("responsable des ressources humaines", "HR manager", ""),
]  # fmt: skip
ASSO_ROLES = [
    ("président", "chair", "présidente"),
    ("directeur", "director", "directrice"),
    ("coordinateur des bénévoles", "volunteer coordinator", "coordinatrice des bénévoles"),
    ("trésorier", "treasurer", "trésorière"),
]

MONTHS = [("janvier", "January"), ("février", "February"), ("mars", "March"), ("avril", "April"), ("mai", "May"),
          ("juin", "June"), ("juillet", "July"), ("août", "August"), ("septembre", "September"),
          ("octobre", "October"), ("novembre", "November"), ("décembre", "December")]  # fmt: skip
MONTHS_SHORT = [("janv.", "Jan"), ("févr.", "Feb"), ("mars", "Mar"), ("avr.", "Apr"), ("mai", "May"), ("juin", "Jun"),
                ("juil.", "Jul"), ("août", "Aug"), ("sept.", "Sep"), ("oct.", "Oct"), ("nov.", "Nov"),
                ("déc.", "Dec")]  # fmt: skip
WEEKDAYS_ALL = [("lundi", "Monday"), ("mardi", "Tuesday"), ("mercredi", "Wednesday"), ("jeudi", "Thursday"),
                ("vendredi", "Friday"), ("samedi", "Saturday"), ("dimanche", "Sunday")]  # fmt: skip


def li(lang: str) -> int:
    return 0 if lang == "fr" else 1


def pick(rng: random.Random, pairs, lang: str):
    """One (fr, en) pair of the pool, in the language."""
    return rng.choice(pairs)[li(lang)]


def weighted(rng: random.Random, pairs) -> str:
    x, acc = rng.random(), 0.0
    for name, w in pairs:
        acc += w
        if x < acc:
            return name
    return pairs[-1][0]


def slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def strip_accents(text: str) -> str:
    """Accents dropped as a hurried typist does; symbols (€, %, «) kept."""
    return unicodedata.normalize("NFC", "".join(ch for ch in unicodedata.normalize("NFKD", text)
                                                if not unicodedata.combining(ch)))  # fmt: skip


def de(word: str) -> str:
    """« de » with elision: « d'Inès », « d'Ateliers Lormond », « de Groupe Vernet »."""
    return f"d'{word}" if re.match(r"[AEIOUYÉÈÊÀÂÎÔÛaeiouyéèêàâîôûh]", word) else f"de {word}"


# ---------------------------------------------------------------- numbers (one format, the same in prompt and answer)


def num(v: float, lang: str, dec: int = 0) -> str:
    s = f"{v:,.{dec}f}"
    if lang == "fr":
        s = s.replace(",", " ").replace(".", ",")
    return s


def eur(v: float, lang: str, dec: int = 0) -> str:
    return f"{num(v, lang, dec)} €" if lang == "fr" else f"€{num(v, lang, dec)}"


def pct(v: float, lang: str, dec: int = 1, sign: bool = False) -> str:
    s = re.sub(r"[.,]0+$", "", num(abs(v), lang, dec))
    pre = ("+" if v > 0 else "−" if v < 0 else "") if sign else ("−" if v < 0 else "")
    return f"{pre}{s} %" if lang == "fr" else f"{pre}{s}%"


# ---------------------------------------------------------------- one example's context


@dataclass
class Person:
    first: str
    last: str
    female: bool

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    def civil(self, lang: str) -> str:
        if lang == "fr":
            return f"{'Madame' if self.female else 'Monsieur'} {self.last}"
        return f"{'Ms' if self.female else 'Mr'} {self.last}"

    def email(self, domain: str) -> str:
        return f"{slug(self.first)}.{slug(self.last)}@{domain}"


@dataclass
class Ctx:
    rng: random.Random
    lang: str
    tu: bool  # French register of the user (Bird mirrors it); False in English
    org: dict
    me: Person  # the user
    role: str
    names: str | None = None  # language of the generated names (None: the example's language)
    derived: set[str] = field(default_factory=set)  # figures computed by the generator, allowed in the answer
    _people: set[str] = field(default_factory=set)
    _orgs: set[str] = field(default_factory=set)  # first words of the organisations' names (never lowercased)

    @property
    def fr(self) -> bool:
        return self.lang == "fr"

    def t(self, fr: str, en: str) -> str:
        return fr if self.fr else en

    def r(self, text: str) -> str:
        """Bird's register in French: « <<tu form|vous form>> » follows the user."""
        return re.sub(r"<<([^|<>]*)\|([^|<>]*)>>", lambda m: m.group(1) if self.tu else m.group(2), text)

    def person(self, lang: str | None = None) -> Person:
        lang = lang or self.names or self.lang
        while True:
            female = self.rng.random() < 0.5
            if lang == "fr":
                p = Person(self.rng.choice(FIRST_F_FR if female else FIRST_M_FR), self.rng.choice(LAST_FR), female)
            else:
                p = Person(self.rng.choice(FIRST_F_EN if female else FIRST_M_EN), self.rng.choice(LAST_EN), female)
            if p.first not in self._people and p.last not in self._people:
                self._people |= {p.first, p.last}
                return p

    def org2(self, kind: str | None = None) -> dict:
        """Another (fictional) organisation: a client, a supplier, a partner."""
        o = make_org(self.rng, self.lang, kind, self.names)
        self._orgs.add(o["name"].split()[0])
        return o

    def _day(self, m: int, d: int, weekday: bool) -> str:
        s = f"{d} {MONTHS[m][li(self.lang)]}"
        if weekday:  # the real weekday of that date in 2027 (the dates of the scenarios are next year's)
            s = f"{WEEKDAYS_ALL[datetime.date(2027, m + 1, d).weekday()][li(self.lang)]} {s}"
        return s

    def date(self, weekday: bool = False) -> str:
        return self.dates(1, weekday)[0]

    def dates(self, k: int, weekday: bool = False) -> list[str]:
        """``k`` distinct dates of one year, in calendar order (a due date before the payment deadline); with
        ``weekday``, working days only, named with their real weekday."""
        pool = [(m, d) for m in range(12) for d in range(2, 29)
                if not weekday or datetime.date(2027, m + 1, d).weekday() < 5]  # fmt: skip
        return [self._day(m, d, weekday) for m, d in sorted(self.rng.sample(pool, k))]

    def day(self, d: datetime.date, weekday: bool = False) -> str:
        """A real calendar date, said the way the language says it (« mardi 2 mars », "Tuesday 2 March")."""
        n = "1er" if d.day == 1 and self.fr else str(d.day)  # « le 1er juillet »
        s = f"{n} {MONTHS[d.month - 1][li(self.lang)]}"
        return f"{WEEKDAYS_ALL[d.weekday()][li(self.lang)]} {s}" if weekday else s

    def someday(self, lo: int = 0, hi: int = 300, workday: bool = True) -> datetime.date:
        """A date of the scenario's calendar (from 4 January 2027), on a working day by default."""
        while True:
            d = datetime.date(2027, 1, 4) + datetime.timedelta(days=self.rng.randint(lo, hi))
            if not workday or d.weekday() < 5:
                return d

    def after(self, d: datetime.date, lo: int, hi: int, workday: bool = True) -> datetime.date:
        """A date ``lo`` to ``hi`` days after ``d`` (a deadline after a due date, a reopening after a closure)."""
        while True:
            x = d + datetime.timedelta(days=self.rng.randint(lo, hi))
            if not workday or x.weekday() < 5:
                return x

    def derive(self, *values: str) -> None:
        for v in values:
            self.derived.add(v)


def make_org(rng: random.Random, lang: str, kind: str | None = None, names: str | None = None) -> dict:
    """A fictional organisation; ``names`` sets the language of its name and domain (a French company keeps its
    French name in an English email), the sector follows ``lang``."""
    kind = kind or weighted(rng, KIND_SHARE)
    k, fr, en, tag = rng.choice([o for o in ORGS if o[0] == kind])
    stem = S.stem(rng)
    nl = names or lang
    i = li(nl)
    if kind == "collectivite":
        name = f"{tag[i]} {de(stem)}" if nl == "fr" else f"{stem} {tag[i]}"
    elif kind == "association":
        name = rng.choice([f"{tag[i]} {stem}", f"{stem} {tag[i]}"]) if nl == "fr" else f"{stem} {tag[i]}"
    else:
        form = rng.choice([("{s}", "{s}"), ("Groupe {s}", "{s} Group"), ("{s} {tag}", "{s} {tag}"),
                           ("{s} {tag}", "{s} {tag}"), ("Maison {s}", "{s} & Co"), ("Ateliers {s}", "{s} Works")])
        if kind == "eti" and rng.random() < 0.5:
            form = ("Groupe {s}", "{s} Group")
        name = form[i].format(s=stem, tag=tag[i])
    staff = {"pme": (8, 240), "eti": (260, 4200), "collectivite": (25, 900), "association": (4, 160)}[kind]
    domain = slug(stem) + (".fr" if nl == "fr" or kind in ("collectivite", "association") else rng.choice(
        [".com", ".eu", ".fr"]))
    return {"kind": kind, "name": name, "sector": fr if lang == "fr" else en, "sector_fr": fr, "sector_en": en,
            "staff": rng.randint(*staff), "domain": domain}  # fmt: skip


def make_ctx(rng: random.Random, lang: str, kind: str | None = None, names: str | None = None) -> Ctx:
    """One example's context. ``names``: the language of the people's and organisations' names (a translation pair
    is built twice from one seed with ``names="fr"``, so both sides draw the same random numbers)."""
    org = make_org(rng, lang, kind, names)
    tu = rng.random() < 0.35
    c = Ctx(rng=rng, lang=lang, tu=lang == "fr" and tu, org=org, me=Person("", "", False), role="", names=names)
    c._orgs.add(org["name"].split()[0])
    c.me = c.person()
    pool = {"collectivite": COLLECTIVITE_ROLES + ROLES[:4], "association": ASSO_ROLES + ROLES[1:3]}.get(
        org["kind"], ROLES)
    fr, en, fem = rng.choice(pool)
    c.role = (fem or fr if c.me.female else fr) if lang == "fr" else en
    return c


def role_of(c: Ctx, p: Person) -> str:
    """A job title for another person of the user's organisation (feminine form in French when there is one)."""
    pool = {"collectivite": COLLECTIVITE_ROLES + ROLES[:4], "association": ASSO_ROLES + ROLES[1:3]}.get(
        c.org["kind"], ROLES)
    fr, en, fem = c.rng.choice(pool)
    return (fem or fr if p.female else fr) if c.fr else en


# ---------------------------------------------------------------- the user's message


# the user's register: Bird says « tu » only to a user who does (« peux-tu », « s'il te plaît », « ton devis »)
TU = re.compile(r"\b(?:tu|te|toi|ton|ta|tes|t'|peux-tu|pourrais-tu|veux-tu|stp)\b", re.I)


def lower_first(c: Ctx, s: str) -> str:
    """After « Bonjour, »: the request's first letter in lower case, unless it starts with a name (« Groupe Vernet
    demande… », « Inès Morel arrive… », "I need…")."""
    first = s.split()[0].strip(",.:;!?") if s.split() else ""
    if first in c._people or first in c._orgs or first in ("I", "I'm", "Bird") or first.isupper():
        return s
    return s[0].lower() + s[1:]


def style_prompt(c: Ctx, instruction: str, pasted: str = "", *, sep: str = "\n\n") -> str:
    """The user's message: an instruction (styled: polite, terse, typed fast) and an optional pasted block (kept as
    is: it is the material)."""
    rng = c.rng
    s = instruction.strip()
    style = weighted(rng, (("plain", 0.45), ("polite", 0.2), ("terse", 0.15), ("sloppy", 0.15), ("context", 0.05)))
    if style == "polite":
        hello = rng.choice(["Bonjour, ", "Bonjour Bird, ", "Salut, " if c.tu else "Bonjour, "]) if c.fr else \
            rng.choice(["Hi, ", "Hello, ", "Hi Bird, "])  # fmt: skip
        s = hello + lower_first(c, s)
        if rng.random() < 0.5:
            s += rng.choice([" Merci !", " Merci d'avance."]) if c.fr else rng.choice([" Thanks!", " Thank you."])
    elif style == "terse":
        s = re.sub(r"^(Peux-tu|Pourrais-tu|Pouvez-vous|Pourriez-vous|Can you|Could you)\s+", "", s)
        s = s[0].upper() + s[1:]
        s = s.rstrip(" ?.")
    elif style == "sloppy":
        s = lower_first(c, s)
        if c.fr and rng.random() < 0.6:
            s = strip_accents(s)
        s = s.replace(" ?", "?").rstrip(".")
    elif style == "context":
        who = (f"Je suis {c.role} chez {c.org['name']}." if c.fr else f"I'm the {c.role} at {c.org['name']}.")
        s = f"{who} {s}"
    out = f"{s}{sep}{pasted.strip()}" if pasted else s
    if c.fr:  # Bird mirrors the register of the request itself (the pasted material is someone else's words)
        c.tu = bool(TU.search(s)) or s.startswith("Salut")
    return out


# ---------------------------------------------------------------- tool calls and the harness's own results


def call(name: str, args: dict) -> dict:
    return {"type": "function", "function": {"name": name, "arguments": args}}


def file_name(title: str, ext: str) -> str:
    return f"{(slug(title)[:40].strip('-') or 'bird')}-20261203-101500{ext}"


def doc_result(title: str, n_sections: int) -> str:
    return (f"File created and shown to the user as a download card: {file_name(title, '.docx')} ({n_sections} "
            "sections). Do not write its path.")


def deck_result(title: str, slides: list[dict]) -> str:
    titles = "; ".join(f"{i}. {s['title'][:60]}" for i, s in enumerate(slides, 2))
    return (f"File created and shown to the user as a download card: {file_name(title, '.pptx')} (title slide + "
            f"{len(slides)} slides). Do not write its path.\nSlides: {titles}.\n"
            "Describe the deck from this list only: do not claim content that is not in it.")


def sheet_result(title: str, columns: list, rows: list) -> str:
    return (f"File created and shown to the user as a download card: {file_name(title, '.xlsx')} ({len(columns)} "
            f"columns, {len(rows)} rows). Do not write its path.")


def chart_result(args: dict) -> str:
    kind = {"bar": "bar chart", "line": "line chart", "pie": "pie chart"}[args.get("type", "bar")]
    series = args["columns"][1:]
    vals = [v for r in args["rows"] for v in r[1:] if v is not None]
    unit = f" {args['unit']}" if args.get("unit") else ""

    def f(x):
        return f"{x:g}"

    return (f"Chart displayed to the user (do not quote this note): {kind} « {args['title']} », {len(args['rows'])} "
            f"labels, {len(series)} series ({', '.join(series)}), values from {f(min(vals))} to {f(max(vals))}{unit}. "
            "Do not draw it again or list its figures, in text or as a table: comment on it in 1 to 3 sentences.")


def draft_result(lang: str, has_to: bool = True) -> str:
    state = {"draft": "saved", "shown_as_card": True, "sent": False, "can_send": False,
             "recipient_missing": not has_to, "made_up_address_removed": False}  # fmt: skip
    return (
        json.dumps(state, ensure_ascii=False)
        + "\nDraft saved and shown as a card (copy buttons, open-in-mail-app link). You cannot send emails: never "
        f"offer to send it. Answer with one natural sentence in {'English' if lang == 'en' else 'French'} (the "
        "conversation's language, whatever the draft's) saying the draft is ready to review"
        + (" and that the recipient's address is to be added on the card" if not has_to else "")
        + "; do not list To/Subject/Body, do not repeat the text and write no email address."
    )


def file_read_result(path: str, text: str) -> str:
    return f"Content of {path.rsplit('/', 1)[-1]}:\n\n{text}"


# ---------------------------------------------------------------- an example under construction


@dataclass
class Ex:
    family: str
    messages: list[dict]
    tools: list[dict] | None = None
    thinking: bool = False
    meta: dict = field(default_factory=dict)


def system_msg(c: Ctx) -> list[dict]:
    k = weighted(c.rng, (("default", 0.5), ("company", 0.22), ("none", 0.28)))
    if k == "none":
        return []
    if k == "default":
        return [{"role": "system", "content": DEFAULT_SYSTEM[c.lang]}]
    tpl = c.rng.choice(COMPANY_SYSTEM[c.lang])
    return [{"role": "system", "content": tpl.format(c=c.org["name"], sector=c.org["sector"])}]


def tools_for(c: Ctx, used: set[str], always: bool = False) -> list[dict] | None:
    """The tools of the turn, as the harness serves them: the trained block, then the widget tools routed in. A plain
    answer carries the tools most of the time (the model learns not to call them when nothing calls for it)."""
    if not used and not always and c.rng.random() < 0.3:
        return None
    out = list(BIRD_TOOLS)
    out += [EXTRA_BY_NAME[n] for n in sorted(used) if n in EXTRA_BY_NAME]
    return out
