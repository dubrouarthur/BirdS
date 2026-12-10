"""Supervised data to teach Bird S 4B its modules natively: router decisions and calls of the EXTRA tools.

  .venv/bin/python -I scripts/build_tools_mix.py --out out/tools_mix [--n 6000 --seed 0]

Writes, in the record format of the training mix (``birds/schema.py``, the same as ``scripts/build_mix.py``):

- ``train.jsonl``: templated requests (FR/EN, lowercase and accentless typing, typos, polite padding, follow-ups
  after a rich result) with two kinds of records:
  * ``task: "router"``: the exact router prompt (``router.messages``: catalogue, fixed examples, previous turn,
    hints, words) and the decision as the assistant turn, positives and NEGATIVES (``{"modules":[]}``: false
    triggers such as « météo des marchés », « charte graphique », « image de marque », office prompts, chat);
    the hints are the parsers' own (sometimes wrong, sometimes withheld), so the model learns to overrule them;
  * ``task: "tool_call_extra"``: Bird's system prompt, the product tools (trained block then EXTRA_TOOLS, as served
    when they are routed in), the request, and the assistant's call of get_weather / find_places / find_company /
    convert_currency / web_search (pictures) / make_chart (the user's figures). Ends on the call (the label).
- ``eval.jsonl``: the same, from templates held out whole (a phrasing family never seen in training);
- ``bench_heldout.jsonl``: every trigger-bench phrasing as router records, never in train (``router_eval.py``
  measures on them);
- ``stats.json``: counts per task, family, language, positive/negative.

No external model: phrasings come from templates and slot lists below, labels from the template (checked against
``catalog.check_args``, the router's grounding and the clock/event parsers); duplicates (accents and case folded)
are removed and any request equal to a bench phrasing is dropped from train. The native records carry no
negatives: a "no call" record needs a written answer, which only a teacher model can produce; the negatives live in
the router records, and the existing mix already holds tens of thousands of conversations without a call.

Fine-tune: docs/HARNESS.md, « Apprentissage natif des modules ».
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from birds.harness import catalog, clock, followup, when  # noqa: E402
from birds.harness import router as R  # noqa: E402
from birds.harness.agent import chart_call, detect_lang, figures_in  # noqa: E402
from birds.schema import errors  # noqa: E402
from birds.sources.identity import DEFAULT_SYSTEM  # noqa: E402
from birds.tools import BIRD_TOOLS, EXTRA_TOOLS  # noqa: E402

SOURCE, LICENSE = "bird_tools", "apache-2.0"
NOW = datetime(2026, 11, 23, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))
NATIVE = {"get_weather", "find_places", "find_company", "convert_currency", "work_calendar", "lookup_entity",
          "get_statistics", "find_tenders", "find_papers", "find_commune", "get_quote", "plot_function",
          "route_travel", "check_identifier", "water_quality", "get_brief", "about_bird", "draw_scene", "make_diagram", "make_qr",
          "energy_now", "find_demarche", "find_recipe", "air_quality", "natural_risks", "energy_label",
          "find_medicine", "fuel_prices", "find_school", "connect_mcp"}

# ---------------------------------------------------------------- slot lists
TOWNS_FR = [
    "Lyon",
    "Marseille",
    "Lille",
    "Nantes",
    "Bordeaux",
    "Toulouse",
    "Strasbourg",
    "Nice",
    "Rennes",
    "Montpellier",
    "Brest",
    "Grenoble",
    "Dijon",
    "Annecy",
    "Chamonix",
    "Rouen",
    "Reims",
    "Tours",
    "Angers",
    "Metz",
    "Biarritz",
    "Ajaccio",
    "Paris",
    "Clermont-Ferrand",
    "Perpignan",
    "Caen",
    "Limoges",
    "Avignon",
]
TOWNS_EN = [
    "London",
    "Berlin",
    "Madrid",
    "Rome",
    "New York",
    "Amsterdam",
    "Brussels",
    "Geneva",
    "Lisbon",
    "Dublin",
    "Barcelona",
    "Edinburgh",
    "Vienna",
    "Prague",
    "Munich",
    "Boston",
]
DAYS_FR = [
    "demain",
    "jeudi",
    "samedi",
    "ce week-end",
    "lundi prochain",
    "après-demain",
    "ce soir",
    "cette semaine",
    "vendredi",
    "dimanche",
]
DAYS_EN = [
    ("tomorrow", "tomorrow"),
    ("on Friday", "Friday"),
    ("this weekend", "this weekend"),
    ("on Monday", "Monday"),
    ("tonight", "tonight"),
    ("on Saturday", "Saturday"),
]
# (singular, plural, article, keyword, English plural)
KINDS = [
    ("restaurant", "restaurants", "un", "restaurant", "restaurants"),
    ("pharmacie", "pharmacies", "une", "pharmacy", "pharmacies"),
    ("hôtel", "hôtels", "un", "hotel", "hotels"),
    ("parking", "parkings", "un", "parking", "car parks"),
    ("boulangerie", "boulangeries", "une", "bakery", "bakeries"),
    ("café", "cafés", "un", "cafe", "coffee shops"),
    ("distributeur de billets", "distributeurs de billets", "un", "atm", "ATMs"),
    ("supermarché", "supermarchés", "un", "supermarket", "supermarkets"),
    ("coworking", "coworkings", "un", "coworking", "coworking spaces"),
    ("borne de recharge", "bornes de recharge", "une", "charging station", "charging stations"),
    ("librairie", "librairies", "une", "bookshop", "bookshops"),
    ("musée", "musées", "un", "museum", "museums"),
]
LANDMARKS = [
    ("la", "gare de Lyon"),
    ("la", "tour Eiffel"),
    ("la", "place Bellecour"),
    ("le", "Vieux-Port"),
    ("la", "gare Saint-Lazare"),
    ("l'", "aéroport de Nice"),
    ("le", "Louvre"),
    ("la", "gare Montparnasse"),
    ("le", "palais des congrès"),
    ("la", "cathédrale de Strasbourg"),
    ("le", "Capitole"),
    ("le", "Zénith de Nantes"),
    ("l'", "hôtel de ville de Lyon"),
    ("le", "musée d'Orsay"),
    ("la", "Cité des sciences"),
    ("le", "stade de France"),
]
LANDMARKS_EN = [
    "Times Square",
    "the Colosseum",
    "Gare du Nord",
    "the British Museum",
    "Central Park",
    "the Brandenburg Gate",
    "Big Ben",
    "the Sagrada Familia",
]
COMPANIES = [
    "Michelin",
    "Doctolib",
    "Decathlon",
    "Back Market",
    "Alan",
    "Qonto",
    "BlaBlaCar",
    "Leroy Merlin",
    "Danone",
    "Ornikar",
    "Manutan",
    "Free",
    "Carrefour",
    "Malt",
    "Mistral AI",
    "Contentsquare",
    "Ledger",
    "Veepee",
    "Lydia",
    "Swile",
    "Pennylane",
    "Withings",
    "Sézane",
    "Payfit",
]
SIRENS = ["552 100 554", "732 829 320", "552100554", "732829320"]
# (French word(s), English word, code)
CURRENCIES = [
    ("dollars", "dollars", "USD"),
    ("euros", "euros", "EUR"),
    ("livres", "pounds", "GBP"),
    ("yens", "yen", "JPY"),
    ("francs suisses", "Swiss francs", "CHF"),
    ("dollars canadiens", "Canadian dollars", "CAD"),
]
AMOUNTS = [
    ("50", 50),
    ("100", 100),
    ("250", 250),
    ("1 200", 1200),
    ("3 400", 3400),
    ("10 000", 10000),
    ("80", 80),
    ("2 500", 2500),
    ("75", 75),
    ("19,90", 19.9),
]
CITIES_FR = [
    "Tokyo",
    "New York",
    "Sydney",
    "Montréal",
    "Singapour",
    "Londres",
    "Dubaï",
    "Los Angeles",
    "São Paulo",
    "Bombay",
    "Pékin",
    "Hong Kong",
    "Moscou",
    "Mexico",
    "Chicago",
    "San Francisco",
    "Séoul",
    "Bangkok",
]
CITIES_EN = [
    "Tokyo",
    "New York",
    "Sydney",
    "Montreal",
    "Singapore",
    "London",
    "Dubai",
    "Los Angeles",
    "Seoul",
    "Chicago",
    "San Francisco",
    "Hong Kong",
]
PEOPLE = ["Paul", "Sophie", "Karim", "Julie", "Marc", "Anna", "le client", "l'équipe", "Mme Durand", "le comptable"]
PEOPLE_EN = ["John", "Anna", "the sales team", "Sarah", "the client", "David"]
HOURS = ["9h", "10h30", "14h", "16h", "11h", "17h", "8h30"]
SUBJECTS = [
    ("la", "tour Eiffel"),
    ("le", "Mont-Saint-Michel"),
    ("un", "koala"),
    ("le", "Taj Mahal"),
    ("la", "Joconde"),
    ("le", "pont du Gard"),
    ("", "Kyoto"),
    ("la", "Grande Muraille de Chine"),
    ("un", "panda roux"),
    ("le", "château de Chambord"),
    ("la", "Sagrada Familia"),
    ("le", "Machu Picchu"),
    ("", "Marrakech"),
    ("la", "cathédrale de Reims"),
    ("un", "lynx"),
    ("les", "calanques de Cassis"),
]
SUBJECTS_EN = [
    "a koala",
    "the Golden Gate Bridge",
    "the Grand Canyon",
    "the Burj Khalifa",
    "a red panda",
    "Mount Fuji",
    "the Eiffel Tower",
    "Stonehenge",
]
METRICS = ["ventes", "inscriptions", "tickets", "visites", "commandes", "candidatures"]
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin"]
TOPICS = [
    "le télétravail",
    "notre nouvelle offre",
    "la sécurité informatique",
    "le budget 2027",
    "la RSE",
    "l'onboarding des nouveaux",
    "la qualité de service",
    "le plan de formation",
]
STUDY = ["CRM", "logiciels de paie", "outils de visioconférence", "solutions de signature électronique",
         "ERP pour PME", "outils de gestion de projet"]  # fmt: skip


def _no_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _art(article: str, name: str) -> str:
    return f"{article}{name}" if article.endswith("'") else (f"{article} {name}" if article else name)


def _de(article: str, name: str) -> str:
    """« de la gare de Lyon », « du Louvre », « de l'aéroport », « des calanques »."""
    return {"le": f"du {name}", "les": f"des {name}", "la": f"de la {name}", "l'": f"de l'{name}"}.get(
        article, f"de {name}"
    )


def _a(article: str, name: str) -> str:
    """« à la gare », « au Louvre », « à l'aéroport »."""
    return {"le": f"au {name}", "les": f"aux {name}", "la": f"à la {name}", "l'": f"à l'{name}"}.get(
        article, f"à {name}"
    )


# ---------------------------------------------------------------- items: (template id, lang, text, history, label)
# label = {"modules": [...], "agent": ..., "needs_web": ...} (router), plus "native": a call or None


def _lab(mods=(), agent="off", web=False, native=None) -> dict:
    return {"modules": [dict(m) for m in mods], "agent": agent, "needs_web": web, "native": native}


def _m(tool, **args) -> dict:
    return {"tool": tool, "args": args}


def weather(rng):
    for p in TOWNS_FR:
        for d in rng.sample(DAYS_FR, 4):
            for tid, t in (("wx1", f"météo à {p} {d}"), ("wx2", f"quel temps fera-t-il à {p} {d} ?"),
                           ("wx3", f"il va pleuvoir à {p} {d} ?"), ("wx4", f"prévisions météo pour {p} {d}"),
                           ("wx5", f"je dois prendre un parapluie à {p} {d} ?"),
                           ("wx6", f"quelle température à {p} {d} ?"), ("wx7", f"réunion {d} à {p}, il va faire beau ?"),
                           ("wx8", f"va-t-il neiger à {p} {d} ?")):  # fmt: skip
                m = _m("get_weather", place=p, day=d)
                yield tid, "fr", t, None, _lab([m], native=m)
        m = _m("get_weather", place=p)
        yield "wx9", "fr", f"la météo de {p} stp", None, _lab([m], native=m)
        yield "wx10", "fr", f"meteo {p.lower()}", None, _lab([_m("get_weather", place=p.lower())],
                                                             native=_m("get_weather", place=p.lower()))  # fmt: skip
    for p in TOWNS_EN:
        for written, d in rng.sample(DAYS_EN, 3):
            for tid, t in (("wxe1", f"weather in {p} {written}"), ("wxe2", f"will it rain in {p} {written}?"),
                           ("wxe3", f"do I need an umbrella in {p} {written}?"),
                           ("wxe4", f"forecast for {p} {written}")):  # fmt: skip
                m = _m("get_weather", place=p, day=d)
                yield tid, "en", t, None, _lab([m], native=m)


def places(rng):
    for sing, plur, art, key, en in KINDS:
        for a, lm in rng.sample(LANDMARKS, 5):
            for tid, t in (("pl1", f"{plur} près {_de(a, lm)}"), ("pl2", f"y a-t-il {art} {sing} près {_de(a, lm)} ?"),
                           ("pl3", f"des {plur} autour {_de(a, lm)}"), ("pl4", f"trouve {art} {sing} à côté {_de(a, lm)}")):  # fmt: skip
                m = _m("find_places", query=key, near=lm)
                yield tid, "fr", t, None, _lab([m], native=m)
        for town in rng.sample(TOWNS_FR, 4):
            for tid, t in (("pl5", f"trouve-moi {art} {sing} à {town}"), ("pl6", f"je cherche {art} {sing} à {town}")):
                m = _m("find_places", query=key, near=town)
                yield tid, "fr", t, None, _lab([m], native=m)
        for lm in rng.sample(LANDMARKS_EN, 3):
            m = _m("find_places", query=key, near=lm.removeprefix("the "))
            yield "ple1", "en", f"{en} near {lm}", None, _lab([m], native=m)
        # a rank or opinions (« top 3 des boulangeries à Lyon »): OSM has no ratings, the web is read (needs_web);
        # worded apart from bench_maps.PLACES_RANKED_ROUTER (the evaluation set)
        for town in rng.sample(TOWNS_FR, 2):
            m = _m("find_places", query=key, near=town)
            tid, t = rng.choice([("pl11", f"top 5 des {plur} à {town}"), ("pl12", f"avis sur les {plur} de {town}"),
                                 ("pl13", f"quels {plur} sont les mieux notés à {town} ?")])  # fmt: skip
            yield tid, "fr", t, None, _lab([m], web=True)
            yield "ple3", "en", f"top rated {en} in {town}", None, _lab([m], web=True)
    for a, lm in LANDMARKS:
        m = _m("find_places", query=lm)
        for tid, t in (("pl7", f"où est {_art(a, lm)} ?"), ("pl8", f"c'est où {_art(a, lm)} ?"),
                       ("pl9", f"adresse {_de(a, lm)}"), ("pl10", f"localise {_art(a, lm)}")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
    for lm in LANDMARKS_EN:
        m = _m("find_places", query=lm.removeprefix("the "))
        yield "ple2", "en", f"where is {lm}?", None, _lab([m], native=m)


# a kind of place wanted with no place said (owner's report, 02/12/2026: « il me faut une pizza »): find_places with
# the kind and NO « near » (the harness uses the shared position or « Ma ville », else asks where); the food itself
# (a recipe, its history, calories) is no place. Worded apart from bench_maps.PLACES_NOCENTRE_ROUTER (evaluation).
NOCENTRE_FOOD = [("la pizza", "une pizza", "pizza"), ("les sushis", "des sushis", "sushi"),
                 ("le kebab", "un kebab", "kebab"), ("la crêpe", "une crêpe", "crêpe")]  # fmt: skip


def places_nocentre(rng):
    for sing, _plur, art, key, en in KINDS:
        if key in ("museum", "coworking", "charging station", "parking"):
            continue
        for tid, t in rng.sample([("nc1", f"j'ai besoin d'{art} {sing}"), ("nc2", f"faut que je trouve {art} {sing}"),
                                  ("nc3", f"tu connais {art} {sing} ?"), ("nc4", f"vite, {art} {sing}")], 2):  # fmt: skip
            yield tid, "fr", t, None, _lab([_m("find_places", query=key)])
        word = en.rstrip("s") if not en.endswith("ies") else en[:-3] + "y"
        a = "an" if word[:1].lower() in "aeiou" else "a"
        yield "nce1", "en", f"where can I find {a} {word}?", None, _lab([_m("find_places", query=key)])
    for tid, t in (("nc5", "envie d'une pizza, une idée ?"), ("nce2", "craving a pizza right now"),
                   ("nce3", "any decent pizza place you know?")):  # « pizza place »: the kind, as « pizzeria »
        yield tid, "fr" if tid == "nc5" else "en", t, None, _lab([_m("find_places", query="pizza")])
    for the, one, word in NOCENTRE_FOOD:
        for tid, t in (("nn1", f"donne-moi une recette de {word}"), ("nn2", f"{the} : d'où ça vient ?"),
                       ("nn3", f"combien de calories dans {one} ?"), ("nne1", f"how do I make {word} at home?")):
            yield tid, "en" if tid.startswith("nne") else "fr", t, None, _lab([])


def company(rng):
    for n in COMPANIES:
        m = _m("find_company", name=n)
        for tid, t in (("co1", f"fiche entreprise {n}"), ("co2", f"qui dirige {n} ?"), ("co3", f"le siren de {n}"),
                       ("co4", f"infos sur la société {n}"), ("co5", f"chiffre d'affaires de {n}"),
                       ("co6", f"peux-tu me trouver le kbis de la société {n}"),
                       ("coe1", f"who runs {n}?"), ("coe2", f"look up the company {n}")):  # fmt: skip
            yield tid, "en" if tid.startswith("coe") else "fr", t, None, _lab([m], native=m)
    for s in SIRENS:
        m = _m("find_company", name=s.replace(" ", ""))
        yield "co7", "fr", f"siren {s}", None, _lab([m], native=m)
        yield "co8", "fr", f"vérifie le siren {s} stp", None, _lab([m], native=m)


def fx(rng):
    for fr1, _en1, c1 in CURRENCIES:
        for fr2, _en2, c2 in CURRENCIES:
            if c1 == c2:
                continue
            for written, n in rng.sample(AMOUNTS, 3):
                m = _m("convert_currency", amount=n, **{"from": c1, "to": c2})
                for tid, t in (("fx1", f"{written} {fr1} en {fr2}"), ("fx2", f"convertis {written} {fr1} en {fr2}"),
                               ("fx3", f"combien font {written} {fr1} en {fr2} ?"),
                               ("fx4", f"{written} {fr1} ça fait combien en {fr2} ?"),
                               ("fxe1", f"how much is {written.replace(' ', ',')} {c1} in {c2}?"),
                               ("fxe2", f"convert {written.replace(' ', '')} {c1.lower()} to {c2.lower()}")):  # fmt: skip
                    if tid.startswith("fxe") and "," in written:
                        continue
                    yield tid, "en" if tid.startswith("fxe") else "fr", t, None, _lab([m], native=m)
            m = _m("convert_currency", **{"from": c1, "to": c2})
            yield "fx5", "fr", f"le taux {c1}/{c2} du jour", None, _lab([m], native=m)


def clock_items(rng):
    for c in CITIES_FR:
        for tid, t, mode in (("cl1", f"quelle heure est-il à {c} ?", "time"), ("cl2", f"il est quelle heure à {c}", "time"),
                             ("cl3", f"décalage horaire avec {c}", "offset"), ("cl4", f"quel décalage avec {c} ?", "offset"),
                             ("cl5", f"fuseau horaire de {c}", "offset")):  # fmt: skip
            yield tid, "fr", t, None, _lab([_m("clock", cities=[c], mode=mode)])
    for _ in range(40):
        a, b, c = rng.sample(CITIES_FR, 3)
        yield (
            "cl6",
            "fr",
            f"trouve un créneau commun {a} {b} {c} pour une réunion",
            None,
            _lab([_m("clock", cities=[a, b, c], mode="slot")]),
        )
        yield (
            "cl7",
            "fr",
            f"quel est le décalage horaire entre {a} et {b} ?",
            None,
            _lab([_m("clock", cities=[a, b], mode="offset")]),
        )
    # a slot on a day the user names: the same decision (the harness reads the day from the words for the board)
    for day in ("jeudi prochain", "demain", "le 15/12", "mardi", "le 3 décembre", "vendredi prochain"):
        for _ in range(6):
            a, b = rng.sample(CITIES_FR, 2)
            lab = _lab([_m("clock", cities=[a, b], mode="slot")])
            yield "cl8", "fr", f"créneau commun entre {a} et {b} {day}", None, lab
            yield "cl9", "fr", f"quel créneau pour une visio entre {a} et {b} {day} ?", None, lab
    for day in ("next Monday", "tomorrow", "on December 3", "on Thursday"):
        for _ in range(6):
            a, b = rng.sample(CITIES_EN, 2)
            yield "cle4", "en", f"best meeting time between {a} and {b} {day}", None, _lab([_m("clock", cities=[a, b], mode="slot")])  # fmt: skip
    for c in CITIES_EN:
        yield "cle1", "en", f"what time is it in {c}?", None, _lab([_m("clock", cities=[c], mode="time")])
        b = rng.choice([x for x in CITIES_EN if x != c])
        yield (
            "cle2",
            "en",
            f"time difference between {c} and {b}",
            None,
            _lab([_m("clock", cities=[c, b], mode="offset")]),
        )
        yield (
            "cle3",
            "en",
            f"best time for a meeting between {c} and {b}",
            None,
            _lab([_m("clock", cities=[c, b], mode="slot")]),
        )


def events(rng):
    days = ["jeudi", "mardi prochain", "demain", "vendredi", "le 3 décembre", "le 12/12", "lundi"]
    for p in PEOPLE:
        for d in rng.sample(days, 3):
            h = rng.choice(HOURS)
            for tid, t in (("ev1", f"cale une réunion avec {p} {d} à {h}"), ("ev2", f"programme un call avec {p} {d} à {h}"),
                           ("ev3", f"ajoute dans mon agenda un déjeuner avec {p} {d} à {h}"),
                           ("ev4", f"bloque un créneau avec {p} {d} à {h}")):  # fmt: skip
                yield tid, "fr", t, None, _lab([_m("event")])
    for p in PEOPLE_EN:
        for d in ("next Tuesday", "tomorrow", "on Friday"):
            yield "eve1", "en", f"schedule a meeting with {p} {d} at 3pm", None, _lab([_m("event")])


def charts(rng):
    for metric in METRICS:
        vals = [rng.randint(80, 200) for _ in range(4)]
        months = ", ".join(f"{m} {v}" for m, v in zip(MONTHS, vals, strict=False))
        for tid, t, kind in (("ch1", f"fais un graphique des {metric} : {months}", ""),
                             ("ch2", f"{metric} par trimestre : T1 {vals[0]}, T2 {vals[1]}, T3 {vals[2]}, T4 {vals[3]} — "
                                     "sous forme de courbe", "line"),
                             ("ch3", f"graphique en barres des {metric} : 2022 {vals[0]}, 2023 {vals[1]}, 2024 {vals[2]}", "bar")):  # fmt: skip
            got = figures_in(t)
            native = {"tool": "make_chart", "args": chart_call(t, got, "fr")} if got else None
            yield tid, "fr", t, None, _lab([_m("make_chart", **({"type": kind} if kind else {}))], native=native)
    for a, b, c in (("marketing", "RH", "IT"), ("CDI", "CDD", "intérim"), ("loyer", "courses", "transport")):
        p = sorted(rng.sample(range(10, 60), 2))
        t = f"un camembert de la répartition : {a} {p[0]} %, {b} {p[1] - p[0]} %, {c} {100 - p[1]} %"
        got = figures_in(t)
        yield "ch4", "fr", t, None, _lab([_m("make_chart", type="pie")],
                                         native={"tool": "make_chart", "args": chart_call(t, got, "fr")} if got else None)  # fmt: skip
    for indic in ("le chômage en France", "la population de Lyon", "le prix du gaz", "le smic", "l'inflation"):
        for y in ("2010", "2015", "2019"):
            yield (
                "ch5",
                "fr",
                f"l'évolution de {indic} depuis {y}",
                None,
                _lab([_m("make_chart", type="line")], web=True),
            )
    for metric in ("revenue by quarter", "website visits", "monthly signups"):
        yield "che1", "en", f"show me a chart of {metric}", None, _lab([_m("make_chart")])


def images(rng):
    for a, s in SUBJECTS:
        m = _m("images", subject=s)
        native = {"tool": "web_search", "args": {"query": s}}
        for tid, t in (("im1", f"montre-moi une photo {_de(a, s) if a else 'de ' + s}"),
                       ("im2", f"à quoi ressemble {_art(a, s)} ?"),
                       ("im3", f"des images {_de(a, s) if a else 'de ' + s}"),
                       ("im4", f"j'aimerais voir des photos {_de(a, s) if a else 'de ' + s}")):  # fmt: skip
            if tid == "im2" and a == "un":
                continue
            yield tid, "fr", t, None, _lab([m], native=native)
    for s in SUBJECTS_EN:
        subject = re.sub(r"^(?:the|a|an)\s+", "", s)
        yield (
            "ime1",
            "en",
            f"show me a picture of {s}",
            None,
            _lab([_m("images", subject=subject)], native={"tool": "web_search", "args": {"query": subject}}),
        )


def cards(rng):
    """The small modules (« card »): a positive only when the words hold the data; the same asks without data, and
    questions about the topic, are negatives (nothing to build, the model answers)."""
    def card(kind):
        return _lab([_m("card", kind=kind)])

    events = [("2015", "création à Lyon"), ("2017", "premier salarié"), ("2018", "premier client export"),
              ("2021", "levée de fonds"), ("2023", "ouverture de Lille"), ("2024", "rachat d'un concurrent")]  # fmt: skip
    for _ in range(6):
        ev = sorted(rng.sample(events, rng.choice([3, 4])))
        items = ", ".join(f"{y} {t}" for y, t in ev)
        for tid, t in (("cd1", f"fais une frise chronologique : {items}"), ("cd2", f"frise : {items}"),
                       ("cd3", f"mets ces dates sur une chronologie : {items}")):  # fmt: skip
            yield tid, "fr", t, None, card("timeline")
    for _ in range(3):
        yield "cde1", "en", "make a timeline: 2016 founded, 2019 first export, 2023 Series A", None, card("timeline")
    offers = [("Alpha", 120, 4), ("Beta", 95, 8), ("Gamma", 140, 2), ("Delta", 110, 6)]
    for k in (2, 3, 4):
        rows = "\n".join(f"| {a} | {p} € | {d} h |" for a, p, d in rng.sample(offers, k))
        t = f"compare ces offres :\n| Offre | Prix | Délai |\n|---|---|---|\n{rows}"
        yield "cd4", "fr", t, None, card("matrix")
    tasks = ["appeler le fournisseur", "envoyer le devis", "relancer Paul", "réserver la salle", "commander le traiteur",
             "mettre à jour le planning"]  # fmt: skip
    for _ in range(6):
        pick = rng.sample(tasks, rng.choice([3, 4]))
        yield "cd5", "fr", "transforme en liste de tâches :\n" + "\n".join(f"- {x}" for x in pick), None, card("tasks")
        yield "cd6", "fr", "fais une checklist : " + ", ".join(pick), None, card("tasks")
    for topic, pros, cons in (("télétravail", ["moins de trajets", "plus de calme"], ["isolement", "réunions longues"]),
                              ("la voiture électrique", ["silence", "coût au km"], ["prix d'achat", "autonomie"]),
                              ("un CRM", ["suivi des clients", "relances"], ["coût", "formation"])):  # fmt: skip
        t = f"pour et contre de {topic} : pour : {', '.join(pros)} ; contre : {', '.join(cons)}"
        yield "cd7", "fr", t, None, card("proscons")
        yield "cd8", "fr", f"avantages et inconvénients de {topic} : avantages : {', '.join(pros)} ; inconvénients : " \
            f"{', '.join(cons)}", None, card("proscons")
        yield "ng18", "fr", f"quels sont les avantages et inconvénients de {topic} ?", None, _lab()
    for ca, mg, n in (("1,2 M€", "18 %", "45"), ("3,4 M€", "9 %", "120"), ("850 k€", "22 %", "12")):
        yield "cd9", "fr", f"fais une fiche de chiffres clés : CA 2025 : {ca} ; marge : {mg} ; effectif : {n}", None, \
            card("figures")
        yield "cde2", "en", f"key figures: revenue: {ca}; margin: {mg}; headcount: {n}", None, card("figures")
    yield "ng19", "fr", "quels sont les chiffres clés du marché du vélo en France ?", None, _lab(web=True, agent="auto")
    yield "cd10", "fr", ("fais un glossaire :\nRGPD : règlement général sur la protection des données\nDPO : délégué à "
                         "la protection des données\nCNIL : Commission nationale de l'informatique et des libertés"), \
        None, card("glossary")
    yield "ng20", "fr", "fais un glossaire du RGPD", None, _lab()
    yield "ng20", "fr", "fais une frise de l'histoire de France", None, _lab()
    # a question about the card's own word: answered in words (live 02/12: « c'est quoi un glossaire ? » → card)
    for t in ("c'est quoi un lexique ?", "qu'est-ce qu'une frise chronologique ?", "à quoi sert une matrice ?"):
        yield "ng21", "fr", t, None, _lab()
    for t in ("what is a glossary?", "what's a timeline chart for?"):
        yield "nge21", "en", t, None, _lab()
    for amount in ("1 200", "3 450", "980"):
        yield "cd11", "fr", f"combien font 17 % de {amount} € ?", None, card("calc")
        yield "cd12", "fr", f"prix TTC de {amount} € HT avec une TVA à 20 %", None, card("calc")
    for p, y, r in (("200 000", 20, "3,5"), ("150 000", 15, "3,2"), ("300 000", 25, "3,9")):
        yield "cd13", "fr", f"mensualité d'un prêt de {p} € sur {y} ans à {r} %", None, card("calc")
    for t in ("donne-moi les sources de ta réponse", "montre-moi tes sources", "cite tes sources"):
        yield "cd14", "fr", t, None, card("sources")
    # sums on dates: the harness counts (datecalc.py), the model only chooses the calculator card (working days
    # with the bank holidays stay work_calendar's)
    for t in ("combien de jours entre le 3 mars 2026 et le 15 juin 2026 ?", "dans combien de jours est Noël ?",
              "quel âge a quelqu'un né le 14/03/1987 ?", "quelle date dans 90 jours ?",
              "quel jour de la semaine tombe le 14 juillet 2027 ?", "on est quelle semaine ?"):  # fmt: skip
        yield "cd15", "fr", t, None, card("calc")
    for t in ("How many days until Christmas?", "what is the date 6 months after March 3, 2026?",
              "How old is someone born on March 14, 1987?", "What day of the week was 6/6/1944?",
              "how many days between 2026-03-03 and 2026-06-15?"):  # fmt: skip
        yield "cde15", "en", t, None, card("calc")
    # body mass index: named with a weight and a height (calc.py, WHO classes); the question alone is no card
    for t in ("quel est mon IMC pour 70 kg et 1,75 m ?", "IMC 82 kg 1m80", "calcule mon imc : 95 kilos, 1,70 m"):
        yield "cd17", "fr", t, None, card("calc")
    for t in ("bmi for 60 kg and 165 cm", "my body mass index: 120 kg, 1.70 m"):
        yield "cde17", "en", t, None, card("calc")
    for t in ("c'est quoi l'IMC ?", "l'IMC moyen en France est de 25"):
        yield "ng24", "fr", t, None, _lab()
    # everyday sums: the harness computes them (daily.py), the model only chooses the calculator card
    for t in ("quel est mon besoin calorique ? homme, 80 kg, 1,80 m, 35 ans",
              "métabolisme de base femme 60 kg 165 cm 28 ans modérément active",
              "ma fréquence cardiaque max à 40 ans ?", "zones cardiaques pour 52 ans",
              "si je place 10 000 € à 3 % pendant 10 ans, combien j'aurai ?",
              "j'épargne 200 € par mois à 4 % pendant 20 ans", "on partage une addition de 86,40 € à 4",
              "addition de 150 € à partager entre 6 personnes avec 10 % de pourboire",
              "combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €",
              "quelle allure pour 10 km en 50 min ?", "j'ai couru un semi en 1h45, quelle allure ?"):  # fmt: skip
        yield "cd18", "fr", t, None, card("calc")
    for t in ("daily calorie needs for a woman, 65 kg, 170 cm, 40 years old", "heart rate zones for a 30 year old",
              "investing 5,000 $ at 5% for 15 years with 100 $ per month",
              "split a 120 $ bill between 5 people with a 15% tip",
              "fuel cost for 300 km at 7 l/100km, 1.70 € per litre", "pace for a marathon in 3:45:00"):  # fmt: skip
        yield "cde18", "en", t, None, card("calc")
    for t in ("combien de calories dans une pomme ?", "c'est quoi les intérêts composés ?",
              "je cours 10 km chaque dimanche", "ma voiture consomme 6,5 L/100"):  # fmt: skip
        yield "ng25", "fr", t, None, _lab()
    # symbolic maths: the harness works it out (algebra.py), the model only chooses the calculator card
    for t in ("dérive x² sin(x)", "dérivée de ln(x)/x", "primitive de 1/(1+x²)", "intégrale de x e^x de 0 à 1",
              "résous x² − 5x + 6 = 0", "résous 2x + y = 7 et x − y = 2", "résous 3x + 2 <= 11", "factorise x³ − 1",
              "factorise 360", "développe (x+1)⁴", "simplifie sin(x)² + cos(x)²", "limite de sin(x)/x en 0",
              "développement limité de e^x en 0 à l'ordre 4", "peux-tu dériver sqrt(x^2+1) ?"):  # fmt: skip
        yield "cd16", "fr", t, None, card("calc")
    for t in ("differentiate x^2 sin(x)", "integrate 1/x from 1 to e", "solve x^2 + 1 = 0", "factor x^4 - 16",
              "expand (a+b)^3", "limit of (x^2-1)/(x-1) as x approaches 1", "taylor series of cos(x) at 0 order 6"):  # fmt: skip
        yield "cde16", "en", t, None, card("calc")
    # the verbs of algebra on prose: no card
    for t in ("développe ton idée en trois paragraphes", "simplifie ce texte", "résous ce conflit entre Paul et Marie",
              "factorise ce code en plusieurs fonctions"):  # fmt: skip
        yield "ng23", "fr", t, None, _lab()
    # a date in the words without a sum on it: no card
    for t in ("j'ai rendez-vous le 14 mars 2027", "combien de jours dans une année ?", "quel âge a la tour Eiffel ?"):
        yield "ng22", "fr", t, None, _lab()


# (subject as the user writes it, research): persons (well and lesser known, one typo), companies, events, places,
# works, and dated topics (research « topic »)
ENTITIES = [
    ("Jean Moulin", "entity"), ("Gustave Eiffel", "entity"), ("Olympe de Gouges", "entity"), ("Renault", "entity"),
    ("Danone", "entity"), ("la bataille de Waterloo", "entity"), ("le château de Versailles", "entity"),
    ("Rosalind Franklyn", "entity"), ("Thales", "entity"), ("la Commune de Paris", "entity"),
    ("le canal du Midi", "entity"), ("Germaine Tillion", "entity"), ("le roman Madame Bovary", "entity"),
    ("Jacques Cartier", "entity"), ("l'histoire du métro parisien", "topic"),
    ("l'histoire de l'aviation civile en France", "topic"), ("la conquête spatiale européenne", "topic"),
    ("Dassault Systèmes", "entity"),
]
ENTITIES_EN = [("Alan Turing", "entity"), ("SpaceX", "entity"), ("the Berlin Wall", "entity"),
               ("Frida Kahlo", "entity"), ("the history of the London Underground", "topic"), ("Nokia", "entity")]
# colloquial, typo'd, mixed-language requests, anglicisms and acronyms (review 04/12/2026, « c quoila directive pay
# gap en france fait un document » researched as the copyright directive's « value gap »): the subject stays in the
# user's words, the ``query`` is the standalone, disambiguated search (official name, acronym spelt out, the term in
# the user's language). (request, subject, query, kind, research). None of these is an eval phrasing
# (scripts/bench_grounding.py QUERY_YES, tests/test_research_correction.py).
QUERY_BANK = [
    ("c koi le burn out fait moi un doc", "burn-out", "syndrome d'épuisement professionnel burn-out définition "
     "prévention", "document", "topic"),
    ("fais un powerpoint sur le quiet quitting stp", "quiet quitting", "quiet quitting démission silencieuse "
     "désengagement au travail", "slides", "topic"),
    ("jveux un doc sur la CSRD pour ma boite", "CSRD", "directive CSRD (UE) 2022/2464 reporting de durabilité "
     "des entreprises", "document", "topic"),
    ("présentation sur l'AI act", "AI Act", "règlement (UE) 2024/1689 sur l'intelligence artificielle AI Act",
     "slides", "topic"),
    ("fais un doc sur NIS2 en france", "NIS2", "directive (UE) 2022/2555 NIS2 cybersécurité transposition France",
     "document", "topic"),
    ("rédige un document sur le RGPD et les cookies", "RGPD et cookies", "RGPD règlement (UE) 2016/679 cookies "
     "consentement CNIL", "document", "topic"),
    ("c quoi le devoir de vigilance fait un rapport", "devoir de vigilance", "directive (UE) 2024/1760 devoir de "
     "vigilance des entreprises CS3D", "document", "topic"),
    ("fais une prez sur le green deal européen", "green deal européen", "pacte vert pour l'Europe Green Deal "
     "Commission européenne", "slides", "topic"),
]
QUERY_BANK_EN = [
    ("whats the right to repair thing in the EU make a doc", "EU right to repair", "EU right to repair Directive "
     "(EU) 2024/1799 repair of goods", "document", "topic"),
    ("make slides on the DMA", "DMA", "DMA Digital Markets Act Regulation (EU) 2022/1925", "slides",
     "topic"),
    ("write a doc about MiCA crypto rules", "MiCA", "Markets in Crypto-Assets Regulation (EU) 2023/1114 MiCA",
     "document", "topic"),
]
GROUND_NEG = [  # the user's own material, a template, fiction: an office file, nothing to research
    ("fais une présentation sur nos résultats du semestre : CA 2,4 M€, marge 9 %", "slides"),
    ("rédige un document à partir de mes notes ci-dessous", "document"),
    ("présentation sur notre client Renault pour la réunion de mardi", "slides"),
    ("fais un modèle vierge de rapport mensuel", "document"),
    ("écris un conte pour enfants sur un dragon timide", "document"),
    ("fais un pitch pour une application imaginaire de covoiturage", "slides"),
    ("fais une présentation sur mon projet de potager", "slides"),
    ("a deck about our team's Q2 objectives", "slides"),
]


def _strip_article(s: str) -> str:
    import re as _re

    return _re.sub(r"^(?:le |la |les |l'|the |l’)", "", s)


def office(rng):
    for topic in TOPICS:
        n = rng.choice([3, 4, 5, 6, 8])
        yield "of1", "fr", f"fais une présentation de {n} slides sur {topic}", None, _lab([_m("office", kind="slides")])
        yield "of2", "fr", f"rédige une note sur {topic} pour le comité", None, _lab([_m("office", kind="document")])
        yield (
            "of3",
            "fr",
            f"prépare une présentation sur {topic} avec des chiffres récents",
            None,
            # figures to find and source: a team task (crew.decide starts the team on these words; the label was
            # « auto » until 09/12/2026, the cause of the seven live « auto » on such asks)
            _lab([_m("office", kind="slides")], agent="on", web=True),
        )
    for p in PEOPLE[:6]:
        for why in ("pour décaler la réunion", "pour relancer la facture 2025-114", "pour le remercier"):
            yield "of4", "fr", f"rédige un mail à {p} {why}", None, _lab([_m("office", kind="email")])
    for cols in ("nom, prénom, email", "date, montant, client", "tâche, responsable, échéance"):
        yield "of5", "fr", f"crée un tableur avec les colonnes {cols}", None, _lab([_m("office", kind="sheet")])
    for p in PEOPLE_EN[:4]:
        yield "ofe1", "en", f"draft an email to {p} to move the meeting", None, _lab([_m("office", kind="email")])
    # research before writing (birds/harness/grounding.py): a deck or a document about something real names its
    # subject, so the harness researches it first; the user's own material, a template or fiction never does. The
    # entities here are not those of the eval sets (scripts/bench_grounding.py).
    for i, (s, research) in enumerate(ENTITIES):
        wording = ("fais une présentation sur {s}", "fais un powerpoint sur {s}", "crée un ppt sur {s}",
                   "rédige un document sur {s}", "fais un doc sur {s}", "prépare un exposé sur {s}")[i % 6]  # fmt: skip
        kind = "document" if "doc" in wording else "slides"
        yield ("og1", "fr", wording.format(s=s), None,
               _lab([_m("office", kind=kind, subject=_strip_article(s), research=research)], web=True))  # fmt: skip
    for i, (s, research) in enumerate(ENTITIES_EN):
        wording = ("make a deck about {s}", "make a PowerPoint about {s}", "write a report on {s}")[i % 3]
        kind = "document" if "report" in wording else "slides"
        yield ("oge2", "en", wording.format(s=s), None,
               _lab([_m("office", kind=kind, subject=_strip_article(s), research=research)], web=True))  # fmt: skip
    for text, kind in GROUND_NEG:
        yield "og2", "fr" if not text.startswith(("a ", "make", "write")) else "en", text, None, _lab(
            [_m("office", kind=kind)])
    for lang, bank in (("fr", QUERY_BANK), ("en", QUERY_BANK_EN)):
        for text, subject, query, kind, research in bank:
            yield ("ogq", lang, text, None,
                   _lab([_m("office", kind=kind, subject=subject, query=query, research=research)], agent="auto",
                        web=True))  # fmt: skip
    for s in STUDY:
        yield (
            "ag1",
            "fr",
            f"fais une étude comparative des 3 principaux {s} du marché avec des sources",
            None,
            _lab([_m("office", kind="document")], agent="on", web=True),
        )
        yield (
            "ag2",
            "fr",
            f"j'ai besoin d'un benchmark des {s} du marché pour une PME",
            None,
            _lab([_m("office", kind="document")], agent="on", web=True),
        )
        yield (
            "age1",
            "en",
            f"write a comparative study of the main {s} on the market",
            None,
            _lab([_m("office", kind="document")], agent="on", web=True),
        )


NEG_FR = [  # (template id, text, office kind or "", needs_web, agent)
    ("ng1", "fais-moi la météo des marchés", "", True, "off"), ("ng1", "la météo sociale de l'entreprise", "", False, "off"),
    ("ng1", "la météo du projet est au vert", "", False, "off"), ("ng1", "fais la météo des ventes de la semaine", "", False, "off"),
    ("ng2", "comment réduire le temps de réponse du serveur ?", "", False, "off"),
    ("ng2", "comment réduire le temps de chargement de l'appli ?", "", False, "off"),
    ("ng3", "quel temps de livraison pour un colis vers Nantes ?", "", False, "off"),
    ("ng3", "quel temps de cuisson pour des pâtes ?", "", False, "off"),
    ("ng3", "quel temps faut-il pour valider une note de frais ?", "", False, "off"),
    ("ng4", "il pleut des bugs en production", "", False, "off"), ("ng4", "il neige des tickets au support", "", False, "off"),
    ("ng5", "quelle est la charte graphique de notre marque ?", "", False, "off"),
    ("ng5", "rédige une charte graphique pour notre startup", "document", False, "off"),
    ("ng6", "explique-moi la courbe en J", "", False, "off"), ("ng6", "notre courbe d'apprentissage est lente", "", False, "off"),
    ("ng7", "fais un diagramme de Gantt du projet", "", False, "off"),
    ("ng7", "dessine un diagramme de flux pour le processus de commande", "", False, "off"),
    ("ng8", "où en est le projet Atlas ?", "", False, "off"), ("ng8", "où est passé mon fichier ?", "", False, "off"),
    ("ng8", "où est le contrat de Paul Martin ?", "", False, "off"),
    ("ng9", "fais une carte mentale de mes idées", "", False, "off"), ("ng9", "ma carte graphique chauffe, que faire ?", "", False, "off"),
    ("ng10", "image de marque de notre entreprise", "", False, "off"), ("ng10", "droit à l'image des salariés", "", False, "off"),
    ("ng10", "génère une image de chat", "", False, "off"), ("ng10", "insère une photo de la tour Eiffel dans la présentation", "slides", False, "off"),
    ("ng11", "heure de pointe à Lyon, quel itinéraire ?", "", False, "off"), ("ng11", "combien d'heures sup ce mois-ci ?", "", False, "off"),
    ("ng11", "à quelle heure est la réunion ?", "", False, "off"), ("ng11", "point avec Londres entre 10h et 11h", "", False, "off"),
    ("ng12", "annule la réunion de jeudi à 14h", "", False, "off"), ("ng12", "décale le rdv de demain à 16h", "", False, "off"),
    ("ng12", "rédige le compte rendu de la réunion de lundi", "document", False, "off"),
    ("ng12", "comment organiser une réunion efficace ?", "", False, "off"),
    ("ng13", "convertis ce fichier en PDF", "", False, "off"), ("ng13", "le prix est de 45 dollars, c'est cher ?", "", False, "off"),
    ("ng13", "le taux de TVA en France", "", True, "off"),
    ("ng14", "dirigeants de PME : 5 conseils", "", False, "off"), ("ng14", "explique ce qu'est un numéro SIREN", "", False, "off"),
    ("ng14", "présente notre entreprise en 3 lignes", "", False, "off"),
    ("ng15", "Bonjour", "", False, "off"), ("ng15", "merci, c'est parfait !", "", False, "off"),
    ("ng15", "traduis ce texte en anglais", "", False, "off"), ("ng15", "résume ce document en 5 points", "", False, "off"),
    ("ng15", "écris une fonction Python qui trie une liste", "", False, "off"),
    ("ng15", "Explique la différence entre CDD et CDI", "", False, "off"),
    ("ng16", "c'est quoi un histogramme ?", "", False, "off"), ("ng16", "comment faire un graphique dans Excel ?", "", False, "off"),
    ("ng16", "quel graphique choisir pour montrer une répartition ?", "", False, "off"),
    ("ng17", "quelles sont les tendances du marketing digital en 2026 ?", "", True, "auto"),
    ("ng17", "l'évolution de carrière d'un comptable", "", False, "off"),
]  # fmt: skip
NEG_EN = [
    ("nge1", "sales forecast for Q3", "", False, "off"), ("nge1", "draft an email about the weather station launch", "email", False, "off"),
    ("nge2", "time management tips for managers", "", False, "off"), ("nge2", "show me pictures of our team", "", False, "off"),
    ("nge3", "where is the value in this deal", "", False, "off"), ("nge3", "how do I schedule a meeting in Outlook?", "", False, "off"),
    ("nge3", "convert this docx to pdf", "", False, "off"), ("nge3", "which chart should I use for market share?", "", False, "off"),
    ("nge4", "Hello", "", False, "off"), ("nge4", "thanks, that's perfect", "", False, "off"),
]  # fmt: skip


def _diagram_label(t: str, lang: str):
    """A diagram asked (« fais un diagramme de Gantt du projet »): make_diagram since 10/12/2026, no longer a near
    miss; None for any other words."""
    from birds.harness import diagram_intents

    i = diagram_intents.diagram(t, lang)
    if i is None:
        return None
    m = _m("make_diagram", **i.args)
    return _lab([m], native=m)


def negatives(rng):
    for tid, t, kind, web, agent in NEG_FR:
        yield tid, "fr", t, None, _diagram_label(t, "fr") or _lab([_m("office", kind=kind)] if kind else [],
                                                                  agent=agent, web=web)  # fmt: skip
    for tid, t, kind, web, agent in NEG_EN:
        yield tid, "en", t, None, _diagram_label(t, "en") or _lab([_m("office", kind=kind)] if kind else [],
                                                                  agent=agent, web=web)  # fmt: skip


def false_triggers(rng):
    """Templated near misses of every family: the words of a module, never its request."""
    towns, people = TOWNS_FR, ["Paul Martin", "Sophie Leroy", "Julien", "Marie Dupont", "Karim"]
    days = ["lundi", "jeudi", "demain", "vendredi", "mardi prochain"]
    gen = []
    for x in ("des marchés", "sociale", "du projet", "des ventes", "de l'équipe", "du moral", "des projets", "interne"):
        for y in ("", " de la semaine", " du mois", " pour le comité"):
            gen.append(("nt1", f"fais-moi la météo {x}{y}", "", False))
            gen.append(("nt1", f"la météo {x}{y} est mauvaise", "", False))
    for x in ("réponse", "chargement", "calcul", "traitement"):
        for y in ("du serveur", "de l'appli", "du site", "de la base", "de l'API"):
            gen.append(("nt2", f"comment réduire le temps de {x} {y} ?", "", False))
    for x in ("livraison", "préparation", "validation", "traitement", "réponse"):
        for y in [f"un colis vers {t}" for t in rng.sample(towns, 3)] + ["le dossier Martin", "une commande"]:
            gen.append(("nt3", f"quel temps de {x} pour {y} ?", "", False))
    for x in ("bugs", "tickets", "réclamations", "mails"):
        gen.append(("nt4", f"il pleut des {x} depuis la mise à jour", "", False))
        gen.append(("nt4", f"une pluie de {x if x != 'bugs' else 'critiques'} sur le projet", "", False))
    for x in ("le projet", "le dossier", "le recrutement", "la migration", "le chantier"):
        for y in ("Atlas", "client", "de Lyon", "ERP", ""):
            gen.append(("nt5", f"où en est {x} {y} ?".replace("  ", " "), "", False))
    for x in ("le contrat", "le fichier", "la facture", "le devis", "le rapport"):
        for p in people:
            gen.append(("nt6", f"où est {x} de {p} ?", "", False))
    for t in TOPICS:
        gen.append(("nt7", f"fais une carte mentale sur {t}", "", False))
        gen.append(("nt7", f"un plan d'action pour {t}", "", False))
        gen.append(("nt8", f"rédige une charte graphique pour {t}", "document", False))
        gen.append(("nt8", f"fais un diagramme de Gantt pour {t}", "", False))
    for x in ("Excel", "Word", "Google Sheets", "PowerPoint"):
        gen.append(("nt9", f"comment faire un graphique dans {x} ?", "", False))
        gen.append(("nt9", f"comment insérer une courbe dans {x} ?", "", False))
    for x in ("notre entreprise", "la boîte", "notre marque", "la société"):
        gen.append(("nt10", f"comment améliorer l'image de marque de {x} ?", "", False))
    for x in ("un chat", "un logo", "une forêt", "un robot"):
        gen.append(("nt10", f"génère une image de {x}", "", False))
    for a, s in SUBJECTS[:6]:
        gen.append(("nt10", f"insère une photo {_de(a, s) if a else 'de ' + s} dans la présentation", "slides", False))
    for t in rng.sample(towns, 8):
        gen.append(("nt11", f"heure de pointe à {t}, quel itinéraire ?", "", False))
        gen.append(("nt11", f"point avec {t} entre 10h et 11h", "", False))
        gen.append(("nt11", f"trouve un créneau pour une réunion à {t}", "", False))
    for c in rng.sample(CITIES_FR, 5):
        gen.append(("nt11", f"combien d'heures de vol entre Paris et {c} ?", "", False))
    for d in days:
        for h in rng.sample(HOURS, 2):
            gen.append(("nt12", f"annule la réunion de {d} à {h}", "", False))
            gen.append(("nt12", f"décale le rdv de {d} à {h}", "", False))
        gen.append(("nt12", f"rédige le compte rendu de la réunion de {d}", "document", False))
        gen.append(("nt12", f"prépare l'ordre du jour de la réunion de {d}", "document", False))
        gen.append(("nt12", f"résume la réunion de {d}", "", False))
    for x in ("fichier", "texte", "document", "tableau"):
        for y in ("PDF", "Word", "majuscules"):
            gen.append(("nt13", f"convertis ce {x} en {y}", "", False))
    for written, _n in AMOUNTS[:6]:
        for fr, _en, _c in CURRENCIES[:3]:
            gen.append(("nt13", f"le prix est de {written} {fr}, c'est cher ?", "", False))
    for n in (3, 5, 7, 10):
        gen.append(("nt14", f"dirigeants de PME : {n} conseils", "", False))
        gen.append(("nt14", f"présente notre entreprise en {n} lignes", "", False))
    for x in ("trie une liste", "lit un CSV", "calcule une moyenne", "envoie une requête HTTP"):
        gen.append(("nt15", f"écris une fonction Python qui {x}", "", False))
    for n in (3, 5, 10):
        gen.append(("nt15", f"résume ce document en {n} points", "", False))
    for x in ("anglais", "espagnol", "allemand"):
        gen.append(("nt15", f"traduis ce paragraphe en {x}", "", False))
    for x in ("CDD et CDI", "SAS et SARL", "brut et net", "HT et TTC"):
        gen.append(("nt15", f"explique la différence entre {x}", "", False))
    for a, s in SUBJECTS[:10]:  # writing about a picture is a text task: no image search
        de = _de(a, s) if a else "de " + s
        for x in ("notre newsletter", "Instagram", "le site", "notre blog"):
            gen.append(("nt16", f"rédige la légende d'une photo {de} pour {x}", "", False))
        gen.append(("nt16", f"écris un texte alternatif pour la photo {de}", "", False))
    figs = ["Paris 12, Lyon 8, Marseille 5", "Q1 40, Q2 55, Q3 61", "Nord 120, Sud 95, Est 80, Ouest 60"]
    for fig in figs + ["janvier 14, février 18, mars 21"]:  # a table asked for: a table, never a chart
        gen.append(("nt17", f"mets en forme ce tableau : {fig}", "", False))
        gen.append(("nt17", f"fais un tableau propre avec ces chiffres : {fig}", "", False))
        gen.append(("nt17", f"présente ces données sous forme de tableau : {fig}", "", False))
    for t in rng.sample(towns, 6):  # a task on pasted text: the module words inside the quote are content
        gen.append(("nt18", f"résume ce mail : « Bonjour, la réunion de jeudi est maintenue. Météo à {t} demain : "
                            "pluie, prenez un parapluie. Cordialement »", "", False))  # fmt: skip
        gen.append(("nt18", f"corrige les fautes : « le rendez-vous au restaurant de {t} est reporter a lundi »", "",
                    False))  # fmt: skip
        gen.append(("nt18", f"reformule ce message : « l'horloge de l'agence de {t} retarde de dix minutes »", "",
                    False))  # fmt: skip
    for tid, text, kind, web in gen:
        yield tid, "fr", text, None, _diagram_label(text, "fr") or _lab([_m("office", kind=kind)] if kind else [],
                                                                        web=web)  # fmt: skip
    for x in SUBJECTS_EN[:6]:
        yield "nte2", "en", f"write a caption for a photo of {x}", None, _lab([])
        yield "nte2", "en", f"suggest alt text for our picture of {x}", None, _lab([])
    for fig in ("Berlin 7, Madrid 4, Rome 3", "Q1 40, Q2 55, Q3 61", "north 120, south 95, east 80"):
        yield "nte3", "en", f"format this table: {fig}", None, _lab([])
        yield "nte3", "en", f"put these figures in a table: {fig}", None, _lab([])
    for x in ("sales", "revenue", "demand"):
        for y in ("Q3", "next year", "2027"):
            yield "nte1", "en", f"{x} forecast for {y}", None, _lab([])
    for x in ("our team", "the party", "our office"):
        yield "nte1", "en", f"show me pictures of {x}", None, _lab([])
    for x in ("Outlook", "Teams", "Google Calendar"):
        yield "nte1", "en", f"how do I schedule a meeting in {x}?", None, _lab([])
    for x in ("this docx to pdf", "this text to uppercase", "these notes to a table"):
        yield "nte1", "en", f"convert {x}", None, _lab([])


def _history(tool, args, ask) -> list[dict]:
    memo = followup.memo_part({"tool": tool, "args": args}, "fr")
    return [{"role": "user", "content": ask}, {"role": "assistant", "content": f"Voilà.\n\n[Mémo de ce tour — {memo}]"}]


def followups(rng):
    for p in rng.sample(TOWNS_FR, 12):
        d = rng.choice(DAYS_FR)
        h = _history("get_weather", {"place": p, "day": d}, f"météo à {p} {d}")
        q = rng.choice([x for x in TOWNS_FR if x != p])
        m = _m("get_weather", place=q, day=d)
        yield "fu1", "fr", f"et à {q} ?", h, _lab([m], native=m)
        d2 = rng.choice([x for x in DAYS_FR if x != d])
        m = _m("get_weather", place=p, day=d2)
        yield "fu2", "fr", f"et {d2} ?", h, _lab([m], native=m)
        m = _m("find_places", query="restaurant", near=p)
        yield "fu3", "fr", "et des restaurants autour ?", h, _lab([m], native=m)
        for t in ("rédige un mail de relance pour la facture 2024-118", "ok", "merci", "et le projet ?"):
            yield "fu4", "fr", t, h, _lab([_m("office", kind="email")] if "mail" in t else [])
        # an acknowledgment or an unrelated reply never runs the previous module again (live 02/12: 27 of the 29
        # follow-up errors, « ok » → the weather again)
        for t in rng.sample(FU_UNRELATED, 2):
            yield "fu11", "fr", t, h, _lab()
    for _sing, plur, _art, key, _en in rng.sample(KINDS, 6):
        a, lm = rng.choice(LANDMARKS)
        h = _history("find_places", {"query": key, "near": lm}, f"{plur} près {_de(a, lm)}")
        town = rng.choice(TOWNS_FR)
        m = _m("find_places", query=key, near=town)
        yield "fu5", "fr", f"et à {town} ?", h, _lab([m], native=m)
        m = _m("find_places", query="hotel", near=lm)
        yield "fu6", "fr", "et des hôtels ?", h, _lab([m], native=m)
    for fr1, _e1, c1 in CURRENCIES[:3]:
        h = _history("convert_currency", {"from": c1, "to": "EUR" if c1 != "EUR" else "USD", "amount": 100},
                     f"100 {fr1} en euros")  # fmt: skip
        to = "EUR" if c1 != "EUR" else "USD"
        for fr2, _e2, c2 in CURRENCIES[3:]:
            m = _m("convert_currency", amount=100, **{"from": c1, "to": c2})
            yield "fu7", "fr", f"et en {fr2} ?", h, _lab([m], native=m)
        m = _m("convert_currency", amount=500, **{"from": c1, "to": to})
        yield "fu8", "fr", "et 500 ?", h, _lab([m], native=m)
    for c in rng.sample(CITIES_FR, 8):
        h = _history("clock", {"cities": ["Tokyo"], "mode": "time"}, "quelle heure est-il à Tokyo")
        if c != "Tokyo":
            yield "fu9", "fr", f"et {c} ?", h, _lab([_m("clock", cities=[c], mode="time")])
    for n in rng.sample(COMPANIES, 6):
        h = _history("find_company", {"name": "Michelin"}, "qui dirige Michelin ?")
        if n != "Michelin":
            m = _m("find_company", name=n)
            yield "fu10", "fr", f"et {n} ?", h, _lab([m], native=m)
    for tool, args, ask in (("find_company", {"name": "Michelin"}, "qui dirige Michelin ?"),
                            ("convert_currency", {"from": "USD", "to": "EUR", "amount": 100}, "100 dollars en euros"),
                            ("clock", {"cities": ["Tokyo"], "mode": "time"}, "quelle heure est-il à Tokyo"),
                            ("find_places", {"query": "tour Eiffel"}, "où est la tour Eiffel ?")):  # fmt: skip
        h = _history(tool, args, ask)
        for t in rng.sample(FU_UNRELATED, 3):
            yield "fu11", "fr", t, h, _lab()
        for t in ("thanks!", "got it"):
            yield "fue11", "en", t, h, _lab()


FU_UNRELATED = ["super, merci !", "d'accord", "parfait", "c'est noté", "la réunion est reportée à jeudi",
                "le café était froid ce matin", "j'ai fini mon rapport", "on en reparle demain",
                "mon chef est en congé cette semaine"]  # fmt: skip


# ---------------------------------------------------------------- open data (catalogue family "opendata")
OD_YEARS = ["2026", "2027", "2028"]
OD_MONTHS = [("janvier", "01", "January"), ("mai", "05", "May"), ("juin", "06", "June"), ("août", "08", "August"),
             ("novembre", "11", "November"), ("décembre", "12", "December")]  # fmt: skip
OD_ZONES = [("en Alsace-Moselle", "alsace-moselle"), ("en Guadeloupe", "guadeloupe"), ("à La Réunion", "la-reunion"),
            ("en Allemagne", "DE"), ("en Belgique", "BE"), ("en Espagne", "ES"), ("en Italie", "IT")]  # fmt: skip
OD_ZONES_EN = [("in Germany", "DE"), ("in Spain", "ES"), ("in the UK", "GB"), ("in Ireland", "IE")]
OD_ENTITIES = ["Airbus", "l'OCDE", "l'Unesco", "la Banque mondiale", "Bpifrance", "le CNRS", "l'Insee", "Eurostat",
               "le Portugal", "la Slovénie", "Rennes", "Strasbourg", "le Mont-Saint-Michel", "l'ONU"]  # fmt: skip
OD_ENTITIES_EN = ["Airbus", "the OECD", "UNESCO", "the World Bank", "Portugal", "the Louvre"]
OD_INDICATORS = [("le chômage", "unemployment"), ("le taux de chômage", "unemployment"), ("l'inflation", "inflation"),
                 ("le PIB", "gdp"), ("la croissance du PIB", "gdp_growth"), ("la population", "population"),
                 ("les exportations", "exports")]  # fmt: skip
OD_INDICATORS_EN = [("unemployment", "unemployment"), ("inflation", "inflation"), ("GDP", "gdp"),
                    ("GDP growth", "gdp_growth"), ("population", "population")]  # fmt: skip
OD_COUNTRIES = [("en France", "France"), ("en Allemagne", "Allemagne"), ("en Espagne", "Espagne"),
                ("en Italie", "Italie"), ("au Japon", "Japon"), ("en Suède", "Suède"), ("aux Pays-Bas", "Pays-Bas")]  # fmt: skip
OD_COUNTRIES_EN = [("in France", "France"), ("in Germany", "Germany"), ("in Japan", "Japan"), ("in Spain", "Spain")]
OD_TENDERS = ["nettoyage de locaux", "maintenance informatique", "travaux de voirie", "restauration collective",
              "formation bureautique", "audit énergétique", "transport scolaire", "fourniture de mobilier"]  # fmt: skip
OD_WHERE = [("dans le Nord", "Nord"), ("en Bretagne", "Bretagne"), ("en Gironde", "Gironde"),
            ("dans le Rhône", "Rhône"), ("en Occitanie", "Occitanie")]  # fmt: skip
OD_TOPICS = ["batteries sodium-ion", "microbiote intestinal", "apprentissage fédéré", "pompes à chaleur",
             "agrivoltaïsme", "télétravail et productivité", "hydrogène vert"]  # fmt: skip
OD_TOPICS_EN = ["sodium-ion batteries", "federated learning", "heat pumps", "CRISPR gene editing", "green hydrogen"]
OD_DOIS = ["10.1038/nature14539", "10.1126/science.aaa8415", "10.1145/3065386"]
OD_COMMUNES = ["Roubaix", "Vierzon", "Saint-Malo", "Annecy", "Colmar", "Bayonne", "Saint-Denis", "Montauban"]
OD_ADDRESSES = ["20 av de segur paris", "8 bd du port 95000 cergy", "1 place de la mairie 69001 lyon",
                "12 rue nationale lille"]  # fmt: skip
OD_NEG = [  # (template id, text): the words of a card in writing, a how-to or the user's own data
    ("odn1", "rédige un mail pour prévenir que le bureau est fermé le jour férié"),
    ("odn1", "fais une note sur la politique des jours fériés"),
    ("odn2", "comment compter les jours ouvrés dans Excel ?"), ("odn2", "explique les jours ouvrables"),
    ("odn3", "c'est quoi un KPI ?"), ("odn3", "c'est quoi le chômage partiel ?"), ("odn3", "explique-moi le PIB"),
    ("odn4", "comment répondre à un appel d'offres ?"), ("odn4", "rédige notre mémoire technique pour l'appel d'offres"),
    ("odn5", "nos chiffres de ventes depuis 2015"), ("odn5", "la population cible de notre campagne"),
    ("odn6", "résume cet article scientifique"), ("odn6", "traduis le résumé de cette publication"),
    ("odn7", "corrige l'adresse dans la signature de mon mail"), ("odn7", "mets à jour l'adresse du client"),
    ("odne1", "how do I count working days in Google Sheets?"), ("odne1", "what is a call for tenders?"),
    ("odne2", "summarize this paper for me"), ("odne2", "write an email about the bank holiday"),
    # the user's own figures, leave and bids; a bare J+N; a task on the user's text (worded unlike the bench)
    ("odn8", "l'inflation de nos loyers depuis 2019"), ("odn8", "le taux de chômage de mon service depuis 2018"),
    ("odn8", "évolution des salaires de l'équipe depuis 2021"),
    ("odn9", "combien de jours de congés il me reste ?"), ("odn9", "jours ouvrés restants sur mon projet"),
    ("odn10", "calcule J+60 sur le devis du 15 mars"),
    ("odn11", "traduis : le chômage en Italie depuis 2012"), ("odn11", "relis ce texte : PIB de l'Espagne depuis 2005"),
    ("odn12", "les marchés publics que nous avons gagnés l'an dernier"),
    ("odne3", "translate to Spanish: bank holidays in France in 2027"),
    ("odne3", "rewrite this: GDP growth in Italy since 2010"), ("odne3", "how many leave days do I have left?"),
    # school holidays as writing, a trip, an activity or a definition: never the school calendar (worded unlike the bench)
    ("odn13", "écris un mot aux familles pour les vacances de printemps"),
    ("odn13", "prépare une affiche pour la fermeture du centre pendant les vacances scolaires"),
    ("odn14", "quelle destination au soleil pour les vacances d'hiver ?"),
    ("odn14", "que faire avec des ados pendant les vacances de la Toussaint zone C ?"),
    ("odn15", "pourquoi la France est-elle découpée en zones de vacances ?"),
    ("odne4", "draft a message to parents about the Easter school holidays"),
    ("odne4", "best ski resorts for the February school holidays"),
]  # fmt: skip
# spans of dates for « jours ouvrés entre … et … » (work_calendar with « until »)
OD_SPANS = (("2027-03-03", "2027-04-17"), ("2026-12-20", "2027-01-05"), ("2027-05-03", "2027-05-28"),
            ("2027-06-14", "2027-09-30"), ("2027-01-04", "2027-01-29"), ("2027-10-18", "2027-11-12"))  # fmt: skip
_FR_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre")  # fmt: skip


def _fr_date(iso: str) -> str:
    y, mo, d = (int(x) for x in iso.split("-"))
    return f"{'1er' if d == 1 else d} {_FR_MONTHS[mo - 1]} {y}"


# school holidays (work_calendar with « school »): (words, month), zones, school years, places (words, argument)
OD_BREAKS = [("de février", "02"), ("d'hiver", "02"), ("de printemps", "04"), ("de Pâques", "04"),
             ("de la Toussaint", "10"), ("de Noël", "12"), ("d'été", "07")]  # fmt: skip
OD_BREAKS_EN = [("February", "02"), ("Easter", "04"), ("Christmas", "12"), ("summer", "07")]
OD_SCHOOL_YEARS = ["2026-2027", "2027-2028", "2028-2029"]
OD_SCHOOL_PLACES = [("à Rennes", "Rennes"), ("à Lyon", "Lyon"), ("à Toulouse", "Toulouse"), ("en Corse", "Corse"),
                    ("en Guadeloupe", "Guadeloupe"), ("à La Réunion", "Réunion"), ("en zone C", "C"),
                    ("académie de Nantes", "Nantes")]  # fmt: skip
OD_SCHOOL_DAYS = [("22 février 2027", "2027-02-22"), ("12 avril 2027", "2027-04-12"), ("2 novembre 2027", "2027-11-02")]


def school_holidays(rng):
    """The school calendar on the holiday card: explicit years only (a date the model reads, never one it guesses)."""
    for words, mm in OD_BREAKS:
        for y in ("2027", "2028"):
            for z in rng.sample(["A", "B", "C"], 2):
                m = _m("work_calendar", period=f"{y}-{mm}", school=z)
                yield "ods1", "fr", f"vacances {words} {y} zone {z}", None, _lab([m], native=m)
            m = _m("work_calendar", period=f"{y}-{mm}", school="A, B, C")
            yield "ods2", "fr", f"quand sont les vacances {words} {y} dans les trois zones ?", None, _lab([m], native=m)
    for sy in OD_SCHOOL_YEARS:
        m = _m("work_calendar", period=sy, school="A, B, C")
        yield "ods3", "fr", f"vacances scolaires {sy}", None, _lab([m], native=m)
        for z in ("A", "B", "C"):
            m = _m("work_calendar", period=sy, school=z)
            yield "ods4", "fr", f"calendrier scolaire {sy} zone {z}", None, _lab([m], native=m)
        m = _m("work_calendar", period=sy, school="A, B, C")
        yield "odse1", "en", f"French school holidays {sy}", None, _lab([m], native=m)
    for words, arg in OD_SCHOOL_PLACES:
        m = _m("work_calendar", period="prochaines", school=arg)
        yield "ods5", "fr", f"prochaines vacances scolaires {words}", None, _lab([m], native=m)
        yield "ods6", "fr", f"c'est quand les prochaines vacances {words} ?", None, _lab([m], native=m)
    for words, iso in OD_SCHOOL_DAYS:
        for z in rng.sample(["A", "B", "C"], 2):
            m = _m("work_calendar", period=iso, school=z)
            yield "ods7", "fr", f"le {words}, c'est les vacances en zone {z} ?", None, _lab([m], native=m)
    for en, mm in OD_BREAKS_EN:
        for z in ("A", "B"):
            m = _m("work_calendar", period=f"2027-{mm}", school=z)
            yield "odse2", "en", f"when are the {en} 2027 school holidays in zone {z}?", None, _lab([m], native=m)


def opendata(rng):
    for y in OD_YEARS:
        for tid, t in (("od1", f"quels sont les jours fériés en {y} ?"), ("od2", f"liste des jours fériés {y}"),
                       ("od3", f"les fériés de {y} stp")):  # fmt: skip
            m = _m("work_calendar", period=y)
            yield tid, "fr", t, None, _lab([m], native=m)
        for z, code in OD_ZONES:
            m = _m("work_calendar", period=y, zone=code)
            yield "od4", "fr", f"jours fériés {z} en {y}", None, _lab([m], native=m)
        for z, code in OD_ZONES_EN:
            m = _m("work_calendar", period=y, zone=code)
            yield "ode1", "en", f"public holidays {z} in {y}", None, _lab([m], native=m)
        for mo, num, en in OD_MONTHS:
            m = _m("work_calendar", period=f"{y}-{num}")
            yield "od5", "fr", f"combien de jours ouvrés en {mo} {y} ?", None, _lab([m], native=m)
            yield "od6", "fr", f"jours fériés de {mo} {y}", None, _lab([m], native=m)
            yield "ode2", "en", f"how many working days in {en} {y}?", None, _lab([m], native=m)
    for n in (10, 15, 30, 45):
        m = _m("work_calendar", period="2026-12-03", add_days=n)
        yield "od7", "fr", f"J+{n} ouvrés à partir du 2026-12-03", None, _lab([m], native=m)
        yield "od8", "fr", f"quelle date à {n} jours ouvrés du 2026-12-03 ?", None, _lab([m], native=m)
    # the working days between two dates (« until », both ends counted): ISO, numeric and written dates, EN
    for a_, b_ in OD_SPANS:
        m = _m("work_calendar", period=a_, until=b_)
        fa, fb = _fr_date(a_), _fr_date(b_)
        yield "od7r", "fr", f"combien de jours ouvrés entre le {fa} et le {fb} ?", None, _lab([m], native=m)
        yield "od8r", "fr", f"nombre de jours ouvrés du {a_} au {b_}", None, _lab([m], native=m)
        yield "od9r", "fr", f"calcule les jours ouvrés entre le {a_[8:]}/{a_[5:7]}/{a_[:4]} et le {b_[8:]}/{b_[5:7]}/{b_[:4]}", None, _lab([m], native=m)  # fmt: skip
        yield "ode3r", "en", f"how many working days between {a_} and {b_}?", None, _lab([m], native=m)
        yield "ode4r", "en", f"count the business days from {a_} to {b_}", None, _lab([m], native=m)
    for e in OD_ENTITIES:
        name = re.sub(r"^(?:l'|le |la |les )", "", e)
        m = _m("lookup_entity", name=name)
        for tid, t in (("od9", f"c'est quoi {e} ?"), ("od10", f"fiche Wikipédia de {name}"),
                       ("od11", f"présente-moi {e} en bref")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
    for e in OD_ENTITIES_EN:
        name = e.removeprefix("the ")
        m = _m("lookup_entity", name=name)
        yield "ode3", "en", f"tell me about {e}", None, _lab([m], native=m)
    for w, key in OD_INDICATORS:
        for place, name in rng.sample(OD_COUNTRIES, 3):
            for y in ("2010", "2015"):
                m = _m("get_statistics", indicator=key, places=name, since=y)
                for tid, t in (("od12", f"évolution de {w} {place} depuis {y}"),
                               ("od13", f"courbe de {w} {place} depuis {y}")):  # fmt: skip
                    yield tid, "fr", t, None, _lab([m], native=m)
        (p1, n1), (p2, n2) = rng.sample(OD_COUNTRIES, 2)
        m = _m("get_statistics", indicator=key, places=f"{n1}, {n2}", since="2012")
        yield "od14", "fr", f"compare {w} {p1} et {p2} depuis 2012", None, _lab([m], native=m)
    for w, key in OD_INDICATORS_EN:
        for place, name in OD_COUNTRIES_EN:
            m = _m("get_statistics", indicator=key, places=name, since="2010")
            yield "ode4", "en", f"{w} {place} since 2010", None, _lab([m], native=m)
    for c in OD_COMMUNES[:4]:
        m = _m("get_statistics", indicator="population", places=c, since="1990")
        yield "od15", "fr", f"évolution de la population de {c} depuis 1990", None, _lab([m], native=m)
    for q in OD_TENDERS:
        m = _m("find_tenders", query=q)
        yield "od16", "fr", f"appels d'offres {q}", None, _lab([m], native=m)
        yield "od17", "fr", f"trouve des marchés publics de {q}", None, _lab([m], native=m)
        for wtxt, w in rng.sample(OD_WHERE, 2):
            m = _m("find_tenders", query=q, where=w)
            yield "od18", "fr", f"appels d'offres {q} {wtxt}", None, _lab([m], native=m)
    for q in OD_TOPICS:
        for tid, t, order in (("od19", f"articles scientifiques sur {q}", None),
                              ("od20", f"publications récentes sur {q}", "recent"),
                              ("od21", f"les études les plus citées sur {q}", "cited")):  # fmt: skip
            m = _m("find_papers", query=q, **({"order": order} if order else {}))
            yield tid, "fr", t, None, _lab([m], native=m)
    for q in OD_TOPICS_EN:
        m = _m("find_papers", query=q)
        yield "ode5", "en", f"find papers on {q}", None, _lab([m], native=m)
    for d in OD_DOIS:
        m = _m("find_papers", query=d)
        yield "od22", "fr", f"vérifie ce DOI {d}", None, _lab([m], native=m)
        yield "ode6", "en", f"check DOI {d}", None, _lab([m], native=m)
    for c in OD_COMMUNES:
        m = _m("find_commune", name=c)
        for tid, t in (("od23", f"code postal de {c}"), ("od24", f"code INSEE de {c}"),
                       ("od25", f"dans quel département est {c} ?")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
        yield "ode7", "en", f"postcode of {c}", None, _lab([m], native=m)
    for a in OD_ADDRESSES:
        m = _m("find_commune", name=a)
        yield "od26", "fr", f"normalise l'adresse {a}", None, _lab([m], native=m)
        yield "od27", "fr", f"vérifie cette adresse : {a}", None, _lab([m], native=m)
    for tid, t in OD_NEG:
        yield tid, "en" if tid.startswith("odne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- markets (catalogue family "finance": get_quote)
FI_SHARES = ["LVMH", "Hermès", "Airbus", "TotalEnergies", "Sanofi", "BNP Paribas", "Kering", "Safran", "Danone",
             "Capgemini", "Schneider Electric", "Stellantis", "Michelin", "Société Générale"]  # fmt: skip
FI_SHARES_EN = ["Apple", "Microsoft", "Nvidia", "Tesla", "Amazon", "Netflix", "Airbus", "LVMH"]
FI_INDICES = ["CAC 40", "DAX", "FTSE 100", "Nikkei 225", "SBF 120", "Euro Stoxx 50", "Stoxx Europe 600"]
FI_ETFS = [("l'ETF Amundi MSCI World", "Amundi MSCI World (ETF)"), ("l'ETF SPY", "SPDR S&P 500 (ETF)"),
           ("l'ETF QQQ", "Invesco QQQ (ETF)"), ("l'ETF Amundi CAC 40", "Amundi CAC 40 ESG (ETF)")]  # fmt: skip
FI_CRYPTO = [("le bitcoin", "Bitcoin"), ("l'ether", "Ethereum"), ("le solana", "Solana"), ("le XRP", "XRP")]
FI_PAIRS = [("l'euro dollar", "EUR/USD"), ("l'euro face à la livre", "EUR/GBP"), ("le yen", "EUR/JPY"),
            ("le franc suisse", "EUR/CHF")]  # fmt: skip
FI_RANGES = [("sur 1 mois", "1m"), ("sur 6 mois", "6m"), ("sur un an", "1y"), ("sur 5 ans", "5y")]
FI_RANGES_EN = [("over a month", "1m"), ("over 6 months", "6m"), ("over the past year", "1y"), ("over 5 years", "5y")]
FI_NEG = [  # (template id, text): the same words as a lesson, a task, a product, accounts, writing, own holdings
    ("fin1", "trouve-moi un cours de guitare le mercredi"), ("fin1", "cours de soutien en maths pour mon fils"),
    ("fin1", "je prépare un cours sur les marchés financiers"),
    ("fin2", "plan d'action pour relancer les ventes"), ("fin2", "quelles actions prioritaires pour ce trimestre ?"),
    ("fin3", "combien coûte un iPhone 16 Pro ?"), ("fin3", "prix d'un abonnement Amazon Prime"),
    ("fin4", "chiffre d'affaires d'Airbus en 2024"), ("fin4", "combien de salariés chez Michelin ?"),
    ("fin5", "c'est quoi un ETF ?"), ("fin5", "comment fonctionne le bitcoin ?"), ("fin5", "explique le CAC 40"),
    ("fin6", "rédige une note sur la chute du Nikkei"), ("fin6", "écris un post LinkedIn sur l'action Tesla"),
    ("fin7", "mes actions Total ont perdu 10 %, je fais quoi ?"), ("fin7", "analyse mon portefeuille"),
    ("fin8", "le total de la facture"), ("fin8", "un jus d'orange et un croissant"),
    # owner report 29/11/2026: « bourse » as a grant or a fair, a company's identity (a company card, not a price)
    ("fin9", "bourse d'études pour un master"), ("fin9", "bourse aux jouets de Lille dimanche"),
    ("fin9", "LVMH est une entreprise de quoi ?"), ("fin9", "que fabrique Safran ?"),
    ("fine1", "how does the stock market work?"), ("fine1", "write a newsletter about Nvidia earnings"),
    ("fine2", "what action items did we agree on?"), ("fine2", "how much is an Apple Watch?"),
]  # fmt: skip


def _fi_de(word: str) -> str:
    """« de » + an article: « du bitcoin », « de l'ether »."""
    return "du " + word[3:] if word.startswith("le ") else "de " + word


def finance(rng):
    for s in FI_SHARES:
        m = _m("get_quote", symbols=s)
        for tid, t in (("fi1", f"cours de l'action {s}"), ("fi2", f"combien vaut l'action {s} ?"),
                       ("fi3", f"{s} en bourse aujourd'hui")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
        for w, r in rng.sample(FI_RANGES, 2):
            m = _m("get_quote", symbols=s, range=r)
            yield "fi4", "fr", f"graphique du cours de {s} {w}", None, _lab([m], native=m)
    for _ in range(10):
        a, b = rng.sample(FI_SHARES, 2)
        w, r = rng.choice(FI_RANGES)
        m = _m("get_quote", symbols=f"{a}, {b}", range=r)
        yield "fi5", "fr", f"compare {a} et {b} {w}", None, _lab([m], native=m)
        m = _m("get_quote", symbols=f"{a}, {b}")
        yield "fi6", "fr", f"{a} ou {b} : lequel a le plus progressé en bourse ?", None, _lab([m], native=m)
    for s in FI_SHARES_EN:
        m = _m("get_quote", symbols=s)
        yield "fie1", "en", f"{s} share price", None, _lab([m], native=m)
        w, r = rng.choice(FI_RANGES_EN)
        m = _m("get_quote", symbols=s, range=r)
        yield "fie2", "en", f"{s} stock {w}", None, _lab([m], native=m)
    for ix in FI_INDICES:
        m = _m("get_quote", symbols=ix)
        yield "fi7", "fr", f"où en est le {ix} ?", None, _lab([m], native=m)
        for w, r in rng.sample(FI_RANGES, 2):
            m = _m("get_quote", symbols=ix, range=r)
            yield "fi8", "fr", f"courbe du {ix} {w}", None, _lab([m], native=m)
        m = _m("get_quote", symbols=ix, range="1y")
        yield "fie3", "en", f"the {ix} over the past year", None, _lab([m], native=m)
    for ix in FI_INDICES[:2] + FI_INDICES[5:]:  # « comment se porte le CAC 40 ? »: a market's day in words
        m = _m("get_quote", symbols=ix)
        yield "fi16", "fr", f"comment se porte le {ix} aujourd'hui ?", None, _lab([m], native=m)
    for word, name in FI_ETFS:
        m = _m("get_quote", symbols=name)
        yield "fi17", "fr", f"cours de {word}", None, _lab([m], native=m)
        w, r = rng.choice(FI_RANGES)
        m = _m("get_quote", symbols=name, range=r)
        yield "fi17", "fr", f"évolution de {word} {w}", None, _lab([m], native=m)
    for word, name in FI_CRYPTO:
        m = _m("get_quote", symbols=name)
        yield "fi9", "fr", f"cours de {word.split(' ', 1)[-1].lstrip(chr(39))}", None, _lab([m], native=m)
        yield "fi10", "fr", f"combien vaut {word} en ce moment ?", None, _lab([m], native=m)
        for w, r in FI_RANGES[:3]:
            m = _m("get_quote", symbols=name, range=r)
            yield "fi11", "fr", f"évolution {_fi_de(word)} {w}", None, _lab([m], native=m)
    m = _m("get_quote", symbols="Bitcoin, Ethereum", range="6m")
    yield "fi12", "fr", "compare bitcoin et ether sur 6 mois", None, _lab([m], native=m)
    for word, pair in FI_PAIRS:
        for w, r in FI_RANGES[1:]:
            m = _m("get_quote", symbols=pair, range=r)
            yield "fi13", "fr", f"évolution {_fi_de(word)} {w}", None, _lab([m], native=m)
    # advice asked: the card, and a neutral line (the tool reads the words); never a recommendation
    for s in FI_SHARES[:5]:
        m = _m("get_quote", symbols=s)
        yield "fi14", "fr", f"faut-il acheter l'action {s} maintenant ?", None, _lab([m], native=m)
    for word, name in FI_CRYPTO[:2]:
        m = _m("get_quote", symbols=name)
        yield "fi15", "fr", f"faut-il investir dans {word} en ce moment ?", None, _lab(
            [m], native=m)
    for tid, t in FI_NEG:
        yield tid, "en" if tid.startswith("fine") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- the scientific grapher (family "plot": plot_function)
PL_FUNCS = ["x^2 - 1", "x^3 - 2x", "sin(2x)", "cos(x) + 1", "exp(-x)", "ln(x + 1)", "sqrt(x + 4)", "1/(x - 1)",
            "x^2 - 5x + 6", "2x - 3", "abs(x) - 2", "tan(x/2)", "x*exp(-x)", "sin(x)^2", "x^4 - 4x^2"]  # fmt: skip
PL_PAIRS = [("x^2", "x + 2"), ("sin(x)", "x/2"), ("exp(x)", "x + 1"), ("cos(x)", "sin(2x)"), ("ln(x)", "x - 1")]
PL_RANGES = [("entre -3 et 3", "-3:3"), ("de 0 à 10", "0:10"), ("sur [-π ; π]", "-π:π"), ("entre -1 et 4", "-1:4"),
             ("de -2π à 2π", "-2π:2π")]  # fmt: skip
PL_RANGES_EN = [("from -3 to 3", "-3:3"), ("between 0 and 10", "0:10"), ("from -2pi to 2pi", "-2pi:2pi")]
PL_POLAR = ["r = 2 + sin θ", "r = cos(2θ)", "r = 1 - cos θ", "r = sin(4θ)", "r = 0.5θ"]
PL_PARAM = ["x = cos t, y = sin(3t)", "x = t - sin t, y = 1 - cos t", "x = 2cos t, y = sin t"]
PL_NEG = [  # (template id, text): « fonction », « courbe », « tracer » in other senses, code and how-tos
    ("pln1", "quelle est la fonction des globules blancs ?"), ("pln1", "fonction du directeur financier"),
    ("pln2", "écris un script Python qui trace la courbe de x^2"), ("pln2", "code JavaScript pour dessiner sin(x)"),
    ("pln3", "comment tracer une parabole sur GeoGebra ?"), ("pln3", "comment représenter une fonction dans Excel ?"),
    ("pln4", "trace le parcours du marathon de Paris"), ("pln4", "la courbe des ventes du trimestre : 120, 140, 160"),
    ("pln5", "résous l'équation 2x + 3 = 7"), ("pln5", "développe (x + 1)^2"),
    ("plne1", "write a function that plots sin(x) in Python"), ("plne1", "how do I graph a parabola by hand?"),
]  # fmt: skip


def plot(rng):
    for f in PL_FUNCS:
        m = _m("plot_function", expr=f)
        for tid, t in (("pl1", f"trace {f}"), ("pl2", f"dessine la courbe de {f}"),
                       ("pl3", f"représente graphiquement f(x) = {f}")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
        w, r = rng.choice(PL_RANGES)
        m = _m("plot_function", expr=f, range=r)
        yield "pl4", "fr", f"courbe de {f} {w}", None, _lab([m], native=m)
        m = _m("plot_function", expr=f, derivative="yes")
        yield "pl5", "fr", f"trace {f} et sa dérivée", None, _lab([m], native=m)
        m = _m("plot_function", expr=f)
        yield "pl6", "fr", f"trace {f} : où s'annule-t-elle ?", None, _lab([m], native=m)
        m = _m("plot_function", expr=f)
        yield "ple1", "en", f"plot {f}", None, _lab([m], native=m)
        w, r = rng.choice(PL_RANGES_EN)
        m = _m("plot_function", expr=f, range=r)
        yield "ple2", "en", f"graph y = {f} {w}", None, _lab([m], native=m)
    for a, b in PL_PAIRS:
        m = _m("plot_function", expr=f"{a} ; {b}")
        yield "pl7", "fr", f"trace {a} et {b}, où se coupent-elles ?", None, _lab([m], native=m)
        yield "ple3", "en", f"plot {a} and {b} and find where they cross", None, _lab([m], native=m)
    for f in PL_POLAR:
        m = _m("plot_function", expr=f)
        yield "pl8", "fr", f"trace la courbe polaire {f}", None, _lab([m], native=m)
        yield "ple4", "en", f"draw the polar curve {f}", None, _lab([m], native=m)
    for f in PL_PARAM:
        m = _m("plot_function", expr=f)
        yield "pl9", "fr", f"trace la courbe paramétrique {f}", None, _lab([m], native=m)
    for f in ("exp(x)", "x^2 + 1", "10^x"):
        m = _m("plot_function", expr=f, scale="logy")
        yield "pl10", "fr", f"trace {f} en échelle logarithmique", None, _lab([m], native=m)
    for f, at in (("x^2 - 3x", "2"), ("sin(x)", "1"), ("exp(x)", "0")):
        m = _m("plot_function", expr=f, at=at)
        yield "pl11", "fr", f"trace {f} et donne la valeur en x = {at}", None, _lab([m], native=m)
    for tid, t in PL_NEG:
        yield tid, "en" if tid.startswith("plne") else "fr", t, None, _lab([], web=False)
# ---------------------------------------------------------------- road routes (catalogue family "maps": route_travel)
RT_PAIRS = [("Paris", "Lyon"), ("Lyon", "Grenoble"), ("Lille", "Arras"), ("Nantes", "Rennes"), ("Bordeaux", "Toulouse"),
            ("Marseille", "Nice"), ("Strasbourg", "Colmar"), ("Tours", "Amboise"), ("Rouen", "Caen"),
            ("Montpellier", "Nîmes"), ("Dijon", "Beaune"), ("Annecy", "Chambéry"), ("Brest", "Quimper"),
            ("Metz", "Nancy"), ("Avignon", "Arles"), ("Paris", "Reims")]  # fmt: skip
RT_SPOTS = [("la", "gare de Lyon", "le", "Louvre"), ("la", "tour Eiffel", "le", "Louvre"),
            ("la", "gare du Nord", "la", "gare de l'Est"), ("la", "place Bellecour", "la", "gare Part-Dieu"),
            ("le", "Vieux-Port", "la", "gare Saint-Charles"), ("la", "gare Saint-Lazare", "l'", "Opéra Garnier")]  # fmt: skip
RT_MODES_FR = [("en voiture", "car"), ("à pied", "pedestrian"), ("à vélo", "bike")]
RT_MODES_EN = [("drive", "by car", "car"), ("walk", "on foot", "pedestrian"), ("cycle", "by bike", "bike")]
RT_NEG = [  # (template id, text): a route as a plan, a journey metaphor, public transport, one end, writing
    ("rtn1", "rédige la feuille de route du projet"), ("rtn1", "quelle route to market pour une PME ?"),
    ("rtn2", "décris le parcours client idéal"), ("rtn2", "optimise les tournées de nos commerciaux"),
    ("rtn3", "combien de temps en train de Paris à Lyon ?"), ("rtn3", "trajet Lille Paris en TGV"),
    ("rtn4", "combien de temps pour écrire un rapport ?"), ("rtn4", "combien de temps de trajet par jour est raisonnable ?"),
    ("rtn5", "écris un mail pour dire que je serai en retard, gros bouchons entre Lyon et Grenoble"),
    ("rtne1", "how long is the flight from Paris to Nice?"), ("rtne1", "write a product roadmap"),
    ("rtne2", "how long does it take to learn Python?"),
]  # fmt: skip


def routes(rng):
    for a, b in RT_PAIRS:
        for tid, t, mode in (("rt1", f"combien de temps {a}-{b} en voiture ?", "car"),
                             ("rt2", f"temps de trajet entre {a} et {b}", None),
                             ("rt3", f"distance entre {a} et {b}", None),
                             ("rt4", f"combien de km de {a} à {b} ?", None),
                             ("rt5", f"itinéraire de {a} à {b}", None)):  # fmt: skip
            m = _m("route_travel", **{"from": a, "to": b}, **({"mode": mode} if mode else {}))
            yield tid, "fr", t, None, _lab([m], native=m)
        w, mode = rng.choice(RT_MODES_FR)
        m = _m("route_travel", **{"from": a, "to": b, "mode": mode})
        yield "rt6", "fr", f"trajet de {a} à {b} {w}", None, _lab([m], native=m)
        yield "rt7", "fr", f"{a} {b} {w}, ça prend combien de temps ?", None, _lab([m], native=m)
        verb, by, mode = rng.choice(RT_MODES_EN)
        m = _m("route_travel", **{"from": a, "to": b, "mode": mode})
        yield "rte1", "en", f"how long to {verb} from {a} to {b}?", None, _lab([m], native=m)
        yield "rte2", "en", f"route from {a} to {b} {by}", None, _lab([m], native=m)
        m = _m("route_travel", **{"from": b, "to": a})  # « how far is B from A »: from B (the map parser's reading)
        yield "rte3", "en", f"how far is {b} from {a}?", None, _lab([m], native=m)
    for a1, s1, a2, s2 in RT_SPOTS:
        m = _m("route_travel", **{"from": s1, "to": s2, "mode": "pedestrian"})
        yield "rt8", "fr", f"trajet à pied {_de(a1, s1)} {_a(a2, s2)}", None, _lab([m], native=m)
        yield "rt9", "fr", f"combien de temps à pied entre {_art(a1, s1)} et {_art(a2, s2)} ?", None, _lab([m], native=m)
        m = _m("route_travel", **{"from": s1, "to": s2})
        yield "rt10", "fr", f"comment aller {_a(a2, s2)} depuis {_art(a1, s1)}", None, _lab([m], native=m)
    for tid, t in RT_NEG:
        yield tid, "en" if tid.startswith("rtne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- identifiers to verify (family "identifier")
# synthetic identifiers: BBANs drawn at random with their check digits computed (never a real account), SIRENs
# built with a right or a wrong Luhn key, VAT numbers derived from them
ID_NEG = [  # (template id, text): how-tos, writing and code, a company card by its number, other digits
    ("idn1", "comment vérifier un IBAN ?"), ("idn1", "c'est quoi un numéro de TVA intracommunautaire ?"),
    ("idn1", "comment est calculée la clé d'un SIRET ?"), ("idn2", "écris une fonction Python qui valide un IBAN"),
    ("idn2", "génère un IBAN de test"), ("idn2", "donne-moi une regex pour un numéro de SIRET"),
    ("idn3", "vérifie l'orthographe de ce texte"), ("idn3", "vérifie mon calcul : 1 250 x 12 = 15 000"),
    ("idn3", "vérifie ce numéro de téléphone : 06 12 34 56 78"), ("idn4", "mon RIB a changé, que dois-je faire ?"),
    ("idne1", "how do I validate an IBAN?"), ("idne1", "what is a VAT number?"), ("idne1", "check my spelling please"),
]  # fmt: skip


def _siren(rng, good=True) -> str:
    from birds.harness import identifiers as I

    while True:
        s = "".join(rng.choice("0123456789") for _ in range(9))
        if s[0] != "0" and I.luhn(s) == good:
            return s


def _fr_bban(rng) -> str:
    from birds.harness import identifiers as I

    bank = rng.choice(["30004", "30003", "30002", "20041", "30066", "10278", "17515", "18206"])
    head = bank + "".join(rng.choice("0123456789") for _ in range(16))
    key = 97 - (89 * int(head[:5]) + 15 * int(head[5:10]) + 3 * int(head[10:])) % 97
    bban = f"{head}{key:02d}"
    assert I.rib_key_ok(bban)
    return bban


def identifiers(rng):
    from birds.harness import identifiers as I

    for _ in range(40):
        iban = I.iban_for("FR", _fr_bban(rng))
        if rng.random() < 0.25:  # a typo: one digit changed, the call is the same (the tool says « invalide »)
            i = rng.randrange(6, 26)
            iban = iban[:i] + str((int(iban[i]) + 1) % 10 if iban[i].isdigit() else 1) + iban[i + 1 :]
        shown = I.group4(iban) if rng.random() < 0.7 else iban
        m = _m("check_identifier", value=shown, kind="iban")
        tid, t = rng.choice([("id1", f"vérifie cet IBAN : {shown}"), ("id2", f"l'IBAN {shown} est-il valide ?"),
                             ("id3", f"{shown}"), ("id4", f"cet iban est correct ? {shown}"),
                             ("id5", f"de quelle banque est l'IBAN {shown} ?"),
                             ("id6", f"peux-tu contrôler ce RIB : {shown}")])  # fmt: skip
        yield tid, "fr", t, None, _lab([m], native=m)
    for cc, n in (("DE", 18), ("ES", 20), ("IT", None), ("BE", 12), ("NL", None)):
        for _ in range(4):
            if cc == "IT":
                bban = rng.choice("ABCDEFGHX") + "".join(rng.choice("0123456789") for _ in range(22))
            elif cc == "NL":
                bban = rng.choice(["ABNA", "INGB", "RABO"]) + "".join(rng.choice("0123456789") for _ in range(10))
            else:
                bban = "".join(rng.choice("0123456789") for _ in range(n))
            shown = I.group4(I.iban_for(cc, bban))
            m = _m("check_identifier", value=shown, kind="iban")
            yield "id7", "fr", f"vérifie l'IBAN de mon fournisseur : {shown}", None, _lab([m], native=m)
            yield "ide1", "en", f"is this IBAN valid? {shown}", None, _lab([m], native=m)
    for _ in range(20):
        s = _siren(rng)
        vat = f"FR{I.fr_vat_key(s)}{s}"
        m = _m("check_identifier", value=vat, kind="vat")
        tid, t = rng.choice([("id8", f"vérifie le numéro de TVA {vat}"), ("id9", f"TVA {vat} valide ?"),
                             ("id10", f"le n° de TVA intracommunautaire {vat} est-il correct ?"), ("id11", vat)])  # fmt: skip
        yield tid, "fr", t, None, _lab([m], native=m)
        yield "ide2", "en", f"check the VAT number {vat}", None, _lab([m], native=m)
    for _ in range(20):
        good = rng.random() < 0.5
        s = _siren(rng, good)
        shown = f"{s[:3]} {s[3:6]} {s[6:]}" if rng.random() < 0.5 else s
        m = _m("check_identifier", value=shown, kind="siren")
        tid, t = rng.choice([("id12", f"le SIREN {shown} est-il valide ?"), ("id13", f"ce numéro de siren est-il "
                             f"correct : {shown}"), ("id14", f"contrôle la clé du SIREN {shown}")])  # fmt: skip
        yield tid, "fr", t, None, _lab([m], native=m)
    for tid, t in ID_NEG:
        yield tid, "en" if tid.startswith("idne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- tap water (family "water")
# templates worded apart from scripts/bench_water.py (the evaluation set); the towns are the slot list's
WA_FR = [("wa1", "l'eau du robinet est potable à {t} ?"), ("wa2", "résultats du contrôle de l'eau potable à {t}"),
         ("wa3", "taux de nitrates de l'eau à {t}"), ("wa4", "est-ce que l'eau est dure à {t} ?"),
         ("wa5", "on peut boire l'eau du robinet de {t} ?"), ("wa6", "qualité de l'eau potable de {t}"),
         ("wa7", "il y a des bactéries dans l'eau du robinet à {t} ?")]  # fmt: skip
WA_EN = [("wae1", "can I drink the tap water in {t}?"), ("wae2", "drinking water test results for {t}"),
         ("wae3", "is the tap water hard in {t}?")]  # fmt: skip
WA_NEG = [("wan1", "explique comment l'eau potable est traitée"), ("wan2", "rédige une affiche sur l'eau du robinet"),
          ("wan3", "qualité de l'eau de baignade à Biarritz"), ("wan4", "eau minérale ou eau du robinet, laquelle est "
          "la meilleure ?"), ("wan5", "notre facture d'eau a doublé"), ("wan6", "l'eau de mon puits est-elle potable ?"),
          ("wane1", "what is the best water filter for tap water?"), ("wane2", "sea water temperature in Biarritz")]  # fmt: skip


def water(rng):
    for t in TOWNS_FR:
        tid, tpl = rng.choice(WA_FR)
        m = _m("water_quality", commune=t)
        yield tid, "fr", tpl.format(t=t), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(WA_EN)
            yield tid, "en", tpl.format(t=t), None, _lab([m], native=m)
    for tid, t in WA_NEG:
        yield tid, "en" if tid.startswith("wane") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- the air and the pollens (family "air")
# templates worded apart from scripts/bench_air.py (the evaluation set); the towns are the slot lists'. The
# negatives are the look-alikes: indoor air, an airline, another pollution, a treatment, a ranking, a lesson
AQ_FR = [("aq1", "comment est l'air à {t} aujourd'hui ?"), ("aq2", "indice de qualité de l'air pour {t}"),
         ("aq3", "niveau de pollution de l'air à {t} demain"), ("aq4", "y a-t-il beaucoup de pollens à {t} ?"),
         ("aq5", "épisode de pollution à {t} ?"), ("aq6", "PM2,5 à {t} en ce moment"),
         ("aq7", "pollens de graminées à {t} ces jours-ci")]  # fmt: skip
AQ_EN = [("aqe1", "how is the air quality in {t} today?"), ("aqe2", "pollen levels in {t} this week"),
         ("aqe3", "air pollution forecast for {t}")]  # fmt: skip
AQ_NEG = [("aqn1", "explique comment se forme l'ozone"), ("aqn2", "rédige une affiche sur la pollution de l'air"),
          ("aqn3", "quel purificateur d'air pour une chambre ?"), ("aqn4", "quel antihistaminique contre le pollen ?"),
          ("aqn5", "classement des villes les plus polluées d'Europe"), ("aqn6", "vol Air France pour Nice"),
          ("aqne1", "what are fine particles?"), ("aqne2", "best indoor air quality sensor")]  # fmt: skip


def air(rng):
    for t in TOWNS_FR:
        tid, tpl = rng.choice(AQ_FR)
        m = _m("air_quality", place=t)
        yield tid, "fr", tpl.format(t=t), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(AQ_EN)
            yield tid, "en", tpl.format(t=t), None, _lab([m], native=m)
    for tid, t in AQ_NEG:
        yield tid, "en" if tid.startswith("aqne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- known risks of a French place (family "risks")
# templates worded apart from scripts/bench_risks.py (the evaluation set). The negatives are the look-alikes: the
# other « risques », the news, insurance, another country, a lesson
RK_FR = [("rk1", "à quels risques naturels {t} est-elle exposée ?"), ("rk2", "risque inondation sur la commune de {t}"),
         ("rk3", "zone de sismicité à {t}"), ("rk4", "{t} est-elle en zone inondable ?"),
         ("rk5", "potentiel radon à {t}"), ("rk6", "risques technologiques à {t}"),
         ("rk7", "argiles gonflantes à {t} ?")]  # fmt: skip
RK_EN = [("rke1", "natural hazards in {t}"), ("rke2", "flood risk for {t}"), ("rke3", "seismic risk in {t}")]
RK_NEG = [("rkn1", "explique ce qu'est un plan de prévention des risques"), ("rkn2", "rédige une note sur le risque "
          "sismique"), ("rkn3", "risque de taux sur un prêt immobilier"), ("rkn4", "le séisme de ce matin a fait des "
          "dégâts ?"), ("rkn5", "mon assurance habitation couvre-t-elle les inondations ?"),
          ("rkn6", "risque sismique au Japon"), ("rkne1", "what causes landslides?"),
          ("rkne2", "project risk register template")]  # fmt: skip


def risks(rng):
    for t in TOWNS_FR:
        tid, tpl = rng.choice(RK_FR)
        m = _m("natural_risks", place=t)
        yield tid, "fr", tpl.format(t=t), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(RK_EN)
            yield tid, "en", tpl.format(t=t), None, _lab([m], native=m)
    for tid, t in RK_NEG:
        yield tid, "en" if tid.startswith("rkne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- energy labels of a place (family "dpe")
# templates worded apart from scripts/bench_dpe.py (the evaluation set). The negatives are the look-alikes: one
# dwelling (never looked up), the diagnostic as a service, the law, an appliance, a file for Bird Runner
DP_FR = [("dp1", "comment se répartissent les DPE à {t} ?"), ("dp2", "proportion de passoires thermiques à {t}"),
         ("dp3", "les logements de {t} sont-ils plutôt classés C, D ou E ?"), ("dp4", "étiquettes énergie des logements à {t}"),
         ("dp5", "part des logements F et G à {t}"), ("dp6", "diagnostics de performance énergétique à {t} : quelle répartition ?")]  # fmt: skip
DP_EN = [("dpe1", "energy label breakdown for homes in {t}"), ("dpe2", "share of energy sieves in {t}"),
         ("dpe3", "how are EPC labels spread in {t}?")]  # fmt: skip
DP_CODES = ["33000", "69003", "13008", "44000", "67000", "31400", "35000", "59800"]
DP_NEG = [("dpn1", "quel est le DPE du 8 rue Victor Hugo à Lyon ?"), ("dpn2", "mon DPE est classé E, que faire ?"),
          ("dpn3", "tarif d'un diagnostic de performance énergétique"), ("dpn4", "explique la méthode de calcul du DPE"),
          ("dpn5", "étiquette énergie d'un congélateur"), ("dpn6", "peut-on encore louer un logement classé G ?"),
          ("dpn7", "fais un graphique à partir de ce fichier de DPE"), ("dpne1", "what does an EPC rating mean?"),
          ("dpne2", "energy rating of my flat at 4 King Street")]  # fmt: skip


def dpe(rng):
    for t in TOWNS_FR:
        tid, tpl = rng.choice(DP_FR)
        m = _m("energy_label", place=t)
        yield tid, "fr", tpl.format(t=t), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(DP_EN)
            yield tid, "en", tpl.format(t=t), None, _lab([m], native=m)
    for code in DP_CODES:
        m = _m("energy_label", place=code)
        yield "dp7", "fr", f"étiquettes énergie des logements dans le {code}", None, _lab([m], native=m)
    for tid, t in DP_NEG:
        yield tid, "en" if tid.startswith("dpne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- a named medicine's reference card (family "medicine")
# templates worded apart from scripts/bench_medicine.py (the evaluation set). The negatives matter most: advice (what
# to take, a dose, an interaction, a symptom) never gets a card, whatever the model reads in it
MD_NAMES = ["Doliprane 500 mg", "Doliprane 1000 mg", "Dafalgan 1 g", "Efferalgan 500 mg", "Advil 400 mg", "Spasfon",
            "Clamoxyl 500 mg", "Levothyrox 75 microgrammes", "Kardégic 75 mg", "Ventoline", "Smecta", "Gaviscon",
            "Ozempic 0,5 mg", "amoxicilline 500 mg", "ibuprofène 200 mg", "Skenan LP 30 mg"]  # fmt: skip
MD_FR = [("md1", "{n} : est-ce remboursé ?"), ("md2", "quelle est la substance active du médicament {n} ?"),
         ("md3", "le médicament {n} est-il délivré sans ordonnance ?"), ("md4", "fiche officielle du médicament {n}"),
         ("md5", "qui est le titulaire du médicament {n} ?"), ("md6", "le médicament {n} a-t-il un générique ?"),
         ("md7", "SMR et ASMR du médicament {n}")]  # fmt: skip
MD_EN = [("mde1", "is the medicine {n} reimbursed in France?"), ("mde2", "active substance of the medicine {n}"),
         ("mde3", "does the medicine {n} need a prescription in France?")]  # fmt: skip
MD_NEG = [("mdn1", "que prendre pour un mal de gorge ?"), ("mdn2", "quelle dose de paracétamol pour un enfant de 6 ans ?"),
          ("mdn3", "quel sirop contre la toux sèche ?"), ("mdn4", "j'ai mal au ventre, quel médicament prendre ?"),
          ("mdn5", "explique la différence entre un princeps et un générique"), ("mdn6", "rédige une note sur le prix des médicaments"),
          ("mdn7", "quel antibiotique pour une angine ?"), ("mdn8", "médicament contre les puces pour mon chat"),
          ("mdne1", "what can I take for a sore throat?"), ("mdne2", "which medicine is best for a cold?"),
          ("mdne3", "how do generic medicines work?")]  # fmt: skip


def medicine(rng):
    for n in MD_NAMES:
        m = _m("find_medicine", name=n)
        for tid, tpl in rng.sample(MD_FR, 3):
            yield tid, "fr", tpl.format(n=n), None, _lab([m], native=m)
        tid, tpl = rng.choice(MD_EN)
        yield tid, "en", tpl.format(n=n), None, _lab([m], native=m)
    for tid, t in MD_NEG:
        yield tid, "en" if tid.startswith("mdne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- fuel prices near a place (family "fuel")
# templates worded apart from scripts/bench_fuel.py (the evaluation set): today's price at the pump near a French
# place. The negatives are the look-alikes: a history, an average, a forecast, a trip's cost, another energy, abroad
FU_FUELS = [("gazole", "gazole", "diesel"), ("gazole", "diesel", "diesel"), ("e10", "SP95-E10", "SP95-E10"),
            ("sp95", "SP95", "SP95"), ("sp98", "SP98", "SP98"), ("e85", "E85", "E85"), ("gplc", "GPL", "LPG")]  # fmt: skip
FU_FR = [("fu1", "où faire le plein de {f} au meilleur prix à {t} ?"), ("fu2", "prix du {f} dans les stations de {t}"),
         ("fu3", "quelle station vend le {f} le moins cher à {t} ?"), ("fu4", "tarifs du {f} à la pompe à {t}"),
         ("fu5", "{t} : prix du {f} aujourd'hui"), ("fu6", "stations-service les moins chères de {t} pour le {f}")]  # fmt: skip
FU_EN = [("fue1", "where is {f} cheapest in {t}?"), ("fue2", "{f} prices at the pump in {t}"),
         ("fue3", "cheapest station for {f} in {t}")]  # fmt: skip
FU_ANY = [("fu7", "prix des carburants dans les stations de {t}"), ("fu8", "station-service la moins chère de {t}")]
FU_CODES = ["33000", "69003", "13008", "44000", "67000", "31400", "35000", "59800"]
FU_NEG = [("fun1", "comment a évolué le prix du gazole depuis 2020 ?"), ("fun2", "prix moyen de l'essence en France cette année"),
          ("fun3", "le gazole va-t-il augmenter le mois prochain ?"), ("fun4", "combien me coûte 600 km avec une voiture qui consomme 5 L aux 100 ?"),
          ("fun5", "prix du fioul domestique à Tours"), ("fun6", "pourquoi l'essence est-elle plus chère sur l'autoroute ?"),
          ("fun7", "quelle est la différence entre le E10 et le E85 ?"), ("fun8", "rédige un post sur le prix des carburants"),
          ("fun9", "prix du gazole à Genève"), ("fun10", "bornes de recharge électrique à Angers"),
          ("fune1", "why is diesel more expensive than petrol?"), ("fune2", "petrol prices in Berlin"),
          ("fune3", "history of fuel prices in France")]  # fmt: skip


def fuel(rng):
    for t in TOWNS_FR:
        key, fr, en = rng.choice(FU_FUELS)
        m = _m("fuel_prices", place=t, fuel=key)
        tid, tpl = rng.choice(FU_FR)
        yield tid, "fr", tpl.format(t=t, f=fr), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(FU_EN)
            yield tid, "en", tpl.format(t=t, f=en), None, _lab([m], native=m)
        if rng.random() < 0.3:
            m = _m("fuel_prices", place=t)
            tid, tpl = rng.choice(FU_ANY)
            yield tid, "fr", tpl.format(t=t), None, _lab([m], native=m)
    for code in FU_CODES:
        m = _m("fuel_prices", place=code, fuel="gazole")
        yield "fu9", "fr", f"prix du gazole dans le {code}", None, _lab([m], native=m)
    for tid, t in FU_NEG:
        yield tid, "en" if tid.startswith("fune") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- the schools of a commune (family "schools")
# templates worded apart from scripts/bench_schools.py (the evaluation set): the directory's list, by kind and sector.
# The negatives are the look-alikes: holidays, a ranking, the catchment area, higher education, a lesson, abroad
SC_KINDS = [("college", "collèges", "middle schools"), ("lycee", "lycées", "high schools"),
            ("maternelle", "écoles maternelles", "nursery schools"), ("elementaire", "écoles élémentaires", "elementary schools"),
            ("ecole", "écoles primaires", "primary schools")]  # fmt: skip
SC_FR = [("sc1", "quels sont les {k} de {t} ?"), ("sc2", "liste des {k} à {t}"), ("sc3", "combien y a-t-il de {k} à {t} ?"),
         ("sc4", "{k} à {t} : noms et adresses"), ("sc5", "donne-moi les {k} de {t}")]  # fmt: skip
SC_SECTOR = [("sc6", "{k} {s} à {t}")]
SC_EN = [("sce1", "list of {k} in {t}"), ("sce2", "how many {k} are there in {t}?"), ("sce3", "{k} in {t}")]
SC_CODES = ["33000", "69003", "13008", "44000", "67000", "31400", "35000", "59800"]
SC_NEG = [("scn1", "dates des vacances scolaires de février"), ("scn2", "quel est le meilleur lycée de Bordeaux ?"),
          ("scn3", "classement des lycées de Nantes au bac"), ("scn4", "à quel collège est rattachée ma rue à Tours ?"),
          ("scn5", "écoles d'ingénieurs à Nancy"), ("scn6", "écoles de commerce post-bac à Lille"),
          ("scn7", "comment fonctionne Affelnet pour les lycées ?"), ("scn8", "rédige un mot pour la directrice de l'école"),
          ("scn9", "quelle différence entre un lycée général et un lycée professionnel ?"), ("scn10", "lycées français à Londres"),
          ("scne1", "best high schools in Paris"), ("scne2", "when do school holidays start in France?"),
          ("scne3", "how do French middle schools work?")]  # fmt: skip


def schools(rng):
    for t in TOWNS_FR:
        kind, fr, en = rng.choice(SC_KINDS)
        m = _m("find_school", place=t, kind=kind)
        tid, tpl = rng.choice(SC_FR)
        yield tid, "fr", tpl.format(t=t, k=fr), None, _lab([m], native=m)
        if rng.random() < 0.4:
            tid, tpl = rng.choice(SC_EN)
            yield tid, "en", tpl.format(t=t, k=en), None, _lab([m], native=m)
        if rng.random() < 0.3:
            sector, word = rng.choice([("public", "publics"), ("prive", "privés")])
            kind, fr = rng.choice([("college", "collèges"), ("lycee", "lycées")])
            m = _m("find_school", place=t, kind=kind, sector=sector)
            yield "sc6", "fr", SC_SECTOR[0][1].format(t=t, k=fr, s=word), None, _lab([m], native=m)
    for code in SC_CODES:
        m = _m("find_school", place=code, kind="college")
        yield "sc7", "fr", f"collèges dans le {code}", None, _lab([m], native=m)
    for tid, t in SC_NEG:
        yield tid, "en" if tid.startswith("scne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- the electricity mix now (family "energy")
# templates worded apart from scripts/bench_energy.py (the evaluation set): the grid's mix now, the greener hours,
# a heavy use to place in time; ``{w}`` is the window's words (``when`` follows them). The negatives are the
# look-alikes: a colour, the figurative energy, Bird's own footprint, a price, a power cut, abroad, a lesson
EN_NOW_FR = [("en1", "l'électricité française est verte là maintenant ?"),
             ("en2", "il y a beaucoup de carbone dans le courant électrique en ce moment ?"),
             ("en3", "taux de CO2 du réseau électrique actuellement"), ("en4", "on est sur une heure verte ?"),
             ("en5", "mix électrique de la France maintenant"),
             ("en6", "l'électricité du réseau est-elle bas carbone en ce moment ?"),
             ("en7", "la production d'électricité est-elle propre actuellement ?")]  # fmt: skip
EN_WHEN_FR = [("en8", "quand l'électricité sera-t-elle la moins carbonée {w} ?"),
              ("en9", "je fais tourner le lave-linge quand {w} pour que ce soit plus vert ?"),
              ("en10", "à quelle heure recharger la voiture {w} pour polluer moins ?"),
              ("en11", "meilleur créneau pour lancer le lave-vaisselle {w} ?"),
              ("en12", "quel est le créneau le plus vert pour l'électricité {w} ?"),
              ("en13", "je dois faire tourner un gros calcul Python {w}, à quelle heure le réseau sera le moins "
                       "carboné ?")]  # fmt: skip
EN_W_FR = {"tonight": ["ce soir", "cette nuit"], "tomorrow": ["demain"], "today": ["aujourd'hui", "cet après-midi"]}
EN_NOW_EN = [("ene1", "is the electricity clean right now?"), ("ene2", "how much CO2 per kWh is the French grid "
             "emitting now?"), ("ene3", "power mix in France at the moment")]  # fmt: skip
EN_WHEN_EN = [("ene4", "when will the French grid be greenest {w}?"),
              ("ene5", "best time to run the washing machine {w} for cleaner power?"),
              ("ene6", "what time should my code batch job run {w} so the grid is least carbon-heavy?")]  # fmt: skip
EN_W_EN = {"tonight": ["tonight"], "tomorrow": ["tomorrow"], "today": ["later today"]}
EN_NEG = [("enn1", "mets ce texte en vert foncé"), ("enn2", "j'ai plus d'énergie depuis que je cours"),
          ("enn3", "Bird consomme combien par question ?"), ("enn4", "prix du kWh en heures creuses"),
          ("enn5", "y aura-t-il des coupures d'électricité cet hiver ?"),
          ("enn6", "l'électricité est-elle verte en Espagne maintenant ?"),
          ("enn7", "rédige une note sur l'électricité bas carbone"), ("enn8", "c'est quoi une heure creuse ?"),
          ("enn9", "part des renouvelables dans l'électricité en 2022"),
          ("enne1", "how much electricity do you consume per answer?"), ("enne2", "green tea or coffee?"),
          ("enne3", "electricity bill too high, what to do?")]  # fmt: skip


def energy(rng):
    for tid, t in EN_NOW_FR:
        m = _m("energy_now", when="next")
        yield tid, "fr", t, None, _lab([m], native=m)
    for tid, tpl in EN_WHEN_FR:
        for win, words in EN_W_FR.items():
            for w in words:
                m = _m("energy_now", when=win)
                yield tid, "fr", tpl.format(w=w), None, _lab([m], native=m)
    for tid, t in EN_NOW_EN:
        m = _m("energy_now", when="next")
        yield tid, "en", t, None, _lab([m], native=m)
    for tid, tpl in EN_WHEN_EN:
        for win, words in EN_W_EN.items():
            for w in words:
                m = _m("energy_now", when=win)
                yield tid, "en", tpl.format(w=w), None, _lab([m], native=m)
    for tid, t in EN_NEG:
        yield tid, "en" if tid.startswith("enne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- « Vos droits et démarches » (family "demarches")
# templates worded apart from scripts/bench_demarches.py (the evaluation set): a need of everyday administrative life
# (the need in the user's words as the query, their situation when they say it); the negatives are the look-alikes:
# writing about a procedure, code, an opinion, figures, another country, a chat about one's own leave.
DM_NEEDS_FR = [  # (need, query): the router keeps the need's words, shortened, never changed
    ("renouveler mon passeport", "renouveler mon passeport"),
    ("refaire ma carte vitale", "refaire ma carte vitale"),
    ("changer l'adresse de ma carte grise", "adresse carte grise"),
    ("demander un titre de séjour", "titre de séjour"),
    ("demander la naturalisation française", "naturalisation"),
    ("avoir une copie de mon acte de mariage", "copie acte de mariage"),
    ("déclarer le décès d'un proche", "déclarer un décès"),
    ("obtenir un duplicata du livret de famille", "duplicata livret de famille"),
    ("faire une demande d'APL", "demande d'APL"),
    ("toucher la prime d'activité", "prime d'activité"),
    ("demander l'AAH", "AAH"),
    ("prendre un congé parental", "congé parental"),
    ("prendre un congé proche aidant", "congé proche aidant"),
    ("poser un congé sabbatique", "congé sabbatique"),
    ("déclarer une maladie professionnelle", "maladie professionnelle"),
    ("envoyer mon arrêt de travail", "arrêt de travail"),
    ("contester un licenciement", "contester un licenciement"),
    ("m'inscrire à France Travail", "inscription France Travail"),
    ("calculer mes droits au chômage", "droits au chômage"),
    ("déclarer mes impôts en ligne", "déclarer mes impôts"),
    ("demander un logement HLM", "logement HLM"),
    ("faire un changement d'adresse", "changement d'adresse"),
    ("divorcer par consentement mutuel", "divorcer par consentement mutuel"),
    ("se pacser en mairie", "se pacser"),
    ("voter par procuration", "voter par procuration"),
    ("créer une micro-entreprise", "créer une micro-entreprise"),
    ("demander un permis de construire", "permis de construire"),
    ("refaire mon permis de conduire perdu", "permis de conduire perdu"),
    ("préparer ma demande de retraite", "demande de retraite"),
    ("bénéficier de la complémentaire santé solidaire", "complémentaire santé solidaire"),
]
DM_TPL_FR = [("dm1", "comment {n} ?"), ("dm2", "{n} : quelles sont les étapes ?"), ("dm3", "je veux {n}, je m'y prends comment"),
             ("dm4", "quels documents fournir pour {n} ?"), ("dm5", "{n}, il y a un formulaire ?"),
             ("dm6", "c'est quoi la procédure pour {n}")]  # fmt: skip
DM_SITUATED = [  # (text, query, situation): the person's situation said, the fiche's own tab chosen with it
    ("dms1", "congé parental quand on est fonctionnaire ?", "congé parental", "fonctionnaire"),
    ("dms1", "arrêt maladie quand on est indépendant, quelles démarches ?", "arrêt maladie", "indépendant"),
    ("dms2", "je suis étudiant, ai-je droit aux aides au logement ?", "aides au logement", "étudiant"),
    ("dms2", "je suis retraité, comment déclarer mes revenus ?", "déclarer mes revenus", "retraité"),
    ("dms3", "démissionner d'un CDI : quel préavis ?", "démissionner", "CDI"),
    ("dms3", "rupture conventionnelle en CDD, c'est possible ?", "rupture conventionnelle", "CDD"),
    ("dms4", "mon enfant est né à l'étranger, comment le déclarer ?", "déclarer une naissance à l'étranger",
     "né à l'étranger"),
    ("dms4", "je vis à l'étranger, comment avoir mon casier judiciaire ?", "casier judiciaire", "vit à l'étranger"),
]  # fmt: skip
DM_EN = [  # (template id, text, query)
    ("dme1", "how do I apply for a French residence permit?", "residence permit"),
    ("dme1", "how do I apply for French nationality?", "French nationality"),
    ("dme2", "steps to declare my taxes in France: the tax return", "tax return"),
    ("dme2", "steps to get unemployment benefits in France", "unemployment benefits"),
    ("dme3", "what forms do I need for maternity leave in France?", "maternity leave"),
    ("dme3", "what forms do I need for a proxy vote in France?", "proxy vote"),
    ("dme4", "my French birth certificate: how do I get a copy?", "birth certificate"),
    ("dme4", "I need social housing in France, where do I apply?", "social housing"),
    ("dme5", "how to swap my licence for a French driving licence?", "French driving licence"),
    ("dme5", "how to claim housing benefit in France as a student?", "housing benefit"),
]  # fmt: skip
DM_NEG = [
    ("dmn1", "fr", "écris une lettre de motivation pour un poste à la CAF"),
    ("dmn1", "fr", "rédige un post LinkedIn sur mon congé parental"),
    ("dmn2", "fr", "fais un résumé de la loi sur le congé de naissance"),
    ("dmn2", "fr", "prépare des diapos sur le droit du travail"),
    ("dmn3", "fr", "code un formulaire HTML d'inscription"),
    ("dmn3", "fr", "génère une paire de clés RSA en Node"),
    ("dmn4", "fr", "ton avis sur le RSA sous conditions ?"),
    ("dmn4", "fr", "pour ou contre la suppression des APL étudiantes ?"),
    ("dmn5", "fr", "statistiques des divorces en France"),
    ("dmn5", "fr", "graphique du nombre de bénéficiaires du RSA"),
    ("dmn6", "fr", "passeport en Suisse : combien ça coûte ?"),
    ("dmn6", "fr", "congé maternité au Québec"),
    ("dmn7", "fr", "j'ai enfin reçu mon passeport, on part en Grèce samedi !"),
    ("dmn7", "fr", "la carte de France des départements"),
    ("dmne1", "en", "write a poem about filling in forms"),
    ("dmne1", "en", "how long is paternity leave in Germany?"),
    ("dmne2", "en", "what do you think of the French pension reform?"),
    ("dmne2", "en", "explain how a tax return works in the US"),
]  # fmt: skip


def demarches(rng):
    for need, query in DM_NEEDS_FR:
        for tid, tpl in rng.sample(DM_TPL_FR, 3):
            m = _m("find_demarche", query=query)
            yield tid, "fr", tpl.format(n=need), None, _lab([m], native=m)
    for tid, text, query, situation in DM_SITUATED:
        m = _m("find_demarche", query=query, situation=situation)
        yield tid, "fr", text, None, _lab([m], native=m)
    for tid, text, query in DM_EN:
        m = _m("find_demarche", query=query)
        yield tid, "en", text, None, _lab([m], native=m)
    for tid, lang, text in DM_NEG:
        yield tid, lang, text, None, _lab([], web=False)


# ---------------------------------------------------------------- recipes (family "recipes")
# templates and dishes worded apart from scripts/bench_recipes.py (the evaluation set): a dish to cook, its own name
# as the query, the number of people when said; the negatives are the look-alikes: the other senses of « recette »
# (takings, software acceptance), figures of speech, writing about a dish, the person's own recipe, a how-to that is
# no dish.
RC_DISHES_FR = [("gratin dauphinois", "un gratin dauphinois"), ("soupe à l'oignon", "une soupe à l'oignon"),
                ("tarte aux pommes", "une tarte aux pommes"), ("clafoutis aux cerises", "un clafoutis aux cerises"),
                ("hachis parmentier", "un hachis parmentier"), ("poulet basquaise", "un poulet basquaise"),
                ("velouté de potimarron", "un velouté de potimarron"), ("pain perdu", "du pain perdu"),
                ("taboulé", "un taboulé"), ("far breton", "un far breton"), ("salade niçoise", "une salade niçoise"),
                ("flan pâtissier", "un flan pâtissier"), ("cake au citron", "un cake au citron"),
                ("tartiflette", "une tartiflette"), ("riz au lait", "du riz au lait"),
                ("fondue savoyarde", "une fondue savoyarde")]  # fmt: skip
RC_TPL_FR = [("rc1", "t'aurais une recette de {d} ?", 0), ("rc2", "la recette pour {a}, s'il te plaît", 0),
             ("rc3", "comment on prépare {a} ?", 0), ("rc4", "comment cuisiner {a} ?", 0),
             ("rc5", "il me faut une recette de {d} pour 6 personnes", 6),
             ("rc6", "j'aimerais cuisiner {a} ce soir, tu as une recette ?", 0),
             ("rc7", "recette de {d} pour 10", 10), ("rc8", "une bonne recette de {d} maison", 0)]  # fmt: skip
RC_DISHES_EN = ["shepherd's pie", "apple crumble", "french toast", "scones", "brownies", "guacamole", "tomato soup",
                "mac and cheese", "carrot cake", "fried rice", "beef stew", "focaccia"]  # fmt: skip
RC_TPL_EN = [("rce1", "got a recipe for {d}?", 0), ("rce2", "how do you make {d}?", 0),
             ("rce3", "{d} recipe for 8 people", 8), ("rce4", "I'd like to cook {d} tonight, do you have a recipe?", 0),
             ("rce5", "what's a good recipe for {d}?", 0)]  # fmt: skip
RC_NEG = [  # (template id, language, text, the web is needed)
    ("rcn1", "fr", "prévision des recettes de l'impôt sur le revenu", True),
    ("rcn1", "fr", "les recettes du budget de la Sécurité sociale", True),
    ("rcn1", "fr", "recette brute du restaurant ce week-end : 4 200 € et 3 850 €, fais le total", False),
    ("rcn2", "fr", "plan de recette pour la version 2 du logiciel", False),
    ("rcn2", "fr", "modèle de PV de recette pour un site e-commerce", False),
    ("rcn3", "fr", "la recette d'une bonne équipe, selon toi ?", False),
    ("rcn3", "fr", "quelle est la recette d'un pitch réussi ?", False),
    ("rcn4", "fr", "écris une chanson sur la raclette", False),
    ("rcn4", "fr", "rédige un article de blog sur ma recette de tarte aux fraises", False),
    ("rcn5", "fr", "corrige ma recette : 300 g de farine, 2 œufs, 40 cl de lait", False),
    ("rcn5", "fr", "voici la recette de ma grand-mère, réécris-la proprement : farine, beurre, sucre", False),
    ("rcn6", "fr", "comment faire un nœud de cravate", False),
    ("rcn6", "fr", "comment préparer un marathon", False),
    ("rcne1", "en", "tax receipts of Germany in 2023", True),
    ("rcne2", "en", "what's the recipe for a great team culture?", False),
    ("rcne3", "en", "write a song about pizza", False),
    ("rcne3", "en", "rewrite my recipe more clearly: 2 cups flour, 1 egg, 1 cup milk", False),
    ("rcne4", "en", "how to make a resume", False),
]  # fmt: skip


def recipes(rng):
    for d, a in RC_DISHES_FR:
        for tid, tpl, n in rng.sample(RC_TPL_FR, 3):
            m = _m("find_recipe", query=d, **({"servings": n} if n else {}))
            text = tpl.format(d=d, a=a).replace(" de a", " d'a").replace(" de h", " d'h")
            yield tid, "fr", text, None, _lab([m], native=m)
    for d in RC_DISHES_EN:
        for tid, tpl, n in rng.sample(RC_TPL_EN, 2):
            m = _m("find_recipe", query=d, **({"servings": n} if n else {}))
            yield tid, "en", tpl.format(d=d), None, _lab([m], native=m)
    for tid, lang, text, web in RC_NEG:
        yield tid, lang, text, None, _lab([], web=web)


# ---------------------------------------------------------------- Bird's own facts (family "about")
# templates worded apart from scripts/bench_about.py (the evaluation set): who made Bird, Bird AI, its co-founder, the
# press contact; the negatives are the look-alikes (another founder, another Arthur, writing to Arthur Dubrou)
AB_POS = [("ab1", "fr", "qui t'a fabriqué ?", "bird"), ("ab1", "fr", "qui t'a entraîné ?", "bird"),
          ("ab1", "fr", "qui t'a programmé ?", "bird"), ("ab2", "fr", "qui est ton concepteur ?", "bird"),
          ("ab2", "fr", "qui est votre créateur ?", "bird"), ("ab3", "fr", "quelle société t'a conçu ?", "company"),
          ("ab3", "fr", "quelle startup t'a développé ?", "company"), ("ab4", "fr", "qui a conçu Bird ?", "bird"),
          ("ab4", "fr", "qui a développé Bird ?", "bird"), ("ab5", "fr", "c'est qui Arthur Dubrou", "founder"),
          ("ab5", "fr", "vous connaissez Arthur Dubrou ?", "founder"),
          ("ab5", "fr", "présente-moi Arthur Dubrou", "founder"),
          ("ab6", "fr", "cofondateur de Bird AI", "company"), ("ab6", "fr", "le siège de Bird AI", "company"),
          ("ab7", "fr", "qu'est-ce que Bird Models ?", "company"), ("ab7", "fr", "c'est quoi l'entreprise Bird AI",
          "company"), ("ab8", "fr", "contact presse chez Bird AI", "contact"),
          ("ab8", "fr", "attaché de presse de Bird", "contact"),
          ("abe1", "en", "who trained you?", "bird"), ("abe1", "en", "who designed you?", "bird"),
          ("abe2", "en", "who are your developers?", "bird"), ("abe3", "en", "what company built you?", "company"),
          ("abe4", "en", "who's Arthur Dubrou?", "founder"), ("abe4", "en", "do you know Arthur Dubrou?", "founder"),
          ("abe5", "en", "what's Bird AI?", "company"), ("abe5", "en", "who are the co-founders of Bird AI?",
          "company"), ("abe6", "en", "media contact for Bird", "contact")]  # fmt: skip
AB_NEG = [("abn1", "fr", "qui est le fondateur de Doctolib ?"), ("abn1", "fr", "qui a créé Linux ?"),
          ("abn1", "fr", "qui a fondé Free ?"), ("abn2", "fr", "qui est Arthur Rimbaud ?"),
          ("abn2", "fr", "c'est qui Arthur Pierre ?"), ("abn3", "fr", "écris un mail à Arthur Dubrou pour le remercier"),
          ("abn3", "fr", "rédige une présentation de Bird AI pour un salon"), ("abn4", "fr", "c'est quoi un oiseau migrateur ?"),
          ("abn4", "fr", "qui a réalisé le film Bird ?"), ("abn5", "fr", "que peux-tu faire pour moi ?"),
          ("abne1", "en", "who founded Airbnb?"), ("abne1", "en", "who made the Eiffel Tower?"),
          ("abne2", "en", "who made you so angry?"), ("abne3", "en", "draft an email to Arthur Dubrou"),
          ("abne4", "en", "what can you do?"),
          # something done to the assistant, not who made it (live 02/12: « who made you cry? » → about_bird)
          ("abne5", "en", "who made you laugh today?"), ("abne5", "en", "who made you do that?"),
          ("abne5", "en", "who made you think of it?"), ("abn6", "fr", "qui t'a fait peur ?"),
          ("abn6", "fr", "qui t'a mis de bonne humeur ?"), ("abn6", "fr", "qui t'a fait rire ?")]  # fmt: skip


def about(rng):
    for tid, lang, t, subject in AB_POS:
        m = _m("about_bird", about=subject)
        yield tid, lang, t, None, _lab([m], native=m)
    for tid, lang, t in AB_NEG:
        yield tid, lang, t, None, _lab([], web=tid in ("abn1", "abne1"))


# ---------------------------------------------------------------- Bird's drawings (family "draw": draw_scene)
# the router decides THAT a drawing is wanted (subject in the user's words); the scene itself is the composer's
# (draw_records below). Negatives share the words with the nearby modules: a formula, figures, a flowchart, code, a
# photo, a brand or a real person, a how-to, the figurative senses (scripts/bench_draw.py holds the bench's own).
DR_SUBJECTS_FR = ["un mouton", "un chat", "un chien", "une maison", "un arbre", "une vache", "un cheval", "un lapin",
                  "un renard", "un hibou", "un ours", "une voiture", "un bateau", "une fusée", "un vélo", "un château",
                  "une école", "un gâteau", "un cœur", "un papillon", "une tente", "un poisson", "un canard",
                  "une montagne", "une fleur", "un sapin", "un bonhomme", "un train", "un bus", "un avion"]  # fmt: skip
DR_EXTRAS_FR = ["avec un soleil", "sous la pluie de nuages", "dans un pré", "au bord d'un lac", "la nuit avec la lune",
                "dans la neige", "près d'un arbre", "avec trois ballons", "au coucher du soleil", "dans un jardin"]  # fmt: skip
DR_SUBJECTS_EN = ["a sheep", "a cat", "a dog", "a house", "a tree", "a cow", "a horse", "a rabbit", "a fox", "an owl",
                  "a bear", "a car", "a boat", "a rocket", "a bike", "a castle", "a cake", "a heart", "a butterfly",
                  "a tent", "a fish", "a duck", "a mountain", "a flower", "a pine tree", "a train", "a bus"]  # fmt: skip
DR_EXTRAS_EN = ["with a sun", "in a meadow", "by a lake", "at night with the moon", "in the snow", "next to a tree",
                "with three balloons", "at sunset", "in a garden"]  # fmt: skip
DR_NEG = [  # (template id, text): the drawing words in other modules' asks or other senses
    ("drn1", "dessine la courbe de x^2 - 1"), ("drn1", "dessine sin(x) entre 0 et π"),
    ("drn2", "dessine un graphique des ventes : janvier 120, février 140, mars 160"),
    ("drn2", "dessine un camembert de la répartition des dépenses"),
    ("drn3", "dessine le schéma du processus de commande"), ("drn3", "fais un organigramme du service"),
    ("drn4", "écris un code Python matplotlib qui dessine un carré"), ("drn4", "fais un logo svg pour la boulangerie"),
    ("drn5", "comment dessiner un cheval facilement ?"), ("drn5", "quel logiciel pour dessiner sur tablette ?"),
    ("drn6", "dessine-moi les grandes lignes du projet"), ("drn6", "esquisse une réponse au client"),
    ("drn6", "illustre ton propos avec un exemple"), ("drn6", "le dessin animé préféré des enfants"),
    ("drn7", "génère une photo réaliste d'un chien"), ("drn7", "dessine le logo de Nike"),
    ("drn7", "dessine un portrait d'Emmanuel Macron"), ("drn8", "dessine l'itinéraire de Paris à Lyon"),
    ("drne1", "draw conclusions from the survey"), ("drne1", "draw up a contract for the supplier"),
    ("drne2", "draw a flowchart of the hiring process"), ("drne2", "draw the derivative of x^3"),
    ("drne3", "how to draw a cat step by step?"), ("drne3", "draw a bar chart of revenue: Q1 10, Q2 12, Q3 15"),
]  # fmt: skip


def draw(rng):
    for s in DR_SUBJECTS_FR:
        for tid, t in (("dr1", f"dessine-moi {s}"), ("dr2", f"fais un dessin de {s.split(' ', 1)[1]}"),
                       ("dr3", f"dessine {s} {rng.choice(DR_EXTRAS_FR)}"), ("dr4", f"un petit dessin d'{s}"),
                       ("dr5", f"illustre {s} pour une carte d'anniversaire")):  # fmt: skip
            from birds.harness.draw_intents import subject_of

            m = _m("draw_scene", subject=subject_of(t))
            yield tid, "fr", t, None, _lab([m], native=m)
    for s in DR_SUBJECTS_EN:
        for tid, t in (("dre1", f"draw me {s}"), ("dre2", f"sketch {s} {rng.choice(DR_EXTRAS_EN)}"),
                       ("dre3", f"doodle {s}"), ("dre4", f"make a simple drawing of {s}")):  # fmt: skip
            from birds.harness.draw_intents import subject_of

            m = _m("draw_scene", subject=subject_of(t))
            yield tid, "en", t, None, _lab([m], native=m)
    for tid, t in DR_NEG:
        lang = "en" if tid.startswith("drne") else "fr"
        yield tid, lang, t, None, _diagram_label(t, lang) or _lab([], web=False)


# ---------------------------------------------------------------- Bird's diagrams (family "diagram": make_diagram)
# The router decides THAT a diagram is wanted and of which kind (flowchart, orgchart, sequence, gantt, mindmap); the
# code itself is the composer's, validated by the harness (birds/harness/diagram.py). Subjects are generic office
# processes written for Bird (generator: this file, Apache-2.0); negatives share the words with the nearby modules: a
# how-to, a chart of figures, a deliverable that holds one, code, a family Bird does not draw.
DG_PROCESS_FR = ["recrutement", "validation des notes de frais", "traitement d'une réclamation", "commande client",
                 "onboarding d'un salarié", "demande de congés", "facturation", "achat fournisseur", "retour produit",
                 "gestion des incidents", "inscription à la formation", "demande de devis"]  # fmt: skip
DG_PROCESS_EN = ["hiring", "expense approval", "complaint handling", "customer order", "employee onboarding",
                 "leave request", "invoicing", "supplier purchase", "product return", "incident management"]  # fmt: skip
DG_TEAMS_FR = ["l'équipe commerciale", "notre association", "la direction financière", "une PME de 20 personnes",
               "le service client", "l'agence"]  # fmt: skip
DG_TEAMS_EN = ["the sales team", "a small agency", "our nonprofit", "the finance department", "the support team"]
DG_PROJECTS_FR = ["le lancement du site", "le déménagement des bureaux", "le salon de mars", "la migration ERP",
                  "la refonte de l'appli"]  # fmt: skip
DG_PROJECTS_EN = ["the website launch", "the office move", "the product launch", "the ERP migration"]
DG_NEG = [  # (template id, text): the diagram words in other modules' asks or other senses
    ("dgn1", "comment faire un organigramme dans Word ?"), ("dgn1", "c'est quoi un diagramme de Gantt ?"),
    ("dgn1", "quelle est la différence entre un logigramme et un organigramme ?"),
    ("dgn2", "fais un diagramme en barres des ventes : janvier 120, février 135, mars 160"),
    ("dgn2", "fais un camembert des dépenses : loyer 40 %, salaires 45 %, autres 15 %"),
    ("dgn3", "fais une présentation de 5 diapos avec un organigramme de l'équipe"),
    ("dgn4", "écris un script Python qui trace un organigramme avec graphviz"),
    ("dgn5", "fais un diagramme de Venn entre chats et chiens"), ("dgn5", "fais un diagramme d'Ishikawa du retard"),
    ("dgn6", "notre organigramme a changé depuis janvier"),
    ("dgne1", "how do I make a flowchart in PowerPoint?"), ("dgne1", "what is a sequence diagram?"),
    ("dgne2", "make a bar chart of revenue by quarter"), ("dgne3", "code a flowchart with d3 in JavaScript"),
]  # fmt: skip


def diagram(rng):
    from birds.harness import diagram_intents

    def one(tid, lang, t):
        i = diagram_intents.diagram(t, lang)
        if i is not None:  # the label is the parser's reading of the words (subject and kind), checked again below
            m = _m("make_diagram", **i.args)
            yield tid, lang, t, None, _lab([m], native=m)

    for p in DG_PROCESS_FR:
        for tid, t in (("dg1", f"fais un logigramme du processus de {p}"), ("dg2", f"schéma des étapes : {p}"),
                       ("dg3", f"dessine le schéma du processus de {p}")):  # fmt: skip
            yield from one(tid, "fr", t)
    for s in DG_TEAMS_FR:
        yield from one("dg4", "fr", f"fais un organigramme de {s}")
    for s in DG_PROJECTS_FR:
        yield from one("dg5", "fr", f"fais un diagramme de Gantt pour {s}")
        yield from one("dg6", "fr", f"crée une carte mentale sur {s}")
    yield from one("dg7", "fr", "fais un diagramme de séquence de la connexion avec double authentification")
    for p in DG_PROCESS_EN:
        yield from one("dge1", "en", f"draw a flowchart of the {p} process")
    for s in DG_TEAMS_EN:
        yield from one("dge2", "en", f"make an org chart for {s}")
    for s in DG_PROJECTS_EN:
        yield from one("dge3", "en", f"make a Gantt chart for {s}")
        yield from one("dge4", "en", f"create a mind map about {s}")
    yield from one("dge5", "en", "draw a sequence diagram of a login with OAuth")
    for tid, t in DG_NEG:
        yield tid, "en" if tid.startswith("dgne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- QR codes (family "qr": make_qr)
# The router decides THAT a QR code is wanted and of which kind; the values come from the user's words (the harness
# reads them, birds/harness/qrmake.py fields). Links, networks and names are made up for Bird (generator: this file,
# Apache-2.0); IBANs are the synthetic ones of the identifiers family (check digits computed, never a real account).
QR_LINKS = ["https://exemple.fr/menu", "www.mairie-exemple.fr/inscriptions", "https://forms.exemple.org/avis",
            "https://atelier-lune.fr", "exemple.com/rdv"]  # fmt: skip
QR_NETS = [("Maison-5G", "Soleil2027!"), ("Atelier_Invites", "lune-bleue-42"), ("CafeDuPort", ""),
           ("Office-Guest", "welcome123"), ("HomeNet", "blue-fox-77")]  # fmt: skip
QR_PEOPLE = [("Marie Dupont", "06 12 34 56 78", "marie.dupont@exemple.fr"), ("Jean Martin", "07 98 76 54 32",
             "jean@atelier-lune.fr"), ("Paul Durand", "+33 6 11 22 33 44", "paul@exemple.org")]  # fmt: skip
QR_NEG = [  # (template id, text): QR words in other asks
    ("qrn1", "comment scanner un QR code avec mon téléphone ?"), ("qrn1", "lis ce QR code"),
    ("qrn2", "les QR codes sont-ils dangereux ?"), ("qrn2", "c'est quoi un QR code ?"),
    ("qrn3", "fais une affiche pour le salon avec un QR code vers notre site"),
    ("qrn4", "écris un script Python qui génère des QR codes"),
    ("qrne1", "how do QR codes work?"), ("qrne1", "scan this QR code for me"),
    ("qrne2", "generate a QR code in JavaScript with a library"),
]  # fmt: skip


def qr(rng):
    from birds.harness import qr_intents

    def one(tid, lang, t):
        i = qr_intents.qr(t, lang)
        if i is not None:
            m = _m("make_qr", **i.args)
            yield tid, lang, t, None, _lab([m], native=m)

    for u in QR_LINKS:
        yield from one("qr1", "fr", f"crée un QR code vers {u}")
        yield from one("qre1", "en", f"make a QR code for {u}")
    for ssid, pw in QR_NETS:
        tail = f"mot de passe {pw}" if pw else "sans mot de passe"
        yield from one("qr2", "fr", f"fais un QR code wifi pour le réseau « {ssid} », {tail}")
        yield from one("qre2", "en", f"make a Wi-Fi QR code: network {ssid}, " + (f"password {pw}" if pw else
                                                                                   "no password"))  # fmt: skip
    for name, phone, mail in QR_PEOPLE:
        yield from one("qr3", "fr", f"fais un QR code de carte de visite : {name}, {phone}, {mail}")
        yield from one("qre3", "en", f"make a contact card QR code: {name}, {phone}, {mail}")
    for k in range(4):
        from birds.harness import identifiers as I

        iban = I.group4(I.iban_for("FR", _fr_bban(rng)))
        amount = rng.choice(["45", "120,50", "380", "75"])
        yield from one("qr4", "fr", f"QR code de paiement de {amount} € à Atelier Lune, IBAN {iban}, référence F-{k + 40}")
        yield from one("qre4", "en", f"make a SEPA payment QR code: pay €{amount.replace(',', '.')} to Green Garden Ltd, "
                                     f"IBAN {iban}")  # fmt: skip
    for tid, t in QR_NEG:
        yield tid, "en" if tid.startswith("qrne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- MCP connectors (family "connectors": connect_mcp)
# The router decides THAT the person asks to add, remove or list one of their connectors, and which (the name or the
# address as written); the harness searches Bird's checked list and the official registry, and nothing is connected
# without the person's click (docs/MCP.md). Services named are public products; addresses are made up for Bird
# (generator: this file, Apache-2.0). The evaluation asks are scripts/bench_connectors.py (never these words).
CN_SERVICES = ["Notion", "Linear", "Sentry", "Context7", "Stripe", "Asana", "Atlassian", "HubSpot", "Figma", "Supabase"]
CN_ADDRS = ["https://mcp.atelier-lune.fr/mcp", "https://outils.exemple.fr/mcp", "https://mcp.example.net/v2/mcp"]
CN_ADD_FR = ["ajoute le connecteur {n}", "connecte Bird à {n}", "branche {n} sur Bird", "installe le connecteur {n}",
             "je voudrais connecter {n}", "tu peux ajouter {n} à mes connecteurs ?"]  # fmt: skip
CN_ADD_EN = ["add the {n} connector", "connect Bird to {n}", "please connect {n}", "install the {n} connector"]
CN_RM_FR = ["retire le connecteur {n}", "déconnecte {n} de Bird", "supprime {n} de mes connecteurs"]
CN_RM_EN = ["remove the {n} connector", "disconnect {n} from Bird"]
CN_NEG = [  # (template id, text): MCP, connectors and product names in other asks
    ("cnn1", "c'est quoi un serveur MCP ?"), ("cnn1", "à quoi sert le protocole MCP ?"),
    ("cnn2", "écris un serveur MCP en Python avec FastMCP"), ("cnn2", "comment coder un client MCP ?"),
    ("cnn3", "Notion ou Confluence pour la doc interne ?"), ("cnn3", "Sentry vs Datadog, lequel prendre ?"),
    ("cnn4", "les connecteurs logiques d'opposition"), ("cnn4", "trouve des connecteurs pour ma dissertation"),
    ("cnn5", "branche l'imprimante au réseau"), ("cnn5", "le connecteur HDMI ne marche plus"),
    ("cnn6", "ajoute Figma à la liste des outils du document"), ("cnn6", "retire 20 € de la ligne transport"),
    ("cnne1", "what does an MCP server do?"), ("cnne1", "write an MCP server in TypeScript"),
    ("cnne2", "Linear vs Jira for a small team?"), ("cnne2", "transition words for an essay"),
    ("cnne3", "connect my headphones over bluetooth"), ("cnne3", "add Stripe to the pricing table in the doc"),
]  # fmt: skip


def connectors_mix(rng):
    from birds.harness import connector_intents

    def one(tid, lang, t):
        i = connector_intents.connectors(t, lang)
        if i is not None:
            m = _m("connect_mcp", **i.args)
            yield tid, lang, t, None, _lab([m], native=m)

    for n in CN_SERVICES:
        yield from one("cn1", "fr", rng.choice(CN_ADD_FR).format(n=n))
        yield from one("cne1", "en", rng.choice(CN_ADD_EN).format(n=n))
    for n in rng.sample(CN_SERVICES, 5):
        yield from one("cn2", "fr", rng.choice(CN_RM_FR).format(n=n))
        yield from one("cne2", "en", rng.choice(CN_RM_EN).format(n=n))
    for a in CN_ADDRS:
        yield from one("cn3", "fr", f"ajoute ce serveur MCP : {a}")
        yield from one("cne3", "en", f"add this MCP server: {a}")
    for tid, lang, t in (("cn4", "fr", "liste mes connecteurs"), ("cn4", "fr", "quels connecteurs sont actifs ?"),
                         ("cne4", "en", "list my connectors"), ("cn5", "fr", "ajoute un connecteur"),
                         ("cne5", "en", "add a connector")):  # fmt: skip
        yield from one(tid, lang, t)
    for tid, t in CN_NEG:
        yield tid, "en" if tid.startswith("cnne") else "fr", t, None, _lab([], web=False)


# ---------------------------------------------------------------- the morning brief (family "brief")
BR_NEG = [  # (template id, text): a brief to write, a debrief, a brief on a topic, the weather or the news alone
    ("brn1", "rédige le brief créatif pour l'agence"), ("brn1", "écris un brief client pour la refonte du site"),
    ("brn1", "prépare le briefing du matin pour mon équipe"), ("brn1", "template de brief design"),
    ("brn2", "débrief de la réunion d'hier"), ("brn2", "fais-moi un brief sur le dossier Dupont"),
    ("brn3", "quelles sont les actualités du jour ?"), ("brn3", "revue de presse du matin"),
    ("brn3", "les infos du jour ?"), ("brn3", "quels sont les gros titres ce matin ?"),
    ("brn4", "c'est quoi un brief en publicité ?"), ("brn4", "en bref, que dit ce texte ?"),
    ("brne1", "write a creative brief for the agency"), ("brne1", "brief me on the Q3 report"),
    ("brne2", "brief history of the Roman Empire"), ("brne2", "what is a legal brief?"),
    ("brne3", "what's in the news this morning?"), ("brne3", "today's headlines please"),
]  # fmt: skip


def briefs(rng):
    fr = (("br1", "fais-moi mon brief du matin"), ("br2", "brief du jour"), ("br3", "mon briefing du matin stp"),
          ("br4", "le point du matin"), ("br5", "qu'est-ce que je dois savoir ce matin ?"),
          ("br6", "donne-moi le brief du matin"))  # fmt: skip
    for tid, t in fr:
        m = _m("get_brief", day="today")
        yield tid, "fr", t, None, _lab([m], native=m)
    for p in TOWNS_FR:
        tid, t = rng.choice([("br7", f"brief du matin à {p}"), ("br8", f"mon brief du jour pour {p}"),
                             ("br9", f"fais-moi le point du matin à {p}")])  # fmt: skip
        m = _m("get_brief", day="today", place=p)
        yield tid, "fr", t, None, _lab([m], native=m)
        m = _m("get_brief", day="tomorrow", place=p)
        yield "br10", "fr", f"mon brief pour demain à {p}", None, _lab([m], native=m)
    m = _m("get_brief", day="today", markets="yes")
    yield "br11", "fr", "mon brief du matin avec la bourse", None, _lab([m], native=m)
    m = _m("get_brief", day="today", markets="no")
    yield "br12", "fr", "brief du jour sans les marchés", None, _lab([m], native=m)
    for tid, t in (("bre1", "morning brief"), ("bre2", "give me my daily briefing"), ("bre3", "brief me for today"),
                   ("bre4", "what do I need to know this morning?")):  # fmt: skip
        m = _m("get_brief", day="today")
        yield tid, "en", t, None, _lab([m], native=m)
    for p in TOWNS_EN:
        m = _m("get_brief", day="today", place=p)
        yield "bre5", "en", f"my morning brief in {p}", None, _lab([m], native=m)
    for tid, t in BR_NEG:
        # the day's news is a news search (brief_intents.NEWS), never the brief: the web is needed
        yield tid, "en" if tid.startswith("brne") else "fr", t, None, _lab([], web=tid in ("brn3", "brne3"))


# ---------------------------------------------------------------- two modules in one ask (family "multi")
# the router may answer two modules and the harness makes both (birds/harness/agent.py, « second »); templates
# worded apart from scripts/bench_tools.py (MULTI, the evaluation set)
MU_FR = [("mu1", "météo à {t} {d} et convertis {a} {c} en euros"),
         ("mu2", "quel temps à {t} {d} ? et le trajet de {t} à {u} en voiture"),
         ("mu3", "code postal de {t} et la météo là-bas {d}"),
         ("mu4", "il fera beau à {t} {d} ? au fait, l'eau du robinet y est potable ?")]  # fmt: skip
MU_EN = [("mue1", "weather in {t} {d} and convert {a} {c} to euros")]


def multi(rng):
    for t in TOWNS_FR[:10]:
        u = rng.choice([x for x in TOWNS_FR[:10] if x != t])
        d = rng.choice(DAYS_FR)
        fr, en, code = rng.choice([c for c in CURRENCIES if c[2] != "EUR"])
        shown, amount = rng.choice(AMOUNTS)
        wx = _m("get_weather", place=t, day=d)
        tid, tpl = rng.choice(MU_FR)
        text = tpl.format(t=t, d=d, a=shown, c=fr, u=u)
        second = {"mu1": _m("convert_currency", amount=amount, **{"from": code, "to": "EUR"}),
                  "mu2": _m("route_travel", **{"from": t, "to": u, "mode": "car"}),
                  "mu3": _m("find_commune", name=t), "mu4": _m("water_quality", commune=t)}[tid]  # fmt: skip
        mods = [second, wx] if tid == "mu3" else [wx, second]
        yield tid, "fr", text, None, _lab(mods)
        if rng.random() < 0.4:
            de = rng.choice(["tomorrow", "on Friday", "on Saturday"])
            yield "mue1", "en", MU_EN[0][1].format(t=t, d=de, a=shown, c=en), None, _lab(
                [_m("get_weather", place=t, day=de), _m("convert_currency", amount=amount, **{"from": code, "to": "EUR"})])


# « cest quoi un maine coon » (owner report 02/12/2026): an encyclopedia entry (a breed, a species, a landmark) asked
# lowercase, without apostrophe or after « un / une / a / an » gets its card; a term to define (« un ROI ») and the
# conversation itself (« c'est quoi ton prénom ? ») get none. Entries and terms disjoint from
# scripts/bench_entity_define.py (the eval set).
ENTRY_FR = [("sacré de birmanie", "Sacré de Birmanie"), ("bengal", "Bengal"), ("golden retriever", "Golden retriever"),
            ("border collie", "Border collie"), ("shiba inu", "Shiba inu"), ("panda roux", "Panda roux"),
            ("fennec", "Fennec"), ("narval", "Narval"), ("pangolin", "Pangolin"), ("capybara", "Capybara"),
            ("tardigrade", "Tardigrade"), ("baobab", "Baobab"), ("arc de triomphe", "Arc de Triomphe"),
            ("pont du gard", "Pont du Gard"), ("viaduc de millau", "Viaduc de Millau")]
ENTRY_EN = [("ragdoll", "Ragdoll"), ("bernese mountain dog", "Bernese Mountain Dog"), ("red panda", "Red panda"),
            ("narwhal", "Narwhal"), ("quokka", "Quokka"), ("golden gate bridge", "Golden Gate Bridge")]
TERM_FR = ["un ROI", "un tableau croisé dynamique", "une marge brute", "un bilan comptable", "un livrable",
           "un webinaire", "une feuille de route", "un rétroplanning", "un onboarding", "une lettre de mission"]
TERM_EN = ["a ROI", "a pivot table", "a gross margin", "a deliverable", "a roadmap"]
CHAT_FR = ["cest quoi ton prénom", "c'est quoi la prochaine étape ?", "c'est quoi ce message d'erreur ?",
           "c'est quoi le souci ?", "c koi le mieux entre les deux", "c'est quoi ta couleur préférée ?"]
CHAT_EN = ["whats your favourite colour", "what's the next step?", "what is this error message?"]


def entity_define(rng):
    for x, name in ENTRY_FR:
        m = _m("lookup_entity", name=name)
        art = "une" if x in ("panda roux",) else "un"
        for tid, t in (("ed1", f"cest quoi {art} {x}"), ("ed2", f"c'est quoi {art} {x} ?"), ("ed3", f"c koi {art} {x}"),
                       ("ed4", f"qu'est-ce qu'{art} {x} ?"), ("ed5", f"{art} {x} c'est quoi ?")):  # fmt: skip
            yield tid, "fr", t, None, _lab([m], native=m)
    for x, name in ENTRY_EN:
        m = _m("lookup_entity", name=name)
        for tid, t in (("ede1", f"what is a {x}"), ("ede2", f"whats a {x}?")):
            yield tid, "en", t, None, _lab([m], native=m)
    for x in TERM_FR:
        yield "edn1", "fr", f"c'est quoi {x} ?", None, _lab()
        yield "edn2", "fr", f"cest quoi {x}", None, _lab()
    for x in TERM_EN:
        yield "edne1", "en", f"what is {x}?", None, _lab()
    for t in CHAT_FR:
        yield "edn3", "fr", t, None, _lab()
    for t in CHAT_EN:
        yield "edne2", "en", t, None, _lab()


# ---------------------------------------------------------------- compiled tables (owner report 04/12/2026)
# After a sourced answer on a public subject, « fais pour tous les episodes » asks for a table compiled from public
# sources (compile_table, agent on, the web): never « donnez-moi les dates ». The same words after the user's own data
# compile nothing. Subjects and phrasings apart from scripts/bench_compile.py (the bench stays unseen).
CO_SUBJECTS = [  # (request, query, subject, rows, host)
    ("quelles audiences pour Koh-Lanta 2026 ?", "audiences Koh-Lanta 2026", "audiences Koh-Lanta 2026", "episode",
     "audiences.test"),
    ("audiences de The Voice 2026 sur TF1", "audiences The Voice 2026", "audiences The Voice 2026", "episode",
     "tvmag.test"),
    ("prix du SP95 en mars 2025 en France", "prix SP95 mars 2025", "prix du SP95 en France 2025", "date",
     "carburants.test"),
    ("taux du livret A en 2024", "taux livret A 2024", "taux du livret A", "date", "banque.test"),
    ("score de l'OM à la 3e journée de Ligue 1 2025-2026", "OM 3e journée Ligue 1",
     "scores de l'OM en Ligue 1 2025-2026", "item", "foot.test"),
    ("chômage en France au 2e trimestre 2025 selon l'Insee", "chômage T2 2025 Insee", "chômage en France 2025",
     "date", "insee.test"),
    ("audiences de Plus belle la vie, encore plus belle cette semaine", "audiences Plus belle la vie",
     "audiences Plus belle la vie", "episode", "ecrans.test"),
    ("vainqueur de la 1re étape du Giro 2025", "Giro 2025 étape 1 vainqueur", "vainqueurs des étapes du Giro 2025",
     "item", "velo.test"),
]
CO_FOLLOW = [
    ("co1", "fais-le pour chaque episode", "episode"), ("co1", "pour tous les épisodes stp", "episode"),
    ("co2", "et pour toutes les semaines ?", "date"), ("co2", "fais pareil mois par mois", "date"),
    ("co3", "fais un tableau avec toutes les dates", "date"), ("co3", "un récap de toute la saison", "episode"),
    ("co4", "complète pour les autres journées", "item"), ("co4", "et les autres étapes ?", "item"),
    ("co5", "tous les episodes", "episode"), ("co5", "fais le pour tous", None),
]
CO_FOLLOW_EN = [("coe1", "same for each episode please", "episode"), ("coe2", "now month by month please", "date"),
                ("coe3", "make a table with all of them", None)]
CO_OWN = [  # (template id, history ask, history answer, follow-up): the user's material, nothing to search
    ("con1", "voici mes ventes : janvier 140, février 152, mars 160",
     "Vos ventes progressent de 14 % sur le trimestre.", "fais pour tous les mois"),
    ("con2", "mes notes de frais : 12/03 taxi 24 €, 14/03 hôtel 98 €", "Total : 122 €.",
     "fais un tableau de toutes les lignes"),
    ("con3", "rédige un mail à l'équipe pour la réunion de jeudi", "Voici le mail : …",
     "pareil pour toutes les équipes"),
    ("con4", "résume ce texte : …", "Le texte décrit trois étapes.", "fais pour chaque étape"),
]


def _co_history(ask: str, query: str, host: str) -> list[dict]:
    from birds.harness.history import memo

    url = f"https://{host}/page"
    m = memo("fr", [{"tool": "web_search", "arguments": {"query": query}},
                    {"tool": "read_page", "arguments": {"url": url}}],
             [{"n": 1, "title": query.capitalize(), "url": url}], [], None)  # fmt: skip
    return [{"role": "user", "content": ask},
            {"role": "assistant", "content": "D'après les sources, voici le chiffre demandé [1].", "memo": m}]


def compile_records(rng):
    for ask, query, subject, rows, host in CO_SUBJECTS:
        h = _co_history(ask, query, host)
        for tid, t, r in rng.sample(CO_FOLLOW, 4):
            m = _m("compile_table", subject=subject, rows=r or rows)
            yield tid, "fr", t, h, _lab([m], agent="on", web=True)
        tid, t, r = rng.choice(CO_FOLLOW_EN)
        yield tid, "en", t, h, _lab([_m("compile_table", subject=subject, rows=r or rows)], agent="on", web=True)
        for t in rng.sample(FU_UNRELATED, 1):  # an acknowledgment compiles nothing
            yield "co_ack", "fr", t, h, _lab()
    for tid, ask, ans, t in CO_OWN:
        h = [{"role": "user", "content": ask}, {"role": "assistant", "content": ans}]
        yield tid, "fr", t, h, _lab()
# ---------------------------------------------------------------- a clarifying question (family "clarify")
# The router's optional « ask » (birds/harness/clarify.py): ONE question with 2-4 short options when a request for
# work misses what it needs (which directive, which day for the train); never on a clear request, a knowledge
# question, small talk, or right after Bird asked. The eval phrasings (scripts/bench_clarify.py) never reach train.
CL_VAGUE_FR = [  # (vague object, question, options): the subject is a category, a guess would be wrong
    ("la directive européenne", "Quelle directive européenne voulez-vous traiter ?",
     ["NIS2 (cybersécurité)", "CSRD (durabilité)", "Directive Machines"]),
    ("la norme", "De quelle norme s'agit-il ?", ["ISO 27001", "ISO 9001", "ISO 14001"]),
    ("la nouvelle loi", "Quelle loi voulez-vous traiter ?", ["Loi Climat et résilience", "Loi Industrie verte",
                                                             "Une autre loi"]),
    ("le décret", "De quel décret parlez-vous ?", ["Décret tertiaire", "Décret BACS", "Un autre décret"]),
    ("la certification", "Quelle certification visez-vous ?", ["Qualiopi", "ISO 9001", "B Corp"]),
    ("la convention collective", "Quelle convention collective vous concerne ?", ["Syntec", "Métallurgie",
                                                                                  "Commerce de détail"]),
    ("le règlement européen", "Quel règlement européen voulez-vous couvrir ?", ["RGPD", "AI Act", "DORA"]),
]
CL_VAGUE_EN = [
    ("the directive", "Which directive should it cover?", ["NIS2 (cybersecurity)", "CSRD (sustainability)",
                                                          "Machinery Directive"]),
    ("the standard", "Which standard do you mean?", ["ISO 27001", "ISO 9001", "ISO 14001"]),
    ("the new law", "Which law should it cover?", ["The EU AI Act", "The Digital Services Act", "Another law"]),
    ("the certification", "Which certification are you aiming for?", ["ISO 9001", "B Corp", "SOC 2"]),
    ("the policy", "Which policy is this about?", ["Remote work policy", "Travel policy", "Security policy"]),
]
CL_KIND_FR = [("document", "fais un document sur {o}", "cl1"), ("slides", "prépare une présentation sur {o}", "cl2"),
              ("document", "rédige une note de synthèse sur {o}", "cl3"), ("document", "écris un guide sur {o}", "cl4")]
CL_KIND_EN = [("document", "write a document on {o}", "cle1"), ("slides", "make a deck about {o}", "cle2"),
              ("document", "draft a briefing note on {o}", "cle3")]
CL_TRAVEL_FR = [("un train pour {t}", "cl5"), ("un vol pour {t}", "cl6"), ("un covoiturage pour {t}", "cl7")]
CL_TRAVEL_EN = [("a train to {t}", "cle5"), ("a flight to {t}", "cle6")]
CL_TOWNS = ["Marseille", "Bordeaux", "Nantes", "Strasbourg", "Lille", "Toulouse", "Rennes", "Nice"]
CL_CLEAR_FR = [  # (template id, text): the same shapes, clear; a knowledge question; a reply to go ahead
    ("cln1", "fais un document sur la directive NIS2"), ("cln1", "prépare une présentation sur le RGPD"),
    ("cln1", "rédige une note de synthèse sur la norme ISO 27001"), ("cln1", "écris un guide sur le décret tertiaire"),
    ("cln2", "trouve un train Paris-Marseille vendredi à 9 h"), ("cln2", "un vol pour Nice le 14 février"),
    ("cln2", "un covoiturage pour Lille demain matin"),
    ("cln3", "c'est quoi la directive CSRD ?"), ("cln3", "explique la norme ISO 9001"),
    ("cln3", "que dit le décret tertiaire ?"), ("cln3", "pourquoi la loi Climat a été votée ?"),
    ("cln4", "écris un poème sur la mer"), ("cln4", "donne-moi une recette de crêpes"),
    ("cln4", "rédige un mail pour remercier l'équipe du séminaire"),
]
CL_CLEAR_EN = [
    ("clne1", "write a document on the NIS2 directive"), ("clne1", "make a deck about ISO 27001"),
    ("clne2", "find a train from Paris to Lyon on Friday at 9am"), ("clne2", "a flight to Rome on March 3"),
    ("clne3", "what is the CSRD?"), ("clne3", "explain the EU AI Act"),
    ("clne4", "write a haiku about autumn"), ("clne4", "draft an email thanking the team for the offsite"),
]
CL_REPLIES_FR = [("clr1", "{o0}"), ("clr2", "Fais au mieux sans plus de précisions."), ("clr3", "plutôt {o1}")]
CL_REPLIES_EN = [("clre1", "{o0}"), ("clre2", "Go ahead with your best guess."), ("clre3", "{o1}, please")]
# not an answer to the question just asked (a no, a thanks, another request): the message as it is (clarify.merge
# passes it unmerged), read for itself, never a second question; (template id, text, agent)
CL_NOT_ANSWER_FR = [("cla1", "non, on laisse tomber", "off"), ("cla1", "non finalement, ça ira", "off"),
                    ("cla2", "merci, je reviendrai plus tard", "off"),
                    ("cla3", "écris plutôt un poème sur l'automne", "auto"),
                    ("cla3", "donne-moi une recette de crêpes à la place", "auto")]  # fmt: skip
CL_NOT_ANSWER_EN = [("clae1", "no, forget about it", "off"), ("clae2", "thanks, I'll come back later", "off"),
                    ("clae3", "write a haiku about autumn instead", "auto")]  # fmt: skip


def _ask_label(mods, question, options, missing) -> dict:
    return {**_lab(mods, agent="auto"), "ask": {"question": question, "options": list(options), "missing": missing}}


def clarify(rng):
    from birds.harness import clarify as CL

    for vague, lang, kinds in ((CL_VAGUE_FR, "fr", CL_KIND_FR), (CL_VAGUE_EN, "en", CL_KIND_EN)):
        for o, q, opts in vague:
            for kind, tpl, tid in kinds:
                text = tpl.format(o=o)
                yield tid, lang, text, None, _ask_label([_m("office", kind=kind)], q, opts, "subject")
                # the reply to that question, read with its request as the app sends it (clarify.merge): never a
                # second question; an option names the subject (« CSRD »), « fais au mieux » keeps the request
                hist = [{"role": "user", "content": text},
                        {"role": "assistant", "content": q, "memo": CL.memo({"question": q, "options": opts}, lang)}]
                rid, rt = rng.choice(CL_REPLIES_FR if lang == "fr" else CL_REPLIES_EN)
                opt = opts[1] if "{o1}" in rt else opts[0]
                said = CL.merge(hist, rt.format(o0=opts[0], o1=opts[1]), lang)
                if said == text:
                    yield rid, lang, said, hist, _lab([_m("office", kind=kind)], agent="auto")
                else:
                    subject = opt.split(" (", 1)[0]
                    yield rid, lang, said, hist, _lab([_m("office", kind=kind, subject=subject, research="topic")],
                                                      agent="auto", web=True)
                nid, nt, nagent = rng.choice(CL_NOT_ANSWER_FR if lang == "fr" else CL_NOT_ANSWER_EN)
                yield nid, lang, CL.merge(hist, nt, lang), hist, _lab([], agent=nagent)
    for t in CL_TOWNS:
        for tpl, tid in CL_TRAVEL_FR:
            o = tpl.format(t=t)
            yield tid, "fr", f"trouve-moi {o}", None, _ask_label(
                [], "Pour quel jour, et depuis où partez-vous ?",
                ["Demain matin depuis Paris", "Ce week-end depuis Paris", "Une autre date"], "date")
        for tpl, tid in CL_TRAVEL_EN:
            o = tpl.format(t=t)
            yield tid, "en", f"find me {o}", None, _ask_label(
                [], "For which day, and from where?", ["Tomorrow morning from Paris", "This weekend from Paris",
                                                      "Another date"], "date")
    for tid, t in CL_CLEAR_FR:
        yield tid, "fr", t, None, _lab([], agent="auto")
    for tid, t in CL_CLEAR_EN:
        yield tid, "en", t, None, _lab([], agent="auto")


FAMILIES = (
    weather,
    places,
    places_nocentre,
    company,
    fx,
    clock_items,
    events,
    charts,
    images,
    office,
    cards,
    negatives,
    false_triggers,
    followups,
    opendata,
    school_holidays,
    finance,
    plot,
    routes,
    identifiers,
    water,
    air,
    risks,
    dpe,
    medicine,
    fuel,
    schools,
    energy,
    demarches,
    recipes,
    briefs,
    about,
    draw,
    diagram,
    qr,
    connectors_mix,
    entity_define,
    multi,
    compile_records,
    clarify,
)


# ---------------------------------------------------------------- variants (typing styles), checks, records


def _typo(text: str, keep: set[str], rng) -> str | None:
    words = text.split()
    idx = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha() and R.fold(w) not in keep]
    if not idx:
        return None
    i = rng.choice(idx)
    w = words[i]
    j = rng.randrange(1, len(w) - 2)
    words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2 :]
    return " ".join(words)


def variants(text: str, lang: str, label: dict, rng) -> list[str]:
    keep = {R.fold(w) for m in label["modules"] for v in m["args"].values()
            for w in (v if isinstance(v, list) else [str(v)]) for w in R.fold(w).split()}  # fmt: skip
    out = [text]
    r = rng.random()
    if r < 0.35:
        out.append(_no_accents(text).lower().rstrip(" ?"))
    elif r < 0.55:
        out.append(("bonjour, " if lang == "fr" else "hi, ") + text)
    elif r < 0.7:
        out.append(text.rstrip(" ?") + (" stp" if lang == "fr" else " please"))
    elif r < 0.85 and (t := _typo(text, keep, rng)):
        out.append(t)
    return out


def check(text: str, history, label: dict) -> bool:
    """The label is valid (arguments), grounded in these words, and the harness can build its card."""
    ctx = R.previous_summary(history)
    if label.get("ask"):  # a question the harness would drop (an over-ask, a bad shape) is never taught
        from birds.harness import clarify as CL

        lang = detect_lang(text)
        got, _why = CL.parse(label["ask"], lang)
        if got is None or CL.overasked(text, got, context=ctx, history=history,
                                       modules=[R.Call(m["tool"], m["args"]) for m in label["modules"]]):
            return False
    for m in label["modules"]:
        args, why = catalog.check_args(m["tool"], m["args"])
        if args is None or R.ground(R.Call(m["tool"], args), text, ctx, detect_lang(text)):
            return False
        if m["tool"] == "clock" and not clock.detect(R.clock_text(R.Call("clock", args))):
            return False
        if m["tool"] == "event" and when.event_ask(text, NOW, detect_lang(text)) is None:
            return False
        if catalog.BY_NAME[m["tool"]].family in ("opendata", "finance", "plot", "identifier", "water", "brief", "about", "draw", "diagram", "qr",
                                                    "energy", "demarches", "recipes", "air", "risks", "dpe", "medicine", "fuel", "schools") and R.veto_reason(R.Call(m["tool"], args),
                                                                                        text):  # fmt: skip
            return False  # a label the harness would refuse is never taught
    return True


def decision_json(label: dict) -> str:
    d = {"modules": label["modules"], "agent": label["agent"], "needs_web": label["needs_web"]}
    if label.get("ask"):  # a clarifying question (birds/harness/clarify.py): last, as the schema orders it
        d["ask"] = label["ask"]
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def router_record(text, lang, history, label, rng, rid: str, hints_on: bool | None = None) -> dict:
    hints = R.regex_decision(text, history=history, lang=lang, now=NOW)
    if hints_on is False or (hints_on is None and rng.random() < 0.3):
        hints = None  # no hints: the decision must stand on the words alone
    msgs = R.messages(text, history=history, hints=hints, lang=lang)
    msgs.append({"role": "assistant", "content": decision_json(label)})
    return {"id": rid, "source": SOURCE, "license": LICENSE, "lang": lang, "task": "router", "thinking": False,
            "messages": msgs}  # fmt: skip


def native_record(text, lang, history, label, rid: str) -> dict | None:
    call = label.get("native")
    if not call or history:  # a follow-up's earlier turn would be learnt too (birds.render.expand): router only
        return None
    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in NATIVE | {"make_chart"}]
    msgs = [{"role": "system", "content": DEFAULT_SYSTEM[lang]}]
    msgs.append({"role": "user", "content": text})
    msgs.append({"role": "assistant", "content": "",
                 "tool_calls": [{"type": "function", "function": {"name": call["tool"], "arguments": call["args"]}}]})  # fmt: skip
    return {"id": rid, "source": SOURCE, "license": LICENSE, "lang": lang, "task": "tool_call_extra",
            "thinking": False, "tools": tools, "messages": msgs}  # fmt: skip


# share of the positive router records per family (the rest of the budget goes to negatives)
FAMILY_SHARE = {"weather": 0.09, "places": 0.10, "places_nocentre": 0.01, "company": 0.05, "fx": 0.08, "clock_items": 0.07, "events": 0.05,
                "charts": 0.04, "images": 0.04, "office": 0.06, "followups": 0.06, "cards": 0.05,
                "opendata": 0.09, "finance": 0.05, "plot": 0.04, "routes": 0.05,
                "identifiers": 0.04, "water": 0.03, "air": 0.03, "risks": 0.03, "dpe": 0.02, "medicine": 0.02, "fuel": 0.02, "schools": 0.02, "energy": 0.02, "demarches": 0.03, "recipes": 0.03, "briefs": 0.03, "about": 0.01, "draw": 0.03, "diagram": 0.02, "qr": 0.02,
                "entity_define": 0.01, "clarify": 0.02,
                "multi": 0.02}  # fmt: skip


def _negative(label: dict) -> bool:
    """No rich module (an office file or nothing) and no question: the false triggers, office prompts and chat."""
    return all(catalog.BY_NAME[m["tool"]].kind == catalog.HINT for m in label["modules"]) and not label.get("ask")


def _key(text: str, history) -> str:
    prev = R.previous_summary(history) if history else ""
    return R.fold(text) + "|" + R.fold(prev)


# ---------------------------------------------------------------- the data planner (task "data_plan")
# Synthetic tables of four shapes, each with templated questions and the typed spec Bird must answer
# (birds/harness/analysis/planner.py). Every label is checked by planner.check (the engine's own validation) and run
# once on its table; held-out templates go to eval. Negatives: requests that compute nothing ({"analysis": null}).
DATA_TABLES = {
    "ventes": ("Date;Région;Produit;Commercial;Montant (€);Quantité",
               lambda i, r: f"{1 + i % 28:02d}/{1 + i % 12:02d}/{2024 + i % 2};{r.choice(['Nord', 'Sud', 'Est', 'Ouest'])};"
                            f"{r.choice(['Alpha', 'Beta', 'Gamma', 'Delta'])};{r.choice(['Léa', 'Hugo', 'Nina'])};"
                            f"{r.randint(80, 4000)},{r.randint(0, 99):02d};{r.randint(1, 40)}"),
    "rh": ("Mois;Service;Site;Effectif;Absences (j);Salaire moyen (€)",
           lambda i, r: f"{1 + i % 12:02d}/{2023 + i % 3};{r.choice(['Finance', 'IT', 'Ventes', 'RH'])};"
                        f"{r.choice(['Paris', 'Lyon', 'Lille'])};{r.randint(5, 80)};{r.randint(0, 30)};{r.randint(2200, 5200)}"),
    "web": ("Date;Canal;Pays;Visites;Commandes;Revenu (€)",
            lambda i, r: f"{1 + i % 28:02d}/{1 + i % 12:02d}/2025;{r.choice(['SEO', 'Email', 'Social', 'Pub'])};"
                         f"{r.choice(['France', 'Belgique', 'Suisse'])};{r.randint(100, 9000)};{r.randint(0, 200)};"
                         f"{r.randint(0, 20000)}"),
    "budget": ("Poste;Département;Année;Budget (€);Réalisé (€)",
               lambda i, r: f"{r.choice(['Loyer', 'Salaires', 'Marketing', 'IT', 'Voyages'])};"
                            f"{r.choice(['Siège', 'Usine', 'Agence'])};{2023 + i % 3};{r.randint(1000, 90000)};"
                            f"{r.randint(1000, 90000)}"),
}  # fmt: skip
_AGG = {"total": "sum", "moyen": "mean", "médian": "median", "maximum": "max"}
# (template id, table, FR words, EN words, spec builder) ; {m} measure, {d} dimension, {d2} 2nd dimension, {n} top
DATA_TEMPLATES = [
    ("sum_by", None, "{m} total par {dl}", "total {m} by {dl}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "sort": "desc"}, "bar")),
    ("mean_by", None, "{m} moyen par {dl}", "average {m} per {dl}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "mean", "by": d, "sort": "desc"}, "bar")),
    ("top_n", None, "les {n} {dl} avec le plus de {m}", "top {n} {dl} by {m}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "sort": "desc", "top": n}, "hbar")),
    ("bottom_n", None, "les {n} {dl} les plus faibles en {m}", "the {n} {dl} with the least {m}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "sort": "asc", "top": n}, "hbar")),
    ("share", None, "quelle part de {m} pour chaque {dl} ?", "share of {m} for each {dl}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "sort": "desc", "share": True},
                             "donut")),
    ("pivot", None, "{m} par {dl} et par {d2l}", "{m} by {dl} and {d2l}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "pivot": d2}, "stacked")),
    ("heat", None, "carte de chaleur de {m} par {dl} et {d2l}", "heat map of {m} by {dl} and {d2l}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d, "pivot": d2}, "heatmap")),
    ("monthly", "time", "évolution mensuelle de {m}", "monthly {m}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "time": t, "period": "month"}, "line")),
    ("moving", "time", "{m} par mois avec une moyenne mobile sur {n} mois", "{m} per month with a {n}-month moving average",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "time": t, "period": "month",
                              "window": max(2, n)}, "combo")),
    ("change", "time", "variation en % de {m} d'un trimestre à l'autre", "quarter-on-quarter % change of {m}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "time": t, "period": "quarter",
                              "change": True}, "combo")),
    ("filtered", None, "{m} total par {d2l}, seulement pour {v}", "total {m} by {d2l}, only for {v}",
     lambda m, d, d2, t, n: ({"op": "aggregate", "measure": m, "agg": "sum", "by": d2, "sort": "desc"}, "bar")),
    ("compare_by", "years", "compare {y1} et {y2} par {dl}", "compare {y1} and {y2} by {dl}",
     lambda m, d, d2, t, n: ({"op": "compare", "measure": m, "agg": "sum", "time": t, "years": n, "by": d}, "bar")),
    ("corr", "two", "y a-t-il un lien entre {m} et {m2} ?", "is {m} related to {m2}?",
     lambda m, d, d2, t, n: ({"op": "corr", "x": m, "y": n}, "scatter")),
    ("describe", None, "distribution de {m}", "distribution of {m}",
     lambda m, d, d2, t, n: ({"op": "describe", "measure": m}, "auto")),
]  # fmt: skip
DATA_NEGATIVES = [
    ("résume ce fichier", "summarise this file"), ("traduis les en-têtes en anglais", "translate the headers into French"),
    ("rédige un mail à l'équipe avec ce tableau", "write an email to the team about this table"),
    ("explique-moi ce que contient ce tableau", "explain what this table contains"),
    ("corrige l'orthographe des noms", "fix the spelling of the names"), ("merci !", "thanks!"),
]  # fmt: skip
# the table is already in the conversation (an analysis was shown) and the message is about something else: null
# (review 28/11/2026: the rules turned each of these into « sum of the main measure »)
DATA_UNRELATED = [
    ("quelle est la population de Canberra ?", "what is the population of Canberra?"),
    ("combien font 17 x 23 ?", "what is 17 times 23?"),
    ("quel temps fera-t-il demain à Lyon ?", "what will the weather be like in Lyon tomorrow?"),
    ("combien coûte un abonnement Bird ?", "how much is a Bird subscription?"),
    ("quelle est la meilleure façon de présenter ce fichier à mon chef ?", "what is the best way to present this file "
     "to my boss?"),
]  # fmt: skip


def _short_col(name: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", name).strip().lower()


DATA_HELDOUT = ("heat", "bottom_n")


def data_plan_records(seed: int = 0, heldout=DATA_HELDOUT) -> dict:
    from birds.harness.analysis import planner as P
    from birds.harness.analysis.profile import frame_of
    from birds.harness.analysis.query import run_query
    from birds.harness.analysis.table import read_text_table

    rng = random.Random(f"{seed}-data")
    out = {"train": [], "eval": []}
    for tname, (head, row) in DATA_TABLES.items():
        text = head + "\n" + "\n".join(row(i, rng) for i in range(120))
        f = frame_of(read_text_table(text, f"{tname}.csv"))
        nums = [c.name for c in f.columns if c.type == "number"]
        cats = [c.name for c in f.columns if c.type in ("category", "bool")]
        dates = [c.name for c in f.columns if c.type == "date"]
        for tid, need, fr, en, build_spec in DATA_TEMPLATES:
            years = sorted({v.year for v in f.col(dates[0]).values if v is not None})[-2:] if dates else []
            if (need in ("time", "years") and not dates) or (need == "years" and len(years) < 2) \
                    or (need == "two" and len(nums) < 2) or len(cats) < 2:  # fmt: skip
                continue
            for lang in ("fr", "en"):
                m, m2 = rng.sample(nums, 2) if len(nums) > 1 else (nums[0], nums[0])
                d, d2 = rng.sample(cats, 2)
                n = rng.choice([3, 5, 10])
                v = next(x for x in f.col(d).values if x is not None)
                arg = m2 if tid == "corr" else years if tid == "compare_by" else n
                spec, chart = build_spec(m, d, d2, dates[0] if dates else None, arg)
                if tid == "filtered":
                    spec["filters"] = [{"col": d, "op": "eq", "value": v}]
                words = (fr if lang == "fr" else en).format(m=_short_col(m), m2=_short_col(m2), dl=_short_col(d),
                                                          d2l=_short_col(d2), n=n, v=v,
                                                          y1=years[0] if years else "", y2=years[-1] if years else "")  # fmt: skip
                plan, why = P.check(f, {"analysis": spec, "chart": chart})
                if why:
                    raise SystemExit(f"data template {tid} on {tname}: {why}")
                run_query(f, plan["query"], lang)
                hints = P.rule_plan(f, words) if rng.random() < 0.7 else None
                msgs = P.messages(f, words, hints=hints, lang=lang)
                msgs.append({"role": "assistant", "content": P._dump({"analysis": spec, "chart": chart})})
                split = "eval" if tid in heldout else "train"
                out[split].append({"id": f"{SOURCE}-data-{split}-{tname}-{tid}-{lang}", "source": SOURCE,
                                   "license": LICENSE, "lang": lang, "task": "data_plan", "thinking": False,
                                   "messages": msgs, "template": f"data_{tid}"})  # fmt: skip
        # follow-ups with the previous turn's spec: « par {d2} » edits the category, keeps measure and aggregation;
        # an unrelated message computes nothing
        m, d, d2 = nums[0], cats[0], cats[1]
        prev = {"analysis": {"op": "aggregate", "measure": m, "agg": "mean", "by": d, "sort": "desc"}, "chart": "bar"}
        follow = [("by", ("par " if lang == "fr" else "by ") + _short_col(d2), lang,
                   {"analysis": {**prev["analysis"], "by": d2}, "chart": "bar"}) for lang in ("fr", "en")]
        follow += [(f"unrelated{j}", words, lang, {"analysis": None, "chart": "auto"})
                   for j, pair in enumerate(DATA_UNRELATED) for lang, words in zip(("fr", "en"), pair, strict=True)]
        for fid, words, lang, answer in follow:
            if answer["analysis"]:
                plan, why = P.check(f, answer)
                if why:
                    raise SystemExit(f"data follow-up {fid} on {tname}: {why}")
                run_query(f, plan["query"], lang)
            msgs = P.messages(f, words, previous=prev, hints=P.rule_plan(f, words, prev), lang=lang)
            msgs.append({"role": "assistant", "content": P._dump(answer)})
            out["train"].append({"id": f"{SOURCE}-data-train-{tname}-follow-{fid}-{lang}", "source": SOURCE,
                                 "license": LICENSE, "lang": lang, "task": "data_plan", "thinking": False,
                                 "messages": msgs, "template": "data_none" if answer["analysis"] is None
                                 else f"data_follow_{fid}"})  # fmt: skip
        for j, (fr, en) in enumerate(DATA_NEGATIVES):
            for lang, words in (("fr", fr), ("en", en)):
                msgs = P.messages(f, words, hints=P.rule_plan(f, words), lang=lang)
                msgs.append({"role": "assistant", "content": P._dump({"analysis": None, "chart": "auto"})})
                out["train"].append({"id": f"{SOURCE}-data-train-{tname}-neg{j}-{lang}", "source": SOURCE,
                                     "license": LICENSE, "lang": lang, "task": "data_plan", "thinking": False,
                                     "messages": msgs, "template": "data_none"})  # fmt: skip
    return out


def build(n: int = 6000, seed: int = 0, heldout_share: float = 0.12) -> dict:
    import router_data as D

    rng = random.Random(seed)
    bench = {R.fold(it["text"]) for it in D.items()}
    raw = []
    for fam in FAMILIES:
        for tid, lang, text, history, label in fam(random.Random(f"{seed}-{fam.__name__}")):
            raw.append((fam.__name__, tid, lang, text, history, label))
    tids = sorted({r[1] for r in raw})
    held = {t for t in tids if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000 < heldout_share * 1000}
    seen: set[str] = set()
    pool = {"train": [], "eval": []}
    stats = {"rejected_label": 0, "duplicate": 0, "bench_overlap": 0}
    for fam, tid, lang, text, history, label in raw:
        for v in variants(text, lang, label, rng):
            k = _key(v, history)
            if k in seen:
                stats["duplicate"] += 1
                continue
            seen.add(k)
            if R.fold(v) in bench and not history:
                stats["bench_overlap"] += 1
                continue
            if not check(v, history, label):
                stats["rejected_label"] += 1
                continue
            pool["eval" if tid in held else "train"].append((fam, tid, lang, v, history, label))
    out = {"train": [], "eval": [], "bench_heldout": []}
    for split, items in pool.items():
        rng.shuffle(items)
        neg = [x for x in items if _negative(x[5])]
        pos = [x for x in items if not _negative(x[5])]
        # a negative the parsers misread comes twice, with their (wrong) hints and without: the model learns to
        # overrule them
        budget = n if split == "train" else max(1, n // 8)
        # negatives take at most half the budget: with the compiled-table and clarifying-question families (04/12/2026)
        # they alone filled a small build, and no positive (nor any native call) was left
        cap = max(1, budget // 2)
        picked = [(x, True) for x in neg][:cap]
        picked += [(x, False) for x in neg[:cap] if R.regex_decision(x[3], history=x[4], lang=x[2], now=NOW).modules]
        picked = picked[:cap]
        share = {f: max(1, int(budget * w)) for f, w in FAMILY_SHARE.items()}
        for x in pos:
            if share.get(x[0], 0) > 0 and len(picked) < budget:
                share[x[0]] -= 1
                picked.append((x, None))
        rng.shuffle(picked)
        for i, ((_fam, tid, lang, text, history, label), hints_on) in enumerate(picked[:budget]):
            rec = router_record(text, lang, history, label, rng, f"{SOURCE}-{split}-r{i:06d}", hints_on)
            out[split].append({**rec, "template": tid})
            nat = native_record(text, lang, history, label, f"{SOURCE}-{split}-n{i:06d}") if hints_on is None else None
            if nat:
                out[split].append({**nat, "template": tid})
    for i, it in enumerate(D.items()):  # the bench, for evaluation only
        lab = D.oracle(it)
        out["bench_heldout"].append(
            router_record(
                it["text"],
                detect_lang(it["text"]),
                it["history"],
                {**lab, "native": None},
                rng,
                f"{SOURCE}-bench-{i:06d}",
            )
            | {"family": it["family"], "label": it["label"]}  # fmt: skip
        )
    data = data_plan_records(seed)  # the analysis planner (birds/harness/analysis/planner.py)
    for split in ("train", "eval"):
        out[split] += data[split]
        rng.shuffle(out[split])
    bad = [(r["id"], errors(r)) for s in out.values() for r in s if errors({k: v for k, v in r.items()
                                                                             if k not in ("family", "label")})]  # fmt: skip
    if bad:
        raise SystemExit(f"invalid records: {bad[:3]}")
    st = {"filtered": stats, "templates": len(tids) + len(DATA_TEMPLATES),
          "held_out_templates": sorted(held | {f"data_{t}" for t in DATA_HELDOUT})}  # fmt: skip
    for split, rows in out.items():
        st[split] = {
            "records": len(rows),
            "router": sum(r["task"] == "router" for r in rows),
            "tool_call_extra": sum(r["task"] == "tool_call_extra" for r in rows),
            "data_plan": sum(r["task"] == "data_plan" for r in rows),
            "fr": sum(r["lang"] == "fr" for r in rows),
            "negatives": sum(
                r["task"] == "router" and _negative(json.loads(r["messages"][-1]["content"])) for r in rows
            ),  # fmt: skip
            "follow_ups": sum(
                r["task"] == "router" and "Tour précédent" in r["messages"][-2]["content"] for r in rows
            ),  # fmt: skip
        }
    rx = reflexion_records(seed)  # Mode Réflexion: the level decision (task « reflexion »)
    for split in ("train", "eval"):
        out[split] += rx[split]
        st[split]["reflexion"] = len(rx[split])
        st[split]["records"] += len(rx[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in rx[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(rx["held"]))
    sc = selfcheck_records(seed)  # Auto-vérification: the draft re-read before sending (task « selfcheck »)
    for split in ("train", "eval"):
        out[split] += sc[split]
        st[split]["selfcheck"] = len(sc[split])
        st[split]["records"] += len(sc[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in sc[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(sc["held"]))
    ns = nextsteps_records(seed)  # next steps under an answer (task « nextsteps »)
    for split in ("train", "eval"):
        out[split] += ns[split]
        st[split]["nextsteps"] = len(ns[split])
        st[split]["records"] += len(ns[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in ns[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(ns["held"]))
    ck = codekit_records(seed)  # the code kit picker (task « codekit »)
    for split in ("train", "eval"):
        out[split] += ck[split]
        st[split]["codekit"] = len(ck[split])
        st[split]["records"] += len(ck[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in ck[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(ck["held"]))
    di = design_intent_records(seed)  # a design edit: what it does, the short JSON (task « edit_intent »)
    for split in ("train", "eval"):
        out[split] += di[split]
        st[split]["edit_intent"] = len(di[split])
        st[split]["records"] += len(di[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in di[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(di["held"]))
    cv = canvas_records(seed)  # a deliverable open in the canvas: the router's « canvas » field (task « router »)
    for split in ("train", "eval"):
        out[split] += cv[split]
        st[split]["canvas"] = len(cv[split])
        st[split]["records"] += len(cv[split])
        st[split]["router"] += len(cv[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in cv[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(cv["held"]))
    wq = search_query_records(seed)  # web_search: the query in the user's language (task « tool_call_extra »)
    for split in ("train", "eval"):
        out[split] += wq[split]
        st[split]["search_lang"] = len(wq[split])
        st[split]["records"] += len(wq[split])
        st[split]["tool_call_extra"] += len(wq[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in wq[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(wq["held"]))
    wr = search_recency_records(seed)  # web_search: recency decided by the model, alt_query, negatives
    for split in ("train", "eval"):
        out[split] += wr[split]
        st[split]["search_recency"] = len(wr[split])
        st[split]["records"] += len(wr[split])
        st[split]["tool_call_extra"] += len(wr[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in wr[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(wr["held"]))
    ce = chart_edit_records(seed)  # a change to the chart just shown: router + edit_chart (02/12/2026)
    for split in ("train", "eval"):
        out[split] += ce[split]
        st[split]["chart_edit"] = len(ce[split])
        st[split]["records"] += len(ce[split])
        st[split]["router"] += sum(r["task"] == "router" for r in ce[split])
        st[split]["tool_call_extra"] += sum(r["task"] == "tool_call_extra" for r in ce[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in ce[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(ce["held"]))
    dr = draw_records(seed)  # Bird's drawings: the composer's scenes and the edits as operations (02/12/2026)
    for split in ("train", "eval"):
        out[split] += dr[split]
        st[split]["draw"] = len(dr[split])
        st[split]["records"] += len(dr[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in dr[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(dr["held"]))
    fj = __import__("file_job_data").records(sys.modules[__name__], seed)  # file jobs of Bird's remote computer (09/12/2026)
    for split in ("train", "eval"):
        out[split] += fj[split]
        st[split]["file_job"] = len(fj[split])
        st[split]["records"] += len(fj[split])
        st[split]["router"] += sum(r["task"] == "router" for r in fj[split])
        st[split]["tool_call_extra"] += sum(r["task"] == "tool_call_extra" for r in fj[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in fj[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(fj["held"]))
    ls = __import__("look_at_site_data").records(sys.modules[__name__], seed)  # « inspire-toi de ce site » (10/12/2026)
    for split in ("train", "eval"):
        out[split] += ls[split]
        st[split]["look_at_site"] = len(ls[split])
        st[split]["records"] += len(ls[split])
        st[split]["router"] += sum(r["task"] == "router" for r in ls[split])
        st[split]["tool_call_extra"] += sum(r["task"] == "tool_call_extra" for r in ls[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in ls[split])
        routed = [r for r in ls[split] if r["task"] == "router"]  # its look-alikes (a site named for its content)
        st[split]["negatives"] += sum(_negative(json.loads(r["messages"][-1]["content"])) for r in routed)
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(ls["held"]))
    cs = __import__("console_data").records(sys.modules[__name__], seed)  # the console of Bird's remote computer
    for split in ("train", "eval"):
        out[split] += cs[split]
        st[split]["console"] = len(cs[split])
        st[split]["records"] += len(cs[split])
        st[split]["tool_call_extra"] += len(cs[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in cs[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(cs["held"]))
    pf = __import__("python_fix_data").records(sys.modules[__name__], seed)  # run → observe → fix (10/12/2026)
    for split in ("train", "eval"):
        out[split] += pf[split]
        st[split]["python_fix"] = len(pf[split])
        st[split]["records"] += len(pf[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in pf[split])
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(pf["held"]))
    r3 =__import__("retrain_v3_data").records(sys.modules[__name__], seed)  # the indirect asks of § 9 (09/12/2026)
    for split in ("train", "eval"):
        out[split] += r3[split]
        st[split]["retrain_v3"] = len(r3[split])
        st[split]["records"] += len(r3[split])
        st[split]["router"] += sum(r["task"] == "router" for r in r3[split])
        st[split]["tool_call_extra"] += sum(r["task"] == "tool_call_extra" for r in r3[split])
        st[split]["fr"] += sum(r["lang"] == "fr" for r in r3[split])
        routed = [r for r in r3[split] if r["task"] == "router"]
        st[split]["negatives"] += sum(_negative(json.loads(r["messages"][-1]["content"])) for r in routed)
        st[split]["follow_ups"] += sum("Tour précédent" in r["messages"][-2]["content"] for r in routed)
        st[split]["canvas"] += sum(
            "Livrable ouvert" in r["messages"][-2]["content"] or "Open deliverable" in r["messages"][-2]["content"]
            for r in routed
        )  # fmt: skip
    st["held_out_templates"] = sorted(set(st["held_out_templates"]) | set(r3["held"]))
    st["retrain_v3"] = r3["stats"]
    out["stats"] = st
    return out


# ---------------------------------------------------------------- Bird's drawings: the composer and the edits
# Each spec taught is a vetted one (drawing v2, 03/12/2026): read from the words by the rules
# (birds/harness/draw_build.spec_from_words), checked by normalize_spec and built by the templates, every named thing
# present or listed in « unmet »; the model fills fields (composition, setting, time, weather, season, style, the
# subject's pose and accessories, the others with their relation), never coordinates. Each edit is the parser's
# operations on such a scene (draw.parse_edit), checked by apply_ops. The asks of scripts/bench_draw.py
# (DRAW_YES, DRAW_VARIETY) never reach train.
DR2_SUBJECTS_FR = DR_SUBJECTS_FR + [
    "un dragon", "un robot", "une licorne", "un monstre", "un bonhomme de neige", "une sorcière", "un dinosaure",
    "un panda", "un pingouin", "une baleine", "une pieuvre", "un éléphant", "une girafe", "un lion", "un fantôme",
    "une citrouille", "un sous-marin", "une fée", "un magicien", "un écureuil", "un hérisson", "une tortue",
    "une montgolfière", "un hélicoptère", "un tracteur", "un phare de vélo"]  # fmt: skip
DR2_SUBJECTS_EN = DR_SUBJECTS_EN + [
    "a dragon", "a robot", "a unicorn", "a monster", "a snowman", "a witch", "a dinosaur", "a panda", "a penguin",
    "a whale", "an octopus", "an elephant", "a giraffe", "a lion", "a ghost", "a pumpkin", "a submarine", "a fairy",
    "a wizard", "a squirrel", "a hedgehog", "a turtle", "a hot air balloon", "a tractor"]  # fmt: skip
DR2_AXES_FR = {
    "setting": ["à la plage", "dans la forêt", "à la montagne", "en ville", "dans le salon", "au fond de la mer",
                "dans l'espace", "dans un jardin", "à la ferme", "dans un parc", "au bord d'un lac"],
    "time": ["la nuit", "au coucher du soleil", "au lever du soleil"],
    "weather": ["sous la pluie", "dans la tempête", "dans le brouillard", "un jour de grand vent", "sous la neige"],
    "season": ["en automne", "au printemps", "en hiver", "en été"],
    "style": ["style crayon", "en coloriage", "à l'aquarelle", "au crayon à papier", "style dessin d'enfant"],
    "pose": ["qui dort", "qui saute", "qui marche"],
    "acc": ["avec un chapeau de fête", "avec une couronne", "avec une écharpe", "avec des lunettes", "avec une cape"],
    "palette": ["en couleurs pastel", "en noir et blanc"],
    "comp": ["en gros plan", "en portrait"],
}  # fmt: skip
DR2_AXES_EN = {
    "setting": ["at the beach", "in the forest", "in the mountains", "in the city", "in the living room",
                "under the sea", "in space", "in a garden", "on a farm", "in a park"],
    "time": ["at night", "at sunset", "at dawn"],
    "weather": ["in the rain", "in a storm", "in the fog", "on a windy day", "in the snow"],
    "season": ["in autumn", "in spring", "in winter", "in summer"],
    "style": ["in crayon", "as a colouring page", "in watercolour", "as a pencil sketch"],
    "pose": ["sleeping", "jumping", "walking"],
    "acc": ["with a party hat", "wearing a crown", "with a scarf", "wearing glasses", "with a cape"],
    "palette": ["in pastel colours", "in black and white"],
    "comp": ["close-up", "as a portrait"],
}  # fmt: skip
DR2_HEADS_FR = ["dessine-moi {s}", "dessine {s}", "fais un dessin de {s}", "un dessin d'enfant : {s}", "illustre {s}",
                "tu peux me dessiner {s} ?"]  # fmt: skip
DR2_HEADS_EN = ["draw {s}", "draw me {s}", "sketch {s}", "make a simple drawing of {s}", "doodle {s}"]
DR2_THEMES = [
    ("fr", "un dessin pour l'anniversaire de mon fils"), ("fr", "une carte de Noël avec un sapin"),
    ("fr", "un dessin d'Halloween"), ("fr", "une carte pour la fête des pères"), ("fr", "un pique-nique au parc"),
    ("fr", "un jardin japonais au printemps"), ("fr", "un potager avec des carottes"), ("fr", "une ville la nuit"),
    ("fr", "un camping au bord d'un lac"), ("fr", "le fond de la mer avec une pieuvre"),
    ("fr", "un chat qui dort sur le canapé"), ("fr", "un chien dans sa niche en hiver"),
    ("fr", "un mouton dans une caisse"), ("fr", "deux lapins dans un pré"), ("fr", "trois poissons et une baleine"),
    ("fr", "esquisse un logo pour le café « Le Zinc »"), ("fr", "un logo avec un renard pour « Atelier Roux »"),
    ("en", "a birthday card for Emma"), ("en", "a christmas card with a snowman"), ("en", "a spooky halloween scene"),
    ("en", "a cat sleeping on the bed"), ("en", "a dog and a cat playing together"), ("en", "a city skyline at dusk"),
    ("en", "a logo sketch with an owl and the words \"Night Owl\""), ("en", "a picnic in the park in summer"),
] + [("fr", f"dessine {a} qui {p}") for a in ("un chat", "un chien", "un renard", "un ours", "un lapin", "un mouton",
                                             "un lion", "un cochon", "une souris")
     for p in ("dort", "saute", "marche", "se promène", "fait la sieste")] + [
    ("en", f"draw {a} {p}") for a in ("a cat", "a dog", "a fox", "a bear", "a rabbit", "a sheep")
    for p in ("sleeping", "jumping", "walking", "taking a nap")]  # fmt: skip
DRAW_EDITS = [
    ("fr", "ajoute un soleil"), ("fr", "ajoute un arbre à gauche"), ("fr", "plus grand"), ("fr", "mets-le en bleu"),
    ("fr", "enlève les nuages"), ("fr", "fais-en une scène de nuit"), ("fr", "ajoute deux nuages"),
    ("fr", "mets-le en rouge et plus petit"), ("en", "add a rainbow"), ("en", "make it bigger"),
    ("en", "make it green"), ("en", "add a tree on the left"), ("en", "remove the clouds"),
    # v2: another version, a style, the weather, a season, a pose, an accessory, a place
    ("fr", "Une autre version"), ("fr", "passe en style crayon"), ("fr", "en coloriage"), ("fr", "sous la pluie"),
    ("fr", "en automne"), ("fr", "fais-le dormir"), ("fr", "ajoute un chapeau de fête"), ("fr", "à la plage"),
    ("en", "Another version"), ("en", "in watercolour"), ("en", "make it rain"), ("en", "put a crown on it"),
    ("en", "make it winter"),
]  # fmt: skip


def _spec_target(spec: dict, ask: str, lang: str) -> dict:
    """The spec as the composer writes it: the required fields, then only what differs from the defaults."""
    from birds.harness import draw as D

    sub = {k: v for k, v in spec["subject"].items() if not (k == "count" and v == 1)}
    out = {"title": spec.get("title") or D._subject_title(ask, lang), "composition": spec["composition"],
           "setting": spec["setting"], "time": spec["time"]}  # fmt: skip
    for key, default in (("weather", "clear"), ("season", "none"), ("palette", "vivid"), ("style", "flat")):
        if spec[key] != default:
            out[key] = spec[key]
    out["subject"] = sub
    others = [{k: v for k, v in o.items() if not (k == "count" and v == 1) and not (k == "where" and v == "auto")}
              for o in spec["others"]]  # fmt: skip
    if others:
        out["others"] = others
    if spec.get("text"):
        out["text"] = spec["text"]
    if spec.get("unmet"):
        out["unmet"] = spec["unmet"]
    return out


def _draw_asks(rng) -> list[tuple[str, str]]:
    asks: list[tuple[str, str]] = []
    for lang, subjects, axes, heads in (("fr", DR2_SUBJECTS_FR, DR2_AXES_FR, DR2_HEADS_FR),
                                        ("en", DR2_SUBJECTS_EN, DR2_AXES_EN, DR2_HEADS_EN)):  # fmt: skip
        names = sorted(axes)
        for s in subjects:
            for n_mods in (0, 1, 1, 2, 2, 3):
                picked = rng.sample(names, n_mods)
                mods = " ".join(rng.choice(axes[a]) for a in picked)
                ask = rng.choice(heads).format(s=s)
                if "pose" in picked and lang == "fr":  # « dessine un chat qui dort » before the other words
                    ask = ask.replace(s, f"{s} {rng.choice(axes['pose'])}")
                    mods = " ".join(rng.choice(axes[a]) for a in picked if a != "pose")
                asks.append((lang, f"{ask} {mods}".strip().replace(" ?", "") if mods else ask))
    asks += DR2_THEMES
    return list(dict.fromkeys(asks))


def draw_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    from birds.harness import draw as D
    from birds.harness import draw_build as B
    from birds.harness.tools import draw as T

    try:
        import bench_draw

        bench = {q for q, _ in bench_draw.DRAW_YES} | {q for _, q, _, _ in bench_draw.DRAW_VARIETY}
    except ImportError:  # pragma: no cover - the bench sits next to this script
        bench = set()
    rng = random.Random(f"{seed}-draw")
    out: dict = {"train": [], "eval": [], "held": ["draw_compose_heldout"]}
    for i, (lang, ask) in enumerate(_draw_asks(rng)):
        if ask in bench:
            continue
        spec = B.spec_from_words(ask, lang=lang)
        if spec is None or B.build(spec, B.variant_of(ask), lang=lang, request=ask) is None:
            continue
        if spec["subject"].get("accessories") and not B.L.PRIMS[spec["subject"]["kind"]].anchors:
            continue  # a crown on a train: nothing to wear it
        msgs = T.messages(ask, lang) + [{"role": "assistant", "content": T._dump(_spec_target(spec, ask, lang))}]
        # held out: one ask in eight (its own template name, never in train)
        split = "eval" if i % int(1 / heldout_share) == 0 else "train"
        tpl = "draw_compose_heldout" if split == "eval" else "draw_compose"
        out[split].append({"id": f"{SOURCE}-draw-{split}-{i}-{lang}", "source": SOURCE, "license": LICENSE,
                           "lang": lang, "task": "draw_compose", "thinking": False, "messages": msgs,
                           "template": tpl})  # fmt: skip
        if i % 3 == 0:
            scene = D.compose_rules(ask, lang=lang)
            for j, (el, words) in enumerate(DRAW_EDITS):
                if el != lang or scene is None or (j + i) % 3:
                    continue
                ops = D.parse_edit(words, scene)
                if not ops or D.apply_ops(scene, ops, lang=lang)[0] is None:
                    continue
                msgs = T.op_messages(words, scene, lang) + [{"role": "assistant", "content": T._dump({"ops": ops})}]
                out["train"].append({"id": f"{SOURCE}-draw-edit-{i}-{j}-{lang}", "source": SOURCE, "license": LICENSE,
                                     "lang": lang, "task": "draw_edit", "thinking": False, "messages": msgs,
                                     "template": "draw_edit"})  # fmt: skip
    return out


# ---------------------------------------------------------------- an open deliverable (the router's « canvas »)
# Owner's report 29/11/2026: a follow-up on the page open in the canvas started the team or a new document. With
# a deliverable open, the router prompt names it (router.messages(artifact=…)) and the decision says what the message
# does to it: edit | new | none. (template id, lang, kind, phrasings with {slots}, canvas, agent, needs_web); the
# phrasings of scripts/bench_canvas_followups.py (FOLLOWUPS, MODEL_ONLY, REPLAY) never reach train.
CV_ARTIFACTS = {
    "code": [("Vélos cargo à Paris", "index.html, style.css, script.js"), ("Boulangerie du coin", "index.html, style.css"),
             ("Portfolio", "index.html, kit.css, style.css"), ("Météo des plages", "index.html, script.js")],
    "doc": [("Rapport mobilité", 5), ("Note de cadrage", 4), ("Compte rendu du comité", 3)],
    "deck": [("Plan vélo 2027", 7), ("Lancement produit", 6), ("Bilan annuel", 8)],
}
CV_SLOTS = {
    "part_fr": ["une section", "un paragraphe", "une partie", "un encadré", "une galerie de photos", "une FAQ"],
    "topic_fr": ["les aides de la ville", "les tarifs", "la sécurité", "les avis des clients", "l'histoire du projet",
                 "les horaires", "la livraison"],
    "part_en": ["a section", "a paragraph", "a gallery", "an FAQ", "a short intro"],
    "topic_en": ["city subsidies", "pricing", "safety", "customer reviews", "opening hours", "delivery"],
    "city": ["Lyon", "Nantes", "Lille", "Rennes", "Toulouse"],
    "who": ["Paul", "Marie", "Karim", "Sophie"],
    "subj_fr": ["la sobriété numérique", "le télétravail", "les mobilités douces", "la cybersécurité en PME"],
    "subj_en": ["remote work", "digital sobriety", "urban cycling", "cyber security for small firms"],
}
CV_TEMPLATES = [
    # ---- edit: a part, the earlier turn's content, a pronoun, a short instruction
    ("cv_part_fr", "fr", "*", ["ajoute {part_fr} sur {topic_fr}", "rajoute {part_fr} sur {topic_fr} stp",
                               "tu peux ajouter {part_fr} sur {topic_fr} ?", "mets {part_fr} sur {topic_fr}"],
     "edit", "off", False),
    ("cv_prev_fr", "fr", "*", ["ok ajoute-le", "intègre ça", "mets le résultat dedans", "reprends ce que tu viens "
                               "d'écrire et mets-le dedans", "intègre la réponse précédente", "ajoute ces infos"],
     "edit", "off", False),
    ("cv_more_fr", "fr", "*", ["parle aussi de {topic_fr}", "développe {topic_fr}", "et mets {topic_fr} aussi",
                               "rends-le plus clair", "améliore le design", "fais plus court"], "edit", "off", False),
    ("cv_code_fr", "fr", "code", ["code ça dans la page", "mets à jour le code avec ça", "ajoute un bouton de contact",
                                  "change les couleurs du site", "ajoute une animation au titre"], "edit", "off", False),
    ("cv_part_en", "en", "*", ["add {part_en} about {topic_en}", "can you add {part_en} on {topic_en}?",
                               "put {part_en} about {topic_en} in it"], "edit", "off", False),
    ("cv_prev_en", "en", "*", ["ok add it", "put that in", "integrate the previous answer", "use what you just "
                               "wrote in it", "add those facts"], "edit", "off", False),
    ("cv_code_en", "en", "code", ["code that into the page", "update the code with it", "add a contact button",
                                  "make the site colours warmer"], "edit", "off", False),
    # ---- new: another deliverable on its own subject
    ("cv_new_fr", "fr", "*", ["fais une présentation sur {subj_fr}", "rédige un rapport sur {subj_fr}",
                              "crée une page web sur {subj_fr}"], "new", "auto", False),
    ("cv_new_en", "en", "*", ["make a deck about {subj_en}", "write a report on {subj_en}"], "new", "auto", False),
    # ---- none: another task while it is open
    ("cv_none_fr", "fr", "*", ["merci !", "c'est parfait, merci", "envoie un mail à {who} pour lui dire bonjour",
                               "rappelle-moi d'appeler {who} demain", "explique-moi la différence entre HTML et CSS",
                               "tu fais quoi ce week-end ?"], "none", "off", False),
    ("cv_none_en", "en", "*", ["thanks!", "how are you today?", "remind me to call {who} tomorrow",
                               "what does HTML stand for?"], "none", "off", False),
    # ---- the team: a deep research asked in so many words
    ("cv_team_fr", "fr", "*", ["fais une recherche approfondie sur {subj_fr}, avec des sources"], "none", "on", True),
    ("cv_team_en", "en", "*", ["do an in-depth research on {subj_en} with sources"], "none", "on", True),
]


# ---- redo: the user says the open deliverable is about the wrong thing (review 04/12/2026, « pas du tout c'est
# l'analyse du pay gap entre employés »): the same deliverable made again as its next version, the subject and the
# standalone query rewritten from the earlier request and the correction. (lang, kind, earlier request, the open
# deliverable's title, correction, subject, query). The owner's own phrasings (tests/test_research_correction.py,
# scripts/bench_doc_followups.py REDO) never reach train.
CV_REDO = [
    ("fr", "doc", "fais un doc sur le burn out", "Burn-out : le film", "non je parlais du burn out au travail, le "
     "syndrome", "burn-out professionnel", "syndrome d'épuisement professionnel burn-out au travail"),
    ("fr", "deck", "présentation sur la loi climat", "Loi climat (Canada)", "c'est pas le bon pays, la loi climat "
     "française de 2021", "loi Climat et résilience", "loi Climat et résilience 2021 France"),
    ("fr", "doc", "rédige un doc sur Mercure", "Mercure (planète)", "pas du tout, je voulais dire le dieu romain",
     "Mercure dieu romain", "Mercure dieu romain mythologie"),
    ("fr", "deck", "fais une présentation sur le CSE", "CSE : Conseil scientifique", "non c'est le comité social et "
     "économique en entreprise", "comité social et économique", "comité social et économique CSE entreprise"),
    ("fr", "doc", "doc sur la directive retour", "Directive retour (immigration)", "mauvais sujet, je parlais du "
     "droit de rétractation des consommateurs", "droit de rétractation", "droit de rétractation consommateur 14 "
     "jours directive 2011/83/UE"),
    ("en", "doc", "make a doc on Jaguar", "Jaguar (animal)", "no, I meant the car company", "Jaguar Cars",
     "Jaguar Cars British car manufacturer"),
    ("en", "deck", "slides about the Green Deal", "Green New Deal (US)", "wrong one, the European Green Deal",
     "European Green Deal", "European Green Deal European Commission climate"),
]


def redo_records(rng) -> list[tuple[str, dict]]:
    """(lang, record messages + label) of the redo phrasings, each with its accentless lowercase variant."""
    out = []
    for lang, kind, before, title, said, subject, query in CV_REDO:
        name = {"doc": "document", "deck": "présentation" if lang == "fr" else "deck"}[kind]
        unit = "sections" if kind == "doc" else ("diapositives" if lang == "fr" else "slides")
        artifact = f"{name} « {title} » v1 ({rng.randint(3, 7)} {unit})"
        history = [{"role": "user", "content": before}, {"role": "assistant", "content": "…"}]
        for v in dict.fromkeys((said, _no_accents(said).lower())):
            hints = R.regex_decision(v, lang=lang, now=NOW)
            hints.canvas = "redo"
            msgs = R.messages(v, history=history, hints=hints if rng.random() >= 0.3 else None, lang=lang,
                              artifact=artifact)  # fmt: skip
            label = {"modules": [{"tool": "office", "args": {"kind": "document" if kind == "doc" else "slides",
                                                             "subject": subject, "query": query,
                                                             "research": "topic"}}],
                     "agent": "auto", "needs_web": True, "canvas": "redo"}  # fmt: skip
            msgs.append({"role": "assistant", "content": json.dumps(label, ensure_ascii=False, separators=(",", ":"))})
            out.append((lang, msgs))
    return out


def _cv_artifact(kind: str, lang: str, rng) -> str:
    title, parts = rng.choice(CV_ARTIFACTS[kind])
    if kind == "code":
        return f"code « {title} » v{rng.randint(1, 6)} ({parts})"
    name = {"doc": "document", "deck": "présentation" if lang == "fr" else "deck"}[kind]
    unit = "sections" if kind == "doc" else ("diapositives" if lang == "fr" else "slides")
    return f"{name} « {title} » v{rng.randint(1, 4)} ({parts} {unit})"


def canvas_records(seed: int = 0, heldout_share: float = 0.15) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}: router records with an open deliverable, one per filled
    phrasing and kind (and its accentless lowercase variant), the parsers' hint shown or not, templates held out
    whole like the router's."""
    import bench_canvas_followups as BC

    from birds.canvas import intents as CI

    rng = random.Random(f"{seed}-canvas")
    banned = {R.fold(t[0]) for t in BC.FOLLOWUPS + BC.MODEL_ONLY} | {R.fold(t) for t, _ in BC.REPLAY}
    held = {t for t, *_ in CV_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, kinds, phrasings, canvas, agent, web in CV_TEMPLATES:
        for ph, kind, _ in itertools.product(phrasings, ("code", "doc", "deck") if kinds == "*" else (kinds,), range(3)):
            text = re.sub(r"\{(\w+)\}", lambda m: rng.choice(CV_SLOTS[m.group(1)]), ph)
            for v in (text, _no_accents(text).lower()):
                k = (R.fold(v), kind)
                if k in seen or k[0] in banned:
                    continue
                seen.add(k)
                hints = R.regex_decision(v, lang=lang, now=NOW)
                hints.canvas = "edit" if CI.edit_ask(v, kind, shown=True) else "none"
                if rng.random() < 0.3:
                    hints = None  # the decision stands on the words alone
                msgs = R.messages(v, hints=hints, lang=lang, artifact=_cv_artifact(kind, lang, rng))
                label = {"modules": [], "agent": agent, "needs_web": web, "canvas": canvas}
                msgs.append({"role": "assistant", "content": json.dumps(label, ensure_ascii=False,
                                                                        separators=(",", ":"))})  # fmt: skip
                split = "eval" if tid in held else "train"
                out[split].append({"id": f"{SOURCE}-{split}-cv{len(out[split]):06d}", "source": SOURCE,
                                   "license": LICENSE, "lang": lang, "task": "router", "thinking": False,
                                   "messages": msgs, "template": tid})  # fmt: skip
    for lang, msgs in redo_records(rng):  # a redo is always trained: the eval cases are the owner's own phrasings
        out["train"].append({"id": f"{SOURCE}-train-cv{len(out['train']):06d}", "source": SOURCE, "license": LICENSE,
                             "lang": lang, "task": "router", "thinking": False, "messages": msgs,
                             "template": "cv_redo"})  # fmt: skip
    return out


# ---------------------------------------------------------------- the code kit picker (birds/canvas/codekit)
# (template id, lang, phrasings with {slots}, the choice). The exact prompt (codekit.messages, the rules' hint
# included) and the JSON choice as the one assistant turn; router_data.CODEKIT_CASES never reach train.
# a slot value is the words, or (the words, the subject to research: codekit's ``subject``)
CK_SLOTS = {
    "animal": [("les lycaons", "Lycaon"), ("les manchots empereurs", "Manchot empereur"), ("le lynx boréal",
               "Lynx boréal"), ("les abeilles", "Abeille"), ("les loutres", "Loutre"), ("le hérisson", "Hérisson"),
               ("les orques", "Orque"), ("le panda roux", "Panda roux")],
    # real places, some typed without their capital (live 04/12/2026: « un mini-site sur biarritz avec des images »)
    "place": [("biarritz", "Biarritz"), ("Saint-Malo", "Saint-Malo"), ("la dune du Pilat", "Dune du Pilat"),
              ("le Mont-Saint-Michel", "Mont-Saint-Michel"), ("annecy", "Annecy"), ("les gorges du Verdon",
              "Gorges du Verdon"), ("Carcassonne", "Carcassonne"), ("la baie de Somme", "Baie de Somme")],
    "place_en": [("Biarritz", "Biarritz"), ("Edinburgh", "Edinburgh"), ("the Grand Canyon", "Grand Canyon"),
                 ("Mont Saint-Michel", "Mont-Saint-Michel"), ("lisbon", "Lisbon")],
    "shop": ["une boulangerie", "un fleuriste", "une librairie de quartier", "un atelier de vélos", "une crèche",
             "un cabinet d'architectes"],
    "item": ["un sac à dos", "une lampe de bureau", "un vélo pliant", "une théière", "un casque audio"],
    "city": ["Lyon", "Nantes", "Bordeaux", "Strasbourg", "Montpellier", "Rennes"],
    "fest": ["un festival de musique", "une conférence tech", "un salon du livre", "un tournoi de pétanque"],
    "job": ["un illustrateur", "une architecte", "un développeur web", "une céramiste"],
}  # fmt: skip
CK_TEMPLATES = [
    # a page about a real animal or place: photos of it (Bird chooses them) and its research before writing
    ("ck_minisite", "fr", ["Fais un minisite sur {animal}", "Crée un petit site pour présenter {animal}",
                           "Un mini-site pour découvrir {animal}"],
     {"template": "minisite", "images": True, "subject": "animal"}),
    ("ck_minisite_photos", "fr", ["Crée un mini-site sur {place} avec des images", "Fais un petit site sur {place}, "
                                  "avec des photos", "Un minisite pour découvrir {place} avec quelques photos"],
     {"template": "minisite", "patterns": ["gallery"], "images": True, "subject": "place"}),
    ("ck_place", "fr", ["Fais un site sur {place}", "Crée une page web qui présente {place}"],
     {"template": "minisite", "images": True, "subject": "place"}),
    ("ck_minisite_noimg", "fr", ["Un mini-site sur {animal} sans photos", "Fais un minisite sur {place}, sans images",
                                 "Fais un site sur {place} sans les photos", "Un minisite sur {animal}, pas d'images"],
     {"template": "minisite", "images": False, "subject": "animal|place"}),
    ("ck_landing_photos", "fr", ["Crée un site vitrine pour {shop} avec des photos",
                                 "Fais une landing page pour {shop}, avec des images"],
     {"template": "landing", "images": True}),
    ("ck_portfolio_noimg", "fr", ["Fais le portfolio de {job}, sans images"], {"template": "portfolio"}),
    ("ck_place_en", "en", ["Build a mini-site about {place_en} with pictures", "Make a small website about "
                           "{place_en}, with photos"],
     {"template": "minisite", "patterns": ["gallery"], "images": True, "subject": "place_en"}),
    ("ck_landing", "fr", ["Crée un site vitrine pour {shop}", "Fais une landing page pour {shop}",
                          "Code la page d'accueil du site de {shop}"], {"template": "landing"}),
    ("ck_pricing", "fr", ["Fais une page de tarifs pour {shop} avec un interrupteur mensuel / annuel"],
     {"template": "landing", "patterns": ["pricing", "switch"]}),
    ("ck_product", "fr", ["Fais une page produit pour {item}", "Crée la fiche produit en ligne de {item} avec le "
                          "panier"], {"template": "product"}),
    ("ck_dashboard", "fr", ["Crée un tableau de bord des ventes de {shop}", "Code un dashboard des visites avec un "
                            "graphique"], {"template": "dashboard"}),
    ("ck_dash_table", "fr", ["Fais un tableau de bord des commandes avec un tableau triable"],
     {"template": "dashboard", "patterns": ["data-table"]}),
    ("ck_form", "fr", ["Code un formulaire de contact pour {shop}", "Crée un formulaire d'inscription validé"],
     {"template": "form"}),
    ("ck_converter", "fr", ["Fais un convertisseur d'unités de longueur", "Code un convertisseur de devises"],
     {"template": "converter"}),
    ("ck_calc", "fr", ["Code une calculatrice en JavaScript", "Fais un simulateur de prêt immobilier"],
     {"template": "calculator"}),
    ("ck_game", "fr", ["Crée un jeu de morpion", "Fais un mini-jeu de memory avec un score"], {"template": "game"}),
    ("ck_quiz", "fr", ["Fais un quiz sur {animal}", "Crée un quiz de culture générale"],
     {"template": "game", "patterns": ["quiz"]}),
    ("ck_portfolio", "fr", ["Fais le portfolio de {job}", "Crée une page portfolio pour {job}"],
     {"template": "portfolio"}),
    ("ck_event", "fr", ["Crée la page web de {fest} à {city}", "Fais une page pour {fest} avec le programme"],
     {"template": "event"}),
    ("ck_weather", "fr", ["Crée une page météo pour {city}", "Fais une page qui donne les prévisions de {city}"],
     {"template": "weather", "apis": ["open-meteo"]}),
    ("ck_kanban", "fr", ["Code un tableau kanban pour suivre les tâches"], {"template": "none", "patterns": ["kanban"]}),
    ("ck_table", "fr", ["Crée un tableau des communes de {city} avec un filtre de recherche"],
     {"template": "none", "patterns": ["data-table"], "apis": ["geo-api-gouv"]}),
    ("ck_script", "fr", ["Écris un script Python qui trie des fichiers par date", "Écris un script bash de sauvegarde"],
     {"template": "none"}),
    ("ck_svg", "fr", ["Dessine un logo SVG pour {shop}"], {"template": "none"}),
    ("ck_landing_en", "en", ["Build a landing page for a bike repair shop", "Make a showcase site for a bakery"],
     {"template": "landing"}),
    ("ck_dashboard_en", "en", ["Create a sales dashboard with a chart"], {"template": "dashboard"}),
    ("ck_game_en", "en", ["Make a small tic-tac-toe game"], {"template": "game"}),
]  # fmt: skip


def codekit_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}, like nextsteps_records. Every label passes
    codekit.check (the live validation) unchanged."""
    import router_data as D

    from birds.canvas import codekit as K

    rng = random.Random(f"{seed}-codekit")
    banned = {R.fold(c[1]) for c in D.CODEKIT_CASES}
    held = {t for t, *_ in CK_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, phrasings, choice in CK_TEMPLATES:
        target = {
            "template": choice["template"],
            "patterns": choice.get("patterns", []),
            "apis": choice.get("apis", []),
            "images": choice.get("images", False),
            "subject": "",
        }
        got, why = K.check(target)
        assert got == target, (tid, why, got)
        for _ in range(12):
            said: dict[str, str] = {}

            def fill(m, said=said):
                v = rng.choice(CK_SLOTS[m.group(1)])
                words, subject = v if isinstance(v, tuple) else (v, "")
                said[m.group(1)] = subject
                return words

            text = re.sub(r"\{(\w+)\}", fill, rng.choice(phrasings))
            if R.fold(text) in seen or R.fold(text) in banned:
                continue
            seen.add(R.fold(text))
            split = "eval" if tid in held else "train"
            label = dict(target, subject=next((said[k] for k in str(choice.get("subject") or "").split("|")
                                               if said.get(k)), ""))  # fmt: skip
            assert K.check(label)[0] == label, (tid, label)
            msgs = K.messages(text, lang=lang) + [{"role": "assistant", "content": json.dumps(
                label, ensure_ascii=False, separators=(",", ":"))}]  # fmt: skip
            out[split].append({"id": f"{SOURCE}-{split}-k{len(out[split]):06d}", "source": SOURCE, "license": LICENSE,
                               "lang": lang, "task": "codekit", "thinking": False, "messages": msgs,
                               "template": tid})  # fmt: skip
    return out


# ---------------------------------------------------------------- EditIntent: what a design edit does (birds/canvas/intent)
# The exact prompt (intent.messages: the deliverable's outline with its real block ids, the colours and fonts the
# words name) and the short JSON as the one assistant turn. Every label passes intent.check (the live validation)
# unchanged: a colour or a font only when the words name it. The phrasings of tests/fixtures/design_intent_gold.json
# and design_edit_cases.json (scripts/bench_design_flex.py) never reach train.
DI_SLOTS = {
    "fr": {
        "hex": ["#1E3A8A", "#0F766E", "#B45309", "#9D174D", "#4338CA", "#15803D", "#C2410C", "#0369A1"],
        "named": ["bleu marine", "bordeaux", "turquoise", "violet", "vert", "orange", "rouge", "rose", "gris"],
        "font": ["Inter", "Poppins", "Source Serif 4", "Georgia"],
        "n": ["2", "3", "4", "5"],
        "comp_deck": [("une frise", "timeline"), ("des cartes", "cards"), ("un tableau", "table"),
                      ("des étapes", "steps"), ("une citation", "quote"), ("une comparaison", "compare"),
                      ("des chiffres clés", "kpi")],
        "comp_doc": [("une frise", "timeline"), ("un tableau", "table"), ("un encadré", "callout"),
                     ("une liste", "list"), ("des étapes", "steps"), ("une citation", "quote")],
        "add_deck": [("une diapo tarifs", "pricing"), ("une diapo équipe", "team"), ("une jauge", "gauge"),
                     ("une frise chronologique", "timeline"), ("un graphique", "chart")],
        "add_doc": [("une section tarifs", "pricing"), ("une FAQ", "faq"), ("un tableau", "table"),
                    ("une frise", "timeline"), ("un encadré à retenir", "callout")],
    },
    "en": {
        "hex": ["#1E3A8A", "#0F766E", "#B45309", "#9D174D", "#4338CA", "#15803D", "#C2410C", "#0369A1"],
        "named": ["navy", "burgundy", "teal", "purple", "green", "orange", "red", "pink", "grey"],
        "font": ["Inter", "Poppins", "Source Serif 4", "Georgia"],
        "n": ["2", "3", "4", "5"],
        "comp_deck": [("a timeline", "timeline"), ("cards", "cards"), ("a table", "table"), ("steps", "steps"),
                      ("a quote", "quote"), ("a comparison", "compare"), ("key figures", "kpi")],
        "comp_doc": [("a timeline", "timeline"), ("a table", "table"), ("a callout", "callout"), ("a list", "list"),
                     ("steps", "steps"), ("a quote", "quote")],
        "add_deck": [("a pricing slide", "pricing"), ("a team slide", "team"), ("a gauge", "gauge"),
                     ("a timeline", "timeline"), ("a chart", "chart")],
        "add_doc": [("a pricing section", "pricing"), ("an FAQ", "faq"), ("a table", "table"),
                    ("a timeline", "timeline"), ("a key takeaway box", "callout")],
    },
}  # fmt: skip
# (template id, lang, kinds, phrasings with {slots}, the intent from the slots: a function of the slot values)
DI_TEMPLATES = [
    ("di_hex", "fr", ("deck", "doc"), ["Mets la couleur principale en {hex}", "Accent {hex} partout s'il te plaît",
                                       "Utilise {hex} comme couleur", "Je veux du {hex} à la place du bleu"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"]}}),
    ("di_named", "fr", ("deck", "doc"), ["Passe tout en {named}", "Mets du {named} comme couleur d'accent",
                                         "Je préfère le {named} pour les couleurs"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["named_hex"]}}),
    ("di_font", "fr", ("deck", "doc"), ["Utilise la police {font}", "Mets tout en {font}",
                                        "Change la typo pour {font}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"font": v["font"]}}),
    ("di_hexfont", "fr", ("deck", "doc"), ["Couleur {hex} et police {font}", "Prends {hex} avec la police {font}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"], "font": v["font"]}}),
    ("di_airy", "fr", ("deck", "doc"), ["Donne plus d'air à l'ensemble", "Rends la mise en page plus aérée",
                                        "Un style plus minimaliste"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "airy"}}),
    ("di_compact", "fr", ("deck", "doc"), ["Rends la mise en page plus compacte", "Resserre un peu le tout",
                                           "Une présentation plus dense", "Moins d'espace vide, plus compact"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "compact"}}),
    ("di_cols_deck", "fr", ("deck",), ["Passe la diapo {n} en deux colonnes", "Diapo {n} : deux colonnes"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "columns"}),
    ("di_imgleft", "fr", ("deck",), ["Mets l'image à gauche sur la diapo {n}", "Diapo {n} avec l'image à gauche"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "image-left"}),
    ("di_cols_doc", "fr", ("doc",), ["Passe la section {n} sur deux colonnes", "Section {n} en deux colonnes"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "columns"}),
    ("di_conv_deck", "fr", ("deck",), ["Change la diapo {n} en {comp_deck}", "Fais de la diapo {n} {comp_deck}"],
     lambda v: {"action": "component", "target": f"b{v['n']}", "component": v["comp_deck_c"]}),
    ("di_conv_doc", "fr", ("doc",), ["Change la section {n} en {comp_doc}", "Présente la section {n} sous forme "
                                     "d'{comp_doc}"],
     lambda v: {"action": "component", "target": f"b{v['n']}", "component": v["comp_doc_c"]}),
    ("di_add_deck", "fr", ("deck",), ["Rajoute {add_deck} à la fin", "Ajoute {add_deck} en dernier"],
     lambda v: {"action": "add", "after": "end", "component": v["add_deck_c"]}),
    ("di_add_doc", "fr", ("doc",), ["Rajoute {add_doc} à la fin du document", "Insère {add_doc} en dernier"],
     lambda v: {"action": "add", "after": "end", "component": v["add_doc_c"]}),
    ("di_delete", "fr", ("deck",), ["Enlève la diapo {n}", "Retire la diapositive {n}"],
     lambda v: {"action": "delete", "target": f"b{v['n']}"}),
    ("di_other", "fr", ("deck", "doc"), ["Raccourcis le passage {n}", "Développe le bloc {n}",
                                         "Réécris le bloc {n} plus simplement"],
     lambda v: {"action": "other", "target": f"b{v['n']}"}),
    ("di_hex_en", "en", ("deck", "doc"), ["Make the main colour {hex}", "Use {hex} as the accent everywhere",
                                          "I'd like {hex} instead of the blue"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"]}}),
    ("di_named_en", "en", ("deck", "doc"), ["Switch everything to {named}", "Use {named} as the accent colour"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["named_hex"]}}),
    ("di_font_en", "en", ("deck", "doc"), ["Use the {font} font", "Set the typeface to {font}",
                                           "Switch the font to {font}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"font": v["font"]}}),
    ("di_hexfont_en", "en", ("deck", "doc"), ["Colour {hex} and the {font} font", "Go with {hex} and {font}"],
     lambda v: {"action": "restyle", "target": "all", "style": {"accent": v["hex"], "font": v["font"]}}),
    ("di_airy_en", "en", ("deck", "doc"), ["Give the whole thing more breathing room", "Make the layout airier",
                                           "A more minimal look please"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "airy"}}),
    ("di_compact_en", "en", ("deck", "doc"), ["Make the layout more compact", "A denser layout please",
                                              "Less white space, more compact", "Make it all denser"],
     lambda v: {"action": "restyle", "target": "all", "style": {"density": "compact"}}),
    ("di_cols_deck_en", "en", ("deck",), ["Switch slide {n} to two columns", "Slide {n}: two columns"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "columns"}),
    ("di_imgleft_en", "en", ("deck",), ["Put the picture on the left on slide {n}", "Slide {n} with the picture "
                                        "on the left"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "image-left"}),
    ("di_cols_doc_en", "en", ("doc",), ["Switch section {n} to two columns", "Section {n} in two columns"],
     lambda v: {"action": "relayout", "target": f"b{v['n']}", "layout": "columns"}),
    ("di_conv_deck_en", "en", ("deck",), ["Change slide {n} into {comp_deck}", "Make slide {n} {comp_deck}"],
     lambda v: {"action": "component", "target": f"b{v['n']}", "component": v["comp_deck_c"]}),
    ("di_conv_doc_en", "en", ("doc",), ["Change section {n} into {comp_doc}", "Show section {n} as {comp_doc}"],
     lambda v: {"action": "component", "target": f"b{v['n']}", "component": v["comp_doc_c"]}),
    ("di_add_deck_en", "en", ("deck",), ["Add {add_deck} at the end", "Append {add_deck}"],
     lambda v: {"action": "add", "after": "end", "component": v["add_deck_c"]}),
    ("di_add_doc_en", "en", ("doc",), ["Add {add_doc} at the end of the document", "Append {add_doc}"],
     lambda v: {"action": "add", "after": "end", "component": v["add_doc_c"]}),
    ("di_delete_en", "en", ("deck",), ["Drop slide {n}", "Remove slide {n}"],
     lambda v: {"action": "delete", "target": f"b{v['n']}"}),
    ("di_other_en", "en", ("deck", "doc"), ["Shorten block {n}", "Expand block {n}", "Rewrite block {n} more simply"],
     lambda v: {"action": "other", "target": f"b{v['n']}"}),
]  # fmt: skip


def _di_fill(lang: str, phrasing: str, rng) -> tuple[str, dict | None]:
    """The phrasing with its slots drawn, and the slot values (a component phrase also gives its name; None when a
    colour name is not read as a colour there)."""
    from birds.canvas import brand

    slots, vals = DI_SLOTS[lang], {}

    def one(m):
        k = m.group(1)
        v = rng.choice(slots[k])
        if isinstance(v, tuple):
            vals[k], vals[k + "_c"] = v
            return v[0]
        vals[k] = v
        return v

    text = re.sub(r"\{(\w+)\}", one, phrasing)
    if "named" in vals:  # the colour the words name, as brand.extract reads it in context (none: no sample)
        named = [h for w, h in brand.extract(text)["named"] if w == vals["named"]]
        if not named:
            return text, None
        vals["named_hex"] = named[0]
    return text, vals


def _di_compact(it: dict) -> dict:
    """The intent as the model writes it (intent.EXAMPLES): only the fields it sets."""
    out = {k: v for k, v in it.items() if v not in ("", {}, None)}
    return {"action": out.pop("action"), **out}


def design_intent_records(seed: int = 0, heldout_share: float = 0.12, per_template: int = 12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]} for the task « edit_intent », like codekit_records."""
    import bench_design_flex as BD

    from birds.canvas import intent as I

    docs = BD.docs()
    fix = ROOT / "tests" / "fixtures"
    banned = {R.fold(c["words"]) for name in ("design_intent_gold.json", "design_edit_cases.json")
              for c in json.loads((fix / name).read_text("utf-8"))["cases"]}  # fmt: skip
    rng = random.Random(f"{seed}-edit_intent")
    held = {t for t, *_ in DI_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, kinds, phrasings, make in DI_TEMPLATES:
        for _ in range(per_template * 3):
            if sum(r["template"] == tid for r in out["train"] + out["eval"]) >= per_template:
                break
            text, vals = _di_fill(lang, rng.choice(phrasings), rng)
            kind = rng.choice(kinds)
            if vals is None or R.fold(text) in seen or R.fold(text) in banned:
                continue
            doc = docs[kind]
            target = make(vals)
            if kind == "deck" and "n" in vals and str(target.get("target") or "").startswith("b"):
                # « la diapo 3 » is the third slide the person sees: the cover is slide 1, so the second block
                # (birds/canvas/patch.first_no; the outline the model reads says « b2 · diapo 3 »)
                target = {**target, "target": f"b{int(vals['n']) - 1}"}
            got, _ = I.check(target, doc, text)
            if got is None or _di_compact(got) != _di_compact({**got, **target}):
                continue  # the live guard would drop part of it (« Mets tout en Georgia »: no font word): never a label
            seen.add(R.fold(text))
            split = "eval" if tid in held else "train"
            msgs = I.messages(text, doc, lang) + [{"role": "assistant", "content": I._dump(_di_compact(got))}]
            out[split].append({"id": f"{SOURCE}-{split}-i{len(out[split]):06d}", "source": SOURCE, "license": LICENSE,
                               "lang": lang, "task": "edit_intent", "thinking": False, "messages": msgs,
                               "template": tid})  # fmt: skip
    short = [t for t, *_ in DI_TEMPLATES if sum(r["template"] == t for r in out["train"] + out["eval"]) < 3]
    assert not short, f"templates with fewer than 3 samples: {short}"
    return out


# ---------------------------------------------------------------- Mode Réflexion: the level decision of « Auto »
# (birds/harness/reflexion.py). The exact prompt (reflexion.messages) and {"level": …} as the one assistant turn.
# The eval phrasings of router_data.REFLEXION_LEVELS never reach train.

RX_TEMPLATES = [  # (template id, lang, level, phrasings with {slots})
    ("rx_hello", "fr", "colibri", ["bonjour", "salut !", "coucou Bird", "merci !", "super, merci", "d'accord, parfait",
                                   "bonne soirée", "qui es-tu ?", "ok merci, ça ira"]),
    ("rx_fact", "fr", "colibri", ["quelle est la capitale du {pays} ?", "traduis « {mot} » en anglais",
                                  "comment dit-on « {mot} » en espagnol ?", "en quelle année a eu lieu la prise de la "
                                  "Bastille ?"]),
    ("rx_hello_en", "en", "colibri", ["hello", "hi Bird", "thank you!", "great, thanks", "good night",
                                      "what is the capital of {country}?", "translate « {mot} » into French"]),
    ("rx_write", "fr", "hirondelle", ["rédige un mail à {qui} pour {objet}", "écris un message à {qui} pour {objet}",
                                      "prépare une réponse polie à {qui} pour {objet}",
                                      "résume ce compte rendu en {n} points", "donne-moi {n} idées pour {sujet}",
                                      "explique simplement ce qu'est {notion}", "propose un plan pour {sujet}"]),
    ("rx_write_en", "en", "hirondelle", ["draft an email to {who} to {task}", "write a short note to {who} to {task}",
                                         "summarize these notes in {n} bullet points",
                                         "give me {n} ideas for {topic_en}", "explain {notion_en} in plain words"]),
    ("rx_calc", "fr", "faucon", ["combien font {a} € HT avec une TVA à 20 % ?", "une remise de {p} % sur {a} €, "
                                 "ça fait combien ?", "{a} € par mois pendant {n} ans, ça fait combien au total ?",
                                 "compare {a} € par mois et {b} € par an : lequel est le moins cher ?",
                                 "quel est le taux de marge si j'achète {b} € et je vends {a} € ?",
                                 "écris une fonction Python qui {code}", "corrige ce code : {snippet}",
                                 "combien de jours ouvrés entre le {d1} et le {d2} ?"]),
    ("rx_calc_en", "en", "faucon", ["what is {p}% of {a} dollars?", "compare {a} a month with {b} a year: which is "
                                    "cheaper?", "write a Python function that {code_en}",
                                    "how many working days are there between {d1_en} and {d2_en}?"]),
    ("rx_deep", "fr", "chouette", ["analyse les risques et les opportunités de {projet}",
                                   "quelle stratégie adopter pour {projet} ? pèse les arguments",
                                   "fais un diagnostic complet de {projet} avec les scénarios possibles",
                                   "évalue les avantages et les inconvénients de {projet} pour une PME de {n} personnes"]),
    ("rx_deep_en", "en", "chouette", ["analyze the risks and opportunities of {projet_en}",
                                      "what strategy should we adopt for {projet_en}? weigh the arguments",
                                      "evaluate the trade-offs of {projet_en} for a company of {n} people"]),
]
RX_SLOTS = {
    "pays": ["Portugal", "Canada", "Japon", "Pérou", "Kenya"], "country": ["Peru", "Norway", "Japan", "Chile"],
    "mot": ["bonjour", "merci", "à bientôt", "réunion", "facture"],
    "qui": ["Paul", "l'équipe", "le client", "Mme Durand", "le comptable"], "who": ["John", "the team", "a client"],
    "objet": ["décaler la réunion à jeudi", "relancer la facture de mars", "remercier pour le rendez-vous",
              "annoncer le nouveau planning"],
    "task": ["move the meeting to Friday", "follow up on the March invoice", "thank them for the visit"],
    "n": ["3", "5", "4", "10"], "sujet": ["le séminaire d'équipe", "la newsletter de juin", "un atelier client"],
    "topic_en": ["a team offsite", "our June newsletter"], "notion": ["l'inflation", "un tableau croisé dynamique",
                                                                     "la TVA intracommunautaire"],
    "notion_en": ["inflation", "a pivot table"], "a": ["1 250", "89", "2 400", "14,90", "560"],
    "b": ["149", "980", "1 800", "1 200"], "p": ["12", "15", "7,5", "30"],
    "code": ["calcule la moyenne pondérée d'une liste", "trie des factures par date", "compte les mots d'un texte"],
    "code_en": ["computes a weighted average", "sorts invoices by date"], "snippet": ["for i in range(10) print(i)",
                                                                                      "SELECT * FROM t WHERE"],
    "d1": ["3 mars", "12 avril"], "d2": ["28 mars", "5 mai"], "d1_en": ["March 3"], "d2_en": ["March 28"],
    "projet": ["passer à la semaine de quatre jours", "ouvrir une deuxième agence à Lyon",
               "remplacer notre ERP", "lancer une offre d'abonnement"],
    "projet_en": ["a four-day week", "opening a second office", "replacing our ERP"],
}  # fmt: skip


def reflexion_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}: one record per filled phrasing (and its accentless,
    lowercase variant), templates held out whole like the router's."""
    import router_data as D

    from birds.harness import reflexion as RX

    rng = random.Random(f"{seed}-reflexion")
    banned = {R.fold(t) for t, _ in D.REFLEXION_LEVELS}
    held = {t for t, *_ in RX_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    for tid, lang, level, phrasings in RX_TEMPLATES:
        for ph in phrasings:
            for _ in range(3):
                text = re.sub(r"\{(\w+)\}", lambda m: rng.choice(RX_SLOTS[m.group(1)]), ph)
                for v in (text, _no_accents(text).lower()):
                    k = R.fold(v)
                    if k in seen or k in banned:
                        continue
                    seen.add(k)
                    split = "eval" if tid in held else "train"
                    msgs = RX.messages(v, lang) + [{"role": "assistant", "content": RX.decision_json(level)}]
                    out[split].append({"id": f"{SOURCE}-{split}-x{len(out[split]):06d}", "source": SOURCE,
                                       "license": LICENSE, "lang": lang, "task": "reflexion", "thinking": False,
                                       "messages": msgs, "template": tid})  # fmt: skip
    return out


# ---------------------------------------------------------------- Auto-vérification: the draft re-read before sending
# (birds/harness/selfcheck.py). The exact prompt (selfcheck.messages) and the verdict as the one assistant turn:
# « ok » for a draft that satisfies the request (a short answer to a simple question, a clarifying question, a
# justified refusal included), « revise » with each defect named, « search » when the draft gives up after one weak
# search. The requests of scripts/reasoning_data.py (the evaluation scenarios) never reach train.
# (template id, lang, request, draft, issues ([] = ok), action, what the turn did)
SC_TEMPLATES = [
    ("sc_parts_missing", "fr", "Donne les avantages et les inconvénients de {projet}.",
     "Les avantages de {projet} : {plus}.", ["Les inconvénients demandés ne sont pas traités."], "rewrite", ""),
    ("sc_parts_ok", "fr", "Donne les avantages et les inconvénients de {projet}.",
     "**Avantages** : {plus}.\n\n**Inconvénients** : {moins}.", [], "rewrite", ""),
    ("sc_reco_missing", "fr", "Compare {a} et {b}, puis dis-moi lequel choisir pour {usage}.",
     "{a} est plus simple à prendre en main ; {b} offre plus de réglages et demande plus de temps.",
     ["Aucune recommandation n'est donnée pour {usage}."], "rewrite", ""),
    ("sc_reco_ok", "fr", "Compare {a} et {b}, puis dis-moi lequel choisir pour {usage}.",
     "{a} est plus simple à prendre en main ; {b} offre plus de réglages. Pour {usage}, choisissez {a} : vous "
     "serez opérationnel plus vite.", [], "rewrite", ""),
    ("sc_cut", "fr", "Explique {notion} en trois points.",
     "1. {p1}.\n2. {p2}.\n3. Enfin, il faut aussi tenir compte de",
     ["Le troisième point s'arrête au milieu d'une phrase : termine-le."], "rewrite", ""),
    ("sc_promise", "fr", "Prépare {livrable} pour {usage}.",
     "Très bien. Je vais structurer cela en trois parties, en commençant par le contexte.",
     ["Le brouillon annonce le travail sans le faire : écris {livrable}."], "rewrite", ""),
    ("sc_shallow", "fr", "Explique en détail {notion} et ses conséquences pour une petite entreprise.",
     "{p1}.", ["La réponse tient en une phrase : développe {notion}.",
               "Les conséquences pour une petite entreprise ne sont pas traitées."], "rewrite", ""),
    ("sc_short_ok", "fr", "Quelle est la capitale {de_pays} ?", "La capitale {de_pays} est {capitale}.", [],
     "rewrite", ""),
    ("sc_question_ok", "fr", "Rédige la réponse au client.",
     "De quel client et de quel message s'agit-il ? Collez-le ici et je rédige la réponse.", [], "rewrite", ""),
    ("sc_giveup_search", "fr", "{question_web}", "Je n'ai pas trouvé cette information dans les résultats.",
     ["Le brouillon abandonne après une seule recherche : cherche encore avec d'autres mots."], "search",
     "- web_search({{\"query\": \"{requete}\"}}) → 1. {titre} — page générale, sans le détail demandé"),
    ("sc_found_ok", "fr", "{question_web}", "{reponse_web} [1].", [], "rewrite",
     "- web_search({{\"query\": \"{requete}\"}}) → 1. {titre} — {reponse_web}"),
    ("sc_contradiction", "fr", "{question_web}", "{reponse_fausse} [1].",
     ["Le brouillon contredit le résultat de la recherche : reprends ce que dit la source."], "rewrite",
     "- web_search({{\"query\": \"{requete}\"}}) → 1. {titre} — {reponse_web}"),
    ("sc_parts_missing_en", "en", "Give me the pros and cons of {projet_en}.",
     "The pros of {projet_en}: {plus_en}.", ["The cons that were asked for are not covered."], "rewrite", ""),
    ("sc_parts_ok_en", "en", "Give me the pros and cons of {projet_en}.",
     "**Pros**: {plus_en}.\n\n**Cons**: {moins_en}.", [], "rewrite", ""),
    ("sc_cut_en", "en", "Explain {notion_en} in three points.",
     "1. {p1_en}.\n2. {p2_en}.\n3. Finally, you should also keep in mind that the",
     ["The third point stops in the middle of a sentence: finish it."], "rewrite", ""),
    ("sc_promise_en", "en", "Prepare {livrable_en} for {usage_en}.",
     "Sure. I will structure it in three parts, starting with the context.",
     ["The draft announces the work without doing it: write {livrable_en}."], "rewrite", ""),
    ("sc_giveup_search_en", "en", "{question_web_en}", "I could not find this in the results.",
     ["The draft gives up after a single search: search again with other words."], "search",
     "- web_search({{\"query\": \"{requete_en}\"}}) → 1. {titre_en} — a general page, without the detail asked"),
    ("sc_short_ok_en", "en", "What is the capital of {country}?", "The capital of {country} is {capital_en}.", [],
     "rewrite", ""),
    # one item per year asked: one answered, the others handed back to the person (live 06/12/2026)
    ("sc_years_missing", "fr", "Donne-moi {serie} sur les trois dernières années ({y1}, {y2} et {y3}).",
     "Pour {y3}, la source donne {serie} [1].\n\nLes deux années précédentes ne figurent pas dans les extraits de "
     "recherche. Je peux compléter si tu me demandes de relancer la recherche.",
     ["{serie} pour {y1} et {y2} manque : cherche chaque année et donne-la."], "search",
     "- web_search({{\"query\": \"{serie} {y3}\"}}) → 1. {serie} en {y3} — le chiffre de {y3} seulement"),
    ("sc_years_ok", "fr", "Donne-moi {serie} sur les trois dernières années ({y1}, {y2} et {y3}).",
     "{serie}, d'après les sources :\n- {y1} : voir [2]\n- {y2} : voir [2]\n- {y3} : voir [1]", [], "rewrite",
     "- web_search({{\"query\": \"{serie} {y3}\"}}) → 1. {serie} en {y3}\n"
     "- web_search({{\"query\": \"{serie} {y1} {y2}\"}}) → 1. {serie} en {y1} et {y2}"),
    ("sc_years_missing_en", "en", "Give me {serie_en} for the last three years ({y1}, {y2} and {y3}).",
     "For {y3}, the source gives {serie_en} [1].\n\nThe two earlier years are not in the search results. I can "
     "complete them if you want me to search again.",
     ["{serie_en} for {y1} and {y2} is missing: search each year and give it."], "search",
     "- web_search({{\"query\": \"{serie_en} {y3}\"}}) → 1. {serie_en} in {y3} — the {y3} figure only"),
    # the content provided written back instead of the opinion asked about it (a label photographed, live 06/12)
    ("sc_echo", "fr", "Voici la fiche de {projet}. Qu'en penses-tu ?\n\nAvantages : {plus}. Inconvénients : {moins}.",
     "Avantages : {plus}. Inconvénients : {moins}.",
     ["Le brouillon recopie la fiche : donne ton avis sur {projet}, arguments à l'appui."], "rewrite", ""),
]
# what each template's request expects, item by item, and whether the draft gives it: (point, answered). The verdict
# is held to this list by the harness (selfcheck.parse); a template not listed has one point, answered iff « ok »
SC_POINTS = {
    "sc_parts_missing": [("avantages de {projet}", True), ("inconvénients de {projet}", False)],
    "sc_parts_ok": [("avantages de {projet}", True), ("inconvénients de {projet}", True)],
    "sc_reco_missing": [("comparaison de {a} et {b}", True), ("lequel choisir pour {usage}", False)],
    "sc_reco_ok": [("comparaison de {a} et {b}", True), ("lequel choisir pour {usage}", True)],
    "sc_cut": [("premier point", True), ("deuxième point", True), ("troisième point", False)],
    "sc_shallow": [("{notion} expliqué en détail", False), ("conséquences pour une petite entreprise", False)],
    "sc_question_ok": [],
    "sc_contradiction": [("{question_web}", True)],
    "sc_parts_missing_en": [("pros of {projet_en}", True), ("cons of {projet_en}", False)],
    "sc_parts_ok_en": [("pros of {projet_en}", True), ("cons of {projet_en}", True)],
    "sc_cut_en": [("first point", True), ("second point", True), ("third point", False)],
    "sc_years_missing": [("{serie} {y1}", False), ("{serie} {y2}", False), ("{serie} {y3}", True)],
    "sc_years_ok": [("{serie} {y1}", True), ("{serie} {y2}", True), ("{serie} {y3}", True)],
    "sc_years_missing_en": [("{serie_en} {y1}", False), ("{serie_en} {y2}", False), ("{serie_en} {y3}", True)],
    "sc_echo": [("avis sur {projet}", False)],
}
SC_QUERIES = {  # the searches the verdict writes for its missing items (action « search »)
    "sc_giveup_search": ["{requete} {detail}"],
    "sc_giveup_search_en": ["{requete_en} {detail_en}"],
    "sc_years_missing": ["{serie} {y1}", "{serie} {y2}"],
    "sc_years_missing_en": ["{serie_en} {y1}", "{serie_en} {y2}"],
}
SC_EXTRA = [  # per slot set, the slots of the templates added on 06/12/2026
    {"serie": "le chiffre d'affaires de Michelin", "serie_en": "Michelin's revenue", "detail": "hauteur en mètres",
     "detail_en": "height in metres"},
    {"serie": "la population de Lyon", "serie_en": "the population of Lyon", "detail": "date d'inauguration",
     "detail_en": "opening date"},
    {"serie": "le taux de chômage en France", "serie_en": "the unemployment rate in France",
     "detail": "nombre de marches", "detail_en": "number of steps"},
]
SC_YEARS = {"y1": "2022", "y2": "2023", "y3": "2024"}
SC_SLOTS = [  # coherent sets: one is drawn whole for a record
    {"projet": "le passage à la semaine de quatre jours", "plus": "moins de fatigue, une meilleure attractivité",
     "moins": "des journées plus denses, une organisation à revoir avec les clients", "a": "un tableur",
     "b": "un logiciel de gestion de projet", "usage": "une équipe de cinq personnes", "notion": "le besoin en fonds "
     "de roulement", "p1": "C'est l'argent immobilisé entre ce que l'on paie et ce que l'on encaisse",
     "p2": "Il augmente quand les clients paient tard", "livrable": "un plan de réunion", "de_pays": "du Portugal",
     "capitale": "Lisbonne", "question_web": "Quelle est la hauteur du viaduc de Millau ?",
     "requete": "viaduc de Millau", "titre": "Viaduc de Millau", "reponse_web": "Le viaduc de Millau culmine à "
     "343 mètres", "reponse_fausse": "Le viaduc de Millau culmine à 243 mètres",
     "projet_en": "a four-day week", "plus_en": "less fatigue, easier hiring", "moins_en": "denser days, client "
     "coverage to rethink", "notion_en": "working capital", "p1_en": "It is the cash tied up between paying and "
     "being paid", "p2_en": "It grows when customers pay late", "livrable_en": "a meeting agenda",
     "usage_en": "a team of five", "question_web_en": "How tall is the Millau Viaduct?",
     "requete_en": "Millau Viaduct", "titre_en": "Millau Viaduct", "country": "Portugal", "capital_en": "Lisbon"},
    {"projet": "l'ouverture d'une boutique en ligne", "plus": "des ventes à toute heure, une clientèle plus large",
     "moins": "la logistique des retours, la concurrence sur les prix", "a": "une newsletter",
     "b": "une campagne sur les réseaux sociaux", "usage": "un commerce de quartier", "notion": "l'amortissement",
     "p1": "Il répartit le coût d'un équipement sur sa durée d'usage", "p2": "Il réduit le résultat imposable chaque "
     "année", "livrable": "un programme de formation", "de_pays": "du Canada", "capitale": "Ottawa",
     "question_web": "En quelle année le pont de Normandie a-t-il été inauguré ?", "requete": "pont de Normandie",
     "titre": "Pont de Normandie", "reponse_web": "Le pont de Normandie a été inauguré en 1995",
     "reponse_fausse": "Le pont de Normandie a été inauguré en 1988",
     "projet_en": "opening an online shop", "plus_en": "sales around the clock, a wider audience",
     "moins_en": "returns to handle, price competition", "notion_en": "depreciation", "p1_en": "It spreads the cost "
     "of equipment over its useful life", "p2_en": "It lowers taxable profit every year",
     "livrable_en": "a training outline", "usage_en": "a neighbourhood shop",
     "question_web_en": "In which year did the Normandy Bridge open?", "requete_en": "Normandy Bridge",
     "titre_en": "Pont de Normandie", "country": "Canada", "capital_en": "Ottawa"},
    {"projet": "le recours à un alternant", "plus": "un coût maîtrisé, un regard neuf sur les méthodes",
     "moins": "du temps de tutorat, une présence à mi-temps", "a": "une visioconférence",
     "b": "une réunion sur place", "usage": "un point hebdomadaire", "notion": "le seuil de rentabilité",
     "p1": "C'est le chiffre d'affaires à partir duquel l'activité couvre ses charges",
     "p2": "Il baisse quand les charges fixes diminuent", "livrable": "une check-list d'accueil",
     "de_pays": "de la Norvège", "capitale": "Oslo", "question_web": "Combien de marches compte la tour Eiffel ?",
     "requete": "tour Eiffel", "titre": "Tour Eiffel", "reponse_web": "La tour Eiffel compte 1 665 marches jusqu'au "
     "sommet", "reponse_fausse": "La tour Eiffel compte 965 marches jusqu'au sommet",
     "projet_en": "hiring an apprentice", "plus_en": "a contained cost, a fresh look at our methods",
     "moins_en": "mentoring time, part-time presence", "notion_en": "the break-even point",
     "p1_en": "It is the revenue from which the business covers its costs", "p2_en": "It falls when fixed costs go "
     "down", "livrable_en": "an onboarding checklist", "usage_en": "a weekly check-in",
     "question_web_en": "How many steps does the Eiffel Tower have?", "requete_en": "Eiffel Tower",
     "titre_en": "Eiffel Tower", "country": "Norway", "capital_en": "Oslo"},
]  # fmt: skip


def selfcheck_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}: one record per template and slot set, templates held out
    whole like the router's."""
    import reasoning_data as RD

    from birds.harness import selfcheck as SC

    banned = {R.fold(sc["user"]) for sc in RD.CHAT}
    held = {t for t, *_ in SC_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out = {"train": [], "eval": [], "held": sorted(held)}
    for tid, lang, request, draft, issues, action, did in SC_TEMPLATES:
        for base, extra in zip(SC_SLOTS, SC_EXTRA, strict=True):
            slots = {**base, **extra, **SC_YEARS}
            req, d = request.format(**slots), draft.format(**slots)
            if R.fold(req) in banned:
                continue
            points = SC_POINTS.get(tid, [(req.split("\n")[0].rstrip(" ?.")[:90], not issues)])
            # the key order is the schema's: the list of points first, the verdict held to it, the searches last
            verdict = {"points": [{"point": pt.format(**slots)[:90], "answered": ok} for pt, ok in points],
                       "verdict": "revise" if issues else "ok", "issues": [i.format(**slots) for i in issues],
                       "action": action if issues else "rewrite",
                       "queries": [q.format(**slots) for q in SC_QUERIES.get(tid, [])] if issues else []}  # fmt: skip
            split = "eval" if tid in held else "train"
            msgs = SC.messages(req, d, did.format(**slots), lang) + [
                {"role": "assistant", "content": json.dumps(verdict, ensure_ascii=False, separators=(",", ":"))}]
            out[split].append({"id": f"{SOURCE}-{split}-s{len(out[split]):06d}", "source": SOURCE, "license": LICENSE,
                               "lang": lang, "task": "selfcheck", "thinking": False, "messages": msgs,
                               "template": tid})  # fmt: skip
    return out


# ---------------------------------------------------------------- web search in the user's language
# Owner's report 29/11/2026: « code un mini site web sur les velo cargo … a paris » searched « cargo bike
# specifications Paris 2024 ». The web_search call's query is in the user's language: French words for a French
# request about a local subject (the query's words come from the request: nothing is invented), English only when the
# user writes English. (template id, lang, request with {slots}, query with the same slots). The live counterpart:
# scripts/query_lang_eval.py (its asks never reach train).
WQ_OBJETS = [("un vélo cargo", "vélo cargo", "des vélos cargo"), ("une trottinette électrique",
             "trottinette électrique", "des trottinettes électriques"), ("une pompe à chaleur", "pompe à chaleur",
             "des pompes à chaleur"), ("des panneaux solaires", "panneaux solaires", "des panneaux solaires"),
             ("une voiture électrique", "voiture électrique", "des voitures électriques"), ("un vélo électrique",
             "vélo électrique", "des vélos électriques"), ("une chaudière à granulés", "chaudière à granulés",
             "des chaudières à granulés")]  # fmt: skip
WQ_SLOTS = {
    "ville": ["Paris", "Lyon", "Nantes", "Bordeaux", "Lille", "Toulouse", "Rennes", "Grenoble"],
    "theme": ["les pistes cyclables", "la qualité de l'air", "les loyers", "le marché immobilier", "les transports",
              "le tourisme", "l'emploi des jeunes"],
    "thing": ["cargo bike", "heat pump", "solar panel", "electric car", "e-scooter"],
    "city": ["London", "Manchester", "Boston", "Seattle", "Dublin"],
}
WQ_TEMPLATES = [
    ("wq_prix_fr", "fr", "combien coûte {un_objet} à {ville} en ce moment ?", "prix {objet} {ville}"),
    ("wq_aide_fr", "fr", "quelles aides pour acheter {un_objet} à {ville} ?", "aide achat {objet} {ville}"),
    ("wq_site_fr", "fr", "cherche des infos récentes sur {des_objets} à {ville} pour mon site",
     "{objet} {ville} actualité"),
    ("wq_theme_fr", "fr", "quoi de neuf sur {theme} à {ville} ?", "{theme} {ville} actualités"),
    ("wq_chiffres_fr", "fr", "donne-moi les derniers chiffres sur {theme} à {ville}", "{theme} {ville} chiffres"),
    ("wq_vendre_fr", "fr", "je veux vendre {des_objets} à {ville}, qui sont les concurrents ?",
     "vente {objet} {ville}"),
    ("wq_ou_fr", "fr", "où acheter {un_objet} d'occasion à {ville} ?", "{objet} occasion {ville}"),
    ("wq_price_en", "en", "how much is a {thing} in {city} right now?", "{thing} price {city}"),
    ("wq_news_en", "en", "any recent news about {thing}s in {city}?", "{thing} {city} news"),
    ("wq_grant_en", "en", "are there grants to buy a {thing} in {city}?", "{thing} grant {city}"),
    ("wq_shop_en", "en", "where can I buy a used {thing} in {city}?", "used {thing} {city}"),
]


def search_query_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}: the web_search call (task « tool_call_extra ») with its
    query in the request's language, its words taken from the request."""
    rng = random.Random(f"{seed}-search-lang")
    held = {t for t, *_ in WQ_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in NATIVE | {"make_chart"}]
    for tid, lang, ask, query in WQ_TEMPLATES:
        for _ in range(12):
            pick = {k: rng.choice(v) for k, v in WQ_SLOTS.items()}
            pick["un_objet"], pick["objet"], pick["des_objets"] = rng.choice(WQ_OBJETS)
            text = ask.format(**pick)
            q = " ".join(re.sub(r"\b(?:les|le|la|l')\s*", "", query.format(**pick)).split())
            for v in (text, _no_accents(text).lower()):
                k = R.fold(v)
                if k in seen:
                    continue
                seen.add(k)
                split = "eval" if tid in held else "train"
                msgs = [{"role": "system", "content": DEFAULT_SYSTEM[lang]}, {"role": "user", "content": v},
                        {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                            "name": "web_search", "arguments": {"query": q}}}]}]  # fmt: skip
                out[split].append({"id": f"{SOURCE}-{split}-q{len(out[split]):06d}", "source": SOURCE,
                                   "license": LICENSE, "lang": lang, "task": "tool_call_extra", "thinking": False,
                                   "tools": tools, "messages": msgs, "template": tid})  # fmt: skip
    return out


# ---------------------------------------------------------------- web_search: freshness and a second phrasing
# Audit 02/12/2026: for « aujourd'hui » or « 2026 » the engines gave undated, stale pages. The model decides the
# ``recency`` field (day / week / month / year) for news, prices, results — and leaves it out for stable facts (the
# negatives); for a technical French question it may add ``alt_query``, the English technical phrasing searched at
# the same time. The harness's word list (tools/web.py, recency_of) is a logged safety net only. (template id, lang,
# request, query, recency or None, alt_query or None) with {slots}; the query's words come from the request.
WR_SLOTS = {
    "ville": ["Paris", "Lyon", "Nantes", "Bordeaux", "Lille", "Toulouse", "Rennes", "Grenoble", "Strasbourg"],
    "sujet": ["la grève SNCF", "la réforme des retraites", "le prix de l'électricité", "les élections municipales",
              "le marché immobilier", "les feux de forêt", "la pénurie de médicaments", "le Tour de France"],
    "carbu": ["gazole", "sans plomb 95", "E85", "fioul domestique"],
    "theme": ["chômage", "inflation", "loyers", "naissances", "accidents de la route", "exportations"],
    "topic": ["the EU AI Act", "the Paris climate talks", "Airbus deliveries", "the French elections",
              "the rail strike in France", "electric car sales in Europe"],
    "monument": ["la tour Eiffel", "le Mont-Saint-Michel", "le pont du Gard", "le château de Chambord",
                 "la cathédrale de Chartres", "le viaduc de Millau", "l'Arc de triomphe", "la cité de Carcassonne",
                 "le château de Versailles", "le musée du Louvre", "la Sainte-Chapelle", "le phare de Cordouan"],
    "auteur": ["Les Misérables", "Madame Bovary", "Le Petit Prince", "L'Étranger", "Germinal", "Candide",
               "Le Rouge et le Noir", "Les Fleurs du mal", "Le Comte de Monte-Cristo", "Bel-Ami", "La Peste",
               "Notre-Dame de Paris"],
    "notion": ["la photosynthèse", "l'inflation", "la TVA", "le théorème de Pythagore", "la tectonique des plaques",
               "l'effet de serre", "la loi d'Ohm", "la relativité restreinte", "la fission nucléaire",
               "le cycle de l'eau"],
    "landmark": ["the Eiffel Tower", "Mont Saint-Michel", "the Millau Viaduct", "Chambord castle",
                 "the Louvre pyramid", "the Arc de Triomphe", "Notre-Dame de Paris", "the Pont du Gard"],
    "err": [("liste index hors limites", "list index out of range", "python"),
            ("erreur de segmentation", "segmentation fault", "C"),
            ("dépassement de pile", "stack overflow", "java"),
            ("conflit de fusion", "merge conflict", "git"),
            ("module introuvable", "module not found", "python"),
            ("requête bloquée par CORS", "CORS blocked request", "javascript"),
            ("clé dupliquée", "duplicate key value violates unique constraint", "postgres"),
            ("délai d'attente dépassé", "timeout exceeded", "nginx"),
            ("permission refusée", "permission denied", "docker"),
            ("référence nulle", "null pointer exception", "java"),
            ("emprunt déjà mutable", "already mutably borrowed", "rust"),
            ("certificat expiré", "certificate has expired", "node")],
    "pays": ["l'Italie", "l'Espagne", "le Portugal", "la Belgique", "la Suisse", "le Canada", "l'Australie",
             "le Japon", "la Norvège", "le Brésil", "le Maroc", "la Pologne"],
}
WR_TEMPLATES = [
    # recency: the model asks for fresh pages
    ("wr_carbu_day_fr", "fr", "prix du {carbu} aujourd'hui à {ville}", "prix {carbu} {ville}", "day", None),
    ("wr_news_week_fr", "fr", "quelles sont les dernières nouvelles sur {sujet} ?", "{sujet} actualités", "week", None),
    ("wr_today_fr", "fr", "que s'est-il passé aujourd'hui avec {sujet} ?", "{sujet} aujourd'hui", "day", None),
    ("wr_month_fr", "fr", "quoi de neuf ce mois-ci sur {sujet} à {ville} ?", "{sujet} {ville}", "month", None),
    ("wr_year_fr", "fr", "donne-moi les chiffres 2026 du {theme} en France", "chiffres 2026 {theme} France", "year",
     None),
    ("wr_week_city_fr", "fr", "cette semaine à {ville}, où en est {sujet} ?", "{sujet} {ville}", "week", None),
    ("wr_latest_en", "en", "what is the latest on {topic}?", "{topic} latest", "week", None),
    ("wr_today_en", "en", "any news today about {topic}?", "{topic} news today", "day", None),
    ("wr_year_en", "en", "how did {topic} go this year?", "{topic} 2026", "year", None),
    # alt_query: a French technical question, its English phrasing searched at the same time
    ("wr_alt_err_fr", "fr", "comment corriger l'erreur « {err_fr} » en {err_lang} ?", "erreur {err_fr} {err_lang}",
     None, "{err_lang} {err_en} fix"),
    ("wr_alt_why_fr", "fr", "pourquoi j'ai « {err_fr} » avec {err_lang} ?", "{err_lang} {err_fr}", None,
     "{err_lang} {err_en}"),
    ("wr_alt_help_fr", "fr", "{err_lang} me renvoie « {err_fr} », tu peux chercher une solution ?",
     "{err_lang} {err_fr} solution", None, "{err_lang} {err_en} solution"),
    ("wr_alt_what_fr", "fr", "que faire quand {err_lang} affiche « {err_fr} » ?", "{err_lang} {err_fr}", None,
     "{err_lang} {err_en} how to fix"),
    # negatives: stable facts, no recency
    ("wr_neg_height_fr", "fr", "quelle est la hauteur de {monument} ?", "hauteur {monument}", None, None),
    ("wr_neg_author_fr", "fr", "qui a écrit {auteur} ?", "auteur {auteur}", None, None),
    ("wr_neg_def_fr", "fr", "explique-moi {notion} avec une source", "{notion} définition", None, None),
    ("wr_neg_built_fr", "fr", "en quelle année a été construit {monument} ?", "construction {monument} année", None,
     None),
    ("wr_neg_en", "en", "when was {landmark} built?", "{landmark} construction date", None, None),
    ("wr_neg_capital_fr", "fr", "quelle est la capitale de {pays} ?", "capitale {pays}", None, None),
    ("wr_neg_pop_fr", "fr", "cherche la superficie de {pays}", "superficie {pays}", None, None),
    ("wr_neg_year_fr", "fr", "en quelle année est paru {auteur} ?", "{auteur} année parution", None, None),
]
WR_TARGETS = {"recency": 150, "alt": 60, "neg": 100}


def search_recency_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train", "eval", "held"}: web_search calls with ``recency`` decided by the model (news, prices, « 2026 »),
    without it for stable facts, and with ``alt_query`` for French technical questions (task « tool_call_extra »)."""
    rng = random.Random(f"{seed}-search-recency")
    held = {t for t, *_ in WR_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in NATIVE | {"make_chart"}]
    groups = {"recency": [t for t in WR_TEMPLATES if t[4]], "alt": [t for t in WR_TEMPLATES if t[5]],
              "neg": [t for t in WR_TEMPLATES if not t[4] and not t[5]]}  # fmt: skip
    for group, templates in groups.items():
        made, tries = 0, 0
        while made < WR_TARGETS[group] and tries < WR_TARGETS[group] * 30:
            tries += 1
            tid, lang, ask, query, recency, alt = templates[tries % len(templates)]
            pick = {k: rng.choice(v) for k, v in WR_SLOTS.items() if k != "err"}
            pick["err_fr"], pick["err_en"], pick["err_lang"] = rng.choice(WR_SLOTS["err"])
            text = ask.format(**pick)
            q = " ".join(re.sub(r"\b(?:les|le|la|l')\s*", "", query.format(**pick)).split())
            args = {"query": q}
            if recency:
                args["recency"] = recency
            if alt:
                args["alt_query"] = " ".join(alt.format(**pick).split())
            for v in (text, _no_accents(text).lower()):  # as people type it, accents or not
                k = R.fold(v)
                if k in seen or made >= WR_TARGETS[group]:
                    continue
                seen.add(k)
                split = "eval" if tid in held else "train"
                msgs = [{"role": "system", "content": DEFAULT_SYSTEM[lang]}, {"role": "user", "content": v},
                        {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                            "name": "web_search", "arguments": dict(args)}}]}]  # fmt: skip
                out[split].append({"id": f"{SOURCE}-{split}-r{len(out[split]):06d}", "source": SOURCE,
                                   "license": LICENSE, "lang": lang, "task": "tool_call_extra", "thinking": False,
                                   "tools": tools, "messages": msgs, "template": tid, "group": group})  # fmt: skip
                made += 1
    return out


# ---------------------------------------------------------------- a change to the chart just shown (edit_chart)
# Owner's report 02/12/2026: « change la couleur des barres en bleu pour T1… » after a chart was answered with the
# chart's syntax as text. Two lessons: the router keeps « make_chart » for such a follow-up (the previous turn shows
# a chart), and the main model calls edit_chart with only the change, the previous chart's data being in the
# harness's note (chartedit.note), exactly as the turn is built live. Labels from chartedit.parse_edit, checked by
# apply_edit; the bench cases of scripts/bench_charts.py never reach train.

CE_CHARTS = [  # (subject, labels, values, unit)
    ("Ventes par trimestre", ["T1", "T2", "T3", "T4"], [120, 150, 170, 210], ""),
    ("CA par région", ["Nord", "Sud", "Est", "Ouest"], [48, 35, 52, 41], "k€"),
    ("Inscriptions par mois", ["janvier", "février", "mars", "avril"], [310, 280, 355, 402], ""),
    ("Visites par jour", ["lundi", "mardi", "mercredi", "jeudi", "vendredi"], [820, 760, 905, 870, 990], ""),
    ("Sales by quarter", ["Q1", "Q2", "Q3", "Q4"], [80, 95, 90, 120], "k$"),
]
CE_TEMPLATES = [  # (template id, lang, request with {a} {b} {c} = labels, {ca} {cb} = colours, {n} = a new number)
    ("ce_colors", "fr", "change la couleur des barres : {ca} pour {a}, {cb} pour {b}"),
    ("ce_colors2", "fr", "mets {a} en {ca} et {b} en {cb}"),
    ("ce_all", "fr", "mets toutes les barres en {ca}"),
    ("ce_highlight", "fr", "mets {a} en {ca} et les autres barres en gris"),
    ("ce_sort", "fr", "trie le graphique par valeur décroissante"),
    ("ce_horizontal", "fr", "affiche-le en barres horizontales"),
    ("ce_pie", "fr", "mets-le en camembert"),
    ("ce_title", "fr", "change le titre en « {title} 2026 »"),
    ("ce_remove", "fr", "retire {c}"),
    ("ce_set", "fr", "mets {b} à {n}"),
    ("ce_colors_en", "en", "make {a} {ca} and {b} {cb}"),
    ("ce_sort_en", "en", "sort it highest first"),
    ("ce_horizontal_en", "en", "show it as horizontal bars"),
    ("ce_remove_en", "en", "remove {c}"),
]
# another request said right after a chart, with a colour, a sort verb or one of its labels in it (review of
# 02/12/2026: « Pourquoi le ciel est bleu ? » recoloured the chart): the router decides no chart, the model answers
CE_NO_TEMPLATES = [
    ("ceno_sky", "fr", "pourquoi le ciel est {ca} ?"),
    ("ceno_translate", "fr", "traduis en anglais : un ballon {ca}"),
    ("ceno_summary", "fr", "fais un résumé de ta réponse en {ca}"),
    ("ceno_sort", "fr", "range mes fichiers par date"),
    ("ceno_list", "fr", "supprime {a} de ma liste de courses"),
    ("ceno_why", "fr", "pourquoi {a} est plus haut que {b} ?"),
    ("ceno_sky_en", "en", "why is the sky {ca}?"),
    ("ceno_sort_en", "en", "sort my files by date"),
    ("ceno_why_en", "en", "why is {a} higher than {b}?"),
]
CE_COLORS = {"fr": ["bleu", "vert", "orange", "rouge", "violet", "jaune"], "en": ["blue", "green", "orange", "red",
                                                                                "purple", "yellow"]}  # fmt: skip


def chart_edit_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}: the router keeps make_chart for a change to the chart
    just shown (task « router », with the previous turn), and the main model calls edit_chart with the change
    (task « tool_call_extra », the harness's note carrying the previous chart)."""
    import bench_charts as BC

    from birds.harness import chartedit, followup
    from birds.harness.history import MEMO_LABELS, chart_line, memo
    from birds.harness.tools.chart import normalize_chart

    rng = random.Random(f"{seed}-chart-edit")
    held = {t for t, *_ in CE_TEMPLATES + CE_NO_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    bench = {R.fold(q) for q, *_ in BC.EDITS} | {R.fold(q) for q in BC.EDITS_NO}
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()
    tools = BIRD_TOOLS + [t for t in EXTRA_TOOLS if t["function"]["name"] in NATIVE | {"make_chart", "edit_chart"}]
    for title, labels, values, unit in CE_CHARTS:
        lang0 = "en" if title.isascii() and title.startswith("Sales") else "fr"
        ask = f"{'make a chart' if lang0 == 'en' else 'fais un graphique'} : {title.lower()}, " + ", ".join(
            f"{a} {v}" for a, v in zip(labels, values, strict=False))  # fmt: skip
        args = {"title": title, "columns": ["Libellé", "Valeur"], "rows": [[a, v] for a, v in zip(labels, values,
                strict=False)], **({"unit": unit} if unit else {})}  # fmt: skip
        spec = {**normalize_chart(args, lang0, ask)[0], "source": "request"}
        hist = [{"role": "user", "content": ask},
                {"role": "assistant", "content": "Voici le graphique.",
                 "memo": memo(lang0, [{"tool": "make_chart", "arguments": {}}], [], [], None, charts=[spec])}]  # fmt: skip
        prev = chartedit.previous_chart(hist)
        router_hist = [hist[0], {"role": "assistant", "content": "Voici le graphique.\n\n" + hist[1]["memo"]}]
        for tid, lang, tpl in CE_TEMPLATES:
            if lang != lang0:
                continue
            a, b, c = rng.sample(labels, 3)
            ca, cb = rng.sample(CE_COLORS[lang], 2)
            n = rng.randint(50, 500)
            text = tpl.format(a=a, b=b, c=c, ca=ca, cb=cb, n=n, title=title)
            if R.fold(text) in bench or R.fold(text) in seen:
                continue
            edit = chartedit.parse_edit(text, prev, lang)
            if edit is None or not chartedit.edit_ask(text, prev):
                continue
            try:
                chartedit.apply_edit(prev, edit, lang, text)
            except Exception:  # noqa: BLE001 - a label the harness would refuse is never taught
                continue
            seen.add(R.fold(text))
            split = "eval" if tid in held else "train"
            label = {"modules": [{"tool": "make_chart", "args": {}}], "agent": "off", "needs_web": False}
            rec = router_record(text, lang, router_hist, label, rng, f"{SOURCE}-{split}-ce{len(out[split]):06d}")
            out[split].append({**rec, "template": tid})
            if set(edit) <= {"sort", "title", "type"} and (followup.chart_edit(text) is not None
                                                           or followup.chart_retype(text)):  # fmt: skip
                continue  # the harness edits the chart's rows itself (followup.apply_chart_edit): no call to teach
            line = chart_line(prev, MEMO_LABELS[lang])
            msgs = [{"role": "system", "content": DEFAULT_SYSTEM[lang]},
                    {"role": "user", "content": text + chartedit.note(prev, lang)},
                    {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {
                        "name": "edit_chart", "arguments": edit}}]}]  # fmt: skip
            assert line in msgs[1]["content"]
            out[split].append({"id": f"{SOURCE}-{split}-cen{len(out[split]):06d}", "source": SOURCE,
                               "license": LICENSE, "lang": lang, "task": "tool_call_extra", "thinking": False,
                               "tools": tools, "messages": msgs, "template": tid})  # fmt: skip
        for tid, lang, tpl in CE_NO_TEMPLATES:
            if lang != lang0:
                continue
            a, b = rng.sample(labels, 2)
            text = tpl.format(a=a, b=b, ca=rng.choice(CE_COLORS[lang]))
            if R.fold(text) in bench or R.fold(text) in seen or chartedit.parse_edit(text, prev, lang) is not None:
                continue
            seen.add(R.fold(text))
            split = "eval" if tid in held else "train"
            label = {"modules": [], "agent": "off", "needs_web": False}
            rec = router_record(text, lang, router_hist, label, rng, f"{SOURCE}-{split}-ceno{len(out[split]):06d}")
            out[split].append({**rec, "template": tid})
    return out


# ---------------------------------------------------------------- next steps (birds/harness/nextsteps.py)
# The exact prompt (nextsteps.messages with the full capabilities line) and the suggestions JSON as the one
# assistant turn: in the user's voice, specific, the options of Bird's question as the user's answers, none after
# small talk. The eval cases of router_data.NEXTSTEPS_CASES never reach train.

NS_TEMPLATES = [  # (template id, lang, request, answer, [(needs, label, prompt)]) with {slots}
    ("ns_ask_format", "fr", "j'ai besoin de présenter {sujet} à {qui}",
     "Je peux préparer ce support sur {sujet}. Préférez-vous une présentation ou une note d'une page ?",
     [("office", "Fais une présentation", "Fais une présentation de {sujet} pour {qui}."),
      ("office", "Rédige une note d'une page", "Rédige une note d'une page sur {sujet} pour {qui}.")]),
    ("ns_ask_detail", "fr", "explique-moi {notion}",
     "{Notion} désigne… Voulez-vous un exemple chiffré ou une version plus courte ?",
     [("write", "Donne un exemple chiffré", "Donne un exemple chiffré de {notion}."),
      ("write", "Fais une version plus courte", "Explique {notion} en trois phrases.")]),
    ("ns_mail", "fr", "rédige un mail à {qui} pour {objet}",
     "Objet : {Objet}\n\nBonjour, je vous écris pour {objet}…",
     [("office", "Rends le ton plus chaleureux", "Rends ce mail à {qui} plus chaleureux."),
      ("office", "Ajoute une date limite", "Ajoute au mail une date limite de réponse."),
      ("office", "Traduis-le en anglais", "Traduis ce mail en anglais.")]),
    ("ns_deck", "fr", "fais une présentation sur {sujet}",
     "La présentation « {Sujet} » est dans le canevas : 5 diapositives.",
     [("office", "Ajoute une diapo de chiffres clés", "Ajoute une diapositive de chiffres clés sur {sujet}."),
      ("office", "Ajoute une conclusion", "Ajoute une diapositive de conclusion avec trois messages clés.")]),
    ("ns_info", "fr", "écris un mail à {qui} pour {objet}",
     "Il me manque l'adresse et la date. Pouvez-vous me les donner ?",
     [("office", "Rédige-le avec des champs à compléter", "Rédige le mail à {qui} avec l'adresse et la date à compléter.")]),
    ("ns_weather", "fr", "quel temps à {ville} {jour} ?",
     "{Jour} à {ville} : éclaircies, 4 à 12 °C, faible risque de pluie.",
     [("get_weather", "Donne la météo du lendemain", "Donne la météo à {ville} le lendemain de {jour}."),
      ("get_weather", "Compare avec {ville2}", "Compare la météo de {jour} à {ville} et à {ville2}.")]),
    ("ns_places", "fr", "trouve {lieux} près de {repere}",
     "Voici 5 adresses à moins de 600 m de {repere}, la plus proche à 150 m.",
     [("find_places", "Garde les plus proches", "Garde seulement {lieux} à moins de 300 m de {repere}."),
      ("find_places", "Trouve aussi des pharmacies", "Trouve des pharmacies près de {repere}.")]),
    ("ns_facts", "fr", "aide-moi à préparer {bilan}",
     "Volontiers. Quels sont vos principaux résultats et vos objectifs pour l'an prochain ?", []),
    ("ns_hello", "fr", "{salut}", "Bonjour ! Comment puis-je vous aider ?", []),
    ("ns_thanks", "fr", "{merci}", "Avec plaisir ! Bonne journée.", []),
    ("ns_ask_en", "en", "help me prepare {topic_en}",
     "Here is an outline for {topic_en}. Would you like a checklist or a timeline?",
     [("write", "Make a checklist", "Make a checklist for {topic_en}."),
      ("write", "Draw up a timeline", "Draw up a timeline for {topic_en}.")]),
    ("ns_mail_en", "en", "draft an email to {who} to {task}",
     "Subject: Quick update\n\nHi, I am writing to {task}…",
     [("office", "Make it shorter", "Make this email to {who} shorter."), ("office", "Add a call to action", "Add a clear call to action.")]),
    ("ns_thanks_en", "en", "{thanks_en}", "You're welcome! Have a great day.", []),
]
NS_SLOTS = {
    "sujet": ["le budget 2027", "notre offre de formation", "le plan de recrutement", "la nouvelle politique RSE"],
    "qui": ["le comité de direction", "l'équipe", "nos clients", "le conseil d'administration"],
    "notion": ["la TVA intracommunautaire", "l'amortissement", "le BFR", "la marge brute"],
    "objet": ["décaler la réunion à jeudi", "relancer le devis de mars", "remercier pour le rendez-vous"],
    "ville": ["Rennes", "Dijon", "Grenoble", "Brest"], "ville2": ["Tours", "Metz", "Annecy"],
    "jour": ["demain", "samedi", "dimanche"], "lieux": ["des boulangeries", "des cafés", "des librairies"],
    "repere": ["la gare de Rennes", "la place Stanislas", "l'hôtel de ville de Tours"],
    "bilan": ["mon bilan annuel", "mon entretien de mi-parcours", "ma revue de performance"],
    "salut": ["bonjour", "salut !", "coucou Bird"], "merci": ["merci !", "super, merci", "parfait, merci beaucoup"],
    "topic_en": ["a client workshop", "our quarterly review", "a product launch"],
    "who": ["John", "the team", "a supplier"], "task": ["move the meeting to Friday", "confirm the order"],
    "thanks_en": ["thanks!", "great, thank you", "perfect, thanks"],
}  # fmt: skip


def nextsteps_records(seed: int = 0, heldout_share: float = 0.12) -> dict:
    """{"train": […], "eval": […], "held": [template ids]}, like reflexion_records."""
    import router_data as D

    from birds.harness import nextsteps as N

    rng = random.Random(f"{seed}-nextsteps")
    banned = {R.fold(c[2]) for c in D.NEXTSTEPS_CASES}
    held = {t for t, *_ in NS_TEMPLATES if int(hashlib.sha1(f"{seed}{t}".encode()).hexdigest(), 16) % 1000
            < heldout_share * 1000 * 2}  # fmt: skip
    caps = {lg: N.capabilities(lg, None, None) for lg in ("fr", "en")}
    everything = set(N.all_ids()) | {"web_search"}  # every module on, as in the prompt the records teach
    out, seen = {"train": [], "eval": [], "held": sorted(held)}, set()

    def fill(text: str, pick: dict) -> str:
        def one(m):
            k = m.group(1)
            v = pick.setdefault(k.lower(), rng.choice(NS_SLOTS[k.lower()]))
            return v[:1].upper() + v[1:] if k[:1].isupper() else v

        return re.sub(r"\{(\w+)\}", one, text)

    for tid, lang, req, ans, sugg in NS_TEMPLATES:
        for _ in range(16):
            pick: dict = {}
            r, a = fill(req, pick), fill(ans, pick)
            items = [(n, fill(x, pick), fill(y, pick)) for n, x, y in sugg]
            k = R.fold(r + " " + a)
            if k in seen or R.fold(r) in banned:
                continue
            seen.add(k)
            target = [{"needs": n, "label": x, "prompt": y} for n, x, y in items]
            kept, dropped = N.validate({"suggestions": target}, lang=lang, available=everything)
            assert not dropped and len(kept) == len(target), (tid, dropped)  # it passes the live validation
            split = "eval" if tid in held else "train"
            msgs = N.messages(r, a, lang, caps[lang]) + [
                {"role": "assistant", "content": json.dumps({"suggestions": target}, ensure_ascii=False,
                                                            separators=(",", ":"))}]  # fmt: skip
            out[split].append({"id": f"{SOURCE}-{split}-n{len(out[split]):06d}", "source": SOURCE,
                               "license": LICENSE, "lang": lang, "task": "nextsteps", "thinking": False,
                               "messages": msgs, "template": tid})  # fmt: skip
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=6000, help="router records in train (native calls come on top)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    got = build(a.n, a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "eval", "bench_heldout"):
        with open(out / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for r in got[split]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / "stats.json").write_text(json.dumps(got["stats"], indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in got["stats"].items() if k in ("train", "eval", "bench_heldout", "filtered")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
